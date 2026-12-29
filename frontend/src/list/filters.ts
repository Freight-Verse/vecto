// Filter conditions for lists (brief 0012, canvas boards 05, 06). Pure logic; the Filter Builder edits a draft
// list of conditions and Apply turns them into search arguments.

export type FilterOp = "Is" | "Is Not"

export type FilterInput =
	| { kind: "multi"; options: string[]; labels?: Record<string, string> } // several fixed values (keys); labels shown
	| { kind: "select"; options: string[]; labels?: Record<string, string> } // one fixed value (key); labels shown
	| { kind: "link"; doctype: string; titleField: string; extra?: string[] } // one record, searched on the server
	| { kind: "text" } // free text, matched exactly (a city)

export type FilterField = { key: string; label: string; ops: FilterOp[]; input: FilterInput }

export type Condition = {
	field: string
	op: FilterOp
	value: string | string[]
	label?: string // shown for link values (record IDs are UUIDs)
}

export function emptyValue(field: FilterField): string | string[] {
	return field.input.kind === "multi" ? [] : ""
}

export function isComplete(c: Condition): boolean {
	return Array.isArray(c.value) ? c.value.length > 0 : c.value !== ""
}

export function valueLabel(c: Condition): string {
	if (Array.isArray(c.value)) return c.value.join(", ")
	return c.label || c.value
}

/** Calendar range for a preset, as ISO dates in the browser's calendar. Weeks start on Monday. */
export function dateRange(preset: string, today: Date = new Date()): { from: string; to: string } | null {
	const iso = (d: Date) =>
		`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
	const day = new Date(today.getFullYear(), today.getMonth(), today.getDate())
	const monday = new Date(day)
	monday.setDate(day.getDate() - ((day.getDay() + 6) % 7))
	const plus = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)
	if (preset === "Today") return { from: iso(day), to: iso(day) }
	if (preset === "This Week") return { from: iso(monday), to: iso(plus(monday, 6)) }
	if (preset === "Next Week") return { from: iso(plus(monday, 7)), to: iso(plus(monday, 13)) }
	return null
}

/** The fields row `row` may pick. A field whose only operator is Is goes once: two Is conditions on it would match
 * nothing, and a search that keeps one value would show results that don't match the filters shown. */
export function fieldChoices(fields: FilterField[], conditions: Condition[], row: number): FilterField[] {
	const taken = new Set(conditions.filter((_, i) => i !== row).map((c) => c.field))
	return fields.filter((f) => !(taken.has(f.key) && f.ops.length === 1 && f.ops[0] === "Is"))
}
