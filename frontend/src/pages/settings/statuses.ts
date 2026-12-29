// Settings · Load Statuses (brief 0037) and Freight Bill Statuses (brief 0040): one screen for both kinds, the side
// form's draft and the values a save sends.
import { __ } from "@/translate"

export type StatusKind = "load" | "freight_bill" | "quote" | "claim" | "shipment_order"

/** What differs between the two kinds; the rules (fixed categories, order within a category) are the same. */
export const STATUS_KINDS: Record<
	StatusKind,
	{
		title: string
		page: string // the Space page, for the section list
		part: string
		doctype: string
		search: string
		save: string
		reorder: string
		labels: boolean // customer and carrier labels (loads only)
		cancellation: boolean // Billable Cancellation (loads only)
		inUse: (n: number) => string
		count: (n: number) => string
	}
> = {
	load: {
		title: __("Load Statuses"),
		page: "settings",
		part: "vecto.settings.statuses",
		doctype: "Load Status",
		search: "vecto.api.load_status.search",
		save: "vecto.api.load_status.save",
		reorder: "vecto.api.load_status.reorder",
		labels: true,
		cancellation: true,
		inUse: (n) =>
			__("{0} loads use it, so its category stays. Rename it, turn it off or add a new status.", [String(n)]),
		count: (n) => __("{0} loads have this status now.", [String(n)]),
	},
	freight_bill: {
		title: __("Freight Bill Statuses"),
		page: "settings-bill-statuses",
		part: "vecto.settings.bill_statuses",
		doctype: "Freight Bill Status",
		search: "vecto.api.freight_bill_status.search",
		save: "vecto.api.freight_bill_status.save",
		reorder: "vecto.api.freight_bill_status.reorder",
		labels: false,
		cancellation: false,
		inUse: (n) =>
			__("{0} freight bills use it, so its category stays. Rename it, turn it off or add a new status.", [
				String(n),
			]),
		count: (n) => __("{0} freight bills have this status now.", [String(n)]),
	},
	quote: {
		title: __("Quote Statuses"),
		page: "settings-quote-statuses",
		part: "vecto.settings.quote_statuses",
		doctype: "Quote Status",
		search: "vecto.api.quote_status.search",
		save: "vecto.api.quote_status.save",
		reorder: "vecto.api.quote_status.reorder",
		labels: false,
		cancellation: false,
		inUse: (n) =>
			__("{0} quotes use it, so its category stays. Rename it, turn it off or add a new status.", [
				String(n),
			]),
		count: (n) => __("{0} quotes have this status now.", [String(n)]),
	},
	claim: {
		title: __("Claim Statuses"),
		page: "settings-claim-statuses",
		part: "vecto.settings.claim_statuses",
		doctype: "Claim Status",
		search: "vecto.api.claim_status.search",
		save: "vecto.api.claim_status.save",
		reorder: "vecto.api.claim_status.reorder",
		labels: false,
		cancellation: false,
		inUse: (n) =>
			__("{0} claims use it, so its category stays. Rename it, turn it off or add a new status.", [
				String(n),
			]),
		count: (n) => __("{0} claims have this status now.", [String(n)]),
	},
	shipment_order: {
		title: __("Shipment Order Statuses"),
		page: "settings-shipment-order-statuses",
		part: "vecto.settings.shipment_order_statuses",
		doctype: "Shipment Order Status",
		search: "vecto.api.shipment_order_status.search",
		save: "vecto.api.shipment_order_status.save",
		reorder: "vecto.api.shipment_order_status.reorder",
		labels: false,
		cancellation: false,
		inUse: (n) =>
			__("{0} orders use it, so its category stays. Rename it, turn it off or add a new status.", [
				String(n),
			]),
		count: (n) => __("{0} orders have this status now.", [String(n)]),
	},
}

/** How many records have the status: loads for a Load Status, bills for a Freight Bill Status. */
export const usedBy = (row: StatusRow): number | null =>
	row.loads ?? row.bills ?? row.quotes ?? row.claims ?? row.orders ?? null

export type StatusRow = {
	name: string // empty for a status being added
	status_name: string
	category: string
	color: string | null
	sequence: number | null
	is_default_for_category: 0 | 1
	is_active: 0 | 1
	billable_cancellation: 0 | 1
	customer_label: string | null
	carrier_label: string | null
	description: string | null
	modified: string
	loads?: number | null // null: counts go only to those who may change statuses
	bills?: number | null
	quotes?: number | null
	claims?: number | null
	orders?: number | null
	in_use: boolean
}
export type Statuses = { statuses: StatusRow[]; categories: string[]; can_edit: boolean }

