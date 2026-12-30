// @vitest-environment happy-dom
// Settings (brief 0037): the section list, the values a save sends, and the Load Statuses screen.
import { describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { createMemoryHistory, createRouter } from "vue-router"
import { settingsGroups, shown } from "@/settings"
import type { Space } from "@/types"
import {
	afterRefresh,
	moveRow,
	newRow,
	orderChanged,
	sequencesFor,
	statusChanges,
	statusDraft,
	type StatusRow,
} from "./statuses"
import { viewMatches } from "./layouts"
import {
	bandScale,
	formatChanges,
	formatOf,
	intakeModelOptions,
	withIntakeDestination,
	withChatDestinations,
	chatDestinationLines,
	markupOf,
	NO_MODEL,
	newValues,
	valueChanges,
} from "./vectoSettings"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const pass = dc({
		setup:
			(_p, { slots }) =>
			() =>
				h("div", slots.default?.()),
	})
	const input = dc({
		props: { modelValue: [String, Number, Boolean], label: String, disabled: Boolean },
		emits: ["update:modelValue"],
		setup:
			(p, { emit }) =>
			() =>
				h("input", {
					"aria-label": p.label,
					disabled: p.disabled,
					value: p.modelValue,
					onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
				}),
	})
	return {
		Button: dc({
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit }) =>
				() =>
					h("button", { disabled: p.disabled, onClick: () => emit("click") }, p.label),
		}),
		FormControl: input,
		TextInput: input,
		Switch: input,
		Select: input,
		TabButtons: input,
		Tooltip: pass,
		Dialog: pass,
		toast: { success: vi.fn() },
	}
})

const STATUSES = {
	categories: ["Draft", "In Transit", "Cancelled"],
	can_edit: true,
	statuses: [
		{ ...newRow(), name: "Draft", status_name: "Draft", category: "Draft", sequence: 1, modified: "m1" },
		{
			...newRow(),
			name: "Delayed",
			status_name: "Delayed",
			category: "In Transit",
			color: "Orange",
			sequence: 9,
			loads: 4,
			in_use: true,
			modified: "m2",
		},
	],
}
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: vi.fn(async () => STATUSES),
}))

const space = (states: Record<string, "ok" | "no_access">): Space =>
	({
		id: "vecto",
		pages: Object.entries(states).map(([id, state]) => ({
			id,
			slug: id,
			title: id,
			legacy_path: id === "settings" ? "/settings" : `/settings/${id.replace("settings-", "")}`,
			blocks: [{ state }],
		})),
	}) as unknown as Space

describe("settings helpers", () => {
	it("lists the sections the user may open, grouped", () => {
		const groups = settingsGroups(
			space({
				settings: "ok",
				"settings-compliance": "ok",
				"settings-vecto": "no_access",
				"settings-layouts": "ok",
			}),
		)
		expect(groups.map((g) => g.group)).toEqual(["Operations", "App"])
		expect(groups[0].links.map((l) => l.to)).toEqual(["/settings", "/settings/compliance"])
		expect(groups[1].links.map((l) => l.page)).toEqual(["settings-layouts"])
		expect(settingsGroups(null)).toEqual([])
	})

	it("sends only what changed", () => {
		const row = {
			...newRow(),
			name: "Delayed",
			status_name: "Delayed",
			category: "In Transit",
			sequence: 9,
		} as StatusRow
		const draft = { ...statusDraft(row), status_name: "Running Late ", is_active: false }
		expect(statusChanges(row, draft)).toEqual({ status_name: "Running Late", is_active: 0 })
		const added = statusChanges(newRow(), {
			...statusDraft(null),
			status_name: "Rolled",
			category: "In Transit",
		})
		expect(added).toEqual({ status_name: "Rolled", category: "In Transit", color: "Blue", is_active: 1 })
		expect(
			valueChanges(
				{ refresh_interval: 60, map_style_url: null },
				{ refresh_interval: 60, map_style_url: "" },
			),
		).toEqual({})
		expect(valueChanges({ auto_invoice_on_delivery: 0 }, { auto_invoice_on_delivery: true })).toEqual({
			auto_invoice_on_delivery: 1,
		})
		const rows = [
			{ document_type: "Trip", prefix: "TR-", digits: 5, suffix: "", format: "TR-#####", next: "TR-00001" },
		]
		expect(
			formatChanges(rows, [{ document_type: "Trip", prefix: "TR-", digits: "5", suffix: "" }]),
		).toBeNull()
		expect(formatOf({ document_type: "Trip", prefix: "TRP-", digits: "4", suffix: "" })).toBe("TRP-####")
		expect([shown(true), shown(0), shown(null), shown(5)]).toEqual(["On", "Off", "—", "5"])
	})
})

