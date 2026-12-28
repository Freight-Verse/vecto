// Quotes (brief 0041 part 3a, boards 62–64, 111): the list and the quote page. Pure logic for the list, the pricing
// panel and the price sources; the server works out every price, total, margin band and what the user may do
// (services/quote.py).
import type { Column } from "@/list/columns"
import { formatAmount, formatDay, formatMoney } from "@/list/format"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import { statusTone, type Tone } from "@/list/tones"
import { __ } from "@/translate"

// The fixed meaning of a configurable Quote Status (ADR-0006).
export type QuoteCategory = "Draft" | "Sent" | "Won" | "Lost" | "Expired"
export type Band = "low" | "fair" | "good" | null

export type QuoteRow = {
	name: string
	quote_number: string
	status: string
	status_category: QuoteCategory
	status_color: string | null
	shipper: string | null
	shipper_title: string | null
	origin: string | null
	destination: string | null
	lane: string | null
	equipment_type: string | null
	equipment_title: string | null
	load_type: string | null
	pickup_date: string | null
	valid_until: string | null
	currency: string | null
	total_sell: number
	total_buy: number
	margin: number
	margin_pct: number
	band: Band
	load_order: string | null
	url: string
}

export type QuoteCharge = {
	name?: string
	idx?: number
	accessorial: string
	accessorial_title?: string | null
	description: string | null
	quantity: number | null
	rate: number | null
	carrier_rate: number | null
	billable_to: "Customer" | "Carrier" | "Both"
	total?: number
	carrier_total?: number
}

export type LaneHistory = {
	days: number
	quotes: number
	won: number
	won_pct: number | null
	currency: string | null
	avg_sell: number | null
	avg_buy: number | null
	avg_margin_pct: number | null
}

export type QuoteDetail = {
	name: string
	quote_number: string
	status: string
	status_category: QuoteCategory
	status_color: string | null
	shipper: string | null
	shipper_title: string | null
	contact: string | null
	carrier: string | null
	carrier_title: string | null
	contact_title?: string | null
	origin: string | null
	origin_title: string | null
	destination: string | null
	destination_title: string | null
	equipment_type: string | null
	equipment_title: string | null
	load_type: string | null
	pickup_date: string | null
	weight: number | null
	weight_uom: string | null
	pieces: number | null
	miles: number | null
	commodity: string | null
	currency: string | null
	price_source: "Contract" | "Recent Loads" | "Entered" | null
	rate_sheet_sell: string | null
	rate_sheet_buy: string | null
	quoted_sell_rate: number | null
	quoted_buy_rate: number | null
	fuel_percent: number | null
	fsc_sell: number
	fsc_buy: number
	accessorials: QuoteCharge[]
	total_sell: number
	total_buy: number
	margin: number
	margin_pct: number
	band: Band
	minimum_pct: number
	target_pct: number
	below_minimum: boolean
	valid_until: string | null
	approval: "Pending" | "Approved" | "Rejected" | null
	approved_by: string | null
	approval_note: string | null
	sent_on: string | null
	won_on: string | null
	lost_reason: string | null
	load_order: string | null
	load_number: string | null
	notes: string | null
	modified: string
	can_edit: boolean
	actions?: ServerAction[] // what this user can start now (quote.actions); each checks again when it runs
	url: string
	lane_history: LaneHistory
}

export type SourceName = "Contract" | "Recent Loads" | "Carrier Quote" | "Market Rate"
export type PriceSource = {
	source: SourceName
	available: boolean
	title: string | null
	sell: number | null
	buy: number | null
	detail: string | null
	reason: string | null
	needs?: string | null
	loads?: number | null
	buy_reason?: string | null
	sheet?: SheetRef | null // Contract: the customer's sheet that priced the sell
	buy_sheet?: SheetRef | null // Contract: the carrier's sheet that priced the buy
}
export type SheetRef = { name: string; rate_sheet_number: string; rate_sheet_name: string }
export type PriceSources = {
	fuel: {
		percent: number | null
		table_name: string | null
		price: number | null
		price_date: string | null
		reason: string | null
	}
	sources: PriceSource[]
}

// --- list (board 62) ----------------------------------------------------------------------------------------------
export const QUOTE_LIST_PAGE = "quotes"
const ID = "vecto.rating.quotes."
export const QUOTE_PINNED = [`${ID}quote`]
export const QUOTE_HIDDEN = [`${ID}valid_until`, `${ID}mode`]

/** The status's own colour, from Quote Status (configurable, ADR-0006). */
export function quoteTone(row: Pick<QuoteRow, "status_color">): Tone {
	return statusTone(row.status_color)
}

const money = (value: number | null | undefined, r: { currency: string | null; total_sell: number }) =>
	r.total_sell || value ? formatMoney(value, r.currency) : "—"

