// Freight Bills (brief 0040 part 2b, boards 205–208b, 211–211c): carriers' invoices checked line by line against the
// load's agreed carrier side. Pure logic for the list, the bill page and their dialogs; the server decides every
// check, total and what the user may do (services/freight_bill.py).
import type { Column } from "@/list/columns"
import { formatAmount, formatDay, formatMoney } from "@/list/format"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import { statusTone, type Tone } from "@/list/tones"
import { __ } from "@/translate"

export type Audit =
	"Matches" | "Within Tolerance" | "Over Agreed" | "Under Agreed" | "Not Agreed" | "Missing From Bill"
export type BillCategory = "Received" | "Disputed" | "Approved" | "Posted" | "Cancelled"
// Outstanding and total in the invoice's own currency (services/freight_bill._payment).
export type Payment = {
	status: string | null
	submitted: boolean
	outstanding: number
	total: number
	currency?: string | null
}

export type BillRow = {
	name: string
	bill_number: string
	carrier: string
	carrier_title: string | null
	load: string
	load_number: string | null
	carrier_invoice: string
	bill_date: string | null
	due_date: string | null
	currency: string | null
	status: string
	status_category: BillCategory
	status_color: string | null
	audit: Audit | null
	billed: number
	agreed: number
	approved: number
	tax: number
	payable: number // approved plus tax: what the Purchase Invoice pays
	difference: number
	purchase_invoice: string | null
	payment: Payment | null
	url: string
}

export type BillLine = {
	name: string
	line_type: "Linehaul" | "Fuel Surcharge" | "Charge"
	accessorial: string | null
	charge: string
	description: string | null
	billed: number
	agreed: number | null
	approved: number
	check: Audit | null
	check_text: string
	decision: "Accepted" | "Cut" | null
	reason: string | null
	load_charge: string | null
}
export type BillCheck = { key: string; ok: boolean; label: string; text: string }

export type BillDetail = Omit<BillRow, "difference" | "url"> & {
	lane: string | null
	lines: BillLine[]
	checks: BillCheck[]
	dispute_reason: string | null
	pay_amount: number | null
	dispute_message: string | null
	purchase_invoice_url: string | null
	attachment: string | null
	entered_by: string | null
	entered_on: string | null // ISO with the system offset
	modified: string
	other_bills: string[] // bill numbers of this carrier's other bills for the load
	can_approve: boolean
	can_dispute: boolean
	can_resolve: boolean
	undecided: string[]
	url: string
}

export const BILL_LIST_PAGE = "freight-bills"
const ID = "vecto.billing.freight_bills."
export const BILL_PINNED = [`${ID}bill`]
export const BILL_HIDDEN: string[] = [`${ID}bill_date`, `${ID}payment`]

export const AUDITS: Audit[] = [
	"Not Agreed",
	"Over Agreed",
	"Under Agreed",
	"Missing From Bill",
	"Within Tolerance",
	"Matches",
]

export function auditLabel(audit: Audit | null | undefined): string {
	return audit ? __(audit) : "—"
}

// A line or a bill that needs a decision reads warning; one over agreed, danger; a match, success (boards 206–208a).
export const AUDIT_TONE: Record<Audit, Tone> = {
	Matches: "success",
	"Within Tolerance": "success",
	"Over Agreed": "danger",
	"Under Agreed": "warning",
	"Not Agreed": "warning",
	"Missing From Bill": "warning",
}
export function auditTone(audit: Audit | null | undefined): Tone {
	return audit ? AUDIT_TONE[audit] : "neutral"
}

/** "+$150.00", "-$3.00", "$0.00": billed less agreed, cents shown (board 208a). */
export function signedAmount(value: number | null | undefined, currency: string | null): string {
	if (value === null || value === undefined) return "—"
	const amount = formatAmount(Math.abs(value), currency)
	if (Math.abs(value) < 0.005) return amount
	return `${value > 0 ? "+" : "-"}${amount}`
}

