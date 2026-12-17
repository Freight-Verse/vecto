import type { Column } from "@/list/columns"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import { formatDay, formatMoney, formatNumber } from "@/list/format"
import type { Tone } from "@/list/tones"
import { __ } from "@/translate"
import type { CreditStatus, CustomerRow } from "@/types"

// The Customers list (brief 0021, canvas board 45). "Customer" is the UI word for the Shipper DocType. Every
// column has a stable, namespaced ID (ADR-0010), so layouts and extensions can hide, reorder or add columns.
export const CUSTOMER_LIST_PAGE = "customer-list"
const ID = "vecto.customer.list."
export const CUSTOMER_PINNED = [`${ID}name`]
export const CUSTOMER_HIDDEN: string[] = []

// Labels and tones per credit status; the server decides the status (thresholds in TMS Settings).
export const CREDIT: Record<CreditStatus, { label: string; tone: Tone }> = {
	good: { label: __("Good"), tone: "success" },
	near: { label: __("Near Limit"), tone: "warning" },
	over: { label: __("Over Limit"), tone: "danger" },
	none: { label: __("No Limit"), tone: "neutral" },
}
const CREDIT_KEYS = Object.keys(CREDIT) as CreditStatus[]

export function customerColumns(): Column<CustomerRow>[] {
	const money = (v: number | null, r: CustomerRow) => formatMoney(v, r.currency)
	return [
		{
			key: `${ID}name`,
			label: __("Customer Name"),
			width: 190,
			kind: "id",
			sortField: "shipper_name",
			value: (r) => r.shipper_name,
		},
		{
			key: `${ID}code`,
			label: __("Code"),
			width: 80,
			kind: "mono",
			sortField: "customer_code",
			value: (r) => r.customer_code,
		},
		{
			key: `${ID}credit`,
			label: __("Credit"),
			width: 116,
			kind: "badge",
			sortField: "credit_status",
			value: (r) => CREDIT[r.credit_status]?.label,
			tone: (r) => CREDIT[r.credit_status]?.tone ?? "neutral",
		},
		{
			key: `${ID}city`,
			label: __("Billing City"),
			width: 130,
			kind: "text",
			sortField: "billing_city",
			value: (r) => [r.billing_city, r.billing_state].filter(Boolean).join(", "),
		},
		{
			key: `${ID}terms`,
			label: __("Payment Terms"),
			width: 124,
			kind: "text",
			sortField: "payment_terms",
			value: (r) => r.payment_terms,
		},
		{
			key: `${ID}open_loads`,
			label: __("Open Loads"),
			width: 96,
			align: "right",
			kind: "num",
			sortField: "open_loads",
			value: (r) => formatNumber(r.open_loads),
		},
		{
			key: `${ID}credit_used`,
			label: __("Credit Used"),
			width: 112,
			align: "right",
			kind: "money",
			sortField: "credit_used",
			value: (r) => money(r.credit_used, r),
		},
		{
			key: `${ID}credit_limit`,
			label: __("Credit Limit"),
			width: 112,
			align: "right",
			kind: "money",
			sortField: "credit_limit",
			value: (r) => (r.credit_limit ? money(r.credit_limit, r) : null),
		},
		{
			key: `${ID}revenue_90d`,
			label: __("Revenue (90 Days)"),
			width: 140,
			align: "right",
			kind: "money",
			sortField: "revenue_90d",
			value: (r) => money(r.revenue_90d, r),
		},
		{
			key: `${ID}last_pickup`,
			label: __("Last Pickup"),
			width: 110,
			kind: "text",
			sortField: "last_pickup",
			value: (r) => formatDay(r.last_pickup),
		},
	]
}

export const CUSTOMER_FILTER_FIELDS: FilterField[] = [
	{
		key: "credit_status",
		label: __("Credit Status"),
		ops: ["Is", "Is Not"],
		// Saved layouts keep the keys; labels are only shown, so a language change keeps the filter.
		input: {
			kind: "multi",
			options: [...CREDIT_KEYS],
			labels: Object.fromEntries(CREDIT_KEYS.map((k) => [k, CREDIT[k].label])),
		},
	},
	{
		key: "payment_terms",
		label: __("Payment Terms"),
		ops: ["Is"],
		input: { kind: "link", doctype: "Payment Terms Template", titleField: "template_name" },
	},
	{ key: "billing_city", label: __("Billing City"), ops: ["Is"], input: { kind: "text" } },
]

/** Search arguments for `vecto.api.customer.search`; incomplete conditions are ignored. */
export function customerSearchArgs(conditions: Condition[]): Record<string, unknown> {
	const args: Record<string, unknown> = {}
	for (const c of conditions.filter(isComplete)) {
		if (c.field === "credit_status") {
			const picked = (c.value as string[]).filter((k): k is CreditStatus => k in CREDIT)
			// Is Not every status leaves none: [] asks the server for no customers, not all of them.
			args.credit_status = c.op === "Is" ? picked : CREDIT_KEYS.filter((k) => !picked.includes(k))
		} else if (c.field === "payment_terms") args.payment_terms = c.value
		else if (c.field === "billing_city") args.billing_city = c.value
	}
	return args
}

export const CUSTOMER_SORTS: { field: string; label: string }[] = [
	{ field: "shipper_name", label: __("Customer Name") },
	{ field: "credit_used", label: __("Credit Used") },
	{ field: "open_loads", label: __("Open Loads") },
	{ field: "revenue_90d", label: __("Revenue (90 Days)") },
	{ field: "last_pickup", label: __("Last Pickup") },
]

export type CustomerGroup = { key: string; label: string; field: string; value: (r: CustomerRow) => string }
export const CUSTOMER_GROUPS: CustomerGroup[] = [
	{
		key: "credit",
		label: __("Credit"),
		field: "credit_status",
		value: (r) => CREDIT[r.credit_status]?.label ?? "",
	},
	{
		key: "terms",
		label: __("Payment Terms"),
		field: "payment_terms",
		value: (r) => r.payment_terms || __("No Payment Terms"),
	},
]

/** The credit warning for a customer near or over its limit (board 46), or "" when there is nothing to warn about.
 * Warn only: Vecto never blocks a load on credit (brief 0021). */
export function creditWarningText(credit: { status: CreditStatus; percent: number | null } | null): string {
	if (!credit || (credit.status !== "near" && credit.status !== "over")) return ""
	return __("Open loads and unpaid invoices are at {0}% of the credit limit.", [
		Math.round(credit.percent ?? 0),
	])
}
