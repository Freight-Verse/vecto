import type { Tone } from "@/list/tones"
import { COMPLIANCE } from "@/modules/carriers"
import { __ } from "@/translate"
import type { ComplianceState } from "@/types"
import type { WriteResult } from "@/writeFlow"

// A region's Compliance Policy on Settings › Carrier Compliance (brief 0030 part 2, boards 186-191): what each
// finding does to a carrier's state, edited through a preview, then Save Policy.

export const UPDATE_POLICY_METHOD = "vecto.api.compliance_region.update_policy"
export const SET_DEFAULT_METHOD = "vecto.api.compliance_region.set_default"

export type PolicyAction = "Block" | "Review" | "Warn" | "Off"
export const ACTIONS: PolicyAction[] = ["Block", "Review", "Warn", "Off"]

export type PolicyRule = {
	rule: string
	label: string
	help: string
	action: PolicyAction
	actions: PolicyAction[]
	threshold: "days" | "amount" | null
	days: number | null
	amount: number | null
	needs_data: boolean
	note: string | null
	carriers: number
}
export type FixedRule = { rule: string; label: string; action: PolicyAction }
export type Policy = {
	name: string | null
	region: string
	currency: string
	modified: string | null
	modified_by: string | null
	modified_by_title: string | null
	is_default: boolean
	fixed: FixedRule[]
	fixed_carriers: number
	rules: PolicyRule[]
	states: Record<ComplianceState, number>
	carriers: number
	can_edit: boolean
}

export type StateMove = {
	from: ComplianceState
	to: ComplianceState
	count: number
	carriers: { name: string; title: string | null }[]
}
export type BlockedLoads = {
	count: number
	loads: { name: string; load_number: string; carrier_title: string }[]
}

/** One rule being edited: the limit as typed. */
export type RuleDraft = { action: PolicyAction; limit: string }
export type PolicyDraft = Record<string, RuleDraft>

const limitOf = (r: PolicyRule) =>
	r.threshold === "days" ? String(r.days ?? "") : r.threshold === "amount" ? String(r.amount ?? "") : ""

export function policyDraftOf(policy: Policy): PolicyDraft {
	return Object.fromEntries(policy.rules.map((r) => [r.rule, { action: r.action, limit: limitOf(r) }]))
}

/** How many carriers the rule would block, when the saved count says it: the saved rule reports carriers (not
 *  Off) and its limit is unchanged. Otherwise null: only the save preview knows. */
export function blockCount(rule: PolicyRule, draft: PolicyDraft): number | null {
	const d = draft[rule.rule]
	if (rule.action === "Off" || rule.needs_data || (d && rule.threshold && d.limit !== limitOf(rule)))
		return null
	return rule.carriers
}

/** What the draft changes, as `update_policy` takes it: one entry per changed rule. */
export function policyChanges(policy: Policy, draft: PolicyDraft): Record<string, unknown>[] {
	const out: Record<string, unknown>[] = []
	for (const r of policy.rules) {
		const d = draft[r.rule]
		if (!d) continue
		const change: Record<string, unknown> = {}
		if (d.action !== r.action) change.action = d.action
		if (r.threshold && d.limit !== limitOf(r)) change[r.threshold] = d.limit === "" ? null : Number(d.limit)
		if (Object.keys(change).length) out.push({ rule: r.rule, ...change })
	}
	return out
}

export function isChanged(policy: Policy, draft: PolicyDraft, code: string): boolean {
	return policyChanges(policy, draft).some((c) => c.rule === code)
}

/** Picked Block where the saved policy doesn't block: the screen says at once it has no override (board 187). */
export function newlyBlocks(policy: Policy, draft: PolicyDraft, code: string): boolean {
	const saved = policy.rules.find((r) => r.rule === code)
	return !!saved && draft[code]?.action === "Block" && saved.action !== "Block"
}

export function footNote(count: number): string {
	if (!count) return __("You'll see the effect on carriers before anything changes.")
	return count === 1 ? __("1 unsaved change") : __("{0} unsaved changes", [count])
}

/** "Also used for carriers with no USDOT or MC. Last saved 18 Dec 2026 by Anupam V." */
export function policySubtitle(policy: Policy, savedOn: string): string {
	const parts = []
	if (policy.is_default) parts.push(__("Also used for carriers with no USDOT or MC."))
	if (policy.modified && policy.modified_by_title)
		parts.push(__("Last saved {0} by {1}.", [savedOn, policy.modified_by_title]))
	return parts.join(" ").replace(/\.\.$/, ".") // "by Anupam V." ends once
}

export const ACTION_HELP: { action: PolicyAction; text: string }[] = [
	{ action: "Block", text: __("Can't be tendered or accept offers. No override.") },
	{ action: "Review", text: __("Only a Carrier Manager or TMS Admin can tender it, with a reason.") },
	{ action: "Warn", text: __("Can be tendered. The tender preview shows the warning.") },
	{ action: "Off", text: __("The rule isn't checked.") },
]

export const ACTION_TONE: Record<PolicyAction, Tone> = {
	Block: "danger",
	Review: "warning",
	Warn: "warning",
	Off: "neutral",
}

const STATE_ORDER: ComplianceState[] = ["compliant", "warning", "review", "blocked"]
export function stateRows(policy: Policy) {
	return STATE_ORDER.map((s) => ({ state: s, ...COMPLIANCE[s], count: policy.states[s] ?? 0 }))
}

/** A field of the preview: "INSURANCE_EXPIRING.days" → "Insurance Expiring · Days". */
export function changeLabel(policy: Policy, field: string): string {
	const [code, part] = field.split(".")
	const rule = policy.rules.find((r) => r.rule === code)
	if (!rule) return field
	const what = part === "action" ? __("Action") : part === "days" ? __("Days") : __("Minimum")
	return `${rule.label} · ${what}`
}

export function changeValue(
	policy: Policy,
	field: string,
	value: unknown,
	format: (n: number) => string,
): string {
	if (value === null || value === undefined || value === "") return "—"
	if (field.endsWith(".action")) return __(String(value))
	if (field.endsWith(".amount")) return Number(value) ? format(Number(value)) : __("No minimum")
	return __("{0} days", [String(value)])
}

export function effectOf(result: WriteResult | null): StateMove[] {
	return ((result as { effect?: StateMove[] } | null)?.effect ?? []) as StateMove[]
}
export function blockedLoadsOf(result: WriteResult | null): BlockedLoads {
	return ((result as { blocked_loads?: BlockedLoads } | null)?.blocked_loads ?? {
		count: 0,
		loads: [],
	}) as BlockedLoads
}

/** "Bluewater Logistics, Delta Plains Cartage and 2 more" */
export function moveNames(move: StateMove): string {
	const names = move.carriers.map((c) => c.title || c.name).join(", ")
	const more = move.count - move.carriers.length
	return more > 0 ? __("{0} and {1} more", [names, more]) : names
}
