import { fillPrompt } from "@/aiActions"
// Settings → Suggested Actions (brief 0051, board 126): the rows, the side form's draft and what a save sends.
import type { ActionKind, ActionSend } from "@/aiActions"

export type ActionRow = {
	name: string
	label: string
	prompt: string
	page: string
	only_when: string | null
	kind: ActionKind
	send: ActionSend
	roles: string[]
	sort_order: number
	active: number
	vecto_default: boolean
	modified: string
}

export type ActionsOverview = {
	actions: ActionRow[]
	pages: { id: string; label: string }[]
	/** Each page's version: an order is previewed against the one its list was loaded at. */
	versions?: Record<string, string>
	categories: string[]
	kinds: ActionKind[]
	sends: ActionSend[]
	placeholders: string[]
	roles: string[]
	can_edit: boolean
}

export type ActionDraft = {
	label: string
	prompt: string
	page: string
	only_when: string
	kind: ActionKind
	send: ActionSend
	roles: string[]
	active: boolean
}

export function actionDraft(row: ActionRow | null, page = "loads"): ActionDraft {
	return {
		label: row?.label ?? "",
		prompt: row?.prompt ?? "",
		page: row?.page ?? page,
		only_when: row?.only_when ?? "",
		kind: row?.kind ?? "Ask",
		send: row?.send ?? "Send",
		roles: [...(row?.roles ?? [])].sort(),
		active: row ? !!row.active : true,
	}
}

/** What a save sends: every value for a new action (a create sends every value), only changes for an edit. */
export function actionChanges(row: ActionRow | null, draft: ActionDraft): Record<string, unknown> {
	const now: Record<string, unknown> = {
		label: draft.label.trim(),
		prompt: draft.prompt.trim(),
		page: draft.page,
		// Only When is for the Load Form; another page clears it.
		only_when: draft.page === "load" ? draft.only_when || null : null,
		kind: draft.kind,
		send: draft.send,
		roles: [...draft.roles].sort(),
		active: draft.active ? 1 : 0,
	}
	if (!row?.name) return now
	const was = actionDraft(row)
	const before: Record<string, unknown> = {
		label: was.label,
		prompt: was.prompt,
		page: was.page,
		only_when: was.only_when || null,
		kind: was.kind,
		send: was.send,
		roles: was.roles,
		active: was.active ? 1 : 0,
	}
	const out: Record<string, unknown> = {}
	for (const [k, v] of Object.entries(now)) if (JSON.stringify(v) !== JSON.stringify(before[k])) out[k] = v
	return out
}

/** The placeholders a question uses that the server doesn't know, for a hint before saving. */
export function unknownPlaceholders(prompt: string, known: string[]): string[] {
	return [...prompt.matchAll(/\{([^{}]*)\}/g)].map((m) => m[1].trim()).filter((p) => !known.includes(p))
}

/** Rows in a new order: `name` moved to `to`. */
export function moveAction(rows: ActionRow[], name: string, to: number): ActionRow[] {
	const from = rows.findIndex((r) => r.name === name)
	if (from < 0 || to < 0 || to >= rows.length || from === to) return rows
	const out = rows.slice()
	out.splice(to, 0, ...out.splice(from, 1))
	return out
}

/** A pending order after a refresh: the fresh rows in the order the admin set, or null (discarded) once the page's
 * actions are not the same set any more (one added, deleted or moved to another page), since its order would then
 * be refused (INVALID_ORDER). */
export function reconcileOrder(order: ActionRow[] | null, fresh: ActionRow[]): ActionRow[] | null {
	if (!order) return null
	const byName = new Map(fresh.map((r) => [r.name, r]))
	if (order.length !== fresh.length || order.some((r) => !byName.has(r.name))) return null
	return order.map((r) => byName.get(r.name)!)
}

/** The open form after a live refresh: without edits it shows the fresh row, or closes if the action was deleted;
 * with edits it keeps the row as opened, `modified` included, so a save over someone else's change is refused
 * (RECORD_CHANGED) instead of undoing it. */
export function actionAfterRefresh(
	editing: ActionRow | null,
	draft: ActionDraft,
	rows: ActionRow[],
): { editing: ActionRow | null; draft: ActionDraft } {
	if (!editing?.name || Object.keys(actionChanges(editing, draft)).length) return { editing, draft }
	const fresh = rows.find((r) => r.name === editing.name)
	return fresh ? { editing: fresh, draft: actionDraft(fresh) } : { editing: null, draft }
}

// A sample open record per record page, filled in the way the chat fills a real one (fillPrompt).
const SAMPLES: Record<string, { record: string; label: string | null }> = {
	load: { record: "L-00042", label: null },
	carrier: { record: "CAR-0007", label: "Lone Star Freight" },
	customer: { record: "CUS-0012", label: "Acme Retail" },
	facility: { record: "FAC-0031", label: "Dallas DC" },
}

/** A sample of the question as the chat shows it on `page`, for the form's preview. */
export function samplePrompt(prompt: string, page: string, pageLabel: string): string {
	// Any Page has no record of its own: a load stands in, the record page with every placeholder.
	const sample = SAMPLES[page] ?? SAMPLES.load
	const where = { page: SAMPLES[page] ? page : "load", record: sample.record, label: sample.label }
	return fillPrompt(prompt, where, pageLabel)
}
