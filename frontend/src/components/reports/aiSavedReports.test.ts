// @vitest-environment happy-dom
// Vecto AI table and chart answers (brief 0052, board 185): the chat's card, Save as Report with its preview, and
// Reports · From Vecto AI.
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const Dialog = Object.assign(
		dc({
			name: "Dialog",
			props: { open: Boolean },
			emits: ["update:open"],
			setup:
				(p, { slots }) =>
				() =>
					p.open ? h("div", { role: "dialog" }, slots.default?.()) : null,
		}),
		{
			Title: dc({
				setup:
					(_p, { slots }) =>
					() =>
						h("h2", slots.default?.()),
			}),
		},
	)
	return {
		Dialog,
		Button: dc({
			props: { label: String, disabled: Boolean, loading: Boolean },
			emits: ["click"],
			setup:
				(p, { emit, attrs }) =>
				() =>
					h(
						"button",
						{ "data-part": attrs["data-part"], disabled: p.disabled, onClick: () => emit("click") },
						p.label,
					),
		}),
		TextInput: dc({
			props: { modelValue: { type: String, default: "" } },
			emits: ["update:modelValue"],
			setup:
				(p, { emit, attrs }) =>
				() =>
					h("input", {
						"data-part": attrs["data-part"],
						value: p.modelValue,
						onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
					}),
		}),
		// Segmented choices as buttons, so a test can pick one by its label.
		TabButtons: dc({
			props: { modelValue: String, options: Array },
			emits: ["update:modelValue"],
			setup:
				(p, { emit, attrs }) =>
				() =>
					h(
						"div",
						{ "data-part": attrs["data-part"] },
						(p.options as { label: string; value: string }[]).map((o) =>
							h(
								"button",
								{
									"aria-pressed": o.value === p.modelValue,
									onClick: () => emit("update:modelValue", o.value),
								},
								o.label,
							),
						),
					),
		}),
		Dropdown: dc({
			props: { options: Array },
			setup: (p) => () =>
				h(
					"div",
					{ "data-test": "menu" },
					(p.options as { label: string; onClick: () => void }[]).map((o) =>
						h("button", { onClick: o.onClick }, o.label),
					),
				),
		}),
		toast: { success: vi.fn() },
	}
})
const useLive = vi.fn()
vi.mock("@/realtime", () => ({ useLive: (...a: unknown[]) => useLive(...a) }))
const get = vi.fn()
const post = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (...a: unknown[]) => get(...a),
	post: (...a: unknown[]) => post(...a),
}))

import AiSavedReports from "./AiSavedReports.vue"
import ReportCard from "@/components/chat/ReportCard.vue"
import SaveReportDialog from "./SaveReportDialog.vue"
import { ApiError } from "@/api"
import type { ReportPart, ReportResult, SavedReport } from "@/modules/aiReports"

const STUBS = { global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } } }

function result(over: Partial<ReportResult> = {}): ReportResult {
	return {
		spec: {
			doctype: "Load Order",
			filters: [],
			date_field: "delivery_date",
			period: "30d",
			group_by: "assigned_carrier",
			measure: "count",
			show_as: "bar",
		},
		rows: [
			{ key: "a", label: "Northwind", value: 3, count: 3, currency: null, unit: null },
			{ key: "b", label: "Acme", value: 1, count: 1, currency: null, unit: null },
		],
		left_out: 0,
		total: 4,
		show_as: "bar",
		description: {
			data: "Loads",
			period: "Last 30 days",
			grouped_by: "Assigned Carrier",
			measure: "Count of loads",
		},
		columns: [
			{ key: "label", label: "Assigned Carrier" },
			{ key: "value", label: "Count of loads" },
		],
		currencies: [],
		units: [],
		range: { from: "2026-11-20", to: "2026-12-19", field: "Delivery Date" },
		...over,
	}
}

function saved(over: Partial<SavedReport> = {}): SavedReport {
	return {
		name: "r1",
		number: "AIR-00001",
		title: "Late carriers",
		record_type: "Load Order",
		show_as: "bar",
		owner: "me@example.com",
		owner_name: "Sam Dispatcher",
		mine: true,
		can_edit: true,
		can_delete: true,
		only_me: true,
		roles: [],
		modified: "2027-01-02 10:00:00.000000",
		conversation: null,
		...over,
	}
}

