// @vitest-environment happy-dom
// The Exceptions workbench (brief 0042 part 3): filters, time left to act, the resolve form, a stale answer and a
// live refresh while someone is resolving.
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { createMemoryHistory, createRouter } from "vue-router"
import {
	actWithin,
	allCount,
	blankResolve,
	holdRefresh,
	keepSelection,
	resolveArgs,
	resolveReasons,
	searchArgs,
	typeRows,
	vocabChoices,
	vocabDraft,
	vocabValues,
	type ExceptionDetail,
	type ExceptionItem,
	type ExceptionPage,
} from "./exceptions"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const input = dc({
		props: { modelValue: [String, Number, Boolean], ariaLabel: String },
		emits: ["update:modelValue"],
		setup:
			(p, { emit, attrs }) =>
			() =>
				h("input", {
					"aria-label": (attrs["aria-label"] as string) ?? p.ariaLabel,
					value: p.modelValue,
					onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
				}),
	})
	return {
		Button: dc({
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit, slots }) =>
				() =>
					h("button", { disabled: p.disabled, onClick: () => emit("click") }, [p.label, slots.icon?.()]),
		}),
		TextInput: input,
		Switch: input,
		Select: input,
		toast: { success: vi.fn(), warning: vi.fn() },
	}
})

const live: { run?: () => void; busy?: () => boolean } = {}
vi.mock("@/realtime", () => ({
	useLive: (run: () => void, options: () => { busy?: () => boolean }) => {
		live.run = run
		live.busy = options().busy
		return { stale: { value: false }, held: { value: 0 }, notify: () => {}, flush: () => {} }
	},
}))

vi.mock("@/api", async (orig) => ({ ...(await orig<typeof import("@/api")>()), get: vi.fn() }))
const { get } = await import("@/api")

function item(over: Partial<ExceptionItem> = {}): ExceptionItem {
	return {
		name: "e1",
		exception_number: "X-0001",
		status: "Open",
		exception_type: "Late for Pickup",
		color: "Red",
		rule: "late_pickup",
		severity: "Critical",
		title: "Truck not at pickup",
		detail: "window ended 08:00",
		cause_at: null,
		opened_at: "2027-01-04T09:00:00-05:00",
		act_by: "2027-01-04T10:00:00-05:00",
		snoozed_until: null,
		resolved_at: null,
		reason: null,
		assigned_to: null,
		assigned_to_name: null,
		load: "l1",
		load_number: "L-00057",
		load_status: "Covered",
		carrier_name: "Pecos Valley Carriers",
		shipper_name: "Brightline Home",
		lane: "Houston, TX → Atlanta, GA",
		...over,
	}
}

function pageOf(items: ExceptionItem[], over: Partial<ExceptionPage> = {}): ExceptionPage {
	return {
		items,
		total: items.length,
		counts: [{ exception_type: "Late for Pickup", count: items.length }],
		types: [
			{
				name: "Late for Pickup",
				rule: "late_pickup",
				severity: "Critical",
				color: "Red",
				act_within_minutes: 60,
				is_active: 1,
				sequence: 1,
				modified: "m",
			},
			{
				name: "POD Missing",
				rule: "pod_missing",
				severity: "Warning",
				color: null,
				act_within_minutes: 60,
				is_active: 1,
				sequence: 2,
				modified: "m",
			},
			{
				name: "Old Type",
				rule: "manual",
				severity: "Info",
				color: null,
				act_within_minutes: 60,
				is_active: 0,
				sequence: 3,
				modified: "m",
			},
		],
		next_cursor: null,
		has_more: false,
		can_open: true,
		...over,
	}
}

function detailOf(i: ExceptionItem, over: Partial<ExceptionDetail> = {}): ExceptionDetail {
	return {
		...i,
		note: null,
		modified: "2027-01-04 09:00:00.000000",
		resolved_by: null,
		timeline: [{ at: i.opened_at, text: `Exception opened: ${i.title}` }],
		recipients: [
			{ key: "c1", name: "Dana Whitfield", email: "dana@example.com", shipper: "Brightline Home" },
		],
		can_email: true,
		actions: ["assign_to_me", "assign", "snooze", "resolve"],
		reasons: [
			{ name: "Carrier Delay", category: "Carrier", is_active: 1, sequence: 1, modified: "m" },
			{ name: "Old Reason", category: "Other", is_active: 0, sequence: 2, modified: "m" },
			{ name: "Cleared", category: "Cleared", is_active: 1, sequence: 3, modified: "m" },
		],
		...over,
	}
}