describe("new record values", () => {
	it("sends every value, so Active off reaches a DocType whose default is on", () => {
		expect(
			newValues({
				document_type_name: " W-9 ",
				is_required: true,
				has_expiry: false,
				is_active: false,
				description: "",
			}),
		).toEqual({ document_type_name: "W-9", is_required: 1, has_expiry: 0, is_active: 0 })
	})
})

describe("margin bands", () => {
	it("keeps 0–40% for usual limits and grows for higher ones", () => {
		expect(bandScale(10, 15)).toEqual({ max: 40, ticks: [0, 10, 20, 30, 40] })
		expect(bandScale(10, 45).max).toBe(60)
		expect(bandScale(30, 70).max).toBe(100)
		expect(bandScale(0, 100)).toEqual({ max: 100, ticks: [0, 20, 40, 60, 80, 100] })
	})

	it("turns a margin into the markup it equals", () => {
		expect(markupOf(15)).toBe(17.6)
		expect(markupOf(50)).toBe(100)
		expect(markupOf(0)).toBe(0)
		expect(markupOf(100)).toBeNull()
	})
})

describe("role layout switch", () => {
	it("saves only the view loaded for the picked scope and role", () => {
		const view = { scope: "Role", role: "Dispatcher" }
		expect(viewMatches(view, "Role", "Dispatcher")).toBe(true)
		expect(viewMatches(view, "Role", "Tracking Rep")).toBe(false)
		expect(viewMatches(view, "App", "Dispatcher")).toBe(false)
		expect(viewMatches({ scope: "App", role: null }, "App", "Tracking Rep")).toBe(true)
		expect(viewMatches(null, "App", "")).toBe(false)
	})
})

describe("status form during a live refresh", () => {
	const opened: StatusRow = {
		...newRow(),
		name: "Covering",
		status_name: "Covering",
		category: "Tendering",
		color: "Cyan",
		modified: "t1",
	}
	const fresh: StatusRow = { ...opened, color: "Red", modified: "t2" }

	it("keeps the opened row and its timestamp while the form has edits", () => {
		const draft = { ...statusDraft(opened), customer_label: "Booked" }
		const out = afterRefresh(opened, draft, [fresh])
		expect(out.editing?.modified).toBe("t1")
		expect(out.draft).toBe(draft)
		expect(statusChanges(out.editing, out.draft)).toEqual({ customer_label: "Booked" })
	})

	it("shows the fresh row when the form has no edits", () => {
		const out = afterRefresh(opened, statusDraft(opened), [fresh])
		expect(out.editing?.modified).toBe("t2")
		expect(out.draft.color).toBe("Red")
	})
})