/** Carrier Pay's payment cell: no invoice yet, a draft, payment details hidden by Purchase Invoice access, or paid. */
export function carrierPayText(bill: Pick<BillRow, "purchase_invoice" | "payment" | "currency">): string {
	if (!bill.purchase_invoice) return __("Not approved yet")
	if (!bill.payment) return __("Payment details follow Purchase Invoice access; ask Finance.")
	return paymentText(bill.payment, bill.currency) ?? __("Draft: submitted in ERPNext")
}

/** "Part Paid · $900.00 of $1,850.00 paid" (board 208b); null without a submitted invoice. */
export function paymentText(payment: Payment | null | undefined, currency: string | null): string | null {
	if (!payment?.submitted) return null
	currency = payment.currency ?? currency
	const paid = Math.max(payment.total - payment.outstanding, 0)
	if (payment.outstanding <= 0.005) return __("Paid · {0}", [formatAmount(payment.total, currency)])
	if (paid > 0.005)
		return __("Part Paid · {0} of {1} paid", [
			formatAmount(paid, currency),
			formatAmount(payment.total, currency),
		])
	return __("Unpaid · {0} due", [formatAmount(payment.outstanding, currency)])
}

export function billColumns(): Column<BillRow>[] {
	const money = (v: number, r: BillRow) => formatMoney(v, r.currency)
	return [
		{
			key: `${ID}bill`,
			label: __("Freight Bill"),
			width: 112,
			kind: "id",
			sortField: "bill_number",
			value: (r) => r.bill_number,
		},
		{
			key: `${ID}audit`,
			label: __("Audit"),
			width: 124,
			kind: "badge",
			sortField: "audit",
			value: (r) => auditLabel(r.audit),
			tone: (r) => auditTone(r.audit),
		},
		{
			key: `${ID}status`,
			label: __("Status"),
			width: 100,
			kind: "badge",
			sortField: "status",
			value: (r) => r.status,
			// The status's own colour, from Freight Bill Status (configurable, ADR-0006).
			tone: (r) => statusTone(r.status_color),
		},
		{
			key: `${ID}carrier`,
			label: __("Carrier"),
			width: 170,
			kind: "text",
			sortField: "carrier",
			value: (r) => r.carrier_title,
		},
		{
			key: `${ID}load`,
			label: __("Load"),
			width: 90,
			kind: "mono",
			sortField: "load",
			value: (r) => r.load_number,
		},
		{
			key: `${ID}carrier_invoice`,
			label: __("Carrier Invoice"),
			width: 118,
			kind: "mono",
			value: (r) => r.carrier_invoice,
		},
		{
			key: `${ID}billed`,
			label: __("Billed"),
			width: 100,
			align: "right",
			kind: "money",
			sortField: "billed",
			value: (r) => money(r.billed, r),
		},
		{
			key: `${ID}agreed`,
			label: __("Agreed"),
			width: 100,
			align: "right",
			kind: "money",
			sortField: "agreed",
			value: (r) => money(r.agreed, r),
		},
		{
			key: `${ID}difference`,
			label: __("Difference"),
			width: 96,
			align: "right",
			kind: "money",
			sortField: "difference",
			value: (r) => signedAmount(r.difference, r.currency),
		},
		{
			key: `${ID}due`,
			label: __("Due"),
			width: 80,
			kind: "text",
			sortField: "due_date",
			value: (r) => (r.due_date ? formatDay(r.due_date) : "—"),
		},
		{
			key: `${ID}bill_date`,
			label: __("Bill Date"),
			width: 90,
			kind: "text",
			sortField: "bill_date",
			value: (r) => (r.bill_date ? formatDay(r.bill_date) : "—"),
		},
		{
			key: `${ID}purchase_invoice`,
			label: __("Purchase Invoice"),
			width: 140,
			kind: "mono",
			value: (r) => r.purchase_invoice || "—",
		},
		{
			key: `${ID}payment`,
			label: __("Payment"),
			width: 190,
			kind: "text",
			value: (r) => paymentText(r.payment, r.currency) ?? "—",
		},
	]
}