const PREVIEW = {
	ok: true,
	dry_run: true,
	preview: {
		changes: [
			{
				doctype: "Vecto AI Saved Report",
				name: null,
				field: "title",
				from: null,
				to: "Count of loads by Assigned Carrier",
			},
			{
				doctype: "Vecto AI Saved Report",
				name: null,
				field: "where",
				from: null,
				to: "Reports · From Vecto AI",
			},
			{ doctype: "Vecto AI Saved Report", name: null, field: "who_can_see", from: null, to: "Only you" },
		],
	},
}

function button(w: VueWrapper, label: string) {
	const b = w.findAll("button").find((x) => x.text() === label)
	if (!b) throw new Error(`no ${label} button`)
	return b
}

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))

beforeEach(() => {
	get.mockReset()
	post.mockReset()
})

describe("the chat's report card", () => {
	it("shows the rows as bars, and as a table when they mix currencies", () => {
		const part = { type: "report", ...result() } as ReportPart
		const w = mount(ReportCard, { props: { part, conversation: "c1", message: "m1" }, ...STUBS })
		expect(w.text()).toContain("Count of loads by Assigned Carrier")
		// The days it counted, not "the last 30 days", which would be other days when the chat is reopened.
		expect(w.text()).toContain("Loads · 20 Nov – 19 Dec 2026 by Delivery Date")
		expect(w.find("table").exists()).toBe(false) // bars
		expect(w.text()).toContain("Northwind")

		const mixed = {
			type: "report",
			...result({
				spec: { ...result().spec, measure: "sum", measure_field: "total_sell" },
				currencies: ["CAD", "USD"],
				rows: [
					{ key: "a", label: "Northwind", value: 10, count: 1, currency: "CAD", unit: null },
					{ key: "a", label: "Northwind", value: 20, count: 1, currency: "USD", unit: null },
				],
			}),
		} as ReportPart
		const t = mount(ReportCard, { props: { part: mixed, conversation: "c1", message: "m1" }, ...STUBS })
		expect(t.find("table").exists()).toBe(true)
		expect(t.text()).toContain("Northwind · CAD")
		expect(t.text()).toContain("$20.00")
	})

	it("opens Save as Report for its own answer", async () => {
		get.mockResolvedValue({ items: [], next_cursor: null, can_save: true, shareable_roles: [] })
		post.mockResolvedValue(PREVIEW)
		const part = { type: "report", ...result() } as ReportPart
		const w = mount(ReportCard, { props: { part, conversation: "c1", message: "m1" }, ...STUBS })
		await button(w, "Save as Report").trigger("click")
		await flushPromises()
		expect(w.find('[role="dialog"]').exists()).toBe(true)
		const [, args] = post.mock.calls[0]
		expect(args.values).toMatchObject({ conversation: "c1", message: "m1" })
	})
	it("sends the same key after a save whose answer was lost, even once the dialog was closed", async () => {
		get.mockResolvedValue({ items: [], next_cursor: null, can_save: true, shareable_roles: [] })
		post.mockResolvedValueOnce(PREVIEW)
		const part = { type: "report", ...result() } as ReportPart
		const w = mount(ReportCard, { props: { part, conversation: "c1", message: "m1" }, ...STUBS })
		await button(w, "Save as Report").trigger("click")
		await flushPromises()
		post.mockRejectedValueOnce(new Error("Gateway Timeout")) // it may have been saved
		await button(w, "Save Report").trigger("click")
		await flushPromises()
		const key = post.mock.calls[1][1].idempotency_key
		expect(w.text()).toContain("it may have been saved")
		await button(w, "Cancel").trigger("click")
		await flushPromises()
		expect(w.find('[role="dialog"]').exists()).toBe(false)

		post.mockResolvedValueOnce(PREVIEW)
		await button(w, "Save as Report").trigger("click")
		await flushPromises()
		post.mockResolvedValueOnce({ ok: true, dry_run: false, replayed: true, report: "r9" })
		await button(w, "Save Report").trigger("click")
		await flushPromises()
		expect(post.mock.calls[3][1]).toMatchObject({ dry_run: false, idempotency_key: key })
		expect(w.text()).toContain("Open in Reports")
	})
})

