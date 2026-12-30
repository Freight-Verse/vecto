import { parseServerTime } from "@/siteTime"
// Charges on a load and Charges to Approve (brief 0038 part 2, boards 219–226b). Pure logic for the Billing tab,
// the charge dialogs, the Charges to Approve list and Settings · Charge Codes. Rules stay on the server: these only
// shape what it returns.
import type { Column } from "@/list/columns"
import { formatAmount, formatNumber } from "@/list/format"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import type { Tone } from "@/list/tones"
import { __ } from "@/translate"

export type BillableTo = "Customer" | "Carrier" | "Both"
export type Approval = "Approved" | "Pending" | "Rejected"
export type PendingReason = "receipt" | "limit" | "always" | "review"

export type LoadCharge = {
	name: string
	accessorial: string
	description: string | null
	quantity: number
	unit: string | null
	rate: number // customer
	carrier_rate: number
	sell: number
	buy: number
	billable_to: BillableTo
	planned: boolean
	approval: Approval
	approval_note: string | null
	approved_by: string | null
	added_by: string | null
	receipt: string | null
	receipt_name: string | null
	sales_invoice: string | null
	purchase_invoice: string | null
	why_pending: PendingReason | null
}

export type Uninvoiced = {
	count: number
	amount: number
	invoice: string | null
	submitted: boolean
	can_supplement: boolean
}

export type LoadCharges = {
	base: { sell_rate: number; buy_rate: number; fsc_sell: number; fsc_buy: number; rate_override: boolean }
	rows: LoadCharge[]
	pending: { count: number; sell: number; buy: number }
	uninvoiced: { sales: Uninvoiced; purchase: Uninvoiced }
	planned_now: boolean
	can_add: boolean
	can_approve: boolean
	invoice_submit: "Submit" | "Save as Draft"
}

export type ChargeCode = {
	name: string
	accessorial_name: string
	item: string | null
	charge_type: "Flat" | "Per Unit" | "Percent of Linehaul"
	unit: string | null
	quantity_from: "Entered" | "Hours at Stop" | null
	free_quantity: number
	default_amount: number
	default_carrier_amount: number
	billable_to: BillableTo
	needs_receipt: 0 | 1
	auto_approve_limit: number
	is_active: 0 | 1
	description: string | null
	modified: string
}

/** The Select options vecto.api.charge.search returns from the DocType. */
export type ChargeCodeOptions = { charge_type: string[]; quantity_from: string[]; billable_to: string[] }
export type ChargeCodes = { codes: ChargeCode[]; can_edit: boolean; options: ChargeCodeOptions }

/** Who a charge can bill: the DocType's options, without Both for Percent of Linehaul (it goes to one side). */
export function sideChoices(options: string[] | undefined, percent: boolean) {
	return (options ?? [])
		.filter((s) => !percent || s !== "Both")
		.map((s) => ({ label: __(s), value: s as BillableTo }))
}
export const onCustomer = (b: BillableTo | null | undefined) => b !== "Carrier"
export const onCarrier = (b: BillableTo | null | undefined) => b === "Carrier" || b === "Both"

export const APPROVAL_TONE: Record<Approval, Tone> = {
	Approved: "success",
	Pending: "warning",
	Rejected: "danger",
}

/** Why a pending charge waits, as board 219 and 222 word it. */
export function reasonLabel(reason: PendingReason | null | undefined, limit?: string): string {
	switch (reason) {
		case "receipt":
			return __("Needs a receipt")
		case "limit":
			return limit ? __("Over the {0} limit", [limit]) : __("Over the automatic limit")
		case "always":
			return __("Always needs approval")
		case "review":
			return __("Needs review")
		default:
			return ""
	}
}
export const REASON_TONE: Record<PendingReason, Tone> = {
	receipt: "info",
	limit: "warning",
	always: "neutral",
	review: "neutral",
}

/** "h" for hours, "day", "stop": the unit after a quantity (2.25 h, 1 day). Empty for a flat charge. */
export function unitLabel(unit: string | null | undefined, quantity = 1): string {
	if (!unit) return ""
	const u = unit.toLowerCase()
	if (u.startsWith("hour")) return "h"
	if (u.startsWith("day")) return quantity === 1 ? __("day") : __("days")
	if (u.startsWith("stop")) return quantity === 1 ? __("stop") : __("stops")
	return unit
}

/** "2.25 h", "1 day", "1": the quantity as the Qty × Rate column starts. */
export function quantityText(quantity: number, unit: string | null | undefined): string {
	const n = formatNumber(quantity, quantity % 1 ? 2 : 0)
	const u = unitLabel(unit, quantity)
	return u ? `${n} ${u}` : n
}

