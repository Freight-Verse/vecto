// My AI Models (brief 0050 part 2, board 132): a person's own AI keys and the models they show under My Models.
import type { ChatModel } from "@/chat"
import { __ } from "@/translate"

export type OwnKind = "anthropic" | "openai"
export type OwnModel = { model_id: string; title: string; enabled: boolean; company: boolean }
export type OwnKey = {
	kind: OwnKind
	label: string
	last_four: string
	last_tested: string | null
	added: string
	models: OwnModel[]
}
export type MyAiModels = {
	can_add: boolean
	kinds: { kind: OwnKind; label: string }[]
	keys: OwnKey[]
	company_models: ChatModel[]
	unavailable: { title: string; roles: string[] }[]
	choices: ChatModel[]
	// default_model: what they saved (null: their role's default, role_default).
	// choose: Let People Choose a Model; off, everyone starts with their role's default and can't change it.
	// fallback: what answers when nothing is saved (the role's default, else the first of their own models).
	defaults: {
		default_model: string | null
		role_default: string | null
		fallback?: string | null
		choose: boolean
		on_failure: string
	}
}
// A model a key offers, from a key test.
export type ListedModel = { model_id: string; title: string; company: boolean }

/** The key as the screens show it: its last four characters only. */
export const shownOwnKey = (key: OwnKey) => `••••••••${key.last_four}`

/** What a model row says beside its switch (board 132). */
export function ownModelNote(m: { enabled: boolean; company: boolean }): string {
	if (m.enabled) return __("Shows in My Models")
	return m.company ? __("Hidden: your company already gives you this one") : __("Hidden")
}

/** The Model IDs a key's switches turn on, in the key's order. */
export const turnedOn = (models: { model_id: string }[], on: Set<string>) =>
	models.filter((m) => on.has(m.model_id)).map((m) => m.model_id)

/** The models turned on at first after a test: all but the ones the company already gives. */
export const firstOn = (models: ListedModel[]) =>
	new Set(models.filter((m) => !m.company).map((m) => m.model_id))

/** "Two more company models need the Ops Manager role." */
export function unavailableNote(rows: { roles: string[] }[]): string {
	if (!rows.length) return ""
	const roles = [...new Set(rows.flatMap((r) => r.roles))].join(", ")
	return rows.length === 1
		? __("One more company model needs the {0} role.", [roles])
		: __("{0} more company models need the {1} role.", [rows.length, roles])
}