export type StatusDraft = {
	status_name: string
	category: string
	color: string
	sequence: string
	is_default_for_category: boolean
	is_active: boolean
	billable_cancellation: boolean
	customer_label: string
	carrier_label: string
}

/** A row for the form when adding a status. */
export function newRow(): StatusRow {
	return {
		name: "",
		status_name: "",
		category: "",
		color: "Blue",
		sequence: null,
		is_default_for_category: 0,
		is_active: 1,
		billable_cancellation: 0,
		customer_label: null,
		carrier_label: null,
		description: null,
		modified: "",
		in_use: false,
	}
}

export function statusDraft(row: StatusRow | null): StatusDraft {
	const r = row ?? newRow()
	return {
		status_name: r.status_name,
		category: r.category,
		color: r.color ?? "",
		sequence: r.sequence == null ? "" : String(r.sequence),
		is_default_for_category: !!r.is_default_for_category,
		is_active: !!r.is_active,
		billable_cancellation: !!r.billable_cancellation,
		customer_label: r.customer_label ?? "",
		carrier_label: r.carrier_label ?? "",
	}
}

/** What differs from the row: the values a save sends. A new status sends everything it has. */
export function statusChanges(row: StatusRow | null, draft: StatusDraft): Record<string, unknown> {
	if (!row) return {}
	const before = statusDraft(row)
	const out: Record<string, unknown> = {}
	for (const key of Object.keys(draft) as (keyof StatusDraft)[]) {
		const value = typeof draft[key] === "string" ? (draft[key] as string).trim() : draft[key]
		if (row.name && value === before[key]) continue
		if (!row.name && (value === "" || (key !== "is_active" && value === false))) continue
		if (key === "billable_cancellation" && draft.category !== "Cancelled" && !before.billable_cancellation)
			continue
		out[key] =
			key === "sequence"
				? value === ""
					? null
					: Number(value)
				: typeof value === "boolean"
					? value
						? 1
						: 0
					: value
	}
	return out
}

/** `rows` with `name` moved to `to` (an index in `rows`), if it stays in its category; otherwise `rows`. */
export function moveRow(rows: StatusRow[], name: string, to: number): StatusRow[] {
	const from = rows.findIndex((r) => r.name === name)
	if (from < 0 || to < 0 || to >= rows.length || from === to) return rows
	if (rows[to].category !== rows[from].category) return rows
	const out = rows.slice()
	out.splice(to, 0, ...out.splice(from, 1))
	return out
}

/** {status: sequence} for an order, as the server sets it: per category, its sequence numbers, lowest first, go to
 * its statuses in the new order, ties made distinct (services/load_status.sequences_for). */
export function sequencesFor(rows: StatusRow[], order: StatusRow[]): Record<string, number> {
	const out: Record<string, number> = {}
	const slots = new Map<string, number[]>()
	for (const r of rows) slots.set(r.category, [...(slots.get(r.category) ?? []), Number(r.sequence ?? 0)])
	for (const list of slots.values()) {
		list.sort((a, b) => a - b)
		for (let i = 1; i < list.length; i++) list[i] = Math.max(list[i], list[i - 1] + 1) // ties become distinct
	}
	for (const r of order) out[r.name] = slots.get(r.category)?.shift() ?? Number(r.sequence ?? 0)
	return out
}

/** Whether `order` differs from `rows`. */
export function orderChanged(rows: StatusRow[], order: StatusRow[] | null): boolean {
	return !!order && order.some((r, i) => r.name !== rows[i]?.name)
}

/** The open form after a live refresh. Without edits it shows the fresh row. With edits it keeps the row as opened,
 * `modified` included, so a save over someone else's change is refused (RECORD_CHANGED) instead of undoing it. */
export function afterRefresh(
	editing: StatusRow | null,
	draft: StatusDraft,
	rows: StatusRow[],
): { editing: StatusRow | null; draft: StatusDraft } {
	if (!editing?.name || Object.keys(statusChanges(editing, draft)).length) return { editing, draft }
	const fresh = rows.find((r) => r.name === editing.name)
	return fresh ? { editing: fresh, draft: statusDraft(fresh) } : { editing, draft }
}
