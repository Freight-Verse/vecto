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

const PLACE_AND_TIME = ["location", "window_start", "window_end"] as const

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

/** A fresh draft with this user's unsaved edits on it (the changes from `before` to `kept`): detail fields as edited,
 * stops merged stop by stop. With no edits (or no earlier draft) it's the fresh draft. After a save, the saved changes
 * already match the fresh load, so only edits typed since stay. */
export function withEdits(before: Draft | null, kept: Draft | null, fresh: Draft): Draft {
	if (!before || !kept) return fresh
	const pending = changesBetween(before, kept)
	for (const [field, value] of Object.entries(pending)) {
		// Stop by stop: a stop someone else added or changed meanwhile isn't overwritten by the old list.
		if (field === "stops") fresh.stops = mergeStops(before.stops, kept.stops, fresh.stops)
		else (fresh.fields as Record<string, unknown>)[field] = value
	}
	return fresh
}

/** Inputs after a refresh: each takes the new saved value only when this user hasn't changed it from the value it
 * started from (`saved`, null on the first load); an input they changed keeps their value. */
export function refreshedInputs<T extends Record<string, string | null>>(
	current: T,
	saved: T | null,
	next: T,
): { values: T; kept: (keyof T)[] } {
	const values = { ...next }
	const kept: (keyof T)[] = []
	if (saved)
		for (const f of Object.keys(next) as (keyof T)[])
			if ((current[f] ?? null) !== (saved[f] ?? null)) {
				values[f] = current[f]
				kept.push(f)
			}
	return { values, kept }
}

/** The stops after a refresh that keeps unsaved edits: the fresh stops, with this user's edits applied stop by stop.
 * A stop someone else added stays, one they removed stays removed (unless this user edited it: then it's kept as
 * edited, a new row), one this user removed stays removed, and this user's new stops keep their place. The order is
 * the fresh one, unless this user reordered the stops: then theirs, with others' new stops at the end. */
export function mergeStops(original: DraftStop[], kept: DraftStop[], fresh: DraftStop[]): DraftStop[] {
	// After a save: the new stops it sent are in the fresh load under their new names. Each is matched to a fresh stop
	// with the same values (a stop someone else added meanwhile doesn't shift them) and named here too, so edits made
	// to it since, or its removal, carry over like any stop's.
	const known = new Set(original.map((s) => s.name).filter(Boolean))
	const unclaimed = fresh.filter((s) => s.name && !known.has(s.name))
	const named = new Map<string, string>()
	for (const s of original.filter((x) => !x.name)) {
		const i = unclaimed.findIndex((f) => STOP_FIELDS.every((field) => same(f[field], s[field])))
		if (i >= 0) named.set(s.key, unclaimed.splice(i, 1)[0].name as string)
	}
	if (named.size) {
		original = original.map((s) => (named.has(s.key) ? { ...s, name: named.get(s.key) } : s))
		kept = kept.map((s) => (!s.name && named.has(s.key) ? { ...s, name: named.get(s.key) } : s))
	}
	const before = new Map(original.filter((s) => s.name).map((s) => [s.name as string, s]))
	const mine = new Map(kept.filter((s) => s.name).map((s) => [s.name as string, s]))
	const edited = (k: DraftStop) => {
		const o = k.name ? before.get(k.name) : undefined
		return !o || STOP_FIELDS.some((f) => !same(k[f], o[f]))
	}
	const apply = (f: DraftStop): DraftStop => {
		const k = f.name ? mine.get(f.name) : undefined
		const o = f.name ? before.get(f.name) : undefined
		if (!k || !o) return f
		const out = { ...f }
		for (const field of STOP_FIELDS) if (!same(k[field], o[field])) out[field] = k[field]
		// A window is in its facility's local time: if this user changed the location or the window, all three come
		// from their version, so a facility someone else picked isn't paired with times typed for another zone.
		if (PLACE_AND_TIME.some((field) => !same(k[field], o[field])))
			for (const field of PLACE_AND_TIME) out[field] = k[field]
		return out
	}
	const freshNames = new Set(fresh.map((s) => s.name))
	// Removed by this user: in the original, not in what they kept.
	const removedByMe = new Set([...before.keys()].filter((n) => !mine.has(n)))
	const merged = new Map<string, DraftStop>()
	for (const f of fresh) if (!f.name || !removedByMe.has(f.name)) merged.set(f.key, apply(f))
	// A new stop that was in `original` (the draft a save sent) was saved: the fresh load has it, with its name.
	const sentNew = new Set(original.filter((s) => !s.name).map((s) => s.key))
	for (const k of kept) {
		if (!k.name && sentNew.has(k.key)) {
			// Saved, but its saved row couldn't be told apart (someone changed it since): kept only if edited since,
			// as a new stop, so an edit isn't lost silently.
			const sentRow = original.find((s) => s.key === k.key)
			if (sentRow && STOP_FIELDS.some((f) => !same(k[f], sentRow[f]))) merged.set(k.key, k)
			continue
		}
		if (!k.name)
			merged.set(k.key, k) // this user's new stop
		// Removed by someone else but edited here: kept as edited, as a new stop.
		else if (!freshNames.has(k.name) && edited(k)) merged.set(k.key, { ...k, name: undefined })
	}
	const origOrder = original.map((s) => s.name).filter((n) => n && mine.has(n))
	const myOrder = kept.map((s) => s.name).filter((n) => n && before.has(n))
	const reordered = origOrder.join("|") !== myOrder.join("|")
	let out: DraftStop[]
	if (reordered) {
		const byName = new Map([...merged.values()].filter((s) => s.name).map((s) => [s.name as string, s]))
		out = kept.flatMap((k) => (k.name && byName.has(k.name) ? [byName.get(k.name)!] : []))
		for (const s of merged.values()) if (!out.includes(s) && s.name) out.push(s)
	} else out = [...merged.values()].filter((s) => s.name)
	// This user's new stops (and the edited ones someone else removed), each after the stop it followed in their list
	// (first, if none did), so a stop someone else inserted earlier doesn't move it.
	let after: DraftStop | null = null
	for (const k of kept) {
		const row = merged.get(k.key)
		if (row && !row.name) {
			const at = after ? out.indexOf(after) + 1 : 0
			out.splice(at, 0, row)
			after = row
		} else if (k.name) after = out.find((s) => s.name === k.name) ?? after
	}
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
			// The preview carries the key its confirm will use, so the audit can show them as one (brief 0048).
			const key = newKey()
			state.preview = await send<UpdateResult>(method, {
				...target,
				changes,
				modified,
				dry_run: true,
				idempotency_key: key,
			})
			state.changes = changes
			state.key = key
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
