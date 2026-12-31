// Settings → AI Models (brief 0050 part 1, boards 125, 179, 183, 184): the shapes vecto.api.ai_models returns and the
// small rules the page and the Connect dialog share. No Vue here, so it is tested on its own.
import { __ } from "@/translate"

export type ProviderKind = "anthropic" | "openai" | "openai_compatible"
export type ProviderState = "connected" | "no_key" | "off" | "not_set_up" | "elsewhere"

export type AiProvider = {
	kind: ProviderKind
	label: string
	api: string
	provider: string | null
	state: ProviderState
	key_set: boolean
	key_last4: string | null
	base_url: string
	active_models: number
	models: number
}

export type AiModel = {
	name: string
	title: string
	flow_title: string
	provider: string | null
	provider_label: string
	kind: ProviderKind | null
	model_id: string
	tag: string
	note: string
	roles: string[]
	default_for: string[]
	enabled: boolean
	reads_files: boolean
	sort_order: number
	ready: boolean
	version: string
}

export type AiModelsData = {
	providers: AiProvider[]
	models: AiModel[]
	defaults: {
		chat_model: string | null
		chat_on_failure: string
		chat_let_choose: number
		chat_max_tool_calls: number
		chat_daily_tokens: number
	}
	on_failure_options: string[]
	roles: string[]
	chat_on: boolean
	personal: PersonalKeys
	modified: string
}

// Board 125's Personal Keys (brief 0050 part 2).
export type PersonalKeys = {
	on: boolean
	roles: string[]
	on_failure: string
	on_failure_options: string[]
	people: number
}

/** The Personal Keys values that differ from what's saved, as save_personal_keys takes them. */
export function personalChanges(
	saved: PersonalKeys,
	draft: { on: boolean; roles: string[]; on_failure: string },
): Record<string, unknown> {
	const out: Record<string, unknown> = {}
	if (draft.on !== saved.on) out.on = draft.on ? 1 : 0
	if ([...draft.roles].sort().join("\n") !== [...saved.roles].sort().join("\n")) out.roles = draft.roles
	if (draft.on_failure !== saved.on_failure) out.on_failure = draft.on_failure
	return out
}

export type FoundModel = {
	model_id: string
	title: string
	tag: string
	tools: boolean | null
	known: boolean
}

export const TAGS = ["Best", "Balanced", "Fast"] as const

// The three kinds Vecto connects (decision 1), in the board's order, with what each asks for.
export const KINDS: { kind: ProviderKind; label: string; hint: string }[] = [
	{ kind: "anthropic", label: __("Anthropic"), hint: __("API Key") },
	{ kind: "openai", label: __("OpenAI"), hint: __("API Key") },
	{ kind: "openai_compatible", label: __("OpenAI-Compatible"), hint: __("Your Own URL") },
]

export const kindLabel = (kind: ProviderKind) => KINDS.find((k) => k.kind === kind)?.label ?? kind

/** A provider card's badge. */
export function providerBadge(state: ProviderState): {
	label: string
	tone: "success" | "warning" | "neutral"
} {
	if (state === "connected") return { label: __("Connected"), tone: "success" }
	if (state === "no_key") return { label: __("No Key"), tone: "warning" }
	if (state === "off") return { label: __("Off"), tone: "neutral" }
	if (state === "elsewhere") return { label: __("Set Up in Frappe"), tone: "neutral" }
	return { label: __("Not Set Up"), tone: "neutral" }
}

/** Who can use a model, as the table says it: its roles, or TMS Admins when it has none. */
export function whoCanUse(roles: string[]): string {
	return roles.length ? roles.join(", ") : __("TMS Admins Only")
}

/** A key as screens show it: never the key, only that it's set and its last four characters. */
export function shownKey(p: Pick<AiProvider, "key_set" | "key_last4">): string {
	if (!p.key_set) return __("Not Set")
	return p.key_last4 ? `••••••••${p.key_last4}` : "••••••••"
}

export type ModelDraft = {
	display_name: string
	tag: string
	note: string
	roles: string[]
	default_for: string[]
	enabled: boolean
	reads_files: boolean
}

export function modelDraft(m: AiModel): ModelDraft {
	return {
		display_name: m.title === m.flow_title ? "" : m.title,
		tag: m.tag,
		note: m.note,
		roles: [...m.roles],
		default_for: [...m.default_for],
		enabled: m.enabled,
		reads_files: m.reads_files,
	}
}

const sameSet = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x))

/** What Save Model sends: only the values that changed from the saved model. */
export function modelValues(m: AiModel, d: ModelDraft): Record<string, unknown> {
	const saved = modelDraft(m)
	const out: Record<string, unknown> = {}
	if (d.display_name.trim() !== saved.display_name) out.display_name = d.display_name.trim()
	if (d.tag !== saved.tag) out.tag = d.tag
	if (d.note.trim() !== saved.note) out.note = d.note.trim()
	if (!sameSet(d.roles, saved.roles)) out.roles = d.roles
	if (!sameSet(d.default_for, saved.default_for)) out.default_for = d.default_for
	if (d.enabled !== saved.enabled) out.enabled = d.enabled ? 1 : 0
	if (d.reads_files !== saved.reads_files) out.reads_files = d.reads_files ? 1 : 0
	return out
}

/** Turns a role on or off in a list, keeping the list's order. */
export function toggled(list: string[], role: string): string[] {
	return list.includes(role) ? list.filter((r) => r !== role) : [...list, role]
}

/** What Connect sends for the models turned on, with the tags the admin chose. */
export function chosenModels(
	found: FoundModel[],
	on: Record<string, boolean>,
	tags: Record<string, string>,
): { model_id: string; title: string; tag: string }[] {
	return found
		.filter((m) => on[m.model_id])
		.map((m) => ({ model_id: m.model_id, title: m.title, tag: tags[m.model_id] ?? m.tag }))
}

/** Model IDs typed for a server with no model list: one per line or comma. */
export function typedIds(text: string): string[] {
	return [
		...new Set(
			text
				.split(/[\n,]/)
				.map((s) => s.trim())
				.filter(Boolean),
		),
	]
}

/** A Base URL the server will take: https with a host. The server checks it too. */
export function looksLikeHttps(url: string): boolean {
	try {
		const u = new URL(url.trim())
		return u.protocol === "https:" && !!u.hostname && !u.username && !u.password && !u.search
	} catch {
		return false
	}
}