describe("exceptions helpers", () => {
	it("asks the server for the filters on screen", () => {
		expect(searchArgs({ type: null, owner: "everyone" })).toEqual({ view: "open", limit: 50 })
		expect(searchArgs({ type: "POD Missing", owner: "me" })).toEqual({
			view: "open",
			limit: 50,
			exception_type: "POD Missing",
			owner: "me",
		})
	})

	it("lists active types with their counts, and a switched-off type only while it has some open", () => {
		const page = pageOf([item()], {
			counts: [
				{ exception_type: "Late for Pickup", count: 2 },
				{ exception_type: "Old Type", count: 1 },
			],
		})
		expect(typeRows(page).map((r) => [r.name, r.count])).toEqual([
			["Late for Pickup", 2],
			["POD Missing", 0],
			["Old Type", 1],
		])
		expect(allCount(page)).toBe(3)
		expect(typeRows(page)[1].severity).toBe("Warning") // a type colored from its severity
		expect(typeRows(pageOf([], { counts: [] })).map((r) => r.name)).toEqual([
			"Late for Pickup",
			"POD Missing",
		])
	})

	it("says how long is left to act", () => {
		const now = new Date("2027-01-04T09:42:00-05:00")
		// 20 seconds left is not overdue.
		expect(actWithin(item({ act_by: "2027-01-04T09:42:20-05:00" }), now).text).toBe("Act within 1 min")
		expect(actWithin(item(), now)).toEqual({ text: "Act within 18 min", short: "18 min", urgent: true })
		expect(actWithin(item({ act_by: "2027-01-04T10:47:00-05:00" }), now).text).toBe("Act within 1 h 05 min")
		expect(actWithin(item({ act_by: "2027-01-04T12:42:00-05:00" }), now)).toMatchObject({
			short: "3 h",
			urgent: false,
		})
		expect(actWithin(item({ act_by: "2027-01-04T09:22:00-05:00" }), now)).toMatchObject({
			text: "Overdue 20 min",
			urgent: true,
		})
		expect(
			actWithin(item({ status: "Snoozed", snoozed_until: "2027-01-04T10:42:00-05:00" }), now).urgent,
		).toBe(false)
	})

	it("offers only active reasons people may pick, and sends the form as read", () => {
		const d = detailOf(item())
		expect(resolveReasons(d).map((r) => r.name)).toEqual(["Carrier Delay"])
		const draft = { ...blankResolve(d), reason: "Carrier Delay", note: "  Truck arrived  " }
		expect(draft.recipient).toBe("c1")
		expect(resolveArgs(d, draft)).toEqual({
			exception: "e1",
			reason: "Carrier Delay",
			note: "Truck arrived",
			modified: d.modified,
		})
		expect(resolveArgs(d, { ...draft, email: true })).toMatchObject({ email_customer: true, recipient: "c1" })
	})

	it("holds a live refresh while someone is resolving or a preview is open", () => {
		const blank = blankResolve(null)
		expect(holdRefresh({ resolving: false, draft: blank, dialog: false })).toBe(false)
		expect(holdRefresh({ resolving: true, draft: blank, dialog: false })).toBe(false)
		expect(holdRefresh({ resolving: true, draft: { ...blank, note: "x" }, dialog: false })).toBe(true)
		expect(holdRefresh({ resolving: true, draft: { ...blank, reason: "Weather" }, dialog: false })).toBe(true)
		expect(holdRefresh({ resolving: false, draft: blank, dialog: true })).toBe(true)
	})

	it("keeps the picked exception after a refresh while it's still open", () => {
		const page = pageOf([item(), item({ name: "e2" })])
		expect(keepSelection(page, "e2")).toBe("e2")
		expect(keepSelection(page, "gone")).toBe("e1")
		expect(keepSelection(pageOf([]), "e1")).toBeNull()
	})

	it("offers From Severity as a color, and sends it back as empty", () => {
		expect(vocabChoices("color", ["", "Red"])).toEqual([
			{ label: "From Severity", value: "from_severity" },
			{ label: "Red", value: "Red" },
		])
		const row = {
			name: "Late",
			rule: "late_pickup",
			severity: "Critical",
			color: "Red",
			act_within_minutes: 60,
			is_active: 1,
			sequence: 1,
			modified: "m",
		}
		const draft = { ...vocabDraft("type", row), color: "from_severity" }
		expect(vocabValues("type", row, draft)).toEqual({ color: "" })
		expect(vocabDraft("type", { ...row, color: null }).color).toBe("from_severity")
	})

	it("sends every value for a new type and only changes for an existing one", () => {
		const row = {
			name: "Late",
			rule: "late_pickup",
			severity: "Critical",
			color: "Red",
			act_within_minutes: 60,
			is_active: 1,
			sequence: 1,
			modified: "m",
		}
		expect(
			vocabValues("type", null, {
				name: "Reefer",
				rule: "manual",
				severity: "Warning",
				color: "",
				act_within_minutes: "30",
				sequence: "0",
				is_active: false,
			}),
		).toEqual({
			exception_type_name: "Reefer",
			rule: "manual",
			severity: "Warning",
			color: "",
			act_within_minutes: 30,
			sequence: 0,
			is_active: 0,
		})
		expect(
			vocabValues("type", row, {
				name: "Late",
				rule: "late_pickup",
				severity: "Critical",
				color: "Red",
				act_within_minutes: "60",
				sequence: "1",
				is_active: true,
			}),
		).toEqual({})
		expect(
			vocabValues(
				"reason",
				{ name: "Weather", category: "Weather", is_active: 1, sequence: 4, modified: "m" },
				{ name: "Storm", category: "Weather", sequence: "4", is_active: true },
			),
		).toEqual({
			reason_name: "Storm",
		})
	})
})

