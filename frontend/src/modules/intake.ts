// Intake (brief 0046 part 3, board 31): incoming email and uploads, what Vecto AI read from them, the record Vecto
// matched and why, and Confirm per type. The server reads, matches and files (vecto.services.intake); this file
// shapes its answers for the screen.

import type { Tone } from "@/list/tones"
import { __ } from "@/translate"

export type DocumentType = "POD" | "Rate Confirmation" | "Quote Request" | "Carrier Packet" | "Other"
export type IntakeState = "New" | "Read" | "Needs Review" | "Matched" | "Done" | "Not Needed"
export type Confidence = "High" | "Medium" | "Low" | "Entered"
export type IntakeView = "all" | "open" | "done"

// A record an item names. name and title are null when the reader can't open it: the item says only that it exists.
export type IntakeRef = { doctype: string; name: string | null; title: string | null; url: string | null }

export type IntakeItem = {
	name: string
	subject: string | null
	source: "Email" | "Upload"
	state: IntakeState
	document_type: DocumentType | null
	from_address: string | null
	received_at: string | null
	file_count: number
	match: IntakeRef | null
	match_reason: string | null
	result: IntakeRef | null
	modified: string
}

export type IntakeField = {
	key: string
	label?: string
	value: string
	confidence?: Confidence
	source?: string
}

export type IntakeFile = { name: string; file: string; file_name: string; url: string }

export type IntakeDetail = IntakeItem & {
	summary: string | null
	fields: IntakeField[]
	read_error: string | null
	read_truncated: boolean
	body: string
	files: IntakeFile[]
	done_by: string | null
	done_at: string | null
	can_work: boolean
	reading: boolean
	type_fields: Record<string, { key: string; label: string }[]>
}

export type IntakePage = {
	items: IntakeItem[]
	next_cursor: string | null
	open_count: number
	can_work: boolean
	reading: boolean
}

export const VIEWS: { value: IntakeView; label: string }[] = [
	{ value: "all", label: __("All") },
	{ value: "open", label: __("Open") },
	{ value: "done", label: __("Done") },
]

export const DOCUMENT_TYPES: DocumentType[] = [
	"POD",
	"Rate Confirmation",
	"Quote Request",
	"Carrier Packet",
	"Other",
]

/** The type as people say it: a POD is a Proof of Delivery. */
export function typeLabel(type: DocumentType | null | undefined): string {
	if (!type) return __("Not Sorted")
	return type === "POD" ? __("Proof of Delivery") : __(type)
}

export const STATE_TONE: Record<IntakeState, Tone> = {
	New: "neutral",
	Read: "neutral",
	"Needs Review": "warning",
	Matched: "info",
	Done: "success",
	"Not Needed": "neutral",
}

export const CONFIDENCE_TONE: Record<Confidence, Tone> = {
	High: "success",
	Medium: "warning",
	Low: "danger",
	Entered: "neutral",
}

export const CLOSED: IntakeState[] = ["Done", "Not Needed"]

// The record each type is filed on; Other is filed nowhere (the server's MATCH_TARGET).
export const MATCH_TARGET: Partial<Record<DocumentType, "Load Order" | "Shipper" | "Carrier">> = {
	POD: "Load Order",
	"Rate Confirmation": "Load Order",
	"Quote Request": "Shipper",
	"Carrier Packet": "Carrier",
}

// How a record picker shows each target: the field people know it by.
export const TARGET_TITLE: Record<string, string> = {
	"Load Order": "load_number",
	Shipper: "shipper_name",
	Carrier: "carrier_name",
}

export function notThisLabel(type: DocumentType | null): string {
	const target = type ? MATCH_TARGET[type] : undefined
	if (target === "Shipper") return __("Not This Customer")
	if (target === "Carrier") return __("Not This Carrier")
	return __("Not This Load")
}

/** The record a type goes on, for the picker: Load, Customer or Carrier. */
export function targetLabel(type: DocumentType | null): string {
	const target = type ? MATCH_TARGET[type] : undefined
	if (target === "Shipper") return __("Customer")
	if (target === "Carrier") return __("Carrier")
	return __("Load")
}

/** The link that opens the picker when a record is already matched. */
export function changeLabel(type: DocumentType | null): string {
	const target = type ? MATCH_TARGET[type] : undefined
	if (target === "Shipper") return __("Change Customer")
	if (target === "Carrier") return __("Change Carrier")
	return __("Change Load")
}

/** What Confirm does for this type, for its button and the dialog title. */
export function confirmLabel(type: DocumentType | null): string {
	if (type === "Quote Request") return __("Create Draft Quote")
	if (type === "Carrier Packet") return __("Add Carrier Documents")
	return __("Confirm")
}

