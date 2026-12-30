// AI Audit Log (brief 0048 part 2, boards 94–95): every call to a Vecto tool, by a person or an AI client, and one
// entry with What Changed and its preview-then-confirm chain. Pure logic only; the server decides who sees which
// calls (services/tool_audit.py).
import type { Column } from "@/list/columns"
import { formatStamp } from "@/list/format"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import type { Tone } from "@/list/tones"
import { __ } from "@/translate"

// Fixed: worked out from each call, not configurable vocabulary (DECISION_LOG 2026-12-30).
export type AuditMode = "Read" | "Preview" | "Confirmed" | "Denied" | "Error"
export const AUDIT_MODES: AuditMode[] = ["Read", "Preview", "Confirmed", "Denied", "Error"]
export type AuditSource = "chat" | "mcp" | "api" | "app" | "ai"
export const AUDIT_SOURCES: AuditSource[] = ["chat", "mcp", "api", "app", "ai"]

const MODE_TONE: Record<AuditMode, Tone> = {
	Read: "neutral",
	Preview: "warning",
	Confirmed: "success",
	Denied: "danger",
	Error: "danger",
}
export function modeTone(row: { mode: string | null }): Tone {
	return MODE_TONE[row.mode as AuditMode] ?? "neutral"
}
/** The mode as the log shows it; a confirm that only replayed an earlier one says so. */
export function modeLabel(row: { mode: string | null; replayed?: boolean }): string {
	if (!row.mode) return "—"
	return row.mode === "Confirmed" && row.replayed ? __("Confirmed · Replayed") : __(row.mode)
}

export function sourceLabel(source: string | null): string {
	return (
		{
			chat: __("In-app chat"),
			mcp: __("MCP"),
			api: __("API"),
			app: __("App"),
			ai: __("Vecto AI"),
		}[source ?? ""] ??
		source ??
		"—"
	)
}

export type AuditRecord = { doctype: string | null; name: string | null; title: string }
export type AuditRow = {
	name: string
	audit_number: string | null
	time: string | null
	mode: AuditMode | null
	read_only: boolean // the tool only reads, whatever the outcome (a refused read is still a read)
	replayed: boolean
	dry_run: boolean
	tool: string
	method: string | null
	source: AuditSource | null
	user: string | null
	user_name: string | null
	status: string | null
	error_code: string | null
	result: string
	record: AuditRecord | null
	result_count: number | null
	duration_ms: number
	has_key: boolean
	url: string | null
}
export type AuditChange = {
	doctype?: string
	name?: string | null
	field?: string
	from?: unknown
	to?: unknown
}
// `result` on an entry is the call's own result as kept; `outcome` is the row's short "OK" or error.
export type AuditEntry = Omit<AuditRow, "result"> & {
	outcome: string
	args: unknown
	result: unknown
	changes: AuditChange[]
	changes_omitted: number
	chain: AuditRow[]
	chain_total: number
}

/** What a call was about: its record's number, or how many a list returned ("12 results"). */
// A refused call keeps the reference it was given, which can be a record's internal ID: never shown.
const INTERNAL_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
export function recordText(r: Pick<AuditRow, "record" | "result_count">): string {
	if (r.record?.title) return INTERNAL_ID.test(r.record.title.trim()) ? "—" : r.record.title
	if (r.result_count != null)
		return r.result_count === 1 ? __("1 result") : __("{0} results", [r.result_count])
	return "—"
}

export function durationText(ms: number | null | undefined): string {
	return ms ? __("{0} ms", [ms]) : "—"
}

// --- list (board 94) ----------------------------------------------------------------------------------------------
export const AUDIT_LIST_PAGE = "ai-audit-log"
const ID = "vecto.audit.list."
export const AUDIT_PINNED = [`${ID}audit`]
export const AUDIT_HIDDEN: string[] = []

export function auditColumns(): Column<AuditRow>[] {
	return [
		{
			key: `${ID}audit`,
			label: __("Audit ID"),
			width: 100,
			kind: "id",
			sortField: "audit_number",
			value: (r) => r.audit_number,
		},
		{
			key: `${ID}time`,
			label: __("Time"),
			width: 150,
			kind: "text",
			sortField: "time",
			value: (r) => formatStamp(r.time),
		},
		{
			key: `${ID}mode`,
			label: __("Mode"),
			width: 150,
			kind: "badge",
			sortField: "mode",
			value: modeLabel,
			tone: modeTone,
		},
		{
			key: `${ID}tool`,
			label: __("Tool"),
			width: 220,
			kind: "mono",
			sortField: "tool",
			value: (r) => r.tool,
		},
		{
			key: `${ID}record`,
			label: __("Record"),
			width: 120,
			kind: "text",
			sortField: "record",
			value: recordText,
		},
		{
			key: `${ID}who`,
			label: __("Who"),
			width: 160,
			kind: "text",
			sortField: "user",
			value: (r) => r.user_name || r.user,
		},
		{
			key: `${ID}source`,
			label: __("Source"),
			width: 110,
			kind: "text",
			sortField: "source",
			value: (r) => sourceLabel(r.source),
		},
		{ key: `${ID}result`, label: __("Result"), width: 220, kind: "text", value: (r) => r.result },
		{
			key: `${ID}duration`,
			label: __("Time Taken"),
			width: 110,
			kind: "text",
			sortField: "duration",
			value: (r) => durationText(r.duration_ms),
		},
	]
}

