import { parseServerTime } from "@/siteTime"
// The Exceptions workbench (brief 0042 part 3, boards 79, 80, 115): loads at risk, most urgent first. The server
// opens, orders and counts them (vecto.services.exceptions); this file shapes its answers for the screen.

import { formatShortTime } from "@/list/format"
import { statusTone, type Tone } from "@/list/tones"
import { __ } from "@/translate"

export type ExceptionItem = {
	name: string
	exception_number: string
	status: "Open" | "Snoozed" | "Resolved"
	exception_type: string
	color: string | null
	rule: string
	severity: "Critical" | "Warning" | "Info"
	title: string
	detail: string | null
	cause_at: string | null
	opened_at: string | null
	act_by: string | null
	snoozed_until: string | null
	resolved_at: string | null
	reason: string | null
	assigned_to: string | null
	assigned_to_name: string | null
	load: string | null
	load_number: string | null
	load_status: string | null
	carrier_name: string | null
	shipper_name: string | null
	lane: string | null
}

export type ExceptionType = {
	name: string
	rule: string
	severity: string
	color: string | null
	act_within_minutes: number
	is_active: number
	sequence: number
	modified: string
}

export type ExceptionReason = {
	name: string
	category: string
	is_active: number
	sequence: number
	modified: string
}

export type ExceptionPage = {
	items: ExceptionItem[]
	total: number
	counts: { exception_type: string; count: number }[]
	types: ExceptionType[]
	next_cursor: string | null
	has_more: boolean
	can_open: boolean
}

export type Recipient = { key: string; name: string; email: string; shipper: string }

export type ExceptionDetail = ExceptionItem & {
	note: string | null
	modified: string
	resolved_by: string | null
	timeline: { at: string | null; text: string }[]
	recipients: Recipient[]
	can_email: boolean
	actions: ("assign_to_me" | "assign" | "snooze" | "resolve")[]
	reasons: ExceptionReason[]
}

export type Owner = "everyone" | "me" | "unassigned"
export type Filters = { type: string | null; owner: Owner }

export const OWNERS: { value: Owner; label: string }[] = [
	{ value: "everyone", label: __("Everyone") },
	{ value: "me", label: __("Assigned to Me") },
	{ value: "unassigned", label: __("Unassigned") },
]

/** The search tool's arguments for the filters on screen. */
export function searchArgs(f: Filters, cursor?: string | null): Record<string, unknown> {
	const args: Record<string, unknown> = { view: "open", limit: 50 }
	if (cursor) args.cursor = cursor
	if (f.type) args.exception_type = f.type
	if (f.owner !== "everyone") args.owner = f.owner
	return args
}

/** The left list: every active type in the server's order with its count, then any type with open exceptions that
 * was switched off since (its exceptions still show). */
export function typeRows(
	page: ExceptionPage | null,
): { name: string; color: string | null; severity?: string; count: number }[] {
	if (!page) return []
	const counts = new Map(page.counts.map((c) => [c.exception_type, c.count]))
	const rows: { name: string; color: string | null; severity?: string; count: number }[] = page.types
		.filter((t) => t.is_active || counts.get(t.name))
		.map((t) => ({ name: t.name, color: t.color, severity: t.severity, count: counts.get(t.name) ?? 0 }))
	for (const [name, count] of counts)
		if (!rows.some((r) => r.name === name)) rows.push({ name, color: null, severity: undefined, count })
	return rows
}

export function allCount(page: ExceptionPage | null): number {
	return page ? page.counts.reduce((sum, c) => sum + c.count, 0) : 0
}

export function tone(color: string | null | undefined, severity?: string): Tone {
	if (color) return statusTone(color)
	return severity === "Critical" ? "danger" : severity === "Warning" ? "warning" : "neutral"
}

export const SEVERITY_TONE: Record<string, Tone> = { Critical: "danger", Warning: "warning", Info: "info" }

export function span(minutes: number): string {
	if (minutes < 60) return __("{0} min", [minutes])
	if (minutes < 24 * 60) {
		const h = Math.floor(minutes / 60)
		const m = minutes % 60
		return m ? __("{0} h {1} min", [h, String(m).padStart(2, "0")]) : __("{0} h", [h])
	}
	return __("{0} d", [Math.floor(minutes / (24 * 60))])
}