describe("status order", () => {
	const row = (name: string, category: string, sequence: number): StatusRow => ({
		...newRow(),
		name,
		status_name: name,
		category,
		sequence,
	})
	const rows = [
		row("Draft", "Draft", 10),
		row("Tendered", "Tendering", 30),
		row("Covering", "Tendering", 35),
		row("Covered", "Covered", 40),
	]

	it("moves a status only within its category", () => {
		const moved = moveRow(rows, "Covering", 1)
		expect(moved.map((r) => r.name)).toEqual(["Draft", "Covering", "Tendered", "Covered"])
		expect(moveRow(rows, "Covering", 3)).toBe(rows)
		expect(moveRow(rows, "Draft", 1)).toBe(rows)
		expect(orderChanged(rows, moved)).toBe(true)
		expect(orderChanged(rows, rows.slice())).toBe(false)
	})

	it("gives each category its own sequence numbers in the new order", () => {
		const moved = moveRow(rows, "Covering", 1)
		expect(sequencesFor(rows, moved)).toEqual({ Draft: 10, Covering: 30, Tendered: 35, Covered: 40 })
	})

	it("makes tied sequence numbers distinct so the new order saves", () => {
		const tied = [row("A", "Tendering", 10), row("B", "Tendering", 10)]
		expect(sequencesFor(tied, [tied[1], tied[0]])).toEqual({ B: 10, A: 11 })
	})
})

describe("SettingsStatuses", () => {
	it("groups by category and keeps an in-use status's category", async () => {
		document.body.innerHTML = '<div id="page-actions"></div>' // the header's slot for page actions
		setActivePinia(createPinia())
		const { default: Page } = await import("./SettingsStatuses.vue")
		const router = createRouter({
			history: createMemoryHistory(),
			routes: [{ path: "/:p(.*)*", component: Page }],
		})
		const w = mount(Page, {
			global: { plugins: [router], stubs: { WritePreviewDialog: true, ToneBadge: true, LinkValue: true } },
		})
		await flushPromises()
		const rows = w.findAll('[data-part="vecto.settings.statuses.table"] tbody tr')
		expect(rows).toHaveLength(2)
		expect(rows[1].text()).toContain("In Transit")
		await rows[1].trigger("click")
		const form = w.find('[data-part="vecto.settings.statuses.form"]')
		expect(form.text()).toContain("4 loads use it, so its category stays")
		expect(form.find('input[aria-label="Category *"]').attributes("disabled")).toBeDefined()
		expect(form.text()).not.toContain("Billable Cancellation")
	})
})

describe("SettingsBillStatuses", () => {
	it("is the same screen for freight bills: their count, no customer or carrier labels", async () => {
		document.body.innerHTML = '<div id="page-actions"></div>'
		setActivePinia(createPinia())
		const { get } = await import("@/api")
		vi.mocked(get).mockResolvedValueOnce({
			categories: ["Received", "Disputed", "Approved", "Posted", "Cancelled"],
			can_edit: true,
			statuses: [
				{
					...newRow(),
					name: "Received",
					status_name: "Received",
					category: "Received",
					sequence: 1,
					bills: 7,
					in_use: true,
					modified: "m1",
				},
			],
		})
		const { default: Page } = await import("./SettingsBillStatuses.vue")
		const router = createRouter({
			history: createMemoryHistory(),
			routes: [{ path: "/:p(.*)*", component: Page }],
		})
		const w = mount(Page, {
			global: { plugins: [router], stubs: { WritePreviewDialog: true, ToneBadge: true, LinkValue: true } },
		})
		await flushPromises()
		expect(vi.mocked(get)).toHaveBeenLastCalledWith("vecto.api.freight_bill_status.search")
		const table = w.find('[data-part="vecto.settings.statuses.table"]')
		expect(table.text()).not.toContain("Customer Label")
		await table.find("tbody tr").trigger("click")
		const form = w.find('[data-part="vecto.settings.statuses.form"]')
		expect(form.text()).toContain("7 freight bills use it, so its category stays")
		expect(form.find('input[aria-label="Customer Label"]').exists()).toBe(false)
	})
})

