// EDI (brief 0047 part 2, boards 90–93): the messages list, a message and its 990, and Trading Partners. Pure logic
// only; the server reads the X12, checks it and says what the user may do (services/edi.py).
import type { Column } from "@/list/columns"
import { formatStamp } from "@/list/format"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import type { Tone } from "@/list/tones"
import { __ } from "@/translate"

// Fixed protocol states, not configurable vocabulary: they follow the X12 exchange (DECISION_LOG 2026-12-30).
export type EdiStatus =
	"Received" | "Parsed" | "Needs Response" | "Error" | "Queued" | "Sent" | "Acknowledged" | "Rejected"
export const EDI_STATUSES: EdiStatus[] = [
	"Received",
	"Parsed",
	"Needs Response",
	"Error",
	"Queued",
	"Sent",
	"Acknowledged",
	"Rejected",
]
export const EDI_SETS = ["204", "990", "214", "210", "997"] as const

const STATUS_TONE: Record<EdiStatus, Tone> = {
	Received: "neutral",
	Parsed: "info",
	"Needs Response": "warning",
	Error: "danger",
	Queued: "neutral",
	Sent: "info",
	Acknowledged: "success",
	Rejected: "danger",
}
export function ediTone(row: { status: string | null }): Tone {
	return STATUS_TONE[row.status as EdiStatus] ?? "neutral"
}

export type EdiRow = {
	name: string
	message_number: string
	status: EdiStatus
	partner: string | null
	partner_name: string | null
	direction: "In" | "Out"
	x12_set: string | null
	set_label: string | null
	shipment_id: string | null
	shipment_order: string | null
	shipment_number: string | null
	load_order: string | null
	load_number: string | null
	ack_status: string | null
	due_at: string | null
	time: string | null
	modified: string | null
	url: string | null
}

export type ParsedField = { key: string; label: string; value: string | number | null; ref: string | null }
export type EdiCheck = { name: string; ok: boolean; text: string }

/** Board 91's check names; an unknown one shows as sent. */
export function checkLabel(c: Pick<EdiCheck, "name">): string {
	return (
		{
			envelope: __("Envelope and control numbers"),
			addresses: __("Addresses"),
			duplicate: __("Duplicate check"),
			required: __("Required fields"),
			order: __("Shipment Order"),
		}[c.name] ?? c.name
	)
}
export type EdiPartner = {
	name: string
	partner_name: string
	shipper: string | null
	shipper_name: string | null
	is_active: 0 | 1
	usage: "Production" | "Test"
	isa_qualifier: string
	isa_id: string
	gs_id: string | null
	receives_204: 0 | 1
	sends_990: 0 | 1
	sends_214: 0 | 1
	sends_210: 0 | 1
	default_equipment: string | null
	respond_within_hours: number | null
	notes: string | null
	documents: string[]
	modified: string | null
}
export type EdiMessage = EdiRow & {
	raw: string | null
	st_control: string | null
	gs_control: string | null
	parsed: ParsedField[]
	checks: EdiCheck[]
	error: string | null
	channel: string | null
	sent_at: string | null
	attempts: number
	replies: EdiRow[]
	partner_detail: EdiPartner | null
	can_respond: boolean
	can_reprocess: boolean
}

// --- list (board 90) ----------------------------------------------------------------------------------------------
export const EDI_LIST_PAGE = "edi"
const ID = "vecto.edi.list."
export const EDI_PINNED = [`${ID}message`]
export const EDI_HIDDEN: string[] = []

/** The order or load a message is about: the load once there is one (214, 210), else the order. */
export function recordOf(r: Pick<EdiRow, "load_number" | "shipment_number">): string {
	return r.load_number || r.shipment_number || "—"
}

export function ediColumns(): Column<EdiRow>[] {
	return [
		{
			key: `${ID}message`,
			label: __("Message"),
			width: 110,
			kind: "id",
			sortField: "message_number",
			value: (r) => r.message_number,
		},
		{
			key: `${ID}status`,
			label: __("Status"),
			width: 140,
			kind: "badge",
			sortField: "status",
			value: (r) => __(r.status),
			tone: ediTone,
		},
		{
			key: `${ID}partner`,
			label: __("Partner"),
			width: 170,
			kind: "text",
			sortField: "partner",
			value: (r) => r.partner_name,
		},
		{
			key: `${ID}type`,
			label: __("Type"),
			width: 150,
			kind: "text",
			sortField: "x12_set",
			value: (r) => r.set_label || r.x12_set || __("Unsupported"),
		},
		{
			key: `${ID}direction`,
			label: __("Direction"),
			width: 90,
			kind: "text",
			sortField: "direction",
			value: (r) => (r.direction === "In" ? __("In") : __("Out")),
		},
		{ key: `${ID}record`, label: __("Order or Load"), width: 120, kind: "mono", value: recordOf },
		{
			key: `${ID}time`,
			label: __("Time"),
			width: 130,
			kind: "text",
			sortField: "creation",
			value: (r) => formatStamp(r.time),
		},
		{
			key: `${ID}ack`,
			label: __("Acknowledgement"),
			width: 150,
			kind: "text",
			value: (r) => ackText(r),
		},
	]
}

