// The Billing Queue (brief 0040 part 1, boards 28, 210–210b): delivered loads to invoice. Pure logic for the list
// and the Create Invoices dialog; the server decides each load's invoice state and what can be invoiced.
import type { Column } from "@/list/columns"
import { formatAmount, formatDay, formatMoney, formatPercent, pageTotalsByCurrency } from "@/list/format"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import type { Tone } from "@/list/tones"
import { __ } from "@/translate"

export type InvoiceState = "waiting_for_pod" | "no_customer_rate" | "ready" | "draft" | "submitted"
export type CarrierBill = "waiting" | "draft" | "submitted"

export type QueueRow = {
	name: string
	load_number: string
	customer: string | null
	customer_title: string | null
	carrier: string | null
	carrier_title: string | null
	delivered: string | null // ISO with the facility's offset
	pod_received: boolean
	customer_rate: number
	carrier_cost: number
	margin: number
	margin_percent: number | null
	currency: string | null
	invoice_status: InvoiceState
	invoice: string | null
	/** Still in Billing with no open customer invoice: its invoice was cancelled, to invoice again. */
	invoice_cancelled?: boolean
	carrier_bill: CarrierBill
	purchase_invoice: string | null
}

export const QUEUE_LIST_PAGE = "billing-queue"
const ID = "vecto.billing.queue."
export const QUEUE_PINNED = [`${ID}load`]
export const QUEUE_HIDDEN: string[] = [`${ID}carrier`]

export const INVOICE_STATES: InvoiceState[] = [
	"waiting_for_pod",
	"no_customer_rate",
	"ready",
	"draft",
	"submitted",
]

export function invoiceLabel(state: InvoiceState): string {
	return {
		waiting_for_pod: __("Waiting for POD"),
		no_customer_rate: __("No Customer Rate"),
		ready: __("Ready to Invoice"),
		draft: __("Draft"),
		// Vecto doesn't send it: the customer invoice is submitted in ERPNext (brief 0040, decision 5).
		submitted: __("Submitted"),
	}[state]
}

/** The Invoice Status cell: a cancelled invoice says so, whatever the load needs next. */
export function rowInvoiceLabel(r: Pick<QueueRow, "invoice_status" | "invoice_cancelled">): string {
	return r.invoice_cancelled ? __("Invoice Cancelled") : invoiceLabel(r.invoice_status)
}

export const INVOICE_TONE: Record<InvoiceState, Tone> = {
	waiting_for_pod: "warning",
	no_customer_rate: "danger",
	ready: "neutral",
	draft: "info",
	submitted: "success",
}

export function carrierBillLabel(state: CarrierBill): string {
	return { waiting: __("Waiting"), draft: __("Draft"), submitted: __("Submitted") }[state]
}
const CARRIER_TONE: Record<CarrierBill, Tone> = { waiting: "warning", draft: "info", submitted: "success" }

export function queueColumns(): Column<QueueRow>[] {
	const money = (v: number, r: QueueRow) => formatMoney(v, r.currency)
	return [
		{
			key: `${ID}load`,
			label: __("Load Number"),
			width: 112,
			kind: "id",
			sortField: "load_number",
			value: (r) => r.load_number,
		},
		{
			key: `${ID}customer`,
			label: __("Customer"),
			width: 170,
			kind: "text",
			sortField: "customer",
			value: (r) => r.customer_title,
		},
		{ key: `${ID}carrier`, label: __("Carrier"), width: 160, kind: "text", value: (r) => r.carrier_title },
		{
			key: `${ID}delivered`,
			label: __("Delivered"),
			width: 104,
			kind: "text",
			sortField: "delivered",
			// The facility's own date: the server sends its local time with the offset.
			value: (r) => formatDay(r.delivered),
		},
		{
			key: `${ID}documents`,
			label: __("Documents"),
			width: 124,
			kind: "badge",
			value: (r) => (r.pod_received ? __("POD Received") : __("POD Missing")),
			tone: (r) => (r.pod_received ? "success" : "warning"),
		},
		{
			key: `${ID}customer_rate`,
			label: __("Customer Rate"),
			width: 112,
			align: "right",
			kind: "money",
			sortField: "customer_rate",
			value: (r) => money(r.customer_rate, r),
		},
		{
			key: `${ID}carrier_cost`,
			label: __("Carrier Cost"),
			width: 104,
			align: "right",
			kind: "money",
			sortField: "carrier_cost",
			value: (r) => money(r.carrier_cost, r),
		},
		{
			key: `${ID}margin`,
			label: __("Margin"),
			width: 90,
			align: "right",
			kind: "money",
			sortField: "margin",
			value: (r) => money(r.margin, r),
		},
		{
			key: `${ID}margin_percent`,
			label: __("Margin %"),
			width: 84,
			align: "right",
			kind: "percent",
			sortField: "margin_percent",
			value: (r) => formatPercent(r.margin_percent),
		},
		{
			key: `${ID}invoice_status`,
			label: __("Invoice Status"),
			width: 136,
			kind: "badge",
			sortField: "invoice_status",
			value: (r) => rowInvoiceLabel(r),
			title: (r) =>
				r.invoice
					? `${invoiceLabel(r.invoice_status)} · ${r.invoice}`
					: r.invoice_cancelled
						? r.invoice_status === "ready"
							? __("Its customer invoice was cancelled. Invoice it again.")
							: __("Its customer invoice was cancelled. {0} before invoicing it again.", [
									invoiceLabel(r.invoice_status),
								])
						: invoiceLabel(r.invoice_status),
			tone: (r) => (r.invoice_cancelled ? "warning" : INVOICE_TONE[r.invoice_status]),
		},
		{
			key: `${ID}carrier_bill`,
			label: __("Carrier Bill"),
			width: 110,
			kind: "badge",
			value: (r) => carrierBillLabel(r.carrier_bill),
			title: (r) => (r.purchase_invoice ? `${carrierBillLabel(r.carrier_bill)} · ${r.purchase_invoice}` : ""),
			tone: (r) => CARRIER_TONE[r.carrier_bill],
		},
	]
}