describe("Exceptions page", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		vi.mocked(get).mockReset()
	})

	it("loads the next page, and a refresh keeps both", async () => {
		const many = Array.from({ length: 50 }, (_, i) => item({ name: `e${i}`, exception_number: `X-${i}` }))
		const later = item({ name: "e50", exception_number: "X-50", title: "Fifty-first" })
		vi.mocked(get).mockImplementation(async (method: string, args?: Record<string, unknown>) => {
			if (method === "vecto.api.exception.get") return detailOf(many[0])
			if (args?.cursor) return pageOf([later], { total: 51 })
			return pageOf(many, { total: 51, has_more: true, next_cursor: "50" })
		})
		const w = await mountPage()
		await flushPromises()
		expect(w.findAll('[role="option"]')).toHaveLength(50)
		await w
			.findAll("button")
			.find((b) => b.text() === "Load More")!
			.trigger("click")
		await flushPromises()
		expect(w.findAll('[role="option"]')).toHaveLength(51)
		live.run?.()
		await flushPromises()
		expect(w.findAll('[role="option"]')).toHaveLength(51)
		expect(w.findAll("button").some((b) => b.text() === "Load More")).toBe(false)
	})

	it("doesn't keep the old list when the read for a new filter fails", async () => {
		const { ApiError } = await import("@/api")
		vi.mocked(get).mockImplementation(async (method: string, args?: Record<string, unknown>) => {
			if (method === "vecto.api.exception.get") return detailOf(item())
			if (args?.owner === "me") throw new ApiError([{ code: "VALIDATION", message: "Search failed" }])
			return pageOf([item()])
		})
		const w = await mountPage()
		await flushPromises()
		await w
			.findAll("button")
			.find((b) => b.text() === "Resolve…")!
			.trigger("click")
		await w
			.findAll('[data-part="vecto.exceptions.filters"] button')
			.find((b) => b.text() === "Assigned to Me")!
			.trigger("click")
		await flushPromises()
		expect(w.findAll('[role="option"]')).toHaveLength(0)
		expect(w.text()).toContain("Search failed")
		expect(live.busy?.()).toBe(false)
	})

	it("says which address the resolve email skipped", async () => {
		const { toast } = await import("frappe-ui")
		vi.mocked(get).mockImplementation(async (method: string) =>
			method === "vecto.api.exception.get" ? detailOf(item()) : pageOf([item()]),
		)
		const w = await mountPage()
		await flushPromises()
		await w
			.findAll("button")
			.find((b) => b.text() === "Resolve…")!
			.trigger("click")
		await w
			.find('[data-part="vecto.exceptions.resolve"] input[aria-label="Reason Code"]')
			.setValue("Carrier Delay")
		await w
			.findAll("button")
			.find((b) => b.text() === "Resolve")!
			.trigger("click")
		await flushPromises()
		w.findComponent({ name: "WritePreviewDialog" }).vm.$emit("done", {
			ok: true,
			emails_not_sent_to: ["dana@example.com"],
		})
		await flushPromises()
		expect(vi.mocked(toast.warning)).toHaveBeenCalledWith("The email wasn't sent to dana@example.com.")
	})

	it("keeps a resolve in progress on screen when a refresh empties the list", async () => {
		let empty = false
		vi.mocked(get).mockImplementation(async (method: string) => {
			if (method === "vecto.api.exception.get") return detailOf(item())
			return empty ? pageOf([]) : pageOf([item()])
		})
		const w = await mountPage()
		await flushPromises()
		await w
			.findAll("button")
			.find((b) => b.text() === "Resolve…")!
			.trigger("click")
		await w.find('[data-part="vecto.exceptions.resolve"] input[aria-label="Note"]').setValue("Called")
		empty = true
		await w
			.findAll("button")
			.find((b) => b.text().includes("Refresh") || b.attributes("aria-label") === "Refresh")
			?.trigger("click")
		live.run?.()
		await flushPromises()
		expect(w.find('[data-part="vecto.exceptions.resolve"]').exists()).toBe(true)
	})

	it("leaves the resolve form alone when a background read fails after it opened", async () => {
		const { ApiError } = await import("@/api")
		let fail: (e: Error) => void = () => {}
		let calls = 0
		vi.mocked(get).mockImplementation(async (method: string) => {
			if (method === "vecto.api.exception.get") {
				calls += 1
				if (calls === 1) return detailOf(item())
				return new Promise<ExceptionDetail>((_r, j) => (fail = j))
			}
			return pageOf([item()])
		})
		const w = await mountPage()
		await flushPromises()
		live.run?.()
		await flushPromises()
		await w
			.findAll("button")
			.find((b) => b.text() === "Resolve…")!
			.trigger("click")
		await w.find('[data-part="vecto.exceptions.resolve"] input[aria-label="Note"]').setValue("Called")
		fail(new ApiError([{ code: "VALIDATION", message: "Server busy" }]))
		await flushPromises()
		expect(w.find('[data-part="vecto.exceptions.resolve"]').exists()).toBe(true)
	})

	it("says a refresh failed while keeping the list", async () => {
		const { ApiError } = await import("@/api")
		let fail = false
		vi.mocked(get).mockImplementation(async (method: string) => {
			if (method === "vecto.api.exception.get") return detailOf(item())
			if (fail) throw new ApiError([{ code: "VALIDATION", message: "Server busy" }])
			return pageOf([item()])
		})
		const w = await mountPage()
		await flushPromises()
		fail = true
		live.run?.()
		await flushPromises()
		expect(w.find('[data-part="vecto.exceptions.refresh_error"]').text()).toContain("Server busy")
		expect(w.findAll('[role="option"]')).toHaveLength(1)
	})

	it("shows a failed detail read with Retry, not a spinner", async () => {
		const { ApiError } = await import("@/api")
		vi.mocked(get).mockImplementation(async (method: string) => {
			if (method === "vecto.api.exception.get")
				throw new ApiError([{ code: "NOT_PERMITTED", message: "Not permitted" }], undefined, 403)
			return pageOf([item()])
		})
		const w = await mountPage()
		await flushPromises()
		expect(w.find('[data-part="vecto.exceptions.detail"] [aria-busy="true"]').exists()).toBe(false)
		expect(w.find('[data-part="vecto.exceptions.detail"]').text()).toContain("Not permitted")
	})

	it("keeps Assign and Snooze off while a resolve is in progress, and drops a late refresh", async () => {
		const first = item()
		let answer: (v: ExceptionDetail) => void = () => {}
		let calls = 0
		vi.mocked(get).mockImplementation(async (method: string) => {
			if (method === "vecto.api.exception.get") {
				calls += 1
				if (calls === 1) return detailOf(first)
				return new Promise<ExceptionDetail>((r) => (answer = r))
			}
			return pageOf([first])
		})
		const w = await mountPage()
		await flushPromises()
		live.run?.() // a refresh starts before the person begins resolving
		await flushPromises()
		await w
			.findAll("button")
			.find((b) => b.text() === "Resolve…")!
			.trigger("click")
		await w.find('[data-part="vecto.exceptions.resolve"] input[aria-label="Note"]').setValue("Called")
		answer(detailOf({ ...first, title: "Changed meanwhile" }, { modified: "newer" }))
		await flushPromises()
		expect(w.find('[data-part="vecto.exceptions.detail"]').text()).toContain("Truck not at pickup")
		const button = (label: string) => w.findAll("button").find((b) => b.text() === label)!
		expect(button("Assign to Me").attributes("disabled")).toBeDefined()
		expect(button("Snooze 1 h").attributes("disabled")).toBeDefined()
	})

	async function mountPage() {
		const { default: Page } = await import("@/pages/Exceptions.vue")
		const router = createRouter({
			history: createMemoryHistory(),
			routes: [{ path: "/:p(.*)*", component: Page }],
		})
		return mount(Page, {
			global: { plugins: [router], stubs: { WritePreviewDialog: true, ToneBadge: true, VIcon: true } },
		})
	}

	it("drops the answer for a filter that was changed since", async () => {
		const first = item()
		const slow: { resolve?: (v: ExceptionPage) => void } = {}
		vi.mocked(get).mockImplementation(async (method: string, args?: Record<string, unknown>) => {
			if (method === "vecto.api.exception.get") return detailOf(first)
			if (args?.owner === "me") return new Promise<ExceptionPage>((r) => (slow.resolve = r))
			if (args?.owner === "unassigned") return pageOf([item({ name: "e9", title: "POD not received" })])
			return pageOf([first])
		})
		const w = await mountPage()
		await flushPromises()
		const owner = (label: string) =>
			w.findAll('[data-part="vecto.exceptions.filters"] button').find((b) => b.text() === label)!
		await owner("Assigned to Me").trigger("click")
		await flushPromises()
		await owner("Unassigned").trigger("click")
		await flushPromises()
		slow.resolve?.(pageOf([item({ name: "e5", title: "Mine, answered late" })]))
		await flushPromises()
		const rows = w.findAll('[role="option"]')
		expect(rows).toHaveLength(1)
		expect(rows[0].text()).toContain("POD not received")
	})

	it("doesn't replace the exception under a resolve in progress", async () => {
		const first = item()
		let title = first.title
		vi.mocked(get).mockImplementation(async (method: string) => {
			if (method === "vecto.api.exception.get") return detailOf({ ...first, title })
			return pageOf([{ ...first, title }])
		})
		const w = await mountPage()
		await flushPromises()
		const resolve = w.findAll("button").find((b) => b.text() === "Resolve…")!
		await resolve.trigger("click")
		await w
			.find('[data-part="vecto.exceptions.resolve"] input[aria-label="Note"]')
			.setValue("Called the carrier")
		expect(live.busy?.()).toBe(true)
		title = "Changed by someone else"
		const calls = vi.mocked(get).mock.calls.length
		live.run?.() // a refresh that got through anyway (the user pressed Refresh)
		await flushPromises()
		expect(
			vi
				.mocked(get)
				.mock.calls.slice(calls)
				.map((c) => c[0]),
		).not.toContain("vecto.api.exception.get")
		expect(w.find('[data-part="vecto.exceptions.detail"]').text()).toContain("Truck not at pickup")
		expect(
			(w.find('[data-part="vecto.exceptions.resolve"] input[aria-label="Note"]').element as HTMLInputElement)
				.value,
		).toBe("Called the carrier")
	})
})