/** The two lines of the Qty × Rate column (board 219): the customer's, then the carrier's. */
export function rateLines(c: LoadCharge, currency: string | null): { first: string; second: string | null } {
	const qty = quantityText(c.quantity, c.unit)
	const money = (v: number) => formatAmount(v, currency)
	if (c.billable_to === "Carrier") return { first: `${qty} × ${money(c.carrier_rate)}`, second: null }
	return {
		first: `${qty} × ${money(c.rate)}`,
		second: c.billable_to === "Both" ? __("Carrier × {0}", [money(c.carrier_rate)]) : null,
	}
}

/** The Total column: the customer's amount and the carrier's below it, or one of them with its side. */
export function totalLines(c: LoadCharge, currency: string | null): { first: string; second: string } {
	const money = (v: number) => formatAmount(v, currency)
	if (c.billable_to === "Carrier") return { first: money(c.buy), second: __("Carrier") }
	if (c.billable_to === "Customer") return { first: money(c.sell), second: __("Customer") }
	return { first: money(c.sell), second: __("Carrier {0}", [money(c.buy)]) }
}

/** The approved totals strip (board 219): the load's totals, and the pending amounts apart. */
export function pendingText(p: LoadCharges["pending"], currency: string | null): string {
	return __("Sell {0} · Buy {1}", [formatAmount(p.sell, currency), formatAmount(p.buy, currency)])
}

/** A charge's amounts from its inputs, as the Add Charge dialog's Total line shows them. */
export function chargeTotals(
	quantity: number,
	rate: number,
	carrierRate: number,
	billableTo: BillableTo,
): { sell: number; buy: number } {
	const round = (v: number) => Math.round(v * 100) / 100
	return {
		sell: onCustomer(billableTo) ? round(quantity * rate) : 0,
		buy: onCarrier(billableTo) ? round(quantity * carrierRate) : 0,
	}
}

/** The code line under the Charge Code picker (board 220): how it counts, its defaults, receipt and limit. */
export function codeSummary(code: ChargeCode, currency: string | null): string {
	const money = (v: number) => formatAmount(v, currency)
	const parts: string[] = []
	if (code.charge_type === "Percent of Linehaul") {
		parts.push(__("{0}% of linehaul", [formatNumber(code.default_amount, 2)]))
	} else {
		const per = code.charge_type === "Per Unit" && code.unit ? __("per {0}", [code.unit.toLowerCase()]) : ""
		const counted =
			code.quantity_from === "Hours at Stop"
				? __("Per hour after {0}h free time at a stop", [formatNumber(code.free_quantity, 2)])
				: code.charge_type === "Per Unit"
					? __("Per {0}", [(code.unit || __("unit")).toLowerCase()])
					: __("Flat")
		parts.push(counted)
		const carrier = code.default_carrier_amount || code.default_amount
		parts.push(
			code.billable_to === "Customer"
				? __("default {0}", [money(code.default_amount)])
				: code.billable_to === "Carrier"
					? __("default carrier {0}", [money(carrier)])
					: [__("default {0}", [money(code.default_amount)]), __("carrier {0}", [money(carrier)])].join(
							" / ",
						) + (per ? ` ${per}` : ""),
		)
	}
	parts.push(code.needs_receipt ? __("needs a receipt") : __("no receipt needed"))
	parts.push(
		code.auto_approve_limit > 0
			? __("approved automatically up to {0}", [money(code.auto_approve_limit)])
			: __("always needs approval"),
	)
	return parts.join(" · ")
}

/** "Per Hour", "Per Day", "Flat", "10% of Linehaul": Charge Codes' Counted As column (board 226). */
export function countedAs(code: ChargeCode): string {
	if (code.charge_type === "Percent of Linehaul") return __("Percent of Linehaul")
	if (code.charge_type === "Per Unit") return __("Per {0}", [code.unit || __("Unit")])
	return __("Flat")
}

/** Hours and minutes, "4h 10m". */
export function hoursText(hours: number | null | undefined): string {
	if (hours === null || hours === undefined) return "—"
	const minutes = Math.round(hours * 60)
	const h = Math.floor(minutes / 60)
	const m = minutes % 60
	return m ? `${h}h ${m}m` : `${h}h`
}

// --- Charges to Approve (board 222) ----------------------------------------------------------------------------
export type PendingRow = {
	name: string // the charge's row id
	load: string
	load_number: string
	customer: string | null
	customer_title: string | null
	carrier: string | null
	carrier_title: string | null
	accessorial: string
	description: string | null
	quantity: number
	unit: string | null
	rate: number
	carrier_rate: number
	sell: number
	buy: number
	amount: number
	billable_to: BillableTo
	why_pending: PendingReason | null
	added_by: string | null
	added: string
	currency: string | null
}

