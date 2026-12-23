// Load Form editing (brief 0013 part 3): a draft of the editable fields, the changes it makes, and Save.
// Save previews with vecto.api.load.update (dry run), then commits with one idempotency key created with the
// preview, so a double click or a retry saves once. The server decides what is allowed (ADR-0009).
import { reactive } from "vue"
import { ApiError, post, type VectoError } from "@/api"
import type { LoadSummary } from "@/types"

export const DETAIL_FIELDS = [
	"shipper",
	"po_number",
	"load_type",
	"commodity",
	"weight",
	"pieces",
	"dispatcher",
	"equipment_type",
	"miles",
	"currency",
] as const
export type DetailField = (typeof DETAIL_FIELDS)[number]

export const STOP_FIELDS = [
	"stop_type",
	"location",
	"window_start",
	"window_end",
	"contact_name",
	"contact_phone",
	"appointment_status",
	"instructions",
] as const

export type DraftStop = { name?: string; key: string } & Record<(typeof STOP_FIELDS)[number], string | null>
export type Draft = { fields: Record<DetailField, string | number | null>; stops: DraftStop[] }
// Display names for link values, so pickers and the preview show titles, not IDs.
export type Titles = Record<string, string>

let keySeq = 0
const rowKey = () => `row-${++keySeq}`

export function draftFrom(load: LoadSummary): Draft {
	const fields = Object.fromEntries(
		DETAIL_FIELDS.map((f) => [f, (load as unknown as Record<string, string | number | null>)[f] ?? null]),
	) as Draft["fields"]
	const stops = load.stops.map((s) => ({
		name: s.name,
		key: s.name,
		...(Object.fromEntries(
			STOP_FIELDS.map((f) => [f, (s as unknown as Record<string, string | null>)[f] ?? null]),
		) as Record<(typeof STOP_FIELDS)[number], string | null>),
	}))
	return { fields, stops }
}

export function newStop(stopType = "Delivery"): DraftStop {
	const stop = Object.fromEntries(STOP_FIELDS.map((f) => [f, null])) as unknown as DraftStop
	return { ...stop, key: rowKey(), stop_type: stopType }
}

function same(a: unknown, b: unknown): boolean {
	const norm = (v: unknown) => (v === "" || v === undefined ? null : typeof v === "number" ? String(v) : v)
	return norm(a) === norm(b)
}

function stopPayload(s: DraftStop) {
	const out: Record<string, string | null> = {}
	if (s.name) out.name = s.name
	for (const f of STOP_FIELDS) out[f] = s[f] === "" ? null : s[f]
	return out
}

/** The `changes` argument for vecto.api.load.update: changed fields, and all stops when any stop changed. */
export function changesBetween(original: Draft, draft: Draft): Record<string, unknown> {
	const changes: Record<string, unknown> = {}
	for (const f of DETAIL_FIELDS) {
		if (!same(original.fields[f], draft.fields[f]))
			changes[f] = draft.fields[f] === "" ? null : draft.fields[f]
	}
	const stopsChanged =
		original.stops.length !== draft.stops.length ||
		draft.stops.some(
			(s, i) =>
				s.name !== original.stops[i]?.name || STOP_FIELDS.some((f) => !same(s[f], original.stops[i][f])),
		)
	if (stopsChanged) changes.stops = draft.stops.map(stopPayload)
	return changes
}

export type PreviewChange = {
	doctype: string
	name: string | null
	field: string
	from: unknown
	to: unknown
}
export type UpdateResult = {
	ok: boolean
	dry_run: boolean
	replayed: boolean
	load?: string
	customer?: string
	modified: string
	preview: { changes: PreviewChange[] } | null
	// Warn only (brief 0035): a stop when its facility is closed. The save still goes ahead.
	warnings?: { code: string; message: string; hint?: string | null; field?: string | null }[]
}
export type FieldError = VectoError & { field?: string | null }

export function createLoadSave(load: string, send: typeof post = post) {
	return createRecordSave("vecto.api.load.update", { load }, "LOAD_CHANGED", send)
}

/** Save with a preview for any record tool that takes `changes`, `modified`, `dry_run` and an idempotency key
 * (vecto.api.load.update, vecto.api.customer.update). `conflictCode` is the tool's stale-form error. */
export function createRecordSave(
	method: string,
	target: Record<string, string>,
	conflictCode: string,
	send: typeof post = post,
) {
	const state = reactive({
		step: "idle" as "idle" | "preview" | "done",
		busy: false,
		changes: {} as Record<string, unknown>,
		preview: null as UpdateResult | null,
		result: null as UpdateResult | null,
		errors: [] as FieldError[], // field errors and anything else the server refused
		conflict: false, // the stale-form code: someone saved after this form was loaded
		key: "",
	})

	function fail(e: unknown) {
		const errors =
			e instanceof ApiError ? (e.errors as FieldError[]) : [{ code: "ERROR", message: String(e) }]
		state.conflict = errors.some((x) => x.code === conflictCode)
		state.errors = state.conflict ? [] : errors
		state.step = "idle"
	}

	async function runPreview(changes: Record<string, unknown>, modified: string) {
		if (state.busy) return
		state.busy = true
		state.errors = []
		state.conflict = false
		try {
			state.preview = await send<UpdateResult>(method, {
				...target,
				changes,
				modified,
				dry_run: true,
			})
			state.changes = changes
			state.key = newKey()
			state.step = "preview"
		} catch (e) {
			fail(e)
		} finally {
			state.busy = false
		}
	}

	async function confirm(modified: string) {
		if (state.busy || !state.key) return
		state.busy = true
		try {
			state.result = await send<UpdateResult>(method, {
				...target,
				changes: state.changes,
				modified,
				dry_run: false,
				idempotency_key: state.key,
			})
			state.step = "done"
		} catch (e) {
			fail(e)
		} finally {
			state.busy = false
		}
	}

	function reset() {
		Object.assign(state, { step: "idle", preview: null, result: null, errors: [], conflict: false, key: "" })
	}

	return { state, runPreview, confirm, reset }
}

/** Server errors by field path ("po_number", "stops.2.window_end"), for messages beside the fields. */
export function errorsByField(errors: FieldError[]): Record<string, string> {
	const out: Record<string, string> = {}
	for (const e of errors) if (e.field) out[e.field] = e.message
	return out
}

function newKey(): string {
	return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`
}

/** The load number to show in the address when a load was opened by its ID (a notification, a Desk link), so the
 * breadcrumb and a copied link read "L-00042". Null when the address already has it, or the load has no number. */
export function loadNumberRef(ref: string, load: Pick<LoadSummary, "name" | "load_number">): string | null {
	return load.load_number && ref !== load.load_number ? load.load_number : null
}

/** Record Actual Time's arguments: only the times that differ from the stored ones (brief 0035). Resending an
 *  unchanged arrival would read it again, and one in the repeated daylight-saving hour can't be read back. */
export function changedStopTimes(
	edit: { actual: string; departure: string },
	stored: { actual: string; departure: string },
): { actual?: string; departure?: string } {
	return {
		actual: edit.actual && edit.actual !== stored.actual ? edit.actual : undefined,
		departure: edit.departure && edit.departure !== stored.departure ? edit.departure : undefined,
	}
}
