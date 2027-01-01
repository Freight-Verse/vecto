// @vitest-environment happy-dom
/* eslint-disable vue/one-component-per-file -- the test's stand-in components */
// Settings → Suggested Actions (brief 0051, board 126).
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { defineComponent, h } from "vue"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		Button: dc({
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit, attrs }) =>
				() =>
					h("button", { ...attrs, disabled: p.disabled, onClick: () => emit("click") }, p.label),
		}),
		FormControl: dc({
			props: { modelValue: [String, Number, Boolean], label: String, disabled: Boolean },
			emits: ["update:modelValue"],
			setup:
				(p, { emit }) =>
				() =>
					h("input", {
						"aria-label": p.label,
						value: p.modelValue,
						disabled: p.disabled,
						onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
					}),
		}),
		Switch: dc({ props: { modelValue: Boolean }, setup: () => () => h("input", { type: "checkbox" }) }),
		toast: { success: vi.fn(), error: vi.fn() },
	}
})

const get = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (...a: unknown[]) => get(...a),
}))
vi.mock("@/realtime", () => ({ useLive: () => {} }))
const tryInChat = vi.fn()
vi.mock("@/stores/chat", () => ({ useChat: () => ({ tryInChat }) }))

import SettingsSuggestedActions from "./SettingsSuggestedActions.vue"
import { useLayout } from "@/stores/layout"
import {
	actionAfterRefresh,
	actionChanges,
	actionDraft,
	reconcileOrder,
	samplePrompt,
	unknownPlaceholders,
	type ActionRow,
	type ActionsOverview,
} from "./suggestedActions"

const Frame = defineComponent({
	setup:
		(_p, { slots }) =>
		() =>
			h("div", [slots.actions?.(), slots.default?.(), slots.side?.()]),
})
const Dialog = defineComponent({
	props: {
		method: { type: String, default: "" },
		args: { type: Object, default: () => ({}) },
		open: Boolean,
		pin: { type: Function, default: null },
		show: { type: Function, default: null },
	},
	setup: (p) => () =>
		h("div", {
			"data-pin": p.pin
				? JSON.stringify(p.pin({ ok: true, version: "v1", modified: "m1", sort_order: 7 }))
				: "",
			"data-test": "dialog",
			// How the preview shows a new action's empty Send (its Now column), and Fill In.
			"data-show-send": p.show ? `${p.show("send", null)}|${p.show("send", "Fill In")}` : "",
			"data-method": p.method,
			"data-open": String(p.open),
			"data-args": JSON.stringify(p.args),
		}),
})

const row = (over: Partial<ActionRow>): ActionRow => ({
	name: "a1",
	label: "Summarize exceptions",
	prompt: "Summarize the exceptions in {view}.",
	page: "loads",
	only_when: null,
	kind: "Ask",
	send: "Send",
	roles: [],
	sort_order: 1,
	active: 1,
	vecto_default: true,
	modified: "2026-12-31 10:00:00",
	...over,
})

const DATA: ActionsOverview = {
	actions: [
		row({}),
		row({ name: "a2", label: "Mine", prompt: "Show {view}.", vecto_default: false, roles: ["Dispatcher"] }),
		row({ name: "a3", label: "Tender", prompt: "Tender {record}.", page: "load", kind: "Change" }),
	],
	pages: [
		{ id: "loads", label: "Loads List" },
		{ id: "load", label: "Load Form" },
		{ id: "any", label: "Any Page" },
	],
	categories: ["Draft", "Planning"],
	kinds: ["Ask", "Change"],
	sends: ["Send", "Fill In"],
	placeholders: ["record", "view", "customer"],
	roles: ["Dispatcher", "TMS Finance"],
	can_edit: true,
}

const mountPage = () =>
	mount(SettingsSuggestedActions, {
		global: {
			stubs: {
				SettingsFrame: Frame,
				WritePreviewDialog: Dialog,
				ToneBadge: { props: ["label"], template: "<span>{{ label }}</span>" },
				EmptyState: { props: ["title"], template: "<p data-test='empty'>{{ title }}</p>" },
			},
		},
	})

