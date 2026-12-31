// AI usage (brief 0050 part 3, boards 133 and 134): the shapes `vecto.api.ai_usage.summary` returns and the
// helpers the usage pages share.
import { toCsv } from "@/list/csv"
import { __ } from "@/translate"

export type UsagePeriod = "today" | "last_7_days" | "last_30_days" | "this_month"
export type UsageKeys = "all" | "company" | "personal"

export interface UsageModel {
	title: string
	key_kind: "Company" | "Personal"
	tokens: number
	answers: number
	share: number
}

export interface UsagePerson {
	user: string | null
	full_name: string
	role: string | null
	company_tokens: number
	own_tokens: number
	most_used: string | null
}

export interface UsageSummary {
	period: UsagePeriod
	start: string
	keys: UsageKeys
	everyone: boolean
	tiles: {
		tokens: number
		answers: number
		people: number
		people_own_key: number
		personal_tokens: number
		people_total?: number
	}
	per_day: { date: string; tokens: number }[]
	by_model: UsageModel[]
	by_person?: UsagePerson[]
	me?: {
		company_tokens_today: number
		daily_limit: number
		changes_confirmed: number
		// Answers on each key, each once (an answer that two company models finished counts one).
		company_answers: number
		own_answers: number
		previews: number
		// conversation: null for a chat that was deleted (its tokens still count).
		largest_conversations: {
			conversation: string | null
			title: string
			model: string
			own: boolean
			tokens: number
		}[]
	}
}

export const PERIODS: { value: UsagePeriod; label: string }[] = [
	{ value: "today", label: __("Today") },
	{ value: "last_7_days", label: __("Last 7 Days") },
	{ value: "last_30_days", label: __("Last 30 Days") },
	{ value: "this_month", label: __("This Month") },
]

export const KEY_FILTERS: { value: UsageKeys; label: string }[] = [
	{ value: "all", label: __("All Keys") },
	{ value: "company", label: __("Company Keys") },
	{ value: "personal", label: __("Personal Keys") },
]

/** Token counts as the boards write them: 820, 41k, 1.9M. */
export function tokens(n: number | null | undefined): string {
	const v = Number(n) || 0
	if (v >= 1_000_000) return `${trim(v / 1_000_000)}M`
	if (v >= 1_000) return `${trim(v / 1_000)}k`
	return String(v)
}

function trim(v: number): string {
	return (v >= 100 ? Math.round(v) : Math.round(v * 10) / 10).toString()
}

/** Each day's bar height in percent of the highest day; a day with tokens is at least a sliver. */
export function dayHeights(days: { tokens: number }[]): number[] {
	const top = Math.max(0, ...days.map((d) => d.tokens))
	return days.map((d) => (top ? Math.max(d.tokens ? 2 : 0, Math.round((d.tokens * 100) / top)) : 0))
}

/** How much of the daily limit today's company tokens use, 0 to 100. */
export function limitShare(used: number, limit: number): number {
	return limit > 0 ? Math.min(100, Math.round((used * 100) / limit)) : 0
}

/** Settings → AI Usage's Export: By Model, then By Person, as CSV (the shared CSV rules). */
export function usageCsv(summary: UsageSummary): string {
	const models = toCsv<UsageModel>(
		[
			{ label: __("Model"), value: (m) => m.title },
			{ label: __("Key"), value: (m) => m.key_kind },
			{ label: __("Tokens"), value: (m) => m.tokens },
			{ label: __("Answers"), value: (m) => m.answers },
			{ label: __("Share %"), value: (m) => m.share },
		],
		summary.by_model,
	)
	if (!summary.by_person) return models
	const people = toCsv<UsagePerson>(
		[
			{ label: __("Person"), value: (p) => p.full_name },
			{ label: __("Role"), value: (p) => p.role },
			{ label: __("Company Keys"), value: (p) => p.company_tokens },
			{ label: __("Own Key"), value: (p) => p.own_tokens },
			{ label: __("Most Used"), value: (p) => p.most_used },
		],
		summary.by_person,
	)
	return `${models}\r\n${people}`
}

/** A By Model row's key: unique even when two rows share a title ("A removed model" for removed own models). */
export function modelRowKey(m: { key_kind: string; title: string }, i: number): string {
	return `${i}:${m.key_kind}:${m.title}`
}
