// Shipments (brief 0045, boards 76–78): the list and the shipment order page. Pure logic only; the server works out
// the totals, the split plan, its prices and what the user may do (services/shipment_order.py).
import type { Column } from "@/list/columns"
import { formatAmount, formatDay, formatWindow } from "@/list/format"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import { statusTone, type Tone } from "@/list/tones"
import { __ } from "@/translate"

// The fixed meaning of a configurable Shipment Order Status (ADR-0006).
export type OrderCategory = "Received" | "Planned" | "In Progress" | "Delivered" | "Cancelled"
export const SOURCES = ["Manual", "Email", "EDI 204", "Portal"] as const
export type SplitMode = "per_delivery" | "fill_payload"

export type OrderRow = {
	name: string
	shipment_number: string
	status: string
	status_category: OrderCategory | null
	status_color: string | null
	shipper: string
	shipper_title: string | null
	customer_po: string | null
	source: string | null
	pickup_location: string | null
	pickup_place: string | null
	pickup_date: string | null
	deliveries: number
	total_weight: number
	weight_uom: string | null
	loads_count: number
	loads_covered: number
	loads_delivered: number
	url: string | null
}

export type OrderStop = {
	name?: string
	idx?: number
	sequence: number
	stop_type: "Pickup" | "Delivery"
	location: string | null
	location_title?: string | null
	location_place?: string | null
	window_start: string | null
	window_end?: string | null
	time_zone?: string | null
	time_zone_abbr?: string | null
	weight: number
	pieces: number
	reference: string | null
	load?: string | null
	load_number?: string | null
}
export type OrderLoad = {
	name: string
	load_number: string
	status: string
	status_category: string | null
	status_color: string | null
	carrier: string | null
	carrier_title: string | null
	destination_place: string | null
	delivery_date: string | null
	weight: number
	weight_uom?: string | null
	total_sell: number
	currency: string | null
	url: string | null
}
export type ProgressStep = {
	step: string
	label: string
	on?: string | null
	value?: number | null
	of?: number | null
	done: boolean
}
export type OrderAction = "save" | "split" | "cancel"

export type OrderDetail = {
	name: string
	shipment_number: string
	status: string
	status_category: OrderCategory | null
	status_color: string | null
	shipper: string
	shipper_title: string | null
	customer_po: string | null
	source: string | null
	commodity: string | null
	equipment_type: string | null
	temperature: string | null
	currency: string | null
	weight_uom: string | null
	owner_user: string | null
	notes: string | null
	stops: OrderStop[]
	loads: OrderLoad[]
	total_weight: number
	total_pieces: number
	deliveries: number
	pickup_date: string | null
	loads_count: number
	loads_covered: number
	loads_delivered: number
	total_sell: number
	max_payload: number | null
	payload_uom: string | null
	progress: ProgressStep[]
	activity: { on: string; text: string }[]
	modified: string
	can_edit: boolean
	actions: OrderAction[]
	url: string | null
}

export type PlanTruck = {
	truck: number
	stops: OrderStop[]
	weight: number
	pieces: number
	percent: number | null
	over: boolean
	sell_rate: number | null
	fsc_sell: number | null
	total: number | null
	sheet: string | null
	price_reason: string | null
}
export type SplitPlan = {
	mode: SplitMode
	trucks: PlanTruck[]
	payload: number | null
	payload_uom: string | null
	equipment_type: string | null
	currency: string | null
	total_sell: number
}

// --- list (board 76) ----------------------------------------------------------------------------------------------
export const ORDER_LIST_PAGE = "shipments"
const ID = "vecto.shipments.list."
export const ORDER_PINNED = [`${ID}order`]
export const ORDER_HIDDEN = [`${ID}po`]

export function orderTone(row: Pick<OrderRow, "status_color">): Tone {
	return statusTone(row.status_color)
}

export const weightText = (value: number | null | undefined) =>
	value || value === 0 ? Number(value).toLocaleString(undefined, { maximumFractionDigits: 0 }) : "—"

/** "1 of 2" loads with a carrier; "0 of 3" before any is covered; "—" before splitting. */
export function coveredText(r: Pick<OrderRow, "loads_count" | "loads_covered">): string {
	return r.loads_count ? __("{0} of {1}", [String(r.loads_covered), String(r.loads_count)]) : "—"
}

export function orderColumns(): Column<OrderRow>[] {
	return [
		{
			key: `${ID}order`,
			label: __("Order"),
			width: 100,
			kind: "id",
			sortField: "shipment_number",
			value: (r) => r.shipment_number,
		},
		{
			key: `${ID}status`,
			label: __("Status"),
			width: 120,
			kind: "badge",
			sortField: "status",
			value: (r) => r.status,
			tone: orderTone,
		},
		{ key: `${ID}customer`, label: __("Customer"), width: 180, kind: "text", value: (r) => r.shipper_title },
		{ key: `${ID}pickup`, label: __("Pickup"), width: 140, kind: "text", value: (r) => r.pickup_place },
		{
			key: `${ID}deliveries`,
			label: __("Deliveries"),
			width: 90,
			align: "right",
			kind: "text",
			sortField: "deliveries",
			value: (r) => String(r.deliveries),
		},
		{
			key: `${ID}weight`,
			label: __("Weight"),
			width: 110,
			align: "right",
			kind: "text",
			sortField: "total_weight",
			value: (r) => weightText(r.total_weight),
		},
		{
			key: `${ID}pickup_date`,
			label: __("Pickup Date"),
			width: 110,
			kind: "text",
			sortField: "pickup_date",
			value: (r) => formatDay(r.pickup_date),
		},
		{ key: `${ID}covered`, label: __("Loads Covered"), width: 110, kind: "text", value: coveredText },
		{
			key: `${ID}source`,
			label: __("Came From"),
			width: 100,
			kind: "text",
			value: (r) => (r.source ? __(r.source) : "—"),
		},
		{ key: `${ID}po`, label: __("Customer PO"), width: 120, kind: "text", value: (r) => r.customer_po },
	]
}