const saveArgs = (w: ReturnType<typeof mountPage>) =>
	JSON.parse(w.find('[data-method="vecto.api.ai_actions.save"]').attributes("data-args")!)

describe("the form's sample", () => {
	it("fills {record} and {customer} with a record of the chosen page's kind", () => {
		expect(samplePrompt("Insurance of {record}?", "carrier", "Carrier Form")).toBe(
			"Insurance of carrier Lone Star Freight (ID CAR-0007)?",
		)
		expect(samplePrompt("{record} vs {customer}", "customer", "Customer Form")).toBe(
			"customer Acme Retail (ID CUS-0012) vs customer Acme Retail (ID CUS-0012)",
		)
		expect(samplePrompt("Late {record} on {view}", "load", "Load Form")).toBe(
			"Late load L-00042 on Load Form",
		)
	})
})

describe("what a save sends", () => {
	it("sends every value for a new action and only changes for an edit", () => {
		const draft = actionDraft(null, "loads")
		draft.label = " New "
		draft.prompt = "Ask {view}"
		expect(actionChanges(null, draft)).toEqual({
			label: "New",
			prompt: "Ask {view}",
			page: "loads",
			only_when: null,
			kind: "Ask",
			send: "Send",
			roles: [],
			active: 1,
		})
		const existing = row({})
		const edit = actionDraft(existing)
		expect(actionChanges(existing, edit)).toEqual({})
		edit.roles = ["TMS Finance", "Dispatcher"]
		edit.active = false
		expect(actionChanges(existing, edit)).toEqual({ roles: ["Dispatcher", "TMS Finance"], active: 0 })
	})

	it("clears Only When when the action leaves the Load Form", () => {
		const tender = row({ page: "load", only_when: "Planning" })
		const draft = actionDraft(tender)
		draft.page = "loads"
		expect(actionChanges(tender, draft)).toEqual({ page: "loads", only_when: null })
	})

	it("keeps a pending order through a refresh with the fresh rows, and drops it when the set changes", () => {
		const a = row({ name: "a", label: "A" })
		const b = row({ name: "b", label: "B" })
		const renamed = row({ name: "a", label: "A renamed" })
		expect(reconcileOrder([b, a], [renamed, b])).toEqual([b, renamed])
		expect(reconcileOrder([b, a], [a, b, row({ name: "c" })])).toBeNull() // one added
		expect(reconcileOrder([b, a], [a])).toBeNull() // one deleted
		expect(reconcileOrder(null, [a])).toBeNull()
	})

	it("flags placeholders the server can't fill", () => {
		expect(unknownPlaceholders("Show {load} for { record }", ["record", "view"])).toEqual(["load"])
	})

	it("keeps an edit through a live refresh, and shows the fresh row without one", () => {
		const opened = row({})
		const fresh = row({ label: "Renamed", modified: "2026-12-31 11:00:00" })
		const draft = actionDraft(opened)
		expect(actionAfterRefresh(opened, draft, [fresh]).editing).toBe(fresh)
		draft.label = "Mine now"
		const kept = actionAfterRefresh(opened, draft, [fresh])
		expect(kept.editing).toBe(opened)
		expect(kept.draft.label).toBe("Mine now")
		// Deleted by someone else: an unchanged form closes; an edited one stays, so the edit isn't lost.
		expect(actionAfterRefresh(opened, actionDraft(opened), []).editing).toBeNull()
		expect(actionAfterRefresh(opened, draft, []).editing).toBe(opened)
	})
})