export type BillView = "to_review" | "all"
export function viewLabel(view: BillView): string {
	return view === "all" ? __("All Bills") : __("To Review")
}

export function billFilterFields(): FilterField[] {
	return [
		{
			key: "status",
			label: __("Status"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Freight Bill Status", titleField: "status_name" },
		},
		{
			key: "carrier",
			label: __("Carrier"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Carrier", titleField: "carrier_name" },
		},
	]
}

/** Search arguments for `vecto.api.freight_bill.search`; incomplete conditions are ignored. A status filter looks at
 * every bill, so a Posted one is found from To Review too. */
export function billSearchArgs(view: BillView, conditions: Condition[]): Record<string, unknown> {
	const args: Record<string, unknown> = { view }
	for (const c of conditions.filter(isComplete)) {
		if (c.field === "status" || c.field === "carrier") args[c.field] = c.value
	}
	if (args.status) args.view = "all"
	return args
}

export const BILL_SORTS: { field: string; label: string }[] = [
	{ field: "bill_number", label: __("Freight Bill") },
	{ field: "audit", label: __("Audit") },
	{ field: "status", label: __("Status") },
	{ field: "carrier", label: __("Carrier") },
	{ field: "difference", label: __("Difference") },
	{ field: "due_date", label: __("Due") },
]
// With no sort chosen, the server lists the newest bills first (board 208a).

export type BillGroup = { key: string; label: string; field: string; value: (r: BillRow) => string }
export const BILL_GROUPS: BillGroup[] = [
	{ key: "carrier", label: __("Carrier"), field: "carrier", value: (r) => r.carrier_title || "—" },
	{ key: "status", label: __("Status"), field: "status", value: (r) => r.status },
	{ key: "audit", label: __("Audit"), field: "audit", value: (r) => auditLabel(r.audit) },
]

// --- New Freight Bill (boards 205–205c) ---------------------------------------------------------------------------
export type DraftLine = { charge: string; billed: string }
export const LINEHAUL = "Linehaul"
export const FUEL = "Fuel Surcharge"

/** The lines to send: a charge and a number each; a line with neither is dropped, one with only one is kept so the
 * server names what's missing. */
export function linesToSend(lines: DraftLine[]): { charge: string; billed: number | null }[] {
	return lines
		.filter((l) => l.charge || l.billed.trim())
		.map((l) => ({ charge: l.charge, billed: parseAmount(l.billed) }))
}

// 1700, 1700.50, 1,700 or 1,700.50, with an optional leading $: commas only between groups of three, so "12,50" or
// "1 2" is refused rather than read as another amount.
const AMOUNT = /^\$?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$/

/** "1,700" or "1700.50" → 1700.5; anything else is null (Approve, Preview and Save wait for a real amount). */
export function parseAmount(text: string): number | null {
	const clean = text.trim()
	if (!AMOUNT.test(clean)) return null
	const value = Number(clean.replace(/[$,]/g, ""))
	return Number.isFinite(value) ? value : null
}

export function linesTotal(lines: DraftLine[]): number {
	return lines.reduce((sum, l) => sum + (parseAmount(l.billed) ?? 0), 0)
}

// --- Approve Matched (boards 211a, 211c) --------------------------------------------------------------------------
export type MatchedApprove = {
	bill: string
	bill_number: string
	carrier_title: string | null
	amount: number
	currency: string | null
	modified: string // the bill as previewed: Confirm approves it only if it hasn't changed since
}
export type MatchedSkip = { bill: string; bill_number: string; code: string; reason: string }
export type MatchedResult = {
	bill: string
	bill_number: string
	ok: boolean
	purchase_invoice: string | null
	errors: { code: string; message: string }[]
}
export type MatchedRun = {
	ok: boolean
	dry_run: boolean
	replayed: boolean
	preview: { approve: MatchedApprove[]; skip: MatchedSkip[] } | null
	results: MatchedResult[]
	errors: { code: string; message: string; hint?: string | null }[]
}

/** "Ridgeline Freight · $1,850.00" (board 211c): the exact amount the Purchase Invoice gets. */
export function approveLine(r: MatchedApprove): string {
	return [r.carrier_title, formatAmount(r.amount, r.currency)].filter(Boolean).join(" · ")
}

/** "Over Agreed: check it on the bill", "Already approved" (board 211c). */
export function skipText(r: MatchedSkip): string {
	const short: Record<string, string> = {
		NOT_MATCHED: __("Needs review on the bill"),
		NOT_OPEN: __("Already approved or posted"),
		NOT_FOUND: __("Not found"),
	}
	return short[r.code] ?? r.reason
}

// --- The bill page's edits (boards 206–206c) ----------------------------------------------------------------------
export type LineEdit = { approved?: string; reason?: string; decision?: "Accepted" | "Cut" | null }

/** What a line pays with its edits: a cut line nothing, an accepted one what was billed, else the typed amount. */
export function approvedOf(line: BillLine, edit: LineEdit | undefined): number {
	const decision = edit?.decision !== undefined ? edit.decision : line.decision
	if (decision === "Cut") return 0
	if (decision === "Accepted" && edit?.approved === undefined) return line.billed
	if (edit?.approved !== undefined) return parseAmount(edit.approved) ?? 0
	return line.approved
}

export function toApprove(lines: BillLine[], edits: Record<string, LineEdit>): number {
	return lines.reduce((sum, l) => sum + approvedOf(l, edits[l.name]), 0)
}

/** Not Agreed lines still without Accept or Cut, after this page's edits. */
export function stillUndecided(lines: BillLine[], edits: Record<string, LineEdit>): BillLine[] {
	return lines.filter((l) => {
		if (l.check !== "Not Agreed") return false
		const decision = edits[l.name]?.decision !== undefined ? edits[l.name].decision : l.decision
		return !decision
	})
}

/** A line pays more than agreed: approving it needs a reason (the server's REASON_REQUIRED). */
export function needsReason(line: BillLine, edit: LineEdit | undefined): boolean {
	return line.agreed !== null && approvedOf(line, edit) > line.agreed + 0.005
}

/** The edits for `vecto.api.freight_bill.approve`: only lines this page changed, with their amount as a number. */
export function editsToSend(
	lines: BillLine[],
	edits: Record<string, LineEdit>,
): { line: string; approved?: number; reason?: string; decision?: "Accepted" | "Cut" | null }[] {
	const out = []
	for (const l of lines) {
		const e = edits[l.name]
		if (!e) continue
		const row: { line: string; approved?: number; reason?: string; decision?: "Accepted" | "Cut" | null } = {
			line: l.name,
		}
		if (e.decision !== undefined) row.decision = e.decision
		if (e.approved !== undefined) row.approved = parseAmount(e.approved) ?? 0
		if (e.reason !== undefined) row.reason = e.reason
		out.push(row)
	}
	return out
}

/** How far a line may be from its agreed amount and still match: the larger of the amount and the percent (brief 0040
 * decision 3, board 212). */
export function toleranceAllowance(agreed: number, amount: number, percent: number): number {
	return Math.max(amount || 0, ((percent || 0) * Math.abs(agreed)) / 100)
}

/** Lines whose typed amount to approve isn't a number (blank or malformed): Approve waits for them, never pays 0. */
export function invalidAmounts(lines: BillLine[], edits: Record<string, LineEdit>): BillLine[] {
	return lines.filter((l) => {
		const e = edits[l.name]
		const decision = e?.decision !== undefined ? e.decision : l.decision
		return !decision && e?.approved !== undefined && parseAmount(e.approved) === null
	})
}

/** A live read of the open bill: applied, unless this page holds decisions and the bill changed since they were made
 * (a correction replaces its lines). Then it waits for Load Latest, so the decisions keep the bill and `modified` they
 * were made on, and a save refuses what changed instead of applying them to other lines. */
export function liveBill(
	current: { modified: string } | null,
	got: { modified: string },
	edited: boolean,
): "apply" | "hold" {
	return edited && current && got.modified !== current.modified ? "hold" : "apply"
}
