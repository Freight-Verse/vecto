// A form's draft of a record (briefs 0021, 0022): its editable fields and child tables, and the changes it makes.
// Child tables go to the server as the full new list; rows keep their `name`, new rows have none.

export type DraftRow = { key: string; name?: string } & Record<string, unknown>
export type RecordDraft = {
	fields: Record<string, unknown>
	tables: Record<string, DraftRow[]>
}
export type DraftShape = { fields: readonly string[]; tables: Record<string, readonly string[]> }

let seq = 0
export const newRowKey = () => `new-${++seq}`

export function draftOf(record: Record<string, unknown>, shape: DraftShape): RecordDraft {
	return {
		fields: Object.fromEntries(shape.fields.map((f) => [f, record[f] ?? null])),
		tables: Object.fromEntries(
			Object.entries(shape.tables).map(([table, fields]) => [
				table,
				((record[table] as Record<string, unknown>[]) ?? []).map((row) => ({
					key: String(row.name ?? newRowKey()),
					name: row.name as string | undefined,
					...Object.fromEntries(fields.map((f) => [f, row[f] ?? null])),
				})),
			]),
		),
	}
}

export function emptyRow(fields: readonly string[]): DraftRow {
	return { key: newRowKey(), ...Object.fromEntries(fields.map((f) => [f, null])) }
}

function same(a: unknown, b: unknown): boolean {
	const norm = (v: unknown) => (v === "" || v === undefined || v === null ? null : String(v))
	return norm(a) === norm(b)
}

/** The `changes` for a record's update tool: changed fields, and the full list for any table that changed. */
export function draftChanges(
	original: RecordDraft,
	draft: RecordDraft,
	shape: DraftShape,
): Record<string, unknown> {
	const changes: Record<string, unknown> = {}
	for (const f of shape.fields)
		if (!same(original.fields[f], draft.fields[f]))
			changes[f] = draft.fields[f] === "" ? null : draft.fields[f]
	for (const [table, fields] of Object.entries(shape.tables)) {
		const before = original.tables[table] ?? []
		const after = draft.tables[table] ?? []
		const changed =
			before.length !== after.length ||
			after.some((r, i) => r.name !== before[i]?.name || fields.some((f) => !same(r[f], before[i][f])))
		if (changed)
			changes[table] = after.map((r) => ({
				...(r.name ? { name: r.name } : {}),
				...Object.fromEntries(fields.map((f) => [f, r[f] === "" ? null : r[f]])),
			}))
	}
	return changes
}