describe("Settings · Suggested Actions (board 126)", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		get.mockReset()
		tryInChat.mockReset()
	})

	it("lists one page's actions, and switches pages", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const labels = () => w.findAll('[data-part="vecto.settings.suggested_actions.row"]').map((r) => r.text())
		expect(labels()).toHaveLength(2)
		expect(labels()[1]).toContain("Dispatcher")
		expect(labels()[0]).toContain("All Roles")
		const pills = w.find('[data-part="vecto.settings.suggested_actions.pages"]')
		expect(pills.text()).toContain("Loads List · 2")
		await pills.findAll("button")[1].trigger("click")
		expect(labels()).toHaveLength(1)
		expect(labels()[0]).toContain("Tender")
		await pills.findAll("button")[2].trigger("click")
		expect(w.find('[data-test="empty"]').text()).toContain("No Actions on Any Page")
	})

	it("edits a row: changes only, no Delete for Vecto's own, Try in Chat fills the box", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		await w.findAll('[data-part="vecto.settings.suggested_actions.row"]')[0].trigger("click")
		const form = w.find('[data-part="vecto.settings.suggested_actions.form"]')
		expect(form.find('[data-part="vecto.settings.suggested_actions.delete"]').exists()).toBe(false)
		expect(
			form.find('[data-part="vecto.settings.suggested_actions.save"]').attributes("disabled"),
		).toBeDefined()
		await form.find('input[aria-label="Button Label *"]').setValue("Exceptions now")
		expect(saveArgs(w)).toEqual({
			action: "a1",
			values: { label: "Exceptions now" },
			modified: "2026-12-31 10:00:00",
		})
		expect(form.find('[data-part="vecto.settings.suggested_actions.preview"]').text()).toContain(
			"Summarize the exceptions in Loads List.",
		)
		await form.find('[data-part="vecto.settings.suggested_actions.try"]').trigger("click")
		expect(tryInChat).toHaveBeenCalledWith("Summarize the exceptions in Loads List.")
		await w.find('[data-part="vecto.settings.suggested_actions.discard"]').trigger("click")
		await w.findAll('[data-part="vecto.settings.suggested_actions.row"]')[1].trigger("click")
		expect(w.find('[data-part="vecto.settings.suggested_actions.delete"]').exists()).toBe(true)
		// Delete confirms the action its preview read.
		expect(JSON.parse(w.find('[data-method="vecto.api.ai_actions.delete"]').attributes("data-pin")!)).toEqual(
			{
				modified: "m1",
			},
		)
	})

	it("keeps a new action with only a role picked, and confirms it at the place its preview showed", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		await w.find('[data-part="vecto.settings.suggested_actions.add"]').trigger("click")
		const roles = w.find('[data-part="vecto.settings.suggested_actions.roles"]').findAll("button")
		await roles[1].trigger("click")
		// Picking a role is an edit: opening another action waits for it to be saved or discarded.
		await w.findAll('[data-part="vecto.settings.suggested_actions.row"]')[0].trigger("click")
		expect(w.find('input[aria-label="Button Label *"]').element).toHaveProperty("value", "")
		expect(w.find('[data-part="vecto.settings.suggested_actions.discard"]').exists()).toBe(true)
		const pin = JSON.parse(w.find('[data-method="vecto.api.ai_actions.save"]').attributes("data-pin")!)
		expect(pin.values.sort_order).toBe(7)
	})

	it("shows a new action's empty When Clicked as empty in the preview (Codex)", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		await w.find('[data-part="vecto.settings.suggested_actions.add"]').trigger("click")
		const shownSend = w.find('[data-method="vecto.api.ai_actions.save"]').attributes("data-show-send")!
		expect(shownSend.split("|")[0]).not.toBe("Send Right Away")
		expect(shownSend.split("|")[1]).toBe("Put It in the Message Box")
	})

	it("refuses to save a question with a placeholder the page can't fill", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		await w.find('[data-part="vecto.settings.suggested_actions.add"]').trigger("click")
		const form = w.find('[data-part="vecto.settings.suggested_actions.form"]')
		await form.find('input[aria-label="Button Label *"]').setValue("Ask")
		await form.find('input[aria-label="What It Asks Vecto AI *"]').setValue("Show {load}")
		expect(form.text()).toContain("{load} can't be filled in")
		expect(
			form.find('[data-part="vecto.settings.suggested_actions.save"]').attributes("disabled"),
		).toBeDefined()
		await form.find('input[aria-label="What It Asks Vecto AI *"]').setValue("Show {view}")
		expect(
			form.find('[data-part="vecto.settings.suggested_actions.save"]').attributes("disabled"),
		).toBeUndefined()
		expect(saveArgs(w).values).toMatchObject({
			label: "Ask",
			page: "loads",
			kind: "Ask",
			active: 1,
			roles: [],
		})
	})

	it("drops a pending order when a refresh adds an action to the page", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const handle = () => w.findAll('[data-part="vecto.settings.suggested_actions.row"] button')
		await handle()[0].trigger("keydown", { key: "ArrowDown" })
		expect(w.find('[data-part="vecto.settings.suggested_actions.order-bar"]').exists()).toBe(true)
		expect(
			JSON.parse(w.find('[data-method="vecto.api.ai_actions.reorder"]').attributes("data-args")!),
		).toEqual({
			page: "loads",
			order: ["a2", "a1"],
		})
		get.mockResolvedValue({ ...DATA, actions: [...DATA.actions, row({ name: "a4", label: "New one" })] })
		await (w.vm as unknown as { load: () => Promise<void> }).load()
		await flushPromises()
		expect(w.find('[data-part="vecto.settings.suggested_actions.order-bar"]').exists()).toBe(false)
		expect(w.text()).toContain("New one")
	})

	it("confirms a reset with the version its preview read", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const reset = w.find('[data-method="vecto.api.ai_actions.reset_defaults"]')
		expect(JSON.parse(reset.attributes("data-pin")!)).toEqual({ version: "v1" })
	})

	it("keeps unsaved work: a new order and an edited action must be saved or discarded first", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const rows = () => w.findAll('[data-part="vecto.settings.suggested_actions.row"]')
		const pills = () => w.find('[data-part="vecto.settings.suggested_actions.pages"]').findAll("button")
		// A new order stays when another page is picked.
		await rows()[0].find("button").trigger("keydown", { key: "ArrowDown" })
		await pills()[1].trigger("click")
		expect(w.find('[data-part="vecto.settings.suggested_actions.order-bar"]').exists()).toBe(true)
		expect(rows().map((r) => r.text())[0]).toContain("Mine")
		await w
			.find('[data-part="vecto.settings.suggested_actions.order-bar"]')
			.findAll("button")[0]
			.trigger("click")
		// An edited action stays open when another row or Add Action is clicked.
		await rows()[0].trigger("click")
		const label = () => w.find('input[aria-label="Button Label *"]')
		await label().setValue("Edited")
		await rows()[1].trigger("click")
		await w.find('[data-part="vecto.settings.suggested_actions.add"]').trigger("click")
		await w.find('[data-part="vecto.settings.suggested_actions.form"]').trigger("keydown", { key: "Escape" })
		expect((label().element as HTMLInputElement).value).toBe("Edited")
		await w.find('[data-part="vecto.settings.suggested_actions.discard"]').trigger("click")
		expect((label().element as HTMLInputElement).value).toBe("Summarize exceptions")
		await rows()[1].trigger("click")
		expect((label().element as HTMLInputElement).value).toBe("Mine")
	})

	it("keeps an edit and an order apart, pins the order's version, and discards to the latest row", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const rows = () => w.findAll('[data-part="vecto.settings.suggested_actions.row"]')
		const form = () => w.find('[data-part="vecto.settings.suggested_actions.form"]')
		const bar = () => w.find('[data-part="vecto.settings.suggested_actions.order-bar"]')
		// An edit waits: no order starts under it.
		await rows()[0].trigger("click")
		await w.find('input[aria-label="Button Label *"]').setValue("Edited")
		await rows()[0].find("button").trigger("keydown", { key: "ArrowDown" })
		expect(bar().exists()).toBe(false)
		await w.find('[data-part="vecto.settings.suggested_actions.discard"]').trigger("click")
		// An order closes the unchanged form, and no action opens until it's saved or discarded.
		await rows()[0].find("button").trigger("keydown", { key: "ArrowDown" })
		expect(bar().exists()).toBe(true)
		expect(form().exists()).toBe(false)
		await rows()[0].trigger("click")
		expect(form().exists()).toBe(false)
		const reorder = w.find('[data-method="vecto.api.ai_actions.reorder"]')
		expect(JSON.parse(reorder.attributes("data-pin")!)).toEqual({ version: "v1" })
		// Moved back to where it's saved: no order is left waiting.
		await rows()[0].find("button").trigger("keydown", { key: "ArrowDown" })
		expect(bar().exists()).toBe(false)
		// Another admin then saves a new order: it shows as theirs, not as a change waiting here.
		get.mockResolvedValue({ ...DATA, actions: [DATA.actions[1], DATA.actions[0], ...DATA.actions.slice(2)] })
		await (w.vm as unknown as { load: () => Promise<void> }).load()
		await flushPromises()
		expect(bar().exists()).toBe(false)
		get.mockResolvedValue(DATA)
		await (w.vm as unknown as { load: () => Promise<void> }).load()
		await flushPromises()
		await rows()[0].trigger("click")
		await w.find('input[aria-label="Button Label *"]').setValue("Edited")
		// Another admin renames it during the edit: Discard shows their label and takes the new `modified`.
		get.mockResolvedValue({
			...DATA,
			actions: [row({ label: "Theirs", modified: "2026-12-31 12:00:00" }), ...DATA.actions.slice(1)],
		})
		await (w.vm as unknown as { load: () => Promise<void> }).load()
		await flushPromises()
		await w.find('[data-part="vecto.settings.suggested_actions.discard"]').trigger("click")
		expect((w.find('input[aria-label="Button Label *"]').element as HTMLInputElement).value).toBe("Theirs")
		await w.find('input[aria-label="Button Label *"]').setValue("Mine again")
		expect(
			JSON.parse(w.find('[data-method="vecto.api.ai_actions.save"]').attributes("data-args")!).modified,
		).toBe("2026-12-31 12:00:00")
	})

	it("closes a Delete preview when another admin deletes that action, so the next form doesn't open one (Codex)", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const rows = () => w.findAll('[data-part="vecto.settings.suggested_actions.row"]')
		await rows()[1].trigger("click")
		await w.find('[data-part="vecto.settings.suggested_actions.delete"]').trigger("click")
		get.mockResolvedValue({ ...DATA, actions: DATA.actions.filter((a) => a.name !== "a2") })
		await (w.vm as unknown as { load: () => Promise<void> }).load()
		await flushPromises()
		await rows()[0].trigger("click")
		const del = w.find('[data-method="vecto.api.ai_actions.delete"]')
		expect(del.exists() ? del.attributes("data-open") : "false").toBe("false")
	})

	it("closes the order preview when another admin's change undoes the order (Codex)", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const rows = () => w.findAll('[data-part="vecto.settings.suggested_actions.row"]')
		await rows()[0].find("button").trigger("keydown", { key: "ArrowDown" })
		await w.find('[data-part="vecto.settings.suggested_actions.preview-order"]').trigger("click")
		// Another admin adds an action to this page: the order no longer names every row and is dropped.
		get.mockResolvedValue({ ...DATA, actions: [...DATA.actions, row({ name: "a9", label: "Theirs" })] })
		await (w.vm as unknown as { load: () => Promise<void> }).load()
		await flushPromises()
		await rows()[0].find("button").trigger("keydown", { key: "ArrowDown" })
		expect(w.find('[data-method="vecto.api.ai_actions.reorder"]').attributes("data-open")).toBe("false")
	})

	it("previews an order against the page version its list was loaded at (Codex)", async () => {
		get.mockResolvedValue({ ...DATA, versions: { loads: "v-loaded" } })
		const w = mountPage()
		await flushPromises()
		await w
			.findAll('[data-part="vecto.settings.suggested_actions.row"]')[0]
			.find("button")
			.trigger("keydown", {
				key: "ArrowDown",
			})
		// Another admin's change arrives: the order still previews against the version it started from.
		get.mockResolvedValue({ ...DATA, versions: { loads: "v-newer" } })
		await (w.vm as unknown as { load: () => Promise<void> }).load()
		await flushPromises()
		const args = JSON.parse(w.find('[data-method="vecto.api.ai_actions.reorder"]').attributes("data-args")!)
		expect(args.version).toBe("v-loaded")
	})

	it("waits for an open edit before Preview Order or Reset", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const opened = (method: string) =>
			w.find(`[data-method="vecto.api.ai_actions.${method}"]`).attributes("data-open")
		await w.findAll('[data-part="vecto.settings.suggested_actions.row"]')[0].trigger("click")
		await w.find('input[aria-label="Button Label *"]').setValue("Edited")
		await w.find('[data-part="vecto.settings.suggested_actions.reset"]').trigger("click")
		expect(opened("reset_defaults")).toBe("false") // only the edit is open
		await w.find('[data-part="vecto.settings.suggested_actions.discard"]').trigger("click")
		await w
			.findAll('[data-part="vecto.settings.suggested_actions.row"]')[0]
			.find("button")
			.trigger("keydown", {
				key: "ArrowDown",
			})
		await w.find('[data-part="vecto.settings.suggested_actions.reset"]').trigger("click")
		expect(opened("reset_defaults")).toBe("false") // the new order still waits
		await w.find('[data-part="vecto.settings.suggested_actions.preview-order"]').trigger("click")
		expect(opened("reorder")).toBe("true")
	})

	it("deletes the version it opened, and waits for a pending order; Try in Chat keeps work when it would leave", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const rows = () => w.findAll('[data-part="vecto.settings.suggested_actions.row"]')
		await rows()[1].trigger("click")
		const del = () => w.find('[data-method="vecto.api.ai_actions.delete"]')
		expect(JSON.parse(del().attributes("data-args")!)).toEqual({
			action: "a2",
			modified: "2026-12-31 10:00:00",
		})
		// A new order closes the form, so neither Delete nor Try in Chat runs under it.
		await rows()[0].find("button").trigger("keydown", { key: "ArrowDown" })
		expect(w.find('[data-part="vecto.settings.suggested_actions.delete"]').exists()).toBe(false)
		await w
			.find('[data-part="vecto.settings.suggested_actions.order-bar"]')
			.findAll("button")[0]
			.trigger("click")
		await rows()[1].trigger("click")
		// The panel is locked closed: Try in Chat would leave the page with the edit unsaved.
		useLayout().$patch({ lockedPaths: ["chat.open"], chat: { open: false, fullScreen: false, width: 384 } })
		await w.find('input[aria-label="Button Label *"]').setValue("Edited")
		await w.find('[data-part="vecto.settings.suggested_actions.try"]').trigger("click")
		expect(tryInChat).not.toHaveBeenCalled()
		await w.find('[data-part="vecto.settings.suggested_actions.discard"]').trigger("click")
		await w.find('[data-part="vecto.settings.suggested_actions.try"]').trigger("click")
		expect(tryInChat).toHaveBeenCalledWith("Show Loads List.")
		await w.find('[data-part="vecto.settings.suggested_actions.delete"]').trigger("click")
		expect(del().attributes("data-open")).toBe("true")
	})

	it("drops a reply older than the last", async () => {
		let first: (v: ActionsOverview) => void = () => {}
		get
			.mockImplementationOnce(() => new Promise((r) => (first = r)))
			.mockResolvedValueOnce({
				...DATA,
				actions: [row({ label: "Fresh" })],
			})
		const w = mountPage()
		await (w.vm as unknown as { load: () => Promise<void> }).load() // a live refresh while the first is out
		first(DATA) // the older reply comes last
		await flushPromises()
		expect(w.text()).toContain("Fresh")
		expect(w.text()).not.toContain("Summarize exceptions")
	})
})