describe("Save as Report", () => {
	function open(props: Partial<InstanceType<typeof SaveReportDialog>["$props"]> = {}) {
		get.mockResolvedValue({
			items: [],
			next_cursor: null,
			can_save: true,
			shareable_roles: ["Dispatcher", "Sales"],
		})
		return mount(SaveReportDialog, {
			props: {
				open: true,
				result: result(),
				conversation: "c1",
				message: "m1",
				chatTitle: "Late carriers",
				...props,
			},
		})
	}

	it("previews at once, and Save Report sends what the preview showed with the preview's key", async () => {
		post.mockResolvedValueOnce(PREVIEW).mockResolvedValueOnce({ ok: true, dry_run: false, report: "r9" })
		const w = open()
		await flushPromises()
		expect(w.text()).toContain("From the chat “Late carriers” · made by Vecto AI")
		expect(w.text()).toContain("Preview · nothing has been saved yet")
		expect(w.text()).toContain("Reports · From Vecto AI")
		const [method, first] = post.mock.calls[0]
		expect(method).toBe("vecto.api.ai_reports.save")
		expect(first).toMatchObject({ dry_run: true })
		expect(first.values).toMatchObject({ only_me: true, roles: [], spec: { period: "30d", show_as: "bar" } })

		await button(w, "Save Report").trigger("click")
		await flushPromises()
		const [, second] = post.mock.calls[1]
		expect(second).toMatchObject({ dry_run: false, idempotency_key: first.idempotency_key })
		expect(second.values).toEqual(first.values)
		expect(w.emitted("saved")?.[0]).toEqual(["r9"])
	})

	it("keeps the days it counted with Fixed Dates, and shares with a picked role", async () => {
		post.mockResolvedValue(PREVIEW)
		const w = open()
		await flushPromises()
		await button(w, "20 Nov – 19 Dec 2026").trigger("click")
		await button(w, "Dispatcher").trigger("click")
		await wait(350)
		await flushPromises()
		const last = post.mock.calls.at(-1)![1]
		expect(last.values.spec).toMatchObject({ period: "custom", from: "2026-11-20", to: "2026-12-19" })
		expect(last.values).toMatchObject({ only_me: false, roles: ["Dispatcher"] })
		// Only Me takes the roles off again.
		await button(w, "Only Me").trigger("click")
		await wait(350)
		await flushPromises()
		expect(post.mock.calls.at(-1)![1].values).toMatchObject({ only_me: true, roles: [] })
	})

	it("waits for a new preview after a change before Save Report works", async () => {
		post.mockResolvedValue(PREVIEW)
		const w = open()
		await flushPromises()
		expect(button(w, "Save Report").attributes("disabled")).toBeUndefined()
		await button(w, "Table").trigger("click")
		expect(button(w, "Save Report").attributes("disabled")).toBeDefined()
		await wait(350)
		await flushPromises()
		expect(post.mock.calls.at(-1)![1].values.spec.show_as).toBe("table")
		expect(button(w, "Save Report").attributes("disabled")).toBeUndefined()
	})

	it("hides a preview once a change makes it out of date, and names the date field for fixed dates", async () => {
		post.mockResolvedValueOnce(PREVIEW)
		const w = open()
		await flushPromises()
		expect(w.text()).toContain("Only you")
		post.mockRejectedValue(
			new ApiError([{ code: "ROLE_NOT_ALLOWED", message: "Not that role." }], { ok: false }),
		)
		await button(w, "Dispatcher").trigger("click")
		expect(w.text()).not.toContain("Only you") // the old audience is gone at once
		await wait(350)
		await flushPromises()
		expect(w.text()).not.toContain("Only you") // and stays gone when the new preview is refused
		await button(w, "20 Nov – 19 Dec 2026").trigger("click")
		expect(w.find('[data-part="vecto.reports.ai.save.shows"]').text()).toContain(
			"20 Nov – 19 Dec 2026 by Delivery Date",
		)
	})

	it("shows the server's refusal and saves nothing", async () => {
		post.mockRejectedValueOnce(
			new ApiError([{ code: "ROLE_NOT_ALLOWED", message: "You may not share with Sales." }], { ok: false }),
		)
		const w = open()
		await flushPromises()
		expect(w.text()).toContain("You may not share with Sales.")
		expect(button(w, "Save Report").attributes("disabled")).toBeDefined()
	})

	it("previews again after an edit made while a save that failed was being sent", async () => {
		post.mockResolvedValueOnce(PREVIEW)
		const w = open()
		await flushPromises()
		let fail!: (e: unknown) => void
		post.mockImplementationOnce(() => new Promise((_r, reject) => (fail = reject)))
		await button(w, "Save Report").trigger("click")
		await button(w, "Table").trigger("click") // while it saves
		await wait(350) // the debounced preview finds the save still running
		post.mockResolvedValue(PREVIEW)
		fail(new ApiError([{ code: "VALIDATION", message: "Could not save." }], { ok: false }))
		await flushPromises()
		await wait(50)
		await flushPromises()
		expect(post.mock.calls.at(-1)![1]).toMatchObject({
			dry_run: true,
			values: { spec: { show_as: "table" } },
		})
		expect(button(w, "Save Report").attributes("disabled")).toBeUndefined()
	})

	it("stays open while Save Report is being sent", async () => {
		post.mockResolvedValueOnce(PREVIEW)
		const w = open()
		await flushPromises()
		let done!: (r: unknown) => void
		post.mockImplementationOnce(() => new Promise((r) => (done = r)))
		await button(w, "Save Report").trigger("click")
		expect(button(w, "Cancel").attributes("disabled")).toBeDefined()
		w.findComponent({ name: "Dialog" }).vm.$emit("update:open", false) // Esc or the backdrop
		await flushPromises()
		expect(w.emitted("update:open")).toBeUndefined()
		done({ ok: true, dry_run: false, report: "r9" })
		await flushPromises()
		expect(w.emitted("saved")?.[0]).toEqual(["r9"])
	})

	it("offers no rolling range for an answer asked for fixed days", async () => {
		post.mockResolvedValue(PREVIEW)
		const fixed = result({
			spec: { ...result().spec, period: "custom", from: "2026-11-20", to: "2026-12-19" },
		})
		const w = open({ result: fixed })
		await flushPromises()
		const range = w.find('[data-part="vecto.reports.ai.save.range"]')
		expect(range.findAll("button").map((b) => b.text())).toEqual(["20 Nov – 19 Dec 2026"])
	})
})

