// Settings · Carrier Compliance (brief 0029 part 2, canvas boards 168-175): the regions, one region's settings with
// a preview before saving, the write-only web key, the last re-check run and Run Now. The server decides what may
// change and what a change does; this keeps the draft and says what the run panel shows.
import type { Policy } from "@/compliancePolicy"
import type { Tone } from "@/list/tones"
import { formatStamp } from "@/list/format"
import { __ } from "@/translate"

export const GET_METHOD = "vecto.api.compliance_region.get"
export const UPDATE_METHOD = "vecto.api.compliance_region.update"
export const RUN_METHOD = "vecto.api.compliance_region.run_now"

export type RegionCard = {
	name: string
	region_name: string | null
	regulator: string | null
	provider: string
	enabled: 0 | 1
	web_key_set: boolean
	recheck_daily: 0 | 1
	is_default: boolean
}
export type RegionSettings = {
	enabled: number
	freshness_hours: number
	timeout_seconds: number
	cant_operate_state: "Blocked" | "Review"
	require_fresh_check: number
	recheck_daily: number
	daily_check_limit: number
}
export type ComplianceRun = {
	name: string
	trigger: "Daily" | "Run Now"
	status: "Running" | "Finished" | "Stopped"
	started_at: string
	finished_at: string | null
	started_by: string | null
	started_by_title: string
	due: number
	checked: number
	changed: number
	failed: number
	stop_code: string | null
	stop_message: string | null
}
export type RegionSummary = {
	name: string
	region_name: string | null
	regulator: string | null
	provider: string
	modified: string
	settings: RegionSettings
	web_key: { set: boolean; set_on: string | null; set_by: string | null; set_by_title: string | null }
	last_run: ComplianceRun | null
	running: boolean
	affected: { active_with_id: number; out_of_date: number; blocked_by_registry: number; due_next_run: number }
	can_edit: boolean
	can_run: boolean
	policy: Policy | null
}
export type RegionsOverview = { regions: RegionCard[]; region: RegionSummary | null }

// --- the draft ---------------------------------------------------------------------------------------------------
export type Draft = {
	enabled: boolean
	freshness_hours: string
	timeout_seconds: string
	require_fresh_check: boolean
	recheck_daily: boolean
	daily_check_limit: string
	web_key: string | null // null: keep the key; a string: the new key being typed
}

export const SETTING_LABELS: Record<string, string> = {
	enabled: __("Enabled"),
	web_key: __("Web Key"),
	freshness_hours: __("Freshness (Hours)"),
	timeout_seconds: __("Timeout (Seconds)"),
	require_fresh_check: __("Require Fresh Check Before Tender"),
	recheck_daily: __("Re-check Daily"),
	daily_check_limit: __("Daily Check Limit"),
}
const CHECKS = ["enabled", "require_fresh_check", "recheck_daily"] as const
const NUMBERS = ["freshness_hours", "timeout_seconds", "daily_check_limit"] as const

export function draftOf(s: RegionSettings): Draft {
	return {
		enabled: !!s.enabled,
		freshness_hours: String(s.freshness_hours),
		timeout_seconds: String(s.timeout_seconds),
		require_fresh_check: !!s.require_fresh_check,
		recheck_daily: !!s.recheck_daily,
		daily_check_limit: String(s.daily_check_limit),
		web_key: null,
	}
}

/** Only digits go in the number fields (board 169). */
export function digits(text: string): string {
	return text.replace(/[^0-9]/g, "")
}

/** What the draft changes, as `update` takes it; the web key only once something is typed. */
export function changesOf(saved: RegionSettings, draft: Draft): Record<string, unknown> {
	const changes: Record<string, unknown> = {}
	for (const f of CHECKS) if (draft[f] !== !!saved[f]) changes[f] = draft[f]
	for (const f of NUMBERS)
		if (draft[f] !== String(saved[f])) changes[f] = draft[f] === "" ? null : Number(draft[f])
	if (draft.web_key && draft.web_key.trim()) changes.web_key = draft.web_key.trim()
	return changes
}

/** The footer: "3 unsaved changes · Save shows a preview first" (board 169). */
export function footNote(count: number): string {
	if (!count) return __("Changes go through a preview first.")
	return count === 1
		? __("1 unsaved change · Save shows a preview first")
		: __("{0} unsaved changes · Save shows a preview first", [count])
}

/** A setting's value in the preview and the read-only view. */
export function showSetting(field: string, value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	if ((CHECKS as readonly string[]).includes(field)) return value ? __("On") : __("Off")
	return __(String(value))
}

// --- the web key (board 171) ---------------------------------------------------------------------------------------
export function keyState(summary: RegionSummary, draft: Draft): { label: string; tone: Tone } {
	if (draft.web_key) return { label: __("New key not saved"), tone: "warning" }
	return summary.web_key.set
		? { label: __("Set"), tone: "success" }
		: { label: __("Not Set"), tone: "neutral" }
}

export function keyHelp(summary: RegionSummary, draft: Draft): string {
	const k = summary.web_key
	if (draft.web_key !== null)
		return k.set
			? __("The current key stays in use until you confirm. Vecto never shows a key, old or new.")
			: __("Saved write-only. Vecto never shows it again.")
	if (!k.set) return __("No key yet. Add one from FMCSA to turn checks on.")
	if (k.set_on)
		return __("Write-only. Last replaced {0} by {1}. Vecto never shows the key.", [
			formatStamp(k.set_on),
			(k.set_by_title || k.set_by || __("someone")).replace(/\.$/, ""), // "Anupam V." ends the sentence
		])
	return __("Write-only. Vecto never shows the key.")
}

