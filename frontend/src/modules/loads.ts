import type { Column } from "@/list/columns"
import { dateRange, isComplete, type Condition, type FilterField } from "@/list/filters"
import {
	formatDay,
	formatMoney,
	formatNumber,
	formatPercent,
	formatWeight,
	pageTotalsByCurrency,
} from "@/list/format"
import { timeAgo } from "@/notifications"
import { STATUS_CATEGORIES, type LoadRow } from "@/types"
import { __ } from "@/translate"
import { loadTypes } from "@/vocabulary"

// The Loads list (brief 0012): columns in the canvas order and widths (board 01). "Customer" is the UI
// label for the Shipper link (DECISION_LOG 2026-12-14).
export const LOAD_LIST_PAGE = "load-list"
export const LOAD_PINNED = ["load_number"]
export const LOAD_HIDDEN = ["load_type"] // not on the canvas list; available in Column Settings

export function loadColumns(currency: string | null): Column<LoadRow>[] {
	// Each row in its own load's currency; the site currency only as a fallback (brief 0018).
	const money = (v: number | null, r: LoadRow) => formatMoney(v, r.currency || currency)
	return [
		{
			key: "load_number",
			label: __("Load Number"),
			width: 112,
			kind: "id",
			sortField: "load_number",
			value: (r) => r.load_number,
		},
		{
			key: "status",
			label: __("Status"),
			width: 122,
			kind: "badge",
			sortField: "status",
			value: (r) => r.status,
		},
		{ key: "customer", label: __("Customer"), width: 170, kind: "text", value: (r) => r.shipper_title },
		{ key: "origin", label: __("Origin"), width: 130, kind: "text", value: (r) => r.origin_title },
		{
			key: "destination",
			label: __("Destination"),
			width: 130,
			kind: "text",
			value: (r) => r.destination_title,
		},
		{
			key: "pickup",
			label: __("Pickup Date"),
			width: 138,
			kind: "text",
			sortField: "pickup_date",
			value: (r) => formatDay(r.pickup_date),
		},
		{
			key: "delivery",
			label: __("Delivery Date"),
			width: 112,
			kind: "text",
			sortField: "delivery_date",
			value: (r) => formatDay(r.delivery_date),
		},
		{
			key: "carrier",
			label: __("Carrier"),
			width: 170,
			kind: "text",
			value: (r) => r.assigned_carrier_title,
		},
		{
			key: "equipment",
			label: __("Equipment"),
			width: 120,
			kind: "text",
			sortField: "equipment_type",
			value: (r) => r.equipment_type,
		},
		{
			key: "weight",
			label: __("Weight"),
			width: 96,
			align: "right",
			kind: "num",
			sortField: "weight",
			value: (r) => formatWeight(r.weight, r.weight_uom),
		},
		{
			key: "miles",
			label: __("Miles"),
			width: 70,
			align: "right",
			kind: "num",
			sortField: "miles",
			value: (r) => formatNumber(r.miles || null), // 0 = not entered
		},
		{
			key: "rate",
			label: __("Customer Rate"),
			width: 112,
			align: "right",
			kind: "money",
			sortField: "total_sell",
			value: (r) => money(r.total_sell, r),
		},
		{
			key: "cost",
			label: __("Carrier Cost"),
			width: 104,
			align: "right",
			kind: "money",
			sortField: "total_buy",
			value: (r) => money(r.total_buy, r),
		},
		{
			key: "margin",
			label: __("Margin"),
			width: 90,
			align: "right",
			kind: "money",
			sortField: "margin",
			value: (r) => money(r.margin, r),
		},
		{
			key: "margin_pct",
			label: __("Margin %"),
			width: 84,
			align: "right",
			kind: "percent",
			sortField: "margin_pct",
			value: (r) => formatPercent(r.margin_pct),
		},
		{
			key: "dispatcher",
			label: __("Dispatcher"),
			width: 112,
			kind: "text",
			value: (r) => r.dispatcher_title,
		},
		{
			key: "po",
			label: __("PO Number"),
			width: 112,
			kind: "mono",
			sortField: "po_number",
			value: (r) => r.po_number,
		},
		{
			key: "updated",
			label: __("Last Update"),
			width: 104,
			kind: "muted",
			sortField: "modified",
			value: (r) => timeAgo(r.modified),
			title: (r) => r.modified,
		},
		{
			key: "load_type",
			label: __("Load Type"),
			width: 90,
			kind: "text",
			sortField: "load_type",
			value: (r) => r.load_type,
		},
	]
}

// --- toolbar: filters, sort, group (brief 0012, canvas boards 05–07) --------------------------------------

// The footer's page totals: per currency, each in its own (a page of USD and EUR loads shows both).
export function pageTotalsText(rows: LoadRow[], siteCurrency: string | null): string {
	return pageTotalsByCurrency(
		rows.map((r) => ({ currency: r.currency, sell: r.total_sell, margin: r.margin })),
		siteCurrency,
	)
}

export const LOAD_FILTER_FIELDS: FilterField[] = [
	{
		key: "status_category",
		label: __("Status Category"),
		ops: ["Is", "Is Not"],
		input: { kind: "multi", options: [...STATUS_CATEGORIES] },
	},
	{
		key: "pickup",
		label: __("Pickup Date"),
		ops: ["Is"],
		input: { kind: "select", options: ["Today", "This Week", "Next Week"] },
	},
	{
		key: "carrier",
		label: __("Carrier"),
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
		label: __("Customer"),
		ops: ["Is", "Is Not"],
		input: { kind: "link", doctype: "Shipper", titleField: "shipper_name" },
	},
	{
		key: "equipment",
		label: __("Equipment"),
		ops: ["Is"],
		input: { kind: "link", doctype: "Equipment Type", titleField: "equipment_name" },
	},
	{
		key: "load_type",
		label: __("Load Type"),
		ops: ["Is"],
		input: { kind: "select", options: loadTypes() },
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
	{ field: "pickup_date", label: __("Pickup Date") },
	{ field: "delivery_date", label: __("Delivery Date") },
	{ field: "load_number", label: __("Load Number") },
	{ field: "status", label: __("Status") },
	{ field: "total_sell", label: __("Customer Rate") },
	{ field: "margin", label: __("Margin") },
	{ field: "modified", label: __("Last Update") },
]

export type LoadGroup = { key: string; label: string; field: string; value: (r: LoadRow) => string }
export const LOAD_GROUPS: LoadGroup[] = [
	{ key: "status", label: __("Status"), field: "status", value: (r) => r.status },
	{
		key: "customer",
		label: __("Customer"),
		field: "shipper",
		value: (r) => r.shipper_title || __("No Customer"),
	},
	{
		key: "carrier",
		label: __("Carrier"),
		field: "assigned_carrier",
		value: (r) => r.assigned_carrier_title || __("No Carrier"),
	},
	{
		key: "equipment",
		label: __("Equipment"),
		field: "equipment_type",
		value: (r) => r.equipment_type || __("No Equipment"),
	},
]