export function isClosed(item: Pick<IntakeItem, "state">): boolean {
	return CLOSED.includes(item.state)
}

/** Why Confirm can't run yet, or null when it can: the server says the same with its own codes. */
export function confirmBlocker(d: IntakeDetail): string | null {
	if (!d.can_work) return __("You can read Intake but not file it.")
	if (isClosed(d)) return null
	if (!d.document_type) return __("Pick what this is first.")
	if (d.document_type === "Other") return __("An Other document isn't filed anywhere. Mark it Not Needed.")
	if (!d.match?.name) return __("Pick the record it goes on first.")
	return null
}

export type FileKind = "pdf" | "image" | "other"

export function fileKind(file: Pick<IntakeFile, "file_name" | "url">): FileKind {
	const name = (file.file_name || file.url || "").toLowerCase()
	if (name.endsWith(".pdf")) return "pdf"
	if (/\.(png|jpe?g|webp|gif)$/.test(name)) return "image"
	return "other"
}

/** The rows the panel shows for a type: the type's fields in order with what was read, then anything else read. */
export function fieldRows(d: IntakeDetail, type: DocumentType | null = d.document_type): IntakeField[] {
	const read = new Map(d.fields.map((f) => [f.key, f]))
	const keys = (type && d.type_fields[type]) || []
	const rows: IntakeField[] = keys.map((k) => ({
		...read.get(k.key),
		key: k.key,
		label: k.label,
		value: read.get(k.key)?.value ?? "",
	}))
	for (const f of d.fields) if (!keys.some((k) => k.key === f.key)) rows.push(f)
	return rows
}

/** The fields to send to edit: only values the person changed; an empty value removes one. */
export function changedFields(
	d: IntakeDetail,
	draft: Record<string, string>,
): { key: string; value: string }[] {
	const now = new Map(d.fields.map((f) => [f.key, f.value ?? ""]))
	return Object.entries(draft)
		.filter(([key, value]) => (value ?? "").trim() !== (now.get(key) ?? "").trim())
		.map(([key, value]) => ({ key, value: (value ?? "").trim() }))
}

export function draftFrom(
	d: IntakeDetail,
	type: DocumentType | null = d.document_type,
): Record<string, string> {
	return Object.fromEntries(fieldRows(d, type).map((f) => [f.key, f.value ?? ""]))
}

export type PacketRow = { file: string; file_name: string; document_type: string; expiry_date: string }

export function packetRows(d: IntakeDetail, current: PacketRow[] = []): PacketRow[] {
	return d.files.map(
		(f) =>
			current.find((r) => r.file === f.name) ?? {
				file: f.name,
				file_name: f.file_name,
				document_type: "",
				expiry_date: "",
			},
	)
}

// A quote request's places: a quote needs both, and Vecto doesn't guess them from text (the server's _quote_defaults).
export type QuotePlaces = { origin: string; destination: string }

/** Confirm's values: a Carrier Packet sends a document type per file, a Quote Request its places; the server fills
 * the rest from the item. */
export function confirmValues(
	d: IntakeDetail,
	packet: PacketRow[],
	places: QuotePlaces = { origin: "", destination: "" },
): Record<string, unknown> | undefined {
	if (d.document_type === "Quote Request")
		return { origin: places.origin || null, destination: places.destination || null }
	if (d.document_type !== "Carrier Packet") return undefined
	return {
		documents: packet.map((r) => ({
			file: r.file,
			document_type: r.document_type || null,
			expiry_date: r.expiry_date || null,
		})),
	}
}

export function searchArgs(view: IntakeView, query: string, cursor?: string | null): Record<string, unknown> {
	const args: Record<string, unknown> = { view, limit: 20 }
	if (query.trim()) args.query = query.trim()
	if (cursor) args.cursor = cursor
	return args
}

/** After a refresh, keep the open item when it's still on the page; otherwise the first one. */
export function keepSelection(page: IntakePage, current: string | null): string | null {
	if (current && page.items.some((i) => i.name === current)) return current
	return page.items[0]?.name ?? null
}

/** A live refresh waits while a dialog is open, an edit is open, or a record picked isn't matched yet. */
export function holdRefresh(state: { dialog: boolean; editing: boolean; picked: boolean }): boolean {
	return state.dialog || state.editing || state.picked
}

/** "dispatch@ridgeline.example · 10:14 · 1 PDF" under the subject. */
export function fileSummary(files: IntakeFile[]): string {
	if (!files.length) return __("No files")
	const pdfs = files.filter((f) => fileKind(f) === "pdf").length
	if (pdfs === files.length) return pdfs === 1 ? __("1 PDF") : __("{0} PDFs", [pdfs])
	return files.length === 1 ? __("1 file") : __("{0} files", [files.length])
}