/** Where the 997 stands, in the board's words: "997 sent", "997 received", "Waiting for 997". */
export function ackText(r: Pick<EdiRow, "ack_status">): string {
	return r.ack_status ? __(r.ack_status) : "—"
}

export type EdiView = "attention" | "all" | "in" | "out"
export const EDI_VIEWS: EdiView[] = ["attention", "all", "in", "out"]
export function viewLabel(view: EdiView): string {
	return {
		attention: __("Needs Attention"),
		all: __("All Messages"),
		in: __("Inbound"),
		out: __("Outbound"),
	}[view]
}
export function parseView(value: unknown): EdiView {
	return EDI_VIEWS.includes(value as EdiView) ? (value as EdiView) : "attention"
}

export function ediFilterFields(): FilterField[] {
	return [
		{
			key: "status",
			label: __("Status"),
			ops: ["Is"],
			input: {
				kind: "select",
				options: [...EDI_STATUSES],
				labels: Object.fromEntries(EDI_STATUSES.map((x) => [x, __(x)])),
			},
		},
		{
			key: "partner",
			label: __("Partner"),
			ops: ["Is"],
			input: { kind: "link", doctype: "EDI Partner", titleField: "partner_name" },
		},
		{
			key: "x12_set",
			label: __("Type"),
			ops: ["Is"],
			input: { kind: "select", options: [...EDI_SETS] },
		},
	]
}

/** Search arguments for `vecto.api.edi.search`; incomplete conditions are ignored. */
export function ediSearchArgs(view: EdiView, conditions: Condition[]): Record<string, unknown> {
	const args: Record<string, unknown> = { view }
	for (const c of conditions.filter(isComplete)) {
		if (c.field === "status" || c.field === "partner" || c.field === "x12_set") args[c.field] = c.value
	}
	return args
}

export const EDI_SORTS: { field: string; label: string }[] = [
	{ field: "message_number", label: __("Message") },
	{ field: "status", label: __("Status") },
	{ field: "partner", label: __("Partner") },
	{ field: "x12_set", label: __("Type") },
	{ field: "direction", label: __("Direction") },
	{ field: "creation", label: __("Time") },
]
export type EdiGroup = { key: string; label: string; field: string; value: (r: EdiRow) => string }
export const EDI_GROUPS: EdiGroup[] = [
	{ key: "status", label: __("Status"), field: "status", value: (r) => __(r.status) },
	{ key: "partner", label: __("Partner"), field: "partner", value: (r) => r.partner_name || "—" },
	{ key: "type", label: __("Type"), field: "x12_set", value: (r) => r.set_label || r.x12_set || "—" },
]

// --- a message (boards 91–93) -------------------------------------------------------------------------------------
/** The segments of the raw interchange, one per line, as the partner sent them (the terminator kept). */
export function segments(raw: string | null): string[] {
	if (!raw) return []
	// ISA is fixed width: its 106th character is the segment terminator.
	const term = raw.startsWith("ISA") && raw.length > 105 ? raw[105] : "~"
	return raw
		.split(term)
		.map((s) => s.replace(/^[\r\n]+/, ""))
		.filter((s) => s.trim())
		.map((s) => s + term)
}

const ENVELOPE = new Set(["ISA", "GS", "GE", "IEA"])

/** The lines a parsed field's segment reference points to: "N4", "S5 2", "N1/N4", "AT8 at S5 2"… Each name in the
 * reference marks the first line with that tag at or after the stop it names (S5 n), or anywhere without one. An
 * interchange can hold several sets: with `st` (the message's ST02) only that ST…SE is searched, the envelope
 * excepted. With `value`, a line that holds it wins over the first with the tag (an L11 PO after another L11). */