export type AuditView = "all" | "changes" | "denied" | "errors"
export const AUDIT_VIEWS: AuditView[] = ["all", "changes", "denied", "errors"]
export function viewLabel(view: AuditView): string {
	return {
		all: __("All Calls"),
		changes: __("Changes"),
		denied: __("Denied"),
		errors: __("Errors"),
	}[view]
}
export function parseView(value: unknown): AuditView {
	return AUDIT_VIEWS.includes(value as AuditView) ? (value as AuditView) : "all"
}

export function auditFilterFields(): FilterField[] {
	return [
		{
			key: "mode",
			label: __("Mode"),
			ops: ["Is"],
			input: {
				kind: "select",
				options: [...AUDIT_MODES],
				labels: Object.fromEntries(AUDIT_MODES.map((m) => [m, __(m)])),
			},
		},
		{
			key: "source",
			label: __("Source"),
			ops: ["Is"],
			input: {
				kind: "select",
				options: [...AUDIT_SOURCES],
				labels: Object.fromEntries(AUDIT_SOURCES.map((s) => [s, sourceLabel(s)])),
			},
		},
		{ key: "tool", label: __("Tool"), ops: ["Is"], input: { kind: "text" } },
		{
			key: "user",
			label: __("Who"),
			ops: ["Is"],
			input: { kind: "link", doctype: "User", titleField: "full_name" },
		},
	]
}

/** Search arguments for `vecto.api.tool_audit.search`; incomplete conditions are ignored. */
export function auditSearchArgs(view: AuditView, conditions: Condition[]): Record<string, unknown> {
	const args: Record<string, unknown> = { view }
	for (const c of conditions.filter(isComplete)) {
		if (["mode", "source", "tool", "user"].includes(c.field) && typeof c.value === "string")
			args[c.field] = c.field === "tool" ? c.value.trim() : c.value
	}
	return args
}

export const AUDIT_SORTS: { field: string; label: string }[] = [
	{ field: "time", label: __("Time") },
	{ field: "audit_number", label: __("Audit ID") },
	{ field: "mode", label: __("Mode") },
	{ field: "tool", label: __("Tool") },
	{ field: "record", label: __("Record") },
	{ field: "user", label: __("Who") },
	{ field: "source", label: __("Source") },
	{ field: "duration", label: __("Time Taken") },
]
export function whoLabel(r: Pick<AuditRow, "user" | "user_name">): string {
	if (!r.user) return r.user_name || "—"
	return r.user_name && r.user_name !== r.user ? `${r.user_name} · ${r.user}` : r.user
}
export type AuditGroup = { key: string; label: string; field: string; value: (r: AuditRow) => string }
export const AUDIT_GROUPS: AuditGroup[] = [
	{ key: "mode", label: __("Mode"), field: "mode", value: (r) => (r.mode ? __(r.mode) : "—") },
	{ key: "tool", label: __("Tool"), field: "tool", value: (r) => r.tool },
	// The account too: two people can share a full name.
	{ key: "user", label: __("Who"), field: "user", value: (r) => whoLabel(r) },
	{ key: "source", label: __("Source"), field: "source", value: (r) => sourceLabel(r.source) },
]

// --- an entry (board 95) ------------------------------------------------------------------------------------------
/** "Confirmed · OK", "Denied · Role cannot approve". */
export function outcomeText(e: Pick<AuditEntry, "mode" | "replayed" | "outcome">): string {
	return `${modeLabel(e)} · ${e.outcome}`
}

/** A read, a write that needs confirming, or a preview of one. */
export function kindText(e: Pick<AuditRow, "read_only" | "dry_run">): string {
	if (e.read_only) return __("Read")
	return e.dry_run ? __("Write · preview only") : __("Write · needs confirmation")
}

