// @vitest-environment happy-dom
import { describe, expect, it } from "vitest"
import { mount } from "@vue/test-utils"
import LoadDetails from "./LoadDetails.vue"
import LoadRail from "./LoadRail.vue"
import { formatShortTime, formatStamp, formatWindow } from "@/list/format"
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

	it("emits open-tenders from Related and shows the empty activity state", async () => {
		const load = { ...LOAD, tenders: [{ name: "t1" }] } as unknown as LoadSummary
		const w = mount(LoadRail, { props: { load, activity: [] } })
		expect(w.text()).toContain("No activity yet.")
		await w.find('a[href="#tenders"]').trigger("click")
		expect(w.emitted("open-tenders")).toHaveLength(1)
	})
})