export function linesFor(
	ref: string | null,
	lines: string[],
	opts: { st?: string | null; gs?: string | null; value?: unknown } = {},
): number[] {
	if (!ref || ref === "—") return []
	// The ISA's fourth character is the element separator; "*" is only the usual one.
	const sep = lines[0]?.startsWith("ISA") && lines[0].length > 3 ? lines[0][3] : "*"
	// segments() keeps each line's terminator (ISA's 106th character, "~" or a newline): take it off, then any line
	// ending the partner added after it.
	const term = lines[0]?.startsWith("ISA") && lines[0].length > 105 ? lines[0][105] : "~"
	const parts = (line: string) =>
		(line.endsWith(term) ? line.slice(0, -term.length) : line).replace(/[\r\n]+$/, "").split(sep)
	const tagOf = (line: string) => parts(line)[0].trim()
	let lo = 0
	let hi = lines.length - 1
	// The message's functional group first (GS06): groups can reuse ST numbers.
	if (opts.gs) {
		const gs = lines.findIndex((l) => tagOf(l) === "GS" && parts(l)[6] === opts.gs)
		if (gs >= 0) {
			const ge = lines.findIndex((l, n) => n > gs && tagOf(l) === "GE")
			lo = gs
			hi = ge >= 0 ? ge : hi
		}
	}
	if (opts.st) {
		const st = lines.findIndex((l, n) => n >= lo && n <= hi && tagOf(l) === "ST" && parts(l)[2] === opts.st)
		if (st >= 0) {
			const se = lines.findIndex((l, n) => n > st && tagOf(l) === "SE")
			lo = st
			hi = se >= 0 ? se : hi
		}
	}
	const inSet = (n: number) => n >= lo && n <= hi
	let from = lo
	let to = hi
	let stopAt = -1
	const stop = ref.match(/S5\s+(\S+)/)
	if (stop) {
		const at = lines.findIndex((l, n) => inSet(n) && tagOf(l) === "S5" && parts(l)[1] === stop[1])
		if (at < 0) return []
		if (/^S5\s/.test(ref.trim())) return [at]
		// Only this stop's segments: up to the next S5 (or the end of the set).
		const next = lines.findIndex((l, n) => n > at && inSet(n) && tagOf(l) === "S5")
		from = at
		to = next >= 0 ? next - 1 : hi
		stopAt = at
	}
	const tags = ref
		.replace(/S5\s+\S+/, "")
		.split(/[\s/]+/)
		// An element position comes off: ISA06 → ISA, L3-12 → L3; N1 and AT8 are tags.
		.map((t) =>
			t.replace(/-\d+$/, "").replace(/^([A-Z][A-Z0-9]{1,2}?)\d{2}$/, (m, tag) => (m.length > 3 ? tag : m)),
		)
		.filter((t) => /^[A-Z][A-Z0-9]{1,2}$/.test(t))
	const want = opts.value === null || opts.value === undefined ? "" : String(opts.value).trim()
	const out: number[] = []
	for (const tag of tags) {
		const ok = (l: string, n: number) =>
			tagOf(l) === tag && (ENVELOPE.has(tag) || (n >= from && n <= to && inSet(n)))
		const holds = want ? lines.findIndex((l, n) => ok(l, n) && parts(l).some((e) => e.trim() === want)) : -1
		const i = holds >= 0 ? holds : lines.findIndex(ok)
		// A segment the stop lacks (a missing N4): its S5, never the next stop's.
		if (i >= 0) out.push(i)
		else if (stopAt >= 0) out.push(stopAt)
	}
	return [...new Set(out)]
}

/** The segment a failed check names, as a reference linesFor reads: "Stop 2: N4 ZIP …" → "N4 at S5 2". */
export function failedRef(checks: EdiCheck[]): string | null {
	for (const c of checks) {
		if (c.ok) continue
		const m = c.text.match(/Stop (\S+?):\s+([A-Z][A-Z0-9]{1,2})\b/)
		if (m) return `${m[2]} at S5 ${m[1]}`
	}
	return null
}

/** The header's Status line: "Parsed · 990 due by 10:12", "Error · not parsed". */
export function statusLine(m: Pick<EdiMessage, "status" | "due_at" | "direction" | "x12_set">): string {
	if (m.status === "Needs Response" && m.due_at)
		return __("Needs Response · 990 due {0}", [formatStamp(m.due_at)])
	if (m.status === "Error" && m.direction === "In") return __("Error · not applied")
	return __(m.status)
}