export function quoteColumns(): Column<QuoteRow>[] {
	return [
		{
			key: `${ID}quote`,
			label: __("Quote Number"),
			width: 110,
			kind: "id",
			sortField: "quote_number",
			value: (r) => r.quote_number,
		},
		{
			key: `${ID}status`,
			label: __("Status"),
			width: 96,
			kind: "badge",
			sortField: "status",
			value: (r) => r.status,
			tone: quoteTone,
		},
		{ key: `${ID}customer`, label: __("Customer"), width: 170, kind: "text", value: (r) => r.shipper_title },
		{ key: `${ID}lane`, label: __("Lane"), width: 200, kind: "text", value: (r) => r.lane },
		{
			key: `${ID}equipment`,
			label: __("Equipment"),
			width: 96,
			kind: "text",
			value: (r) => r.equipment_title || r.equipment_type,
		},
		{ key: `${ID}mode`, label: __("Mode"), width: 70, kind: "text", value: (r) => r.load_type },
		{
			key: `${ID}pickup`,
			label: __("Pickup"),
			width: 100,
			kind: "text",
			sortField: "pickup_date",
			value: (r) => formatDay(r.pickup_date),
		},
		{
			key: `${ID}total_sell`,
			label: __("Total Sell"),
			width: 104,
			align: "right",
			kind: "money",
			sortField: "total_sell",
			value: (r) => money(r.total_sell, r),
		},
		{
			key: `${ID}total_buy`,
			label: __("Total Buy"),
			width: 104,
			align: "right",
			kind: "money",
			sortField: "total_buy",
			value: (r) => money(r.total_buy, r),
		},
		{
			key: `${ID}margin`,
			label: __("Margin"),
			width: 96,
			align: "right",
			kind: "money",
			sortField: "margin",
			value: (r) => money(r.margin, r),
		},
		{
			key: `${ID}margin_pct`,
			label: __("Margin %"),
			width: 80,
			align: "right",
			kind: "percent",
			sortField: "margin_pct",
			value: (r) => (r.total_sell ? `${r.margin_pct.toFixed(1)}%` : "—"),
		},
		{
			key: `${ID}valid_until`,
			label: __("Valid Until"),
			width: 100,
			kind: "text",
			sortField: "valid_until",
			value: (r) => formatDay(r.valid_until),
		},
	]
}

export type QuoteView = "open" | "all"
export function viewLabel(view: QuoteView): string {
	return view === "all" ? __("All Quotes") : __("Open Quotes")
}

