// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"

// Stand-ins for the Frappe UI controls: a text input with v-model, a button, a menu that lists its options.
vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const input = dc({
		inheritAttrs: false,
		props: { modelValue: [String, Number], options: Array },
		emits: ["update:modelValue"],
		setup:
			(p, { attrs, emit }) =>
			() =>
				h("input", {
					...attrs,
					value: p.modelValue ?? "",
					onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
				}),
	})
	const Dialog = Object.assign(
		dc({
			props: { open: Boolean },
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
		Tooltip: dc({
			props: { text: String },
			setup:
				(p, { slots }) =>
				() =>
					slots.default?.(),
		}),
		Textarea: input,
		TextInput: input,
		Select: input,
		DateTimePicker: input,
		Combobox: input,
		Button: dc({
			props: { label: String },
			emits: ["click"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					h("button", { ...attrs, onClick: () => emit("click") }, p.label),
		}),
		Dropdown: dc({
			props: { options: Array },
			setup:
				(p, { slots }) =>
				() =>
					h("div", [
						slots.default?.(),
						...(p.options as { label: string; onClick: () => void }[]).map((o) =>
							h("button", { "data-menu": o.label, onClick: o.onClick }, o.label),
						),
					]),
		}),
	}
})
import LoadDetails from "./LoadDetails.vue"
import LoadRail from "./LoadRail.vue"
import ChangeStatusDialog from "./ChangeStatusDialog.vue"
import { createPinia, setActivePinia } from "pinia"
import { formatShortTime, formatStamp, formatWindow } from "@/list/format"
import { ApiError } from "@/api"
import {
	changedStopTimes,
	changesBetween,
	createLoadSave,
	draftFrom,
	errorsByField,
	loadNumberRef,
	newStop,
} from "@/loadEdit"
import type { ActivityEvent, LoadSummary } from "@/types"

const LOAD = {
	name: "id-1",
	load_number: "L-00042",
	status: "Draft",
	shipper: "s-1",
	shipper_title: "Acme Retail",
	po_number: "PO-1",
	load_type: "FTL",
	commodity: "Foods",
	weight: 40000,
	weight_uom: "Pound",
	pieces: 22,
	dispatcher: "d@example.com",
	dispatcher_title: "Dee Dispatcher",
	creation: "2026-12-14 08:47:00",
	equipment_type: "Reefer",
	miles: 781,
	stops: [
		{
			name: "st-1",
			sequence: 1,
			stop_type: "Pickup",
			location_title: "Acme DC",
			location_place: "Dallas, TX",
			window_start: "2026-12-14 08:00:00",
			window_end: "2026-12-14 10:00:00",
			appointment_status: "Booked",
			appointment_category: "Confirmed",
			contact_name: "Dock Office",
		},
	],
	total_sell: 2300,
	total_buy: 1850,
	margin: 450,
	margin_pct: 19.565,
	currency: "USD",
	tenders: [],
	trips: [],
} as unknown as LoadSummary

describe("form formatting", () => {
	it("formats windows, stamps and activity times", () => {
		expect(formatWindow("2026-12-14 08:00:00", "2026-12-14 10:00:00")).toBe("Mon 14 Dec, 08:00–10:00")
		expect(formatWindow("2026-12-14 08:00:00", "2026-12-14 10:00:00", "CST")).toBe(
			"Mon 14 Dec, 08:00–10:00 CST",
		)
		expect(formatWindow("2026-12-14 22:00:00", "2026-12-15 02:00:00")).toBe(
			"Mon 14 Dec, 22:00 – Tue 15 Dec, 02:00",
		)
		expect(formatWindow(null, null)).toBe("—")
		expect(formatStamp("2026-12-14 08:47:12")).toBe("14 Dec 2026, 08:47")
		const now = new Date(2026, 11, 14, 12)
		expect(formatShortTime("2026-12-14 10:05:00", now)).toBe("10:05")
		expect(formatShortTime("2026-12-12 10:05:00", now)).toBe("12 Dec")
	})
})

describe("LoadDetails", () => {
	it("shows the details grid and stops with place, window and the configurable appointment name", () => {
		const w = mount(LoadDetails, { props: { load: LOAD } })
		const text = w.text()
		for (const part of ["Acme Retail", "40,000 lb", "Dee Dispatcher", "14 Dec 2026, 08:47", "Reefer", "781"])
			expect(text).toContain(part)
		const cells = w.findAll("tbody td").map((c) => c.text())
		expect(cells).toEqual([
			"1",
			"Pickup",
			"Acme DC, Dallas, TX",
			"Mon 14 Dec, 08:00–10:00",
			"Dock Office",
			"Booked",
		])
		expect(w.findAll("tbody td")[5].classes()).toContain("text-vecto-success-ink")
	})

	it("offers Record Actual Time on each stop once times can be recorded, also after the arrival", async () => {
		expect(
			mount(LoadDetails, { props: { load: LOAD } })
				.find('[data-menu="Record Actual Time"]')
				.exists(),
		).toBe(false)
		const load = { ...LOAD, can_record_stop_time: true }
		const w = mount(LoadDetails, { props: { load } })
		await w.find('[data-menu="Record Actual Time"]').trigger("click")
		expect(w.emitted("record-time")).toEqual([[LOAD.stops[0].name]])
	})
})

describe("LoadRail", () => {
	it("shows totals and describes each kind of activity", () => {
		const activity: ActivityEvent[] = [
			{ at: "2026-12-14 10:00:00", kind: "comment", by: "a", by_title: "Ann", text: "Call the dock" },
			{
				at: "2026-12-14 09:00:00",
				kind: "change",
				by: "a",
				by_title: "Ann",
				changes: [{ field: "po_number", label: "PO Number", from: "PO-1", to: "PO-2", row: null }],
			},
			{
				at: "2026-12-14 08:00:00",
				kind: "change",
				by: "a",
				by_title: "Ann",
				changes: [{ field: "contact_name", label: "Contact Name", from: null, to: "Dock", row: 2 }],
			},
			{
				at: "2026-12-14 07:00:00",
				kind: "status",
				by: "a",
				by_title: "Ann",
				status: "Planning",
				source: "MCP",
				notes: null,
			},
		]
		const w = mount(LoadRail, { props: { load: LOAD, activity } })
		const items = w.findAll("ol li").map((li) => li.text())
		expect(items[0]).toContain("Ann: Call the dock")
		expect(items[1]).toContain("Ann changed PO Number: PO-1 → PO-2")
		expect(items[2]).toContain("Ann changed Stop 2 Contact Name")
		expect(items[3]).toContain("Ann set the status to Planning (MCP)")
		expect(w.text()).toContain("$450")
		expect(w.text()).toContain("19.6%")
	})

	it("marks live entries New until seen, with a pill naming the newest author (board 193)", async () => {
		const fresh: ActivityEvent = {
			at: "2026-12-14 12:52:00",
			kind: "comment",
			by: "d",
			by_title: "Dana Whitfield",
			text: "Driver confirmed",
		}
		const old: ActivityEvent = { ...fresh, at: "2026-12-14 09:00:00", text: "Older" }
		const w = mount(LoadRail, {
			props: { load: LOAD, activity: [fresh, old], fresh: [fresh], isNew: (e: ActivityEvent) => e === fresh },
		})
		const items = w.findAll("ol li")
		expect(items[0].text()).toContain("New")
		expect(items[1].text()).not.toContain("New")
		const pill = w.findAll("button").find((b) => b.text() === "1 New")!
		expect(w.text()).toContain("Live")
		await pill.trigger("click")
		expect(w.emitted("seen")).toHaveLength(1)
	})

	it("emits open-tenders from Related and shows the empty activity state", async () => {
		const load = { ...LOAD, tenders: [{ name: "t1" }] } as unknown as LoadSummary
		const w = mount(LoadRail, { props: { load, activity: [] } })
		expect(w.text()).toContain("No activity yet.")
		await w.find('a[href="#tenders"]').trigger("click")
		expect(w.emitted("open-tenders")).toHaveLength(1)
	})

	it("links Customer to the Customer Form, leaving modified clicks to the browser", async () => {
		const w = mount(LoadRail, { props: { load: LOAD, activity: [] } })
		const link = w.find('a[href="/vecto/customers/s-1"]')
		expect(link.text()).toBe("Acme Retail")
		const plain = new MouseEvent("click", { bubbles: true, cancelable: true })
		link.element.dispatchEvent(plain)
		expect(plain.defaultPrevented).toBe(true) // the SPA navigates
		const newTab = new MouseEvent("click", { bubbles: true, cancelable: true, metaKey: true })
		link.element.dispatchEvent(newTab)
		expect(newTab.defaultPrevented).toBe(false) // ⌘-click opens a new tab
	})
})

describe("loadEdit", () => {
	it("tracks changed fields, and sends all stops in order when any stop changed", () => {
		const original = draftFrom(LOAD)
		const draft = draftFrom(LOAD)
		expect(changesBetween(original, draft)).toEqual({})
		draft.fields.po_number = "PO-2"
		draft.fields.miles = "781" // the same value typed back as text is no change
		expect(changesBetween(original, draft)).toEqual({ po_number: "PO-2" })
		draft.stops.push({ ...newStop("Delivery"), location: "loc-2" })
		const changes = changesBetween(original, draft)
		expect((changes.stops as { name?: string; location: string }[]).map((s) => s.name ?? s.location)).toEqual(
			["st-1", "loc-2"],
		)
	})

	it("previews, then confirms once with the preview's key", async () => {
		const calls: Record<string, unknown>[] = []
		const send = (async (_m: string, args: Record<string, unknown>) => {
			calls.push(args)
			return { ok: true, dry_run: args.dry_run, preview: { changes: [] }, modified: "m2" }
		}) as never
		const save = createLoadSave("L-00042", send)
		await save.runPreview({ po_number: "PO-2" }, "m1")
		expect(save.state.step).toBe("preview")
		await Promise.all([save.confirm("m1"), save.confirm("m1")])
		expect(calls).toHaveLength(2)
		expect(calls[1]).toMatchObject({ dry_run: false, modified: "m1", changes: { po_number: "PO-2" } })
		expect(calls[1].idempotency_key).toBe(save.state.key)
		expect(save.state.step).toBe("done")
	})

	it("turns LOAD_CHANGED into a conflict and field errors into messages by path", async () => {
		const fail = (errors: object[]) => (async () => Promise.reject(new ApiError(errors as never))) as never
		const conflict = createLoadSave("L-1", fail([{ code: "LOAD_CHANGED", message: "changed" }]))
		await conflict.runPreview({ miles: 1 }, "m1")
		expect(conflict.state.conflict).toBe(true)
		expect(conflict.state.errors).toEqual([])

		const bad = createLoadSave(
			"L-1",
			fail([
				{ code: "REQUIRED", message: "Customer is required.", field: "shipper" },
				{ code: "INVALID_WINDOW", message: "Window ends first.", field: "stops.2.window_end" },
			]),
		)
		await bad.runPreview({ shipper: null }, "m1")
		expect(errorsByField(bad.state.errors)).toEqual({
			shipper: "Customer is required.",
			"stops.2.window_end": "Window ends first.",
		})
	})
})

describe("LoadDetails editing", () => {
	it("edits fields, adds and removes stops, and shows server errors on their fields", async () => {
		const draft = draftFrom(LOAD)
		const w = mount(LoadDetails, {
			props: { load: LOAD, draft, fieldErrors: { po_number: "PO Number is too long." } },
		})
		await w.find("#f-po_number").setValue("PO-9")
		expect(draft.fields.po_number).toBe("PO-9")
		expect(w.find('[role="alert"]').text()).toContain("Fix 1 field before saving")
		expect(w.text()).toContain("PO Number is too long.")

		await w
			.findAll("button")
			.find((b) => b.text() === "Add Stop")!
			.trigger("click")
		expect(draft.stops).toHaveLength(2)
		await w.find('[data-menu="Remove Stop"]').trigger("click")
		expect(draft.stops).toHaveLength(1)
	})
})

describe("ChangeStatusDialog", () => {
	const load = {
		...LOAD,
		status_category: "Draft",
		modified: "m1",
		allowed_transitions: [
			{ status: "Quoting", category: "Planning", color: "Blue", requires_reason: false, billable: false },
			{ status: "Tendered", category: "Tendering", color: "Yellow", requires_reason: false, billable: false },
			{
				status: "Cancelled – TONU",
				category: "Cancelled",
				color: "Red",
				requires_reason: true,
				billable: true,
			},
		],
		blocked_transitions: [{ category: "Billing", reason: "Billing is reachable only from Delivered." }],
	} as unknown as LoadSummary

	it("groups allowed statuses, explains blocked ones, and needs a reason to cancel", async () => {
		setActivePinia(createPinia())
		const w = mount(ChangeStatusDialog, { props: { load, open: false } })
		await w.setProps({ open: true })
		const groups = w.findAll('[role="listbox"] > div').map((d) => d.text())
		expect(groups).toEqual(["Planning", "Tendering", "Cancelled"])
		expect(w.find("aside").text()).toContain("Billing is reachable only from Delivered.")

		await w.findAll('[role="option"]').at(2)!.trigger("click")
		expect(w.text()).toContain("Billable")
		await w
			.findAll("button")
			.find((b) => b.text() === "Preview Change")!
			.trigger("click")
		expect(w.text()).toContain("Add a reason. It is saved to the status log.")
	})

	it("opens at the preview of a chosen status when asked to, unless it needs a reason (#241)", async () => {
		setActivePinia(createPinia())
		const post = vi.spyOn(await import("@/api"), "post").mockResolvedValue({
			ok: true,
			dry_run: true,
			from_status: "Draft",
			to_status: "Tendered",
			from_category: "Draft",
			to_category: "Tendering",
			preview: { changes: [] },
		} as never)
		const w = mount(ChangeStatusDialog, {
			props: { load, open: false, initialStatus: "Tendered", preview: true },
		})
		await w.setProps({ open: true })
		await flushPromises()
		expect(post).toHaveBeenLastCalledWith(
			"vecto.api.load.transition",
			expect.objectContaining({ to_status: "Tendered", dry_run: true }),
		)
		expect(w.text()).toContain("Preview · nothing has changed yet")

		post.mockClear()
		const reason = mount(ChangeStatusDialog, {
			props: { load, open: false, initialStatus: "Cancelled – TONU", preview: true },
		})
		await reason.setProps({ open: true })
		await flushPromises()
		expect(post).not.toHaveBeenCalled() // a reason first: it stays on the choose step
		expect(reason.text()).toContain("Preview Change")
		post.mockRestore()
	})

	it("previews with the load's modified, then confirms once", async () => {
		setActivePinia(createPinia())
		const calls: Record<string, unknown>[] = []
		vi.spyOn(await import("@/api"), "post").mockImplementation((async (
			_m: string,
			args: Record<string, unknown>,
		) => {
			calls.push(args)
			return {
				ok: true,
				dry_run: args.dry_run,
				from_status: "Draft",
				to_status: "Quoting",
				from_category: "Draft",
				to_category: "Planning",
				preview: { changes: [] },
			}
		}) as never)
		const w = mount(ChangeStatusDialog, { props: { load, open: false } })
		await w.setProps({ open: true })
		await w.findAll('[role="option"]').at(0)!.trigger("click")
		await w
			.findAll("button")
			.find((b) => b.text() === "Preview Change")!
			.trigger("click")
		await new Promise((r) => setTimeout(r))
		expect(w.text()).toContain("Preview · nothing has changed yet")
		await w
			.findAll("button")
			.find((b) => b.text() === "Confirm Change")!
			.trigger("click")
		await new Promise((r) => setTimeout(r))
		expect(calls.map((c) => [c.dry_run, c.modified])).toEqual([
			[true, "m1"],
			[false, "m1"],
		])
		expect(w.emitted("done")).toHaveLength(1)
	})

	// The compliance gate on the move into Dispatched (brief 0028, boards 147, 148).
	const covered = {
		...load,
		status: "Covered",
		status_category: "Covered",
		allowed_transitions: [
			{
				status: "Dispatched",
				category: "Dispatched",
				color: "Blue",
				requires_reason: false,
				billable: false,
			},
			{ status: "Tendered", category: "Tendering", color: "Yellow", requires_reason: false, billable: false },
		],
	} as unknown as LoadSummary
	const review = new ApiError([
		{
			code: "COMPLIANCE_REVIEW",
			message: "Ridgeline Freight needs a compliance review: Cargo insurance expired on 2026-12-19.",
			hint: "A Carrier Manager or TMS Admin can dispatch anyway with an override reason.",
			reasons: [{ code: "INSURANCE_EXPIRED", message: "Cargo insurance expired on 2026-12-19." }],
		} as never,
	])

	async function previewDispatched(roles: string[], answer: (args: Record<string, unknown>) => unknown) {
		setActivePinia(createPinia())
		const { useSession } = await import("@/stores/session")
		useSession().boot = { user: "u", full_name: "U", roles } as never
		const calls: Record<string, unknown>[] = []
		vi.spyOn(await import("@/api"), "post").mockImplementation((async (
			_m: string,
			args: Record<string, unknown>,
		) => {
			calls.push(args)
			return answer(args)
		}) as never)
		const w = mount(ChangeStatusDialog, { props: { load: covered, open: false } })
		await w.setProps({ open: true })
		await w.findAll('[role="option"]').at(0)!.trigger("click")
		const preview = async () => {
			await w
				.findAll("button")
				.find((b) => b.text() === "Preview Change")!
				.trigger("click")
			await new Promise((r) => setTimeout(r))
		}
		await preview()
		return { w, calls, preview }
	}

	it("shows a review refusal, and a Carrier Manager's reason goes with the next preview", async () => {
		const { w, calls, preview } = await previewDispatched(["Carrier Manager"], (args) => {
			if (!args.override_reason) throw review
			return {
				ok: true,
				from_status: "Covered",
				to_status: "Dispatched",
				preview: { changes: [] },
				compliance_check: null,
				warnings: [],
			}
		})
		const notice = w.find('[data-part="vecto.load.status.compliance"]')
		expect(notice.text()).toContain("Needs a Compliance Review")
		expect(notice.text()).toContain("Cargo insurance expired on 2026-12-19.")
		expect(w.text()).not.toContain("COMPLIANCE_REVIEW") // no second, generic error box
		const field = w.find('textarea, input[placeholder="Why dispatch this carrier anyway?"]')
		await field.setValue("Renewal sent by email")
		await preview()
		expect(calls[1]).toMatchObject({ override_reason: "Renewal sent by email", dry_run: true })
		expect(w.text()).toContain("Preview · nothing has changed yet")
	})

	it("a Dispatcher sees who can go ahead, and no reason field", async () => {
		const { w } = await previewDispatched(["Dispatcher"], () => {
			throw review
		})
		expect(w.text()).toContain("Only a Carrier Manager or TMS Admin can go ahead")
		expect(w.find('input[placeholder="Why dispatch this carrier anyway?"]').exists()).toBe(false)
	})

	it("an out-of-service carrier is refused with no override, and other errors still show", async () => {
		const blocked = new ApiError([
			{
				code: "CARRIER_BLOCKED",
				message: "Ridgeline Freight can't be dispatched: Out of service, according to FMCSA on 2026-12-20.",
				hint: "Assign another carrier.",
			},
		])
		const { w } = await previewDispatched(["Carrier Manager"], () => {
			throw blocked
		})
		const notice = w.find('[data-part="vecto.load.status.compliance"]')
		expect(notice.attributes("role")).toBe("alert")
		expect(notice.text()).toContain("can't be dispatched: Out of service")
		expect(notice.text()).toContain("Assign another carrier.")
		expect(w.find('input[placeholder="Why dispatch this carrier anyway?"]').exists()).toBe(false)

		await w.findAll('[role="option"]').at(1)!.trigger("click") // another status clears the refusal
		expect(w.find('[data-part="vecto.load.status.compliance"]').exists()).toBe(false)
	})

	it("says when it checked the registry just now", async () => {
		const { w } = await previewDispatched(["Dispatcher"], () => ({
			ok: true,
			from_status: "Covered",
			to_status: "Dispatched",
			preview: { changes: [] },
			compliance_check: {
				at: "2026-12-20 09:58:00",
				reused: false,
				ran_now: true,
				result: "Found",
				message: "FMCSA check: authority Active, safety Satisfactory, allowed to operate.",
			},
			warnings: [],
		}))
		const notice = w.find('[data-part="vecto.load.status.compliance"]')
		expect(notice.attributes("role")).toBe("status")
		expect(notice.text()).toContain("Registry Checked Just Now")
		expect(notice.text()).toContain("authority Active")
	})
})

describe("LoadRail comments", () => {
	it("posts a comment once and tells the page to refresh", async () => {
		const api = await import("@/api")
		const spy = vi.spyOn(api, "post").mockResolvedValue({ ok: true } as never)
		const w = mount(LoadRail, { props: { load: LOAD, activity: [] } })
		await w.find('input[aria-label="Add a Comment"]').setValue("Call the dock")
		await w.find("form").trigger("submit")
		await new Promise((r) => setTimeout(r))
		expect(spy).toHaveBeenCalledTimes(1)
		expect(spy.mock.calls[0][1]).toMatchObject({ text: "Call the dock", dry_run: false })
		expect(w.emitted("commented")).toHaveLength(1)
	})
})

describe("loadNumberRef", () => {
	const load = { name: "019b2f3c-7d41-7e2a-9c1d-3f5e8a2b4c6d", load_number: "L-00042" }
	it("swaps an ID in the address for the load number", () => {
		expect(loadNumberRef(load.name, load)).toBe("L-00042")
	})
	it("leaves an address that already has the number", () => {
		expect(loadNumberRef("L-00042", load)).toBeNull()
	})
	it("keeps the ID when the load has no number", () => {
		expect(loadNumberRef(load.name, { ...load, load_number: "" })).toBeNull()
	})
})

describe("changedStopTimes", () => {
	it("sends only the times that changed, so a stored arrival is never read again", () => {
		const stored = { actual: "2026-11-01 01:30:00", departure: "" }
		expect(changedStopTimes({ actual: stored.actual, departure: "2026-11-01 03:10:00" }, stored)).toEqual({
			actual: undefined,
			departure: "2026-11-01 03:10:00",
		})
		expect(changedStopTimes({ ...stored }, stored)).toEqual({ actual: undefined, departure: undefined })
		expect(changedStopTimes({ actual: "2026-11-01 02:00:00", departure: "" }, stored).actual).toBe(
			"2026-11-01 02:00:00",
		)
	})
})