export const PENDING_LIST_PAGE = "charges-to-approve"
const ID = "vecto.charge.pending."
export const PENDING_PINNED = [`${ID}load`]
export const PENDING_HIDDEN: string[] = [`${ID}description`]

/** "1 stop · $75.00 / carrier $50.00", "$50.00": Charges to Approve's Amount column. */
export function pendingAmount(r: PendingRow, currency: string | null): string {
	const money = (v: number) => formatAmount(v, currency)
	const qty = r.quantity !== 1 || r.unit ? `${quantityText(r.quantity, r.unit)} · ` : ""
	if (r.billable_to === "Carrier") return `${qty}${__("carrier {0}", [money(r.buy)])}`
	if (r.billable_to === "Customer") return `${qty}${money(r.sell)}`
	return `${qty}${money(r.sell)} / ${__("carrier {0}", [money(r.buy)])}`
}

/** "4d", "2h", "15m": how long a charge has waited. */
export function ageText(added: string, now: Date = new Date()): string {
	const then = parseServerTime(added) ?? new Date(NaN)
	const minutes = Math.max(0, Math.round((now.getTime() - then.getTime()) / 60000))
	if (minutes < 60) return __("{0}m", [minutes])
	if (minutes < 60 * 24) return __("{0}h", [Math.floor(minutes / 60)])
	return __("{0}d", [Math.floor(minutes / (60 * 24))])
}

export function pendingColumns(): Column<PendingRow>[] {
	return [
		{
			key: `${ID}load`,
			label: __("Load"),
			width: 110,
			kind: "mono",
			sortField: "load_number",
			value: (r) => r.load_number,
		},
		{ key: `${ID}customer`, label: __("Customer"), width: 150, kind: "text", value: (r) => r.customer_title },
		{ key: `${ID}carrier`, label: __("Carrier"), width: 160, kind: "text", value: (r) => r.carrier_title },
		{
			key: `${ID}charge`,
			label: __("Charge"),
			width: 150,
			kind: "text",
			sortField: "accessorial",
			value: (r) => r.accessorial,
		},
		{
			key: `${ID}description`,
			label: __("Description"),
			width: 200,
			kind: "muted",
			value: (r) => r.description,
		},
		{
			key: `${ID}amount`,
			label: __("Amount"),
			width: 230,
			kind: "text",
			sortField: "amount",
			value: (r) => pendingAmount(r, r.currency),
		},
		{
			key: `${ID}why`,
			label: __("Why Pending"),
			width: 170,
			kind: "badge",
			value: (r) => reasonLabel(r.why_pending),
			tone: (r) => (r.why_pending ? REASON_TONE[r.why_pending] : "neutral"),
		},
		{ key: `${ID}added_by`, label: __("Added By"), width: 110, kind: "text", value: (r) => r.added_by },
		{
			key: `${ID}age`,
			label: __("Age"),
			width: 64,
			align: "right",
			kind: "num",
			sortField: "added",
			value: (r) => ageText(r.added),
		},
	]
}

export const REASONS: PendingReason[] = ["receipt", "limit", "always", "review"]

export function pendingFilterFields(): FilterField[] {
	return [
		{
			key: "reason",
			label: __("Why Pending"),
			ops: ["Is"],
			input: {
				kind: "select",
				options: REASONS,
				labels: Object.fromEntries(REASONS.map((r) => [r, reasonLabel(r)])),
			},
		},
		{
			key: "carrier",
			label: __("Carrier"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Carrier", titleField: "carrier_name" },
		},
	]
}

/** Search arguments for `vecto.api.charge.pending`; incomplete conditions are ignored. */
export function pendingSearchArgs(conditions: Condition[]): Record<string, unknown> {
	const args: Record<string, unknown> = {}
	for (const c of conditions.filter(isComplete)) {
		if (c.field === "reason") args.reason = c.value
		else if (c.field === "carrier") args.carrier = c.value
	}
	return args
}

export const PENDING_SORTS: { field: string; label: string }[] = [
	{ field: "added", label: __("Age") },
	{ field: "amount", label: __("Amount") },
	{ field: "load_number", label: __("Load") },
	{ field: "accessorial", label: __("Charge") },
]

export type PendingGroup = { key: string; label: string; field: string; value: (r: PendingRow) => string }
export const PENDING_GROUPS: PendingGroup[] = []