describe("SettingsVecto", () => {
	it("mounts, and another Intake Model turns reading off until it's saved", async () => {
		document.body.innerHTML = '<div id="page-actions"></div>'
		setActivePinia(createPinia())
		const { get } = await import("@/api")
		vi.mocked(get).mockResolvedValueOnce({
			modified: "m1",
			can_edit: true,
			values: { intake_model: "Claude", intake_reads_documents: 1 },
			titles: {},
			keys: {},
			number_formats: [],
			intake_model_ready: true,
			intake_paused: "The Intake Model's provider or endpoint changed since reading was turned on.",
			ai_models: [
				{
					name: "Claude",
					model_id: "anthropic/claude-opus-5-5",
					provider: "anthropic",
					endpoint: "",
					destination: "d1",
				},
				{
					name: "GPT",
					model_id: "openai/gpt-x",
					provider: "openai",
					endpoint: "https://llm.example.com/v1",
					destination: "d2",
				},
			],
		})
		const { default: Page } = await import("./SettingsVecto.vue")
		const router = createRouter({
			history: createMemoryHistory(),
			routes: [{ path: "/:p(.*)*", component: Page }],
		})
		const w = mount(Page, {
			global: { plugins: [router], stubs: { WritePreviewDialog: true, LinkValue: true } },
		})
		await flushPromises()
		const card = w.find('[data-part="vecto.settings.vecto.ai"]')
		expect(card.exists()).toBe(true)
		const [model, reads] = card.findAll("input")
		expect(reads.attributes("value")).toBe("true")
		expect(reads.attributes("disabled")).toBeUndefined()
		expect(card.find('[data-part="vecto.settings.vecto.ai.paused"]').text()).toContain("endpoint changed")
		const where = () => card.find('[data-part="vecto.settings.vecto.ai.destination"]').text()
		expect(where()).toBe("Sends documents to anthropic, at its own endpoint.")
		await model.setValue("GPT")
		expect(where()).toBe("Sends documents to openai at https://llm.example.com/v1.")
		expect(reads.attributes("value")).toBe("false")
		expect(reads.attributes("disabled")).toBeDefined()
		expect(card.text()).toContain("save it, then turn reading on again")
		await model.setValue("Claude") // back to the saved model: reading as saved
		expect(reads.attributes("value")).toBe("true")
		await reads.setValue("") // the admin turns reading off…
		expect(reads.attributes("value")).toBe("false")
		await model.setValue("GPT") // …looks at another model and comes back: still off
		await model.setValue("Claude")
		expect(reads.attributes("value")).toBe("false")
	})
	it("can't turn reading on for a saved model with no destination to agree to, but can turn it off", async () => {
		document.body.innerHTML = '<div id="page-actions"></div>'
		setActivePinia(createPinia())
		const { get } = await import("@/api")
		const settings = (reads: number) => ({
			modified: "m1",
			can_edit: true,
			values: { intake_model: "Restricted", intake_reads_documents: reads },
			titles: {},
			keys: {},
			number_formats: [],
			intake_model_ready: true,
			intake_paused: null,
			ai_models: [],
		})
		const { default: Page } = await import("./SettingsVecto.vue")
		const router = createRouter({
			history: createMemoryHistory(),
			routes: [{ path: "/:p(.*)*", component: Page }],
		})
		for (const [reads, disabled] of [
			[0, true],
			[1, false],
		] as const) {
			vi.mocked(get).mockResolvedValueOnce(settings(reads))
			const w = mount(Page, {
				global: { plugins: [router], stubs: { WritePreviewDialog: true, LinkValue: true } },
			})
			await flushPromises()
			const switchInput = w.find('[data-part="vecto.settings.vecto.ai"]').findAll("input")[1]
			expect(switchInput.attributes("disabled") !== undefined).toBe(disabled)
			w.unmount()
		}
	})
})

