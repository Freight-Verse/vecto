// Settings · Vecto Settings and Number Formats (brief 0037): `vecto.api.settings.get` and the changes a save sends.

export type NumberFormat = {
	document_type: string
	prefix: string
	digits: number
	suffix: string
	format: string
	next: string
}
export type VectoSettings = {
	modified: string
	can_edit: boolean
	values: Record<string, string | number | null>
	titles: Record<string, string>
	keys: Record<string, boolean>
	number_formats: NumberFormat[]
}
export type FormatDraft = { document_type: string; prefix: string; digits: string; suffix: string }

export const GET_METHOD = "vecto.api.settings.get"
export const UPDATE_METHOD = "vecto.api.settings.update"

/** The format a draft row gives, as the screen shows it: L-##### for prefix L-, 5 digits. */
export function formatOf(d: FormatDraft): string {
	const digits = Math.max(0, Math.min(10, Number(d.digits) || 0))
	return `${d.prefix}${"#".repeat(digits)}${d.suffix}`
}

/** The number_formats a save sends: only the rows that changed, or null when none did. */
export function formatChanges(rows: NumberFormat[], drafts: FormatDraft[]): FormatDraft[] | null {
	const changed = drafts.filter((d) => {
		const row = rows.find((r) => r.document_type === d.document_type)
		return !row || row.prefix !== d.prefix || String(row.digits) !== d.digits || row.suffix !== d.suffix
	})
	return changed.length ? changed.map((d) => ({ ...d, digits: d.digits })) : null
}

/** The values a save sends: the fields whose draft differs from what's stored. Empty text counts as unset. */
export function valueChanges(
	stored: Record<string, string | number | null>,
	draft: Record<string, string | number | boolean | null>,
): Record<string, unknown> {
	const out: Record<string, unknown> = {}
	for (const [field, value] of Object.entries(draft)) {
		const before = stored[field]
		const now = typeof value === "boolean" ? (value ? 1 : 0) : value
		const same =
			typeof before === "number" || typeof now === "number"
				? Number(before ?? 0) === Number(now === "" ? 0 : (now ?? 0))
				: String(before ?? "") === String(now ?? "")
		if (!same) out[field] = now === "" ? null : now
	}
	return out
}