describe("Reports · From Vecto AI", () => {
	const list = (items: SavedReport[]) => ({
		items,
		next_cursor: null,
		can_save: true,
		shareable_roles: ["Dispatcher"],
	})

	it("lists saved reports, and says how to make one when there are none", async () => {
		get.mockResolvedValueOnce(list([]))
		const empty = mount(AiSavedReports, STUBS)
		await flushPromises()
		expect(empty.text()).toContain("No Saved Reports Yet")
		expect(empty.text()).toContain("Save as Report")

		get.mockResolvedValueOnce(list([saved({ only_me: false, roles: ["Dispatcher"] })]))
		const w = mount(AiSavedReports, STUBS)
		await flushPromises()
		expect(w.text()).toContain("Late carriers")
		expect(w.text()).toContain("Sam Dispatcher")
		expect(w.text()).toContain("Dispatcher")
	})

	it("renames, reshares and deletes from the list, for a report that no longer runs", async () => {
		get.mockResolvedValueOnce(
			list([
				saved(),
				saved({ name: "r2", title: "Theirs", mine: false, can_edit: false, can_delete: false }),
			]),
		)
		post.mockResolvedValueOnce({
			ok: true,
			preview: { changes: [{ doctype: "x", name: "r1", field: "title", from: "Late carriers", to: null }] },
		})
		const w = mount(AiSavedReports, STUBS)
		await flushPromises()
		const menus = w.findAll('[data-test="menu"]')
		expect(menus.length).toBe(1) // not for the report shared with them
		expect(menus[0].text()).toBe("RenameWho Can See ItDelete")
		await button(w, "Delete").trigger("click")
		await flushPromises()
		const [method, args] = post.mock.calls[0]
		expect(method).toBe("vecto.api.ai_reports.delete")
		expect(args).toMatchObject({ report: "r1", modified: "2027-01-02 10:00:00.000000", dry_run: true })
	})

	it("reads every loaded page again on a live update, and keeps the rows when Load More fails", async () => {
		const reports = (from: number, n: number) =>
			Array.from({ length: n }, (_, i) => saved({ name: `r${from + i}`, title: `Report ${from + i}` }))
		get.mockResolvedValueOnce({ ...list(reports(0, 20)), next_cursor: "20" })
		const w = mount(AiSavedReports, STUBS)
		await flushPromises()
		for (const from of [20, 40]) {
			get.mockResolvedValueOnce({ ...list(reports(from, 20)), next_cursor: String(from + 20) })
			await button(w, "Load More").trigger("click")
			await flushPromises()
		}
		// Load More fails: the 60 rows stay, with the error, and Load More tries again.
		get.mockRejectedValueOnce(new ApiError([{ code: "ERROR", message: "Gateway timeout" }], undefined, 504))
		await button(w, "Load More").trigger("click")
		await flushPromises()
		expect(w.text()).toContain("Gateway timeout")
		expect(w.text()).toContain("Report 59")
		expect(w.findAll("button").some((b) => b.text() === "Load More")).toBe(true)
		// A live update: Report 55 was deleted, so every loaded page is read again, 50 at a time.
		const left = reports(0, 61).filter((r) => r.name !== "r55")
		get.mockResolvedValueOnce({ ...list(left.slice(0, 50)), next_cursor: "50" })
		get.mockResolvedValueOnce({ ...list(left.slice(50, 60)), next_cursor: "60" })
		const refresh = useLive.mock.calls.at(-1)![0] as () => void
		refresh()
		await flushPromises()
		const calls = get.mock.calls.slice(-2).map((c) => c[1])
		expect(calls).toEqual([
			{ cursor: undefined, limit: 50 },
			{ cursor: "50", limit: 10 },
		])
		expect(w.text()).not.toContain("Report 55")
		expect(w.text()).toContain("Report 60")
	})

	it("shows why the list couldn't be read", async () => {
		get.mockRejectedValueOnce(new ApiError([{ code: "ERROR", message: "Gateway timeout" }], undefined, 504))
		const w = mount(AiSavedReports, STUBS)
		await flushPromises()
		expect(w.text()).toContain("Gateway timeout")
	})

	it("runs an opened report now, with its owner's actions, and none for someone it was shared with", async () => {
		get.mockResolvedValueOnce({ report: saved(), result: result() })
		const w = mount(AiSavedReports, { props: { report: "r1" }, ...STUBS })
		await flushPromises()
		expect(get).toHaveBeenCalledWith("vecto.api.ai_reports.get", { report: "r1" })
		expect(w.text()).toContain("AIR-00001")
		// Which dates it counts by, so two reports on the same records by different dates don't look the same.
		// and what it's grouped by, which bars have no column heading for.
		expect(w.text()).toContain("Loads · Last 30 days · Count of loads by Assigned Carrier")
		expect(w.find('[data-test="menu"]').text()).toBe("RenameWho Can See ItDelete")

		get.mockResolvedValueOnce({
			report: saved({ mine: false, can_edit: false, can_delete: false }),
			result: result(),
		})
		const other = mount(AiSavedReports, { props: { report: "r1" }, ...STUBS })
		await flushPromises()
		expect(other.find('[data-test="menu"]').exists()).toBe(false)
	})

	it("looks at another range without saving it, and drops an answer for a range no longer picked", async () => {
		get.mockResolvedValueOnce({ report: saved(), result: result() })
		const w = mount(AiSavedReports, { props: { report: "r1" }, ...STUBS })
		await flushPromises()
		let answer90!: (r: ReportResult) => void
		get.mockImplementationOnce(
			() => new Promise((r) => (answer90 = (x: ReportResult) => r({ report: saved(), result: x }))),
		)
		get.mockResolvedValueOnce({
			report: saved(),
			result: result({ total: 99, description: { ...result().description, measure: "Year count" } }),
		})
		await button(w, "Last 90 Days, Rolling").trigger("click")
		await flushPromises()
		expect(get.mock.calls.at(-1)).toEqual(["vecto.api.ai_reports.get", { report: "r1", period: "90d" }])
		expect(w.text()).toContain("Only for this view")
		await button(w, "This Year, Rolling").trigger("click")
		await flushPromises()
		answer90(result({ description: { ...result().description, measure: "Stale 90" } }))
		await flushPromises()
		expect(w.text()).toContain("Year count")
		expect(w.text()).not.toContain("Stale 90")
		// Back to the saved range: no save, no new read.
		const reads = get.mock.calls.length
		await button(w, "Last 30 Days, Rolling").trigger("click")
		await flushPromises()
		expect(get.mock.calls.length).toBe(reads)
		expect(post).not.toHaveBeenCalled()
	})

	it("renames through a preview that sends the report's modified time", async () => {
		get.mockResolvedValueOnce({ report: saved(), result: result() })
		post.mockResolvedValueOnce({
			ok: true,
			preview: { changes: [{ doctype: "x", name: "r1", field: "title", from: "Late carriers", to: "Late" }] },
		})
		const w = mount(AiSavedReports, { props: { report: "r1" }, ...STUBS })
		await flushPromises()
		await button(w, "Rename").trigger("click")
		await flushPromises()
		const input = w.find('[role="dialog"] input')
		await input.setValue("Late")
		await button(w, "Preview").trigger("click")
		await flushPromises()
		const [method, args] = post.mock.calls[0]
		expect(method).toBe("vecto.api.ai_reports.update")
		expect(args).toMatchObject({
			report: "r1",
			values: { title: "Late" },
			modified: "2027-01-02 10:00:00.000000",
			dry_run: true,
		})
		expect(w.text()).toContain("Late carriers")
	})
})