// --- the run panel (boards 168, 172-174) ---------------------------------------------------------------------------
export type RunPanel = {
	title: string
	state: string | null
	tone: Tone
	when: string
	stats: { label: string; value: string; note: string }[]
	foot: string
	progress: { done: number; total: number } | null
	stop: string | null
}

const RUN_TONE: Record<ComplianceRun["status"], Tone> = {
	Running: "info",
	Finished: "success",
	Stopped: "danger",
}

export function runPanel(summary: RegionSummary, user: string): RunPanel {
	const run = summary.last_run
	if (!run)
		return {
			title: __("Last Run"),
			state: null,
			tone: "neutral",
			when: __("No run yet"),
			stats: [],
			foot: summary.settings.recheck_daily
				? __(
						"The first run is with tonight's daily jobs. Run Now checks the carriers due today, up to the limit.",
					)
				: __("Re-check Daily is off. Run Now checks the carriers due today, up to the limit."),
			progress: null,
			stop: null,
		}
	const running = run.status === "Running"
	const mine = running && run.started_by === user
	const who = run.started_by ? (mine ? __("you") : run.started_by_title) : __("Daily Check")
	const soFar = running ? __("so far") : ""
	return {
		title: running && run.trigger === "Run Now" ? __("Run Now") : __("Last Run"),
		state: __(run.status),
		tone: RUN_TONE[run.status],
		when: running
			? __("Started {0} by {1} · {2} of {3} checked", [
					formatStamp(run.started_at),
					who,
					run.checked,
					run.due,
				])
			: `${formatStamp(run.started_at)} · ${who}`,
		stats: [
			{ label: __("Checked"), value: String(run.checked), note: __("of {0} due", [run.due]) },
			{ label: __("Changed"), value: String(run.changed), note: soFar || __("compliance changed") },
			{
				label: __("Failed"),
				value: run.status === "Stopped" && !run.failed ? "—" : String(run.failed),
				note: soFar || (run.status === "Stopped" ? __("run stopped") : __("tried again tomorrow")),
			},
		],
		foot: running
			? mine
				? __(
						"You can leave this page; the run goes on in the background. Changes notify people as they are found.",
					)
				: __("One run per region at a time. This one finishes on its own; Run Now opens again when it does.")
			: run.status === "Stopped"
				? __(
						"TMS Admins were told once, in the bell. Carriers keep their last check; out-of-date ones are checked before tender.",
					)
				: __(
						"Next run tomorrow with the daily jobs. Run Now checks the carriers due today, up to the limit.",
					),
		progress: running ? { done: run.checked, total: Math.max(run.due, 1) } : null,
		stop: run.status === "Stopped" ? run.stop_message : null,
	}
}

/** Why Run Now is off, or null when it can start (board 168's note). */
export function runBlocker(summary: RegionSummary): string | null {
	if (summary.running) return __("A run is already going for this region")
	const on = !!summary.settings.enabled
	const key = summary.web_key.set
	if (!on && !key) return __("Turn the region on and add a web key, then save")
	if (!on) return __("Turn the region on and save first")
	if (!key) return __("Add a web key and save first")
	return null
}

/** The Region card's last line: "USDOT, MC · web key set · re-checked daily". */
export function cardLine(card: RegionCard): string {
	return [
		card.provider === "FMCSA QCMobile" ? __("USDOT, MC") : null,
		card.web_key_set ? __("web key set") : __("web key not set"),
		card.recheck_daily ? __("re-checked daily") : __("no daily check"),
	]
		.filter(Boolean)
		.join(" · ")
}

/** The poll's answer applied under unsaved changes: the run and the counts only. The settings, the key and
 * `modified` stay the ones the draft was made from (Codex on #225). */
export function withProgress(mine: RegionSummary, got: RegionSummary): RegionSummary {
	return { ...mine, last_run: got.last_run, running: got.running, affected: got.affected }
}

/** A fresh read of the same region applied under unsaved changes: a tab with edits keeps the settings (and `modified`)
 * or the policy its draft started from, so the next save of that tab refuses what someone else changed meanwhile
 * instead of undoing it. The rest is the fresh read. */
export function keepingBaselines(
	mine: RegionSummary,
	got: RegionSummary,
	keep: { settings: boolean; policy: boolean },
): RegionSummary {
	return {
		...got,
		...(keep.settings && { settings: mine.settings, modified: mine.modified }),
		...(keep.policy && { policy: mine.policy }),
	}
}

/** How often the screen asks again while a run is going (until realtime refresh, ADR-0010). */
export const POLL_MS = 4000

// Which region reads apply. Only the latest read does; and while a region the user picked is still loading, a
// background read (the run's poll or its change events, still for the region shown) doesn't start, so it can't
// make the picked region's answer look old.
export function readGate() {
	let latest = 0
	let picked = 0 // a foreground read still waiting
	return {
		start(background: boolean): number | null {
			if (background && picked) return null
			latest += 1
			if (!background) picked = latest
			return latest
		},
		current: (ticket: number) => ticket === latest,
		end(ticket: number) {
			if (picked === ticket) picked = 0
		},
	}
}