/** Board 91's line above Parsed Into Vecto: what the message did. */
export function outcomeText(m: EdiMessage): string {
	if (m.status === "Error") return __("Stopped at a check")
	if (m.shipment_number) {
		if (m.x12_set === "204") return __("Shipment Order {0}", [m.shipment_number])
		return m.load_number ? __("Load {0}", [m.load_number]) : __("Shipment Order {0}", [m.shipment_number])
	}
	return ""
}

export function directionText(m: Pick<EdiRow, "direction" | "set_label" | "x12_set">): string {
	const set = m.set_label || m.x12_set || __("Unsupported set")
	return m.direction === "In" ? __("{0} · inbound", [set]) : __("{0} · outbound", [set])
}

/** What Respond With 990 sends: Accept, or Decline with its reason. */
export function respondArgs(
	m: Pick<EdiMessage, "name" | "modified">,
	accept: boolean,
	reason: string,
): Record<string, unknown> {
	const out: Record<string, unknown> = { name: m.name, modified: m.modified, accept }
	if (!accept) out.reason = reason.trim()
	return out
}

/** What Respond With 990 does. A test partner's 204 made no Shipment Order, so its 990 changes none. */
export function respondText(test: boolean, accept: boolean, order: string | null): string {
	const queued = __("The 990 is queued, then marked sent when the connector sends it.")
	if (test)
		return (
			__(
				"This is a test tender: the 990 goes back marked test and no Shipment Order is made, kept or cancelled.",
			) +
			" " +
			queued
		)
	const what = accept
		? __("Accepting keeps Shipment Order {0}.", [order || "—"])
		: __("Declining cancels Shipment Order {0}.", [order || "—"])
	return `${what} ${queued} ${__("A 204 gets one 990.")}`
}

// --- Trading Partners ---------------------------------------------------------------------------------------------
export type PartnerDraft = {
	partner_name: string
	shipper: string
	is_active: boolean
	usage: "Production" | "Test"
	isa_qualifier: string
	isa_id: string
	gs_id: string
	receives_204: boolean
	sends_990: boolean
	sends_214: boolean
	sends_210: boolean
	default_equipment: string
	respond_within_hours: string
	notes: string
}

export function partnerDraft(p: EdiPartner | null): PartnerDraft {
	return {
		partner_name: p?.partner_name ?? "",
		shipper: p?.shipper ?? "",
		is_active: p ? !!p.is_active : true,
		usage: p?.usage ?? "Production",
		isa_qualifier: p?.isa_qualifier ?? "ZZ",
		isa_id: p?.isa_id ?? "",
		gs_id: p?.gs_id ?? "",
		receives_204: p ? !!p.receives_204 : true,
		sends_990: p ? !!p.sends_990 : true,
		sends_214: p ? !!p.sends_214 : true,
		sends_210: p ? !!p.sends_210 : true,
		default_equipment: p?.default_equipment ?? "",
		respond_within_hours: String(p?.respond_within_hours ?? 2),
		notes: p?.notes ?? "",
	}
}

/** The values a save sends: every value for a new partner (Active off included), only what changed otherwise. */
export function partnerValues(p: EdiPartner | null, d: PartnerDraft): Record<string, unknown> {
	const next: Record<string, unknown> = {
		partner_name: d.partner_name.trim(),
		shipper: d.shipper || null,
		is_active: d.is_active ? 1 : 0,
		usage: d.usage,
		isa_qualifier: d.isa_qualifier.trim().toUpperCase(),
		isa_id: d.isa_id.trim().toUpperCase(),
		gs_id: d.gs_id.trim().toUpperCase() || null,
		receives_204: d.receives_204 ? 1 : 0,
		sends_990: d.sends_990 ? 1 : 0,
		sends_214: d.sends_214 ? 1 : 0,
		sends_210: d.sends_210 ? 1 : 0,
		default_equipment: d.default_equipment || null,
		respond_within_hours: Number(d.respond_within_hours || 0),
		notes: d.notes.trim() || null,
	}
	if (!p) return next
	const out: Record<string, unknown> = {}
	for (const [k, v] of Object.entries(next)) {
		const was = (p as unknown as Record<string, unknown>)[k]
		const norm = (x: unknown) => (x === undefined || x === "" ? null : typeof x === "boolean" ? Number(x) : x)
		if (norm(was) !== norm(v)) out[k] = v
	}
	return out
}

/** "204 in · 990 out · 214 out · 210 out", or a dash. */
export function documentsText(p: Pick<EdiPartner, "documents">): string {
	return p.documents.length ? p.documents.map((d) => __(d)).join(" · ") : "—"
}
