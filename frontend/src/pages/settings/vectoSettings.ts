import { __ } from "@/translate"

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
	/** The Flow Models the Intake Model may be (brief 0046). */
	ai_models: IntakeModel[] | null
	/** Whether the saved Intake Model is on (whoever may use it). */
	intake_model_ready: boolean
	/** Why reading is on but Intake reads nothing (a provider or endpoint changed since), else null. */
	intake_paused: string | null
	/** Where chats could go now, for a TMS Admin turning chat on (brief 0049); null for others. */
	chat_destinations: ChatDestination[] | null
}
export type ChatDestination = { destination: string; provider: string; endpoint: string; models: string[] }
/** A Flow Model the Intake Model may be, and where it sends documents (endpoint empty: the provider's own). */
export type IntakeModel = {
	name: string
	model_id: string
	provider: string
	endpoint: string
	destination: string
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

/** Every value of a record being created, booleans as 0/1 and empty text left out, so a value that matches no
 * baseline (Active off, where the DocType's default is on) is still sent. */
export function newValues(draft: Record<string, string | number | boolean | null>): Record<string, unknown> {
	const out: Record<string, unknown> = {}
	for (const [field, value] of Object.entries(draft)) {
		const v = typeof value === "string" ? value.trim() : value
		if (v === "" || v === null) continue
		out[field] = typeof v === "boolean" ? (v ? 1 : 0) : v
	}
	return out
}

/** The Margin Bands bar's scale: 0–40% for usual brokerage margins, growing to 60, 80 or 100% so a higher limit
 * still shows where its band starts. Ticks every 10% up to 40, then every 20%. */
export function bandScale(low: number, good: number): { max: number; ticks: number[] } {
	const top = Math.max(low, good, 0)
	const max = [40, 60, 80, 100].find((m) => top <= m * 0.8) ?? 100
	const step = max === 40 ? 10 : 20
	return { max, ticks: Array.from({ length: max / step + 1 }, (_, i) => i * step) }
}

/** The markup that a margin on the sell price equals: margin ÷ (100 − margin). 15% margin is 17.6% markup.
 * None at 100% or more (no carrier cost). */
export function markupOf(margin: number): number | null {
	if (!Number.isFinite(margin) || margin >= 100) return null
	return Math.round((margin / (100 - margin)) * 1000) / 10
}

// Select options can't be empty: "No Model" stands for an unset Intake Model.
export const NO_MODEL = "__none__"

/** The Intake Model choices: No Model, the Flow Models this admin may pick, and the stored model when it isn't one
 * of them, so the screen matches what's saved: marked Off only when the server says it's off (it may just be a model
 * this admin may not use). Without a list (people who can't change settings get none) only the stored value shows. */
export function intakeModelOptions(
	models: { name: string }[] | null,
	current: string | null,
	currentReady = false,
): { label: string; value: string }[] {
	if (models === null)
		return [current ? { label: current, value: current } : { label: __("No Model"), value: NO_MODEL }]
	const out = [
		{ label: __("No Model"), value: NO_MODEL },
		...models.map((m) => ({ label: m.name, value: m.name })),
	]
	if (current && !models.some((m) => m.name === current)) {
		out.push({ label: currentReady ? current : __("{0} (Off)", [current]), value: current })
	}
	return out
}

/** Where the picked model sends documents, in words, or null when it isn't in the list. */
export function intakeDestinationText(models: IntakeModel[] | null, model: string | null): string | null {
	const m = models?.find((x) => x.name === model)
	if (!m) return null
	return m.endpoint
		? __("Sends documents to {0} at {1}.", [m.provider, m.endpoint])
		: __("Sends documents to {0}, at its own endpoint.", [m.provider])
}

/** Turning reading on agrees to where the picked model sends documents, as shown: the save carries it, and the
 * server refuses it if that changed since. */
export function withIntakeDestination(
	out: Record<string, unknown>,
	stored: Record<string, string | number | null>,
	models: IntakeModel[] | null,
	model: string | null,
): Record<string, unknown> {
	if (Number(out.intake_reads_documents) !== 1 || Number(stored.intake_reads_documents)) return out
	const m = models?.find((x) => x.name === model)
	return m ? { ...out, intake_destination: m.destination } : out
}

/** Where chats go, one line per provider and endpoint. */
export function chatDestinationLines(destinations: ChatDestination[] | null): string[] {
	return (destinations ?? []).map((d) =>
		d.endpoint
			? __("{0} at {1}: {2}", [d.provider, d.endpoint, d.models.join(", ")])
			: __("{0}, at its own endpoint: {1}", [d.provider, d.models.join(", ")]),
	)
}

/** Turning chat on agrees to every destination shown: the save carries them, and the server refuses it if they
 * changed since. */
export function withChatDestinations(
	out: Record<string, unknown>,
	stored: Record<string, string | number | null>,
	destinations: ChatDestination[] | null,
): Record<string, unknown> {
	if (Number(out.chat_sends_data) !== 1 || Number(stored.chat_sends_data)) return out
	return destinations ? { ...out, chat_destinations: destinations.map((d) => d.destination) } : out
}
