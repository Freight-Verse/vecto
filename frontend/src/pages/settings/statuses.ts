// Settings · Load Statuses (brief 0037): the side form's draft and the values a save sends.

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
	loads: number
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
		loads: 0,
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