export function quoteFilterFields(): FilterField[] {
	return [
		{
			key: "status",
			label: __("Status"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Quote Status", titleField: "status_name" },
		},
		{
			key: "shipper",
			label: __("Customer"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Shipper", titleField: "shipper_name" },
		},
	]
}

/** Search arguments for `vecto.api.quote.search`; incomplete conditions are ignored. A status filter looks at every
 * quote, so a Won one is found from Open Quotes too. */
export function quoteSearchArgs(view: QuoteView, conditions: Condition[]): Record<string, unknown> {
	const args: Record<string, unknown> = { view }
	for (const c of conditions.filter(isComplete)) {
		if (c.field === "status" || c.field === "shipper") args[c.field] = c.value
	}
	if (args.status) args.view = "all"
	return args
}

export const QUOTE_SORTS: { field: string; label: string }[] = [
	{ field: "quote_number", label: __("Quote Number") },
	{ field: "status", label: __("Status") },
	{ field: "pickup_date", label: __("Pickup") },
	{ field: "total_sell", label: __("Total Sell") },
	{ field: "margin", label: __("Margin") },
	{ field: "margin_pct", label: __("Margin %") },
	{ field: "valid_until", label: __("Valid Until") },
]
// With no sort chosen, the server lists the newest quotes first (board 62).

export type QuoteGroup = { key: string; label: string; field: string; value: (r: QuoteRow) => string }
export const QUOTE_GROUPS: QuoteGroup[] = [
	{ key: "status", label: __("Status"), field: "status", value: (r) => r.status },
	{ key: "customer", label: __("Customer"), field: "shipper", value: (r) => r.shipper_title || "—" },
	{
		key: "equipment",
		label: __("Equipment"),
		field: "equipment_type",
		value: (r) => r.equipment_title || r.equipment_type || "—",
	},
]

// --- the quote page (boards 63, 64, 111) --------------------------------------------------------------------------
/** The header line under the breadcrumb: where the quote is, in words (board 63: "Draft · not sent · expires …"). */
export function stateLine(q: QuoteDetail): string {
	const parts: string[] = [q.status]
	if (q.status_category === "Draft") {
		parts.push(__("not sent"))
		if (q.valid_until) parts.push(__("expires {0} if not sent", [formatDay(q.valid_until)]))
	} else if (q.status_category === "Sent" && q.sent_on) {
		parts.push(__("sent {0}", [formatDay(q.sent_on)]))
		if (q.valid_until) parts.push(__("valid until {0}", [formatDay(q.valid_until)]))
	} else if (q.status_category === "Won") {
		if (q.won_on) parts.push(__("won {0}", [formatDay(q.won_on)]))
		parts.push(q.load_number ? __("load {0}", [q.load_number]) : __("no load order yet"))
	} else if (q.status_category === "Lost" && q.lost_reason) {
		parts.push(q.lost_reason)
	}
	if (q.approval === "Pending") parts.push(__("waiting for approval"))
	else if (q.approval === "Approved") parts.push(__("approved below the minimum"))
	else if (q.approval === "Rejected") parts.push(__("approval rejected"))
	return parts.join(" · ")
}

/** "$2,000.00 / $1,600.00" for a source's sell and buy; "Buy $1,600.00" when it has only a buy. */
export function sourceAmounts(s: PriceSource, currency: string | null): string {
	if (!s.available) return "—"
	const sell = s.sell === null || s.sell === undefined ? null : formatAmount(s.sell, currency)
	const buy = s.buy === null || s.buy === undefined ? null : formatAmount(s.buy, currency)
	if (sell && buy) return `${sell} / ${buy}`
	if (sell) return __("Sell {0}", [sell])
	if (buy) return __("Buy {0}", [buy])
	return "—"
}

/** The rates and price source a picked source puts on the draft. A source without a buy (a Contract with no carrier
 * sheet) keeps the buy already there. Carrier Quote and Market Rate set nothing yet. */
export function sourceRates(
	s: PriceSource,
	current: { sell: number | null; buy: number | null },
): { quoted_sell_rate: number | null; quoted_buy_rate: number | null; price_source: string } | null {
	if (!s.available || (s.source !== "Contract" && s.source !== "Recent Loads")) return null
	return {
		quoted_sell_rate: s.sell ?? current.sell,
		quoted_buy_rate: s.buy ?? current.buy,
		price_source: s.source,
	}
}

/** The source the draft's rates come from: the one picked, while its rates are still what the draft has. A rate
 * typed by hand makes the quote Entered (board 64's "linehaul set by hand"). */
export function pickedSource(sources: PriceSource[], draft: Record<string, unknown>): SourceName | null {
	const picked = sources.find((s) => s.source === draft.price_source)
	if (!picked?.available) return null
	const sameSell = picked.sell === null || sameMoney(picked.sell, draft.quoted_sell_rate)
	const sameBuy = picked.buy === null || sameMoney(picked.buy, draft.quoted_buy_rate)
	return sameSell && sameBuy ? picked.source : null
}

export function sameMoney(a: unknown, b: unknown): boolean {
	if (a === null || a === undefined || a === "" || b === null || b === undefined || b === "") return a === b
	return Math.round(Number(a) * 100) === Math.round(Number(b) * 100)
}

/** The linehaul sell that brings the margin to `pct` percent, from the server's latest totals: sell total =
 * buy total ÷ (1 − pct), and fuel adds its percent to the linehaul. Rounded to cents; the server prices it again. */
export function sellForMargin(
	pct: number,
	q: Pick<QuoteDetail, "total_buy" | "total_sell" | "fsc_sell" | "quoted_sell_rate" | "fuel_percent">,
): number | null {
	if (pct >= 100 || !q.total_buy) return null
	const linehaul = Number(q.quoted_sell_rate) || 0
	const charges = q.total_sell - linehaul - q.fsc_sell // the customer charges, outside the linehaul and its fuel
	const fuel = (Number(q.fuel_percent) || 0) / 100
	const target = q.total_buy / (1 - pct / 100)
	const sell = (target - charges) / (1 + fuel)
	return sell > 0 ? Math.round(sell * 100) / 100 : null
}

/** Where on the 0–30% bar (board 63) a margin percent sits, as a fraction of the bar. */
export const BAR_TOP = 30
export function barPosition(pct: number | null | undefined): number {
	if (pct === null || pct === undefined || !Number.isFinite(pct)) return 0
	return Math.min(Math.max(pct / BAR_TOP, 0), 1)
}

export const BAND_TONE: Record<Exclude<Band, null>, Tone> = {
	low: "danger",
	fair: "warning",
	good: "success",
}

/** The three "Set sell to margin" choices (board 63's 12, 15, 18 with a 10% minimum and 15% target): the target and
 * three points either side, never below the minimum. */
export function marginChoices(minimum: number, target: number): number[] {
	return [...new Set([Math.max(target - 3, minimum), target, target + 3])].filter((p) => p > 0 && p < 100)
}

export function fuelText(fuel: PriceSources["fuel"] | null, currency: string | null): string | null {
	if (!fuel) return null
	if (fuel.percent === null || fuel.percent === undefined) return fuel.reason
	const price = fuel.price === null ? null : formatAmount(fuel.price, currency)
	if (fuel.table_name && price)
		return __("Fuel: FSC Table “{0}”, diesel {1} ({2}) → {3}% of linehaul.", [
			fuel.table_name,
			price,
			formatDay(fuel.price_date),
			String(fuel.percent),
		])
	return __("Fuel: {0}% of linehaul.", [String(fuel.percent)])
}

export const BILLABLE_TO = ["Customer", "Carrier", "Both"] as const

// --- actions (brief 0041 part 3b) ---------------------------------------------------------------------------------
/** What the server says this user can start on the quote now (`quote.actions`). */
export type ServerAction =
	"send" | "request_approval" | "decide_approval" | "mark_won" | "mark_lost" | "create_load"
/** The page's actions: decide_approval is two, Approve and Reject. */
export type QuoteAction = Exclude<ServerAction, "decide_approval"> | "approve" | "reject"

export type ActionSpec = {
	method: string
	title: string
	subtitle?: string
	confirm: string
	needs?: "optional" | "required" // a note or reason
	noteArg?: string // the tool's argument for it: `note`, or `reason` for Mark Lost
	noteLabel?: string
	placeholder?: string
}

export const QUOTE_ACTIONS: Record<QuoteAction, (q: QuoteDetail) => ActionSpec> = {
	send: (q) => ({
		method: "vecto.api.quote.send",
		title: __("Send {0}", [q.quote_number]),
		subtitle: __(
			"After sending, the quote is marked as sent; the preview shows its new status. The PDF is saved to the quote.",
		),
		confirm: __("Confirm and Send"),
	}),
	request_approval: (q) => ({
		method: "vecto.api.quote.request_approval",
		title: __("Request Approval for {0}", [q.quote_number]),
		subtitle: __("The margin is below the minimum. TMS Admins are asked to approve these exact totals."),
		confirm: __("Request Approval"),
		needs: "optional",
		noteLabel: __("Why This Price"),
		placeholder: __("For the approver, for example a new customer's first load"),
	}),
	approve: (q) => ({
		method: "vecto.api.quote.decide_approval",
		title: __("Approve {0}", [q.quote_number]),
		subtitle: __("It can then be sent at these exact totals."),
		confirm: __("Approve"),
		needs: "optional",
		noteLabel: __("Note"),
	}),
	reject: (q) => ({
		method: "vecto.api.quote.decide_approval",
		title: __("Reject {0}", [q.quote_number]),
		subtitle: __("It can't be sent at this price."),
		confirm: __("Reject"),
		needs: "required",
		noteLabel: __("Reason"),
	}),
	mark_won: (q) => ({
		method: "vecto.api.quote.mark_won",
		title: __("Mark {0} Won", [q.quote_number]),
		subtitle: __("The customer accepted. You can then create the load order."),
		confirm: __("Mark Won"),
	}),
	mark_lost: (q) => ({
		method: "vecto.api.quote.mark_lost",
		title: __("Mark {0} Lost", [q.quote_number]),
		confirm: __("Mark Lost"),
		needs: "required",
		noteArg: "reason",
		noteLabel: __("Why It Was Lost"),
		placeholder: __("Price, service, no load…"),
	}),
	create_load: (q) => ({
		method: "vecto.api.quote.create_load",
		title: __("Create Load Order from {0}", [q.quote_number]),
		subtitle: __(
			"The quote keeps a link to the new load. Rates stay editable on the load until it reaches Billing.",
		),
		confirm: __("Confirm and Create"),
	}),
}

/** The buttons for the server's actions, in the order the page shows them (the primary one last, at the right). */
export function actionButtons(actions: ServerAction[] = []): QuoteAction[] {
	const has = new Set(actions)
	const out: QuoteAction[] = []
	if (has.has("mark_lost")) out.push("mark_lost")
	if (has.has("decide_approval")) out.push("reject", "approve")
	if (has.has("request_approval")) out.push("request_approval")
	if (has.has("mark_won")) out.push("mark_won")
	if (has.has("send")) out.push("send")
	if (has.has("create_load")) out.push("create_load")
	return out
}

export const ACTION_LABELS: Record<QuoteAction, string> = {
	send: __("Send Quote"),
	request_approval: __("Request Approval"),
	approve: __("Approve"),
	reject: __("Reject"),
	mark_won: __("Mark Won"),
	mark_lost: __("Mark Lost"),
	create_load: __("Create Load Order"),
}