/** A field name as a label: "assigned_carrier" → "Assigned Carrier". */
export function fieldLabel(field: string | undefined): string {
	if (!field) return "—"
	return field
		.split("_")
		.filter(Boolean)
		.map((w) => w[0].toUpperCase() + w.slice(1))
		.join(" ")
}

/** A value in What Changed: empty shows as a dash, anything not text as JSON. */
export function changeValue(value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	if (typeof value === "string") return value
	if (typeof value === "number" || typeof value === "boolean") return String(value)
	return JSON.stringify(value)
}

/** Arguments or a result as formatted JSON; nothing kept says so. */
export function jsonText(value: unknown): string | null {
	if (value === null || value === undefined || value === "") return null
	if (typeof value === "string") {
		try {
			return JSON.stringify(JSON.parse(value), null, 2)
		} catch {
			return value
		}
	}
	return JSON.stringify(value, null, 2)
}

/** One step of the preview-then-confirm chain, in board 95's words. */
export function stepText(r: Pick<AuditRow, "mode" | "dry_run" | "replayed" | "status">): string {
	if (r.mode === "Denied" || r.mode === "Error") return __("dry_run: {0} · refused", [String(r.dry_run)])
	if (r.mode === "Read") return __("read only")
	if (r.dry_run) return __("dry_run: true · nothing saved")
	return r.replayed ? __("dry_run: false · replayed, not saved again") : __("dry_run: false · saved")
}

// The screen that shows a record, for the record link. A DocType without one shows its number only.
const RECORD_PATHS: Record<string, string> = {
	"Load Order": "/loads/",
	Claim: "/claims/",
	Quote: "/quotes/",
	"Shipment Order": "/shipments/",
	"EDI Message": "/edi/",
	"Freight Bill": "/freight-bills/",
	"Rate Sheet": "/rate-sheets/",
	"Vecto Tool Call": "/ai-audit-log/",
}
// These screens take the record's ID, not its number.
const RECORD_PATHS_BY_ID: Record<string, string> = {
	Carrier: "/carriers/",
	Shipper: "/customers/",
	"TMS Location": "/facilities/",
}
export function recordPath(record: AuditRecord | null): string | null {
	if (!record?.doctype) return null
	const byId = RECORD_PATHS_BY_ID[record.doctype]
	if (byId) return record.name ? `${byId}${encodeURIComponent(record.name)}` : null
	const base = RECORD_PATHS[record.doctype]
	return base && record.title ? `${base}${encodeURIComponent(record.title)}` : null
}

/** "Load L-00042 · from the confirmed call". */
export function changesCaption(e: Pick<AuditRow, "record" | "dry_run">): string {
	const where = e.dry_run ? __("from the preview, nothing saved") : __("from the confirmed call")
	if (!e.record?.title) return where
	const kind = e.record.doctype ? __(e.record.doctype) : ""
	return `${kind ? `${kind} ` : ""}${e.record.title} · ${where}`
}

/** Pages of the whole view for Export Log: at most this many rows. */
export const EXPORT_CAP = 2000

/** The view's order for Export Log: Group By sorts its field first, as the list does. */
export function exportSort(
	groupField: string | undefined,
	sort: { field: string; dir: string }[],
): { field: string; dir: string }[] {
	return [
		...(groupField ? [{ field: groupField, dir: "asc" }] : []),
		...sort.filter((s) => s.field !== groupField),
	]
}

/** Export Log's search: the one the table shows (the link's `q`, set on Enter), not text typed since. */
export function exportArgs(o: {
	applied: unknown
	view: AuditView
	filters: Condition[]
	groupField: string | undefined
	sort: { field: string; dir: string }[]
}): Record<string, unknown> {
	const sort = exportSort(o.groupField, o.sort)
	return {
		query: typeof o.applied === "string" ? o.applied : "",
		...auditSearchArgs(o.view, o.filters),
		sort: sort.length ? sort : undefined,
	}
}

export type AuditPage = { items: AuditRow[]; next_cursor: string | null; has_more: boolean }
/** Every page of the view, up to `cap` rows, each after the first asked for with the previous page's cursor (one
 * snapshot of the log). `capped` says rows were left out. */
export async function collectView(
	page: (cursor: string | null) => Promise<AuditPage>,
	cap = EXPORT_CAP,
): Promise<{ rows: AuditRow[]; capped: boolean }> {
	const rows: AuditRow[] = []
	let cursor: string | null = null
	let more = true
	while (more && rows.length < cap) {
		const got: AuditPage = await page(cursor)
		rows.push(...got.items)
		cursor = got.next_cursor
		more = got.has_more && !!cursor
	}
	return { rows: rows.slice(0, cap), capped: more || rows.length > cap }
}