describe("two sidebars", () => {
	it("a save reloads the chat panel's status: chat turned on there shows at once", async () => {
		document.body.innerHTML = '<div id="page-actions"></div>'
		setActivePinia(createPinia())
		const { get } = await import("@/api")
		vi.mocked(get).mockResolvedValue({
			modified: "m1",
			can_edit: true,
			values: {},
			titles: {},
			keys: {},
			number_formats: [],
			ai_models: [],
		})
		const { useChat } = await import("@/stores/chat")
		const status = vi.spyOn(useChat(), "loadStatus").mockResolvedValue()
		const { default: Page } = await import("./SettingsVecto.vue")
		const router = createRouter({
			history: createMemoryHistory(),
			routes: [{ path: "/:p(.*)*", component: Page }],
		})
		const w = mount(Page, {
			global: { plugins: [router], stubs: { WritePreviewDialog: true, LinkValue: true } },
		})
		await flushPromises()
		w.findComponent({ name: "WritePreviewDialog" }).vm.$emit("done", { ok: true })
		await flushPromises()
		expect(status).toHaveBeenCalled()
		w.unmount()
	})

	it("folds the app sidebar under a page sidebar unless the user opens it", async () => {
		const { railed } = await import("@/secondaryNav")
		expect(railed(false, 0, false)).toBe(false)
		expect(railed(false, 1, false)).toBe(true)
		expect(railed(false, 1, true)).toBe(false)
		expect(railed(true, 0, false)).toBe(true)
	})
})

describe("intake model choices", () => {
	it("lists No Model and the models that are on", () => {
		const opts = intakeModelOptions([{ name: "Claude" }, { name: "GPT" }], null)
		expect(opts.map((o) => o.value)).toEqual([NO_MODEL, "Claude", "GPT"])
		expect(opts.every((o) => o.value !== "")).toBe(true) // Select can't take an empty value
	})
	it("keeps a stored model that was turned off, marked Off", () => {
		const opts = intakeModelOptions([{ name: "Claude" }], "Old Model")
		expect(opts.at(-1)).toEqual({ label: "Old Model (Off)", value: "Old Model" })
		expect(intakeModelOptions([{ name: "Claude" }], "Claude")).toHaveLength(2)
	})
	it("shows only the stored model, never Off, to people without the list", () => {
		expect(intakeModelOptions(null, "Claude")).toEqual([{ label: "Claude", value: "Claude" }])
		expect(intakeModelOptions(null, null)).toEqual([{ label: "No Model", value: NO_MODEL }])
	})
	it("turning reading on carries the destination shown, and only then", () => {
		const models = [
			{ name: "GPT", model_id: "openai/x", provider: "openai", endpoint: "", destination: "d2" },
		]
		const off = { intake_reads_documents: 0 }
		expect(withIntakeDestination({ intake_reads_documents: 1 }, off, models, "GPT")).toEqual({
			intake_reads_documents: 1,
			intake_destination: "d2",
		})
		expect(
			withIntakeDestination({ intake_reads_documents: 0 }, { intake_reads_documents: 1 }, models, "GPT"),
		).toEqual({ intake_reads_documents: 0 })
		expect(withIntakeDestination({ x: 1 }, off, models, "GPT")).toEqual({ x: 1 })
	})
	it("turning chat on carries every destination shown, and only then (brief 0049)", () => {
		const shown = [
			{ destination: "d1", provider: "anthropic", endpoint: "", models: ["Claude"] },
			{ destination: "d2", provider: "openai", endpoint: "https://llm.example.com", models: ["GPT", "Mini"] },
		]
		expect(withChatDestinations({ chat_sends_data: 1 }, { chat_sends_data: 0 }, shown)).toEqual({
			chat_sends_data: 1,
			chat_destinations: ["d1", "d2"],
		})
		expect(withChatDestinations({ chat_sends_data: 1 }, { chat_sends_data: 1 }, shown)).toEqual({
			chat_sends_data: 1,
		})
		expect(withChatDestinations({ chat_max_tokens: 9000 }, { chat_sends_data: 0 }, shown)).toEqual({
			chat_max_tokens: 9000,
		})
		expect(chatDestinationLines(shown)).toEqual([
			"anthropic, at its own endpoint: Claude",
			"openai at https://llm.example.com: GPT, Mini",
		])
	})
	it("doesn't call a model Off that is on but not this admin's to pick", () => {
		expect(intakeModelOptions([{ name: "Claude" }], "Restricted", true).at(-1)).toEqual({
			label: "Restricted",
			value: "Restricted",
		})
	})
})