export type ActWithin = { text: string; short: string; urgent: boolean }

/** "Act within 18 min", "Overdue 20 min" or "Snoozed until 14:00" (`short` drops "Act within" for the fact box);
 * urgent when under an hour or past. */
export function actWithin(item: ExceptionItem, now: Date = new Date()): ActWithin {
	if (item.status === "Snoozed" && item.snoozed_until) {
		const text = __("Snoozed until {0}", [formatShortTime(item.snoozed_until, now)])
		return { text, short: text, urgent: false }
	}
	if (!item.act_by) return { text: "—", short: "—", urgent: false }
	const ms = (parseServerTime(item.act_by)?.getTime() ?? NaN) - now.getTime()
	// Past or not is decided on the exact time; only the shown span is rounded.
	const minutes = Math.max(1, Math.round(Math.abs(ms) / 60000))
	if (ms <= 0) {
		const text = __("Overdue {0}", [span(minutes)])
		return { text, short: text, urgent: true }
	}
	return { text: __("Act within {0}", [span(minutes)]), short: span(minutes), urgent: minutes < 60 }
}

export function subline(item: ExceptionItem): string {
	return [item.carrier_name, item.lane, item.detail].filter(Boolean).join(" · ")
}

/** The reasons a person can resolve with: active ones, never the Cleared category Vecto sets itself. */
export function resolveReasons(detail: ExceptionDetail | null): ExceptionReason[] {
	return (detail?.reasons ?? []).filter((r) => r.is_active && r.category !== "Cleared")
}

export type ResolveDraft = { reason: string; note: string; email: boolean; recipient: string }

export function blankResolve(detail: ExceptionDetail | null): ResolveDraft {
	return { reason: "", note: "", email: false, recipient: detail?.recipients[0]?.key ?? "" }
}

/** The resolve tool's arguments, as the form reads. */
export function resolveArgs(detail: ExceptionDetail, d: ResolveDraft): Record<string, unknown> {
	const args: Record<string, unknown> = {
		exception: detail.name,
		reason: d.reason,
		note: d.note.trim() || null,
		modified: detail.modified,
	}
	if (d.email) {
		args.email_customer = true
		args.recipient = d.recipient || null
	}
	return args
}

/** A live refresh waits while the resolve form has something typed or a write is open: it would replace the
 * exception (and its `modified`) under the person's hands. */
export function holdRefresh(state: { resolving: boolean; draft: ResolveDraft; dialog: boolean }): boolean {
	if (state.dialog) return true
	if (!state.resolving) return false
	const d = state.draft
	return !!(d.reason || d.note.trim() || d.email)
}

/** After a refresh, keep the open exception when it's still on the page; otherwise the first one. */
export function keepSelection(page: ExceptionPage, current: string | null): string | null {
	if (current && page.items.some((i) => i.name === current)) return current
	return page.items[0]?.name ?? null
}

// Settings → Exception Types and Exception Reasons: one screen for both, from this spec.
export type VocabKind = "type" | "reason"
export type VocabRow = (ExceptionType | ExceptionReason) & Record<string, unknown>
export type VocabList = { items: VocabRow[]; can_edit: boolean; options: Record<string, string[]> }
export type VocabField = {
	field: string
	label: string
	kind: "text" | "select" | "number" | "switch"
	help?: string
}

export const RULE_LABELS: Record<string, string> = {
	late_pickup: __("Late for Pickup"),
	late_delivery: __("Late Delivery Risk"),
	missed_appointment: __("Missed Appointment"),
	check_call_overdue: __("Check Call Overdue"),
	carrier_fell_off: __("Carrier Fell Off"),
	detention: __("Detention Building"),
	pod_missing: __("POD Missing"),
	manual: __("Opened by Hand"),
}

export const VOCAB: Record<
	VocabKind,
	{
		page: string
		part: string
		title: string
		description: string
		noun: string
		search: string
		save: string
		nameField: string
		doctype: string
		fields: VocabField[]
		note: string
	}