export function queueFilterFields(): FilterField[] {
	return [
		{
			key: "invoice_status",
			label: __("Invoice Status"),
			ops: ["Is"],
			input: {
				kind: "select",
				// No condition is Ready to Invoice (no open customer invoice, brief 0040); Any State lists every state.
				options: ["all", ...INVOICE_STATES],
				labels: {
					all: __("Any State"),
					...Object.fromEntries(INVOICE_STATES.map((s) => [s, invoiceLabel(s)])),
				},
			},
		},
		{
			key: "customer",
			label: __("Customer"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Shipper", titleField: "shipper_name" },
		},
		{
			key: "carrier",
			label: __("Carrier"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Carrier", titleField: "carrier_name" },
		},
	]
}

/** Search arguments for `vecto.api.billing.queue`; incomplete conditions are ignored. */
export function queueSearchArgs(conditions: Condition[]): Record<string, unknown> {
	const args: Record<string, unknown> = {}
	for (const c of conditions.filter(isComplete)) {
		if (c.field === "invoice_status" || c.field === "customer" || c.field === "carrier")
			args[c.field] = c.value
	}
	return args
}

export const QUEUE_SORTS: { field: string; label: string }[] = [
	{ field: "customer", label: __("Customer") },
	{ field: "delivered", label: __("Delivered") },
	{ field: "load_number", label: __("Load Number") },
	{ field: "customer_rate", label: __("Customer Rate") },
	{ field: "margin", label: __("Margin") },
	{ field: "invoice_status", label: __("Invoice Status") },
]
// With no sort chosen, the server lists the queue by customer, then load number (board 28).

export type QueueGroup = { key: string; label: string; field: string; value: (r: QueueRow) => string }
export const QUEUE_GROUPS: QueueGroup[] = [
	{ key: "customer", label: __("Customer"), field: "customer", value: (r) => r.customer_title || "—" },
	{
		key: "invoice_status",
		label: __("Invoice Status"),
		field: "invoice_status",
		value: (r) => invoiceLabel(r.invoice_status),
	},
]

/** The page's totals (board 28), one amount per currency, never converted. */
export function pageTotals(rows: QueueRow[]): string {
	return pageTotalsByCurrency(
		rows.map((r) => ({ currency: r.currency, sell: r.customer_rate, margin: r.margin })),
		"USD",
	)
}

// --- Create Invoices (boards 210a, 210b) ------------------------------------------------------------------------
export type CreateRow = {
	load: string
	load_number: string
	customer?: string | null
	customer_title: string | null
	party?: string | null
	party_new?: boolean
	amount: number | null
	currency: string | null
	submit: boolean
}
export type SkipRow = {
	load: string
	load_number: string
	code: string
	reason: string
	invoice: string | null
}
export type ResultRow = {
	load: string
	load_number: string
	ok: boolean
	invoice: string | null
	errors: { code: string; message: string }[]
}
export type CreateRun = {
	ok: boolean
	dry_run: boolean
	replayed: boolean
	preview: { create: CreateRow[]; skip: SkipRow[] } | null
	results: ResultRow[]
	errors: { code: string; message: string; hint?: string | null }[]
}

/** "Acme Retail · $1,090 · new draft Sales Invoice" (board 210b). */
export function createLine(r: CreateRow): string {
	const kind = r.submit ? __("new submitted Sales Invoice") : __("new draft Sales Invoice")
	// The invoice's exact amount, cents included: what is approved here is what ERPNext gets.
	return [r.customer_title, formatAmount(r.amount, r.currency), kind].filter(Boolean).join(" · ")
}

/** "No POD received", "Already invoiced · SINV-0398" (board 210b). */
export function skipLine(r: SkipRow): string {
	const short: Record<string, string> = {
		NO_POD: __("No POD received"),
		NO_CUSTOMER_RATE: __("No customer rate"),
		ALREADY_INVOICED: __("Already invoiced"),
		NOT_FOUND: __("Not found"),
	}
	const text = short[r.code] ?? r.reason
	return r.invoice ? `${text} · ${r.invoice}` : text
}
