import { describe, expect, it } from "vitest"
import {
	coveredText,
	editableFields,
	laneText,
	orderSearchArgs,
	payloadNote,
	stepNote,
	stopLine,
	truckDates,
	truckPrice,
	windowText,
	type OrderDetail,
	type OrderStop,
	type PlanTruck,
	type SplitPlan,
} from "@/modules/shipments"
import { newStop, orderChanges, orderDraft } from "@/shipmentEdit"

const stop = (over: Partial<OrderStop> = {}): OrderStop => ({
	sequence: 1,
	stop_type: "Pickup",
	location: "dc",
	location_title: "Northgate Foods DC",
	location_place: "Chicago, IL",
	window_start: "2026-12-21 06:00:00",
	window_end: "2026-12-21 14:00:00",
	weight: 0,
	pieces: 0,
	reference: null,
	...over,
})
const truck = (over: Partial<PlanTruck> = {}): PlanTruck => ({
	truck: 1,
	stops: [stop(), stop({ sequence: 2, stop_type: "Delivery", location_place: "Memphis, TN", weight: 40000 })],
	weight: 40000,
	pieces: 22,
	percent: 91,
	over: false,
	sell_rate: 2000,
	fsc_sell: 120,
	total: 2120,
	sheet: "RS-0009",
	price_reason: null,
	...over,
})
const plan: SplitPlan = {
	mode: "per_delivery",
	trucks: [truck()],
	payload: 44000,
	payload_uom: "Pound",
	equipment_type: "Reefer 53 ft",
	currency: "USD",
	total_sell: 2120,
}
const order = (over: Partial<OrderDetail> = {}): OrderDetail =>
	({
		name: "so-1",
		shipment_number: "SO-0231",
		status: "Received",
		status_category: "Received",
		status_color: "Gray",
		shipper: "sh-1",
		shipper_title: "Northgate Foods",
		customer_po: "NG-77120",
		source: "Manual",
		commodity: null,
		equipment_type: "Reefer 53 ft",
		temperature: null,
		currency: "USD",
		weight_uom: "Pound",
		owner_user: null,
		notes: null,
		stops: [
			{ ...stop(), name: "s1" },
			{ ...stop({ sequence: 2, stop_type: "Delivery", weight: 40000 }), name: "s2", load: "L1" },
		],
		loads: [],
		total_weight: 40000,
		total_pieces: 22,
		deliveries: 1,
		pickup_date: "2026-12-21",
		loads_count: 0,
		loads_covered: 0,
		loads_delivered: 0,
		total_sell: 0,
		max_payload: 44000,
		payload_uom: "Pound",
		progress: [],
		activity: [],
		modified: "2026-12-29 10:00:00",
		can_edit: true,
		actions: ["save", "split", "cancel"],
		url: null,
		...over,
	}) as OrderDetail

describe("shipments list", () => {
	it("says how many loads are covered once split, and — before", () => {
		expect(coveredText({ loads_count: 0, loads_covered: 0 })).toBe("—")
		expect(coveredText({ loads_count: 2, loads_covered: 1 })).toBe("1 of 2")
	})
	it("sends the view and complete Is filters only", () => {
		expect(
			orderSearchArgs("open", [
				{ field: "status", op: "Is", value: "Planned" },
				{ field: "shipper", op: "Is", value: "" },
			]),
		).toEqual({ view: "open", status: "Planned" })
	})
})

describe("the order page", () => {
	it("reads a window on one day, and one across days", () => {
		expect(windowText("2026-12-21 06:00:00", "2026-12-21 14:00:00", "CST")).toMatch(/06:00–14:00 CST$/)
		expect(windowText("2026-12-21 22:00:00", "2026-12-22 02:00:00")).toMatch(/22:00 – .*02:00$/)
		expect(windowText(null)).toBe("—")
		expect(windowText(null, "2026-12-22 12:00:00", "CST")).toMatch(/^By .*, 12:00 CST$/)
	})
	it("dates a truck from a window's end when it has no start", () => {
		const t = truck()
		t.stops[0] = { ...t.stops[0], window_start: null }
		t.stops[1] = { ...t.stops[1], window_start: null, window_end: "2026-12-22 12:00:00" }
		expect(truckDates(t.stops)).toMatch(/→ .*12:00$/)
		expect(truckDates(t.stops)).not.toBe("—")
	})
	it("names a truck's lane by its first and last city", () => {
		expect(laneText(truck().stops)).toBe("Chicago → Memphis")
	})
	it("says the payload share, the price and why there's none", () => {
		expect(payloadNote(truck(), plan)).toBe("91% of the 44,000 Pound payload set for Reefer 53 ft")
		expect(payloadNote(truck({ percent: null }), { ...plan, payload: null })).toBe(
			"No payload set for Reefer 53 ft",
		)
		expect(truckPrice(truck({ total: null }), "USD")).toBe("No price")
		expect(truckPrice(truck(), "USD")).toContain("2,120")
		expect(stopLine(truck().stops[1], "lb")).toBe("Stop 2: 40,000 lb · 0 pallets")
	})
	it("shows a step's count of the loads, or a dash before it", () => {
		expect(stepNote({ step: "covered", label: "Covered", value: 1, of: 3, done: false })).toBe("1 of 3")
		expect(stepNote({ step: "planned", label: "Planned", value: null, done: false })).toBe("—")
	})
	it("edits details and stops before splitting, then only the owner and notes", () => {
		expect(editableFields(order()).has("stops")).toBe(true)
		const later = editableFields(order({ status_category: "Planned", actions: ["save"] }))
		expect([...later].sort()).toEqual(["notes", "owner_user"])
		expect(editableFields(order({ actions: [] })).size).toBe(0)
	})
	it("sends every stop with its name, so a split stop keeps its load; a stage's other fields stay", () => {
		const o = order()
		const before = orderDraft(o)
		const draft = orderDraft(o)
		draft.tables.stops[1].weight = 38000
		draft.tables.stops.push(newStop(draft.tables.stops))
		const changes = orderChanges(before, draft, o)
		const stops = changes.stops as Record<string, unknown>[]
		expect(stops.map((s) => s.name)).toEqual(["s1", "s2", undefined])
		expect(stops[2].stop_type).toBe("Delivery")
		const later = order({ status_category: "Planned", actions: ["save"] })
		const d2 = orderDraft(later)
		d2.fields.customer_po = "X"
		d2.fields.notes = "Dock 4"
		expect(orderChanges(orderDraft(later), d2, later)).toEqual({ notes: "Dock 4" })
	})
	it("starts a new order's first stop as the pickup", () => {
		expect(newStop([]).stop_type).toBe("Pickup")
	})
})
