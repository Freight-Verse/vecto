import type { Column } from "@/list/columns"
import { dateRange, isComplete, type Condition, type FilterField } from "@/list/filters"
import { formatDay, formatMoney, formatNumber, formatPercent, formatWeight } from "@/list/format"
import { timeAgo } from "@/notifications"
import { STATUS_CATEGORIES, type LoadRow } from "@/types"

// The Loads list (brief 0012): columns in the canvas order and widths (board 01). "Customer" is the UI
// label for the Shipper link (DECISION_LOG 2026-12-14).
export const LOAD_LIST_PAGE = "load-list"
export const LOAD_PINNED = ["load_number"]
export const LOAD_HIDDEN = ["load_type"] // not on the canvas list; available in Column Settings

export function loadColumns(currency: string | null): Column<LoadRow>[] {
	const money = (v: number | null) => formatMoney(v, currency)
	return [
		{
			key: "load_number",
			label: "Load Number",
			width: 112,
			kind: "id",
			sortField: "load_number",
			value: (r) => r.load_number,
		},
		{
			key: "status",
			label: "Status",
			width: 122,
			kind: "badge",
			sortField: "status",
			value: (r) => r.status,
		},
		{ key: "customer", label: "Customer", width: 170, kind: "text", value: (r) => r.shipper_title },
		{ key: "origin", label: "Origin", width: 130, kind: "text", value: (r) => r.origin_title },
		{ key: "destination", label: "Destination", width: 130, kind: "text", value: (r) => r.destination_title },
		{
			key: "pickup",
			label: "Pickup Date",
			width: 138,
			kind: "text",
			sortField: "pickup_date",
			value: (r) => formatDay(r.pickup_date),
		},
		{
			key: "delivery",
			label: "Delivery Date",
			width: 112,
			kind: "text",
			sortField: "delivery_date",
			value: (r) => formatDay(r.delivery_date),
		},
		{ key: "carrier", label: "Carrier", width: 170, kind: "text", value: (r) => r.assigned_carrier_title },
		{
			key: "equipment",
			label: "Equipment",
			width: 120,
			kind: "text",
			sortField: "equipment_type",
			value: (r) => r.equipment_type,
		},
		{
			key: "weight",
			label: "Weight",
			width: 96,
			align: "right",
			kind: "num",
			sortField: "weight",
			value: (r) => formatWeight(r.weight, r.weight_uom),
		},
		{
			key: "miles",
			label: "Miles",
			width: 70,
			align: "right",
			kind: "num",
			sortField: "miles",
			value: (r) => formatNumber(r.miles || null), // 0 = not entered
		},
		{
			key: "rate",
			label: "Customer Rate",
			width: 112,
			align: "right",
			kind: "money",
			sortField: "total_sell",
			value: (r) => money(r.total_sell),
		},
		{
			key: "cost",
			label: "Carrier Cost",
			width: 104,
			align: "right",
			kind: "money",
			sortField: "total_buy",
			value: (r) => money(r.total_buy),
		},
		{
			key: "margin",
			label: "Margin",
			width: 90,
			align: "right",
			kind: "money",
			sortField: "margin",
			value: (r) => money(r.margin),
		},
		{
			key: "margin_pct",
			label: "Margin %",
			width: 84,
			align: "right",
			kind: "percent",
			sortField: "margin_pct",
			value: (r) => formatPercent(r.margin_pct),
		},
		{ key: "dispatcher", label: "Dispatcher", width: 112, kind: "text", value: (r) => r.dispatcher_title },
		{
			key: "po",
			label: "PO Number",
			width: 112,
			kind: "mono",
			sortField: "po_number",
			value: (r) => r.po_number,
		},
		{
			key: "updated",
			label: "Last Update",
			width: 104,
			kind: "muted",
			sortField: "modified",
			value: (r) => timeAgo(r.modified),
			title: (r) => r.modified,
		},
		{
			key: "load_type",
			label: "Load Type",
			width: 90,
			kind: "text",
			sortField: "load_type",
			value: (r) => r.load_type,
		},
	]
}

// --- toolbar: filters, sort, group (brief 0012, canvas boards 05–07) --------------------------------------

export const LOAD_FILTER_FIELDS: FilterField[] = [
	{
		key: "status_category",
		label: "Status Category",
		ops: ["Is", "Is Not"],
		input: { kind: "multi", options: [...STATUS_CATEGORIES] },
	},
	{
		key: "pickup",
		label: "Pickup Date",
		ops: ["Is"],
		input: { kind: "select", options: ["Today", "This Week", "Next Week"] },
	},
	{
		key: "carrier",
		label: "Carrier",
		ops: ["Is"],
		input: {
			kind: "link",
			doctype: "Carrier",
			titleField: "carrier_name",
			extra: ["Assigned", "Unassigned"],
		},
	},
	{
		key: "customer",
		label: "Customer",
		ops: ["Is", "Is Not"],
		input: { kind: "link", doctype: "Shipper", titleField: "shipper_name" },
	},
	{
		key: "equipment",
		label: "Equipment",
		ops: ["Is"],
		input: { kind: "link", doctype: "Equipment Type", titleField: "equipment_name" },
	},
	{
		key: "load_type",
		label: "Load Type",
		ops: ["Is"],
		input: { kind: "select", options: ["FTL", "LTL", "Partial"] },
	},
]

/** Search arguments for `vecto.api.load.search` from the applied conditions; incomplete ones are ignored. */
export function loadSearchArgs(conditions: Condition[], today: Date = new Date()): Record<string, unknown> {
	const args: Record<string, unknown> = {}
	for (const c of conditions.filter(isComplete)) {
		const value = c.value
		if (c.field === "status_category") args[c.op === "Is" ? "status_category" : "status_category_not"] = value
		else if (c.field === "customer") {
			if (c.op === "Is") args.shipper = value
			else args.shipper_not = [value]
		} else if (c.field === "carrier") {
			if (value === "Assigned" || value === "Unassigned") args.carrier_assigned = value === "Assigned"
			else args.carrier = value
		} else if (c.field === "pickup") {
			const range = dateRange(String(value), today)
			if (range) Object.assign(args, { pickup_from: range.from, pickup_to: range.to })
		} else if (c.field === "equipment") args.equipment_type = value
		else if (c.field === "load_type") args.load_type = value
	}
	return args
}

export const LOAD_SORTS: { field: string; label: string }[] = [
	{ field: "pickup_date", label: "Pickup Date" },
	{ field: "delivery_date", label: "Delivery Date" },
	{ field: "load_number", label: "Load Number" },
	{ field: "status", label: "Status" },
	{ field: "total_sell", label: "Customer Rate" },
	{ field: "margin", label: "Margin" },
	{ field: "modified", label: "Last Update" },
]

export type LoadGroup = { key: string; label: string; field: string; value: (r: LoadRow) => string }
export const LOAD_GROUPS: LoadGroup[] = [
	{ key: "status", label: "Status", field: "status", value: (r) => r.status },
	{ key: "customer", label: "Customer", field: "shipper", value: (r) => r.shipper_title || "No Customer" },
	{
		key: "carrier",
		label: "Carrier",
		field: "assigned_carrier",
		value: (r) => r.assigned_carrier_title || "No Carrier",
	},
	{
		key: "equipment",
		label: "Equipment",
		field: "equipment_type",
		value: (r) => r.equipment_type || "No Equipment",
	},
]