> = {
	type: {
		page: "settings-exception-types",
		part: "vecto.settings.exception_types",
		title: __("Exception Types"),
		description: __("The kinds of exceptions; each follows one fixed rule"),
		noun: __("Exception Type"),
		search: "vecto.api.exception_type.search",
		save: "vecto.api.exception_type.save",
		nameField: "exception_type_name",
		doctype: "Exception Type",
		fields: [
			{
				field: "rule",
				label: __("Rule"),
				kind: "select",
				help: __("What opens it; fixed, rename the type freely"),
			},
			{ field: "severity", label: __("Severity"), kind: "select" },
			{ field: "color", label: __("Color"), kind: "select" },
			{
				field: "act_within_minutes",
				label: __("Act Within"),
				kind: "number",
				help: __("minutes after it opens"),
			},
			{ field: "sequence", label: __("Order"), kind: "number" },
			{
				field: "is_active",
				label: __("Active"),
				kind: "switch",
				help: __("Off: its rule opens nothing new; open ones still clear"),
			},
		],
		note: __(
			"Rule types are opened and cleared by Vecto every 5 minutes; Opened by Hand types are the ones people pick. The first active type for a rule is the one used.",
		),
	},
	reason: {
		page: "settings-exception-reasons",
		part: "vecto.settings.exception_reasons",
		title: __("Exception Reasons"),
		description: __("Reason codes an exception is resolved with; the category feeds the On-Time report"),
		noun: __("Exception Reason"),
		search: "vecto.api.exception_reason.search",
		save: "vecto.api.exception_reason.save",
		nameField: "reason_name",
		doctype: "Exception Reason",
		fields: [
			{
				field: "category",
				label: __("Category"),
				kind: "select",
				help: __("Fixed; rename the reason freely"),
			},
			{ field: "sequence", label: __("Order"), kind: "number" },
			{
				field: "is_active",
				label: __("Active"),
				kind: "switch",
				help: __("Off: no longer offered when resolving"),
			},
		],
		note: __(
			"Cleared is the reason Vecto sets when the cause goes away on its own; it isn't offered to people and the last one can't be removed.",
		),
	},
}

// A Select can't hold an empty value: an empty color (the severity's) is this on screen.
export const FROM_SEVERITY = "from_severity"

/** A picker's options from the server's, an empty color shown as From Severity. */
export function vocabChoices(field: string, values: string[]): { label: string; value: string }[] {
	return values.map((v) => ({ label: optionLabel(field, v), value: v === "" ? FROM_SEVERITY : v }))
}

export function optionLabel(field: string, value: string): string {
	if (field === "color" && (value === "" || value === FROM_SEVERITY)) return __("From Severity")
	if (field === "rule") return RULE_LABELS[value] ?? value
	return __(value)
}

/** A form's values from a row, or the defaults for a new one. */
export function vocabDraft(kind: VocabKind, row: VocabRow | null): Record<string, string | number | boolean> {
	const out: Record<string, string | number | boolean> = { name: row?.name ?? "" }
	for (const f of VOCAB[kind].fields) {
		const v = row?.[f.field]
		if (f.kind === "switch") out[f.field] = row ? !!v : true
		else if (f.kind === "number") out[f.field] = String(v ?? (f.field === "act_within_minutes" ? 60 : 0))
		else if (f.field === "color") out[f.field] = v ? String(v) : FROM_SEVERITY
		else out[f.field] = String(v ?? (f.field === "severity" ? "Warning" : f.field === "rule" ? "manual" : ""))
	}
	return out
}

/** What a save sends: every value for a new one, only what changed (a new name renames it) otherwise. */
export function vocabValues(
	kind: VocabKind,
	row: VocabRow | null,
	draft: Record<string, string | number | boolean>,
): Record<string, unknown> {
	const spec = VOCAB[kind]
	const out: Record<string, unknown> = {}
	const name = String(draft.name ?? "").trim()
	if (!row || name !== row.name) out[spec.nameField] = name
	for (const f of spec.fields) {
		const v = draft[f.field]
		const raw = f.kind === "switch" ? (v ? 1 : 0) : f.kind === "number" ? Number(v || 0) : String(v ?? "")
		const value = f.field === "color" && raw === FROM_SEVERITY ? "" : raw
		if (!row) {
			out[f.field] = value
			continue
		}
		const before = row[f.field]
		const same =
			f.kind === "text" || f.kind === "select"
				? String(before ?? "") === value
				: Number(before ?? 0) === value
		if (!same) out[f.field] = value
	}
	return out
}