export type OrderView = "open" | "all"
export function viewLabel(view: OrderView): string {
	return view === "all" ? __("All Orders") : __("Open Orders")
}

export function orderFilterFields(): FilterField[] {
	return [
		{
			key: "status",
			label: __("Status"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Shipment Order Status", titleField: "status_name" },
		},
		{
			key: "shipper",
			label: __("Customer"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Shipper", titleField: "shipper_name" },
		},
	]
}

/** Search arguments for `vecto.api.shipment_order.search`; incomplete conditions are ignored. */
export function orderSearchArgs(view: OrderView, conditions: Condition[]): Record<string, unknown> {
	const args: Record<string, unknown> = { view }
	for (const c of conditions.filter(isComplete)) {
		if (c.field === "status" || c.field === "shipper") args[c.field] = c.value
	}
	return args
}

export const ORDER_SORTS: { field: string; label: string }[] = [
	{ field: "shipment_number", label: __("Order") },
	{ field: "status", label: __("Status") },
	{ field: "pickup_date", label: __("Pickup Date") },
	{ field: "deliveries", label: __("Deliveries") },
	{ field: "total_weight", label: __("Weight") },
]

export type OrderGroup = { key: string; label: string; field: string; value: (r: OrderRow) => string }
export const ORDER_GROUPS: OrderGroup[] = [
	{ key: "status", label: __("Status"), field: "status", value: (r) => r.status },
]

// --- the order page (boards 77, 78) --------------------------------------------------------------------------------
/** "Mon 21 Dec, 06:00–14:00 CST": a stop's requested window, in the facility's own time as the server sends it. */
export function windowText(
	start: string | null | undefined,
	end?: string | null,
	zone?: string | null,
): string {
	if (!start && end) {
		// A window that gives only its end: a deadline ("by"), in the facility's own time.
		return __("By {0}, {1}", [formatDay(end.slice(0, 10)), `${end.slice(11, 16)}${zone ? ` ${zone}` : ""}`])
	}
	return formatWindow(start, end, zone)
}

/** "Chicago → Memphis" from a truck's first and last stop. */
export function laneText(stops: OrderStop[]): string {
	const city = (s: OrderStop | undefined) => (s?.location_place || s?.location_title || "—").split(",")[0]
	return `${city(stops[0])} → ${city(stops[stops.length - 1])}`
}

/** "Mon 21 → Tue 22 Dec 08:00": when a truck picks up and makes its last delivery. */
export function truckDates(stops: OrderStop[]): string {
	// A window may give only its end; the load's dates come from the same moment.
	const at = (s: OrderStop | undefined) => s?.window_start || s?.window_end || null
	const first = at(stops[0])
	const last = at(stops[stops.length - 1])
	if (!first && !last) return "—"
	const day = (v: string | null) => (v ? formatDay(v.slice(0, 10)) : "—")
	return `${day(first)} → ${day(last)}${last ? ` ${last.slice(11, 16)}` : ""}`
}

/** "91% of the 44,000 lb payload set for Reefer 53 ft", or why there's no bar. */
export function payloadNote(t: PlanTruck, plan: SplitPlan): string {
	if (t.percent === null || !plan.payload) return __("No payload set for {0}", [plan.equipment_type || ""])
	return __("{0}% of the {1} {2} payload set for {3}", [
		String(t.percent),
		weightText(plan.payload),
		plan.payload_uom || "",
		plan.equipment_type || "",
	])
}

/** The truck's price, or "No price" when no rate matched (the reason shows under it). */
export function truckPrice(t: PlanTruck, currency: string | null): string {
	return t.total === null ? __("No price") : formatAmount(t.total, currency)
}

/** A delivery line on a truck card: "Stop 2: 40,000 lb · 22 pallets". */
export function stopLine(s: OrderStop, uom: string | null): string {
	return __("Stop {0}: {1} {2} · {3} pallets", [
		String(s.sequence),
		weightText(s.weight),
		uom || "",
		String(s.pieces || 0),
	])
}

/** Board 78's progress row: its date, a count, or "—" before it happens. */
export function stepNote(s: ProgressStep): string {
	if (s.on) return formatDay(s.on.slice(0, 10))
	if (s.of) return __("{0} of {1}", [String(s.value ?? 0), String(s.of)])
	if (s.value) return String(s.value)
	return "—"
}

export const MODE_LABELS: Record<SplitMode, string> = {
	per_delivery: __("One Truck per Delivery"),
	fill_payload: __("Fill Trucks to Payload Limit"),
}

export const HEADER_FIELDS = [
	"shipper",
	"customer_po",
	"commodity",
	"equipment_type",
	"temperature",
	"currency",
	"weight_uom",
	"owner_user",
	"notes",
] as const
export const LATER_FIELDS = ["owner_user", "notes"] as const

/** What a save may change at this stage, as the server allows it (services/shipment_order._check_values). */
export function editableFields(o: Pick<OrderDetail, "status_category" | "actions">): Set<string> {
	if (!o.actions.includes("save")) return new Set()
	if (o.status_category === "Received") return new Set([...HEADER_FIELDS, "stops"])
	return new Set(LATER_FIELDS)
}
