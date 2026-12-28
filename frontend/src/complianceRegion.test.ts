import { describe, expect, it } from "vitest"
import {
	readGate,
	cardLine,
	changesOf,
	digits,
	draftOf,
	footNote,
	keyHelp,
	keyState,
	runBlocker,
	runPanel,
	showSetting,
	withProgress,
	keepingBaselines,
	type ComplianceRun,
	type RegionSummary,
} from "./complianceRegion"

const settings = {
	enabled: 1,
	freshness_hours: 24,
	timeout_seconds: 10,
	cant_operate_state: "Blocked" as const,
	require_fresh_check: 1,
	recheck_daily: 1,
	daily_check_limit: 500,
}
const summary = (extra: Partial<RegionSummary> = {}): RegionSummary => ({
	name: "US",
	region_name: "United States",
	regulator: "FMCSA",
	provider: "FMCSA QCMobile",
	modified: "2026-12-20 10:00:00",
	settings,
	web_key: { set: true, set_on: null, set_by: "admin@example.com", set_by_title: "Anupam V." },
	last_run: null,
	running: false,
	affected: { active_with_id: 212, out_of_date: 7, blocked_by_registry: 2, due_next_run: 7 },
	can_edit: true,
	can_run: true,
	policy: null,
	...extra,
})
const run = (extra: Partial<ComplianceRun> = {}): ComplianceRun => ({
	name: "r1",
	trigger: "Daily",
	status: "Finished",
	started_at: "2026-12-20 00:30:00",
	finished_at: "2026-12-20 00:31:00",
	started_by: null,
	started_by_title: "Daily Check",
	due: 212,
	checked: 212,
	changed: 2,
	failed: 1,
	stop_code: null,
	stop_message: null,
	...extra,
})

describe("the settings draft", () => {
	it("sends only what changed, numbers as numbers", () => {
		const draft = draftOf(settings)
		expect(changesOf(settings, draft)).toEqual({})
		draft.freshness_hours = "12"
		draft.recheck_daily = false
		expect(changesOf(settings, draft)).toEqual({ freshness_hours: 12, recheck_daily: false })
	})
	it("sends the web key only once one is typed, trimmed", () => {
		const draft = draftOf(settings)
		draft.web_key = "   "
		expect(changesOf(settings, draft)).toEqual({})
		draft.web_key = " k-2f9c "
		expect(changesOf(settings, draft)).toEqual({ web_key: "k-2f9c" })
	})
	it("sends an emptied number as null, for the server to refuse", () => {
		const draft = draftOf(settings)
		draft.daily_check_limit = ""
		expect(changesOf(settings, draft)).toEqual({ daily_check_limit: null })
	})
	it("keeps only digits in number fields", () => {
		expect(digits("1,2a0")).toBe("120")
	})
	it("counts unsaved changes in the footer", () => {
		expect(footNote(0)).toBe("Changes go through a preview first.")
		expect(footNote(1)).toBe("1 unsaved change · Save shows a preview first")
		expect(footNote(3)).toBe("3 unsaved changes · Save shows a preview first")
	})
	it("shows switches as On and Off", () => {
		expect(showSetting("recheck_daily", 1)).toBe("On")
		expect(showSetting("enabled", false)).toBe("Off")
		expect(showSetting("daily_check_limit", 800)).toBe("800")
		expect(showSetting("web_key", null)).toBe("—")
	})
})

describe("the web key (board 171)", () => {
	it("says whether a key is set, never the key", () => {
		const draft = draftOf(settings)
		expect(keyState(summary(), draft)).toEqual({ label: "Set", tone: "success" })
		expect(
			keyState(summary({ web_key: { set: false, set_on: null, set_by: null, set_by_title: null } }), draft),
		).toEqual({ label: "Not Set", tone: "neutral" })
		draft.web_key = "k"
		expect(keyState(summary(), draft)).toEqual({ label: "New key not saved", tone: "warning" })
	})
	it("explains what replacing does", () => {
		const draft = draftOf(settings)
		expect(keyHelp(summary(), draft)).toBe("Write-only. Vecto never shows the key.")
		const replaced = summary({
			web_key: { set: true, set_on: "2026-12-02 09:14:00", set_by: "a", set_by_title: "Anupam V." },
		})
		expect(keyHelp(replaced, draft)).toMatch(
			/^Write-only\. Last replaced .+ by Anupam V\. Vecto never shows the key\.$/,
		)
		draft.web_key = ""
		expect(keyHelp(summary(), draft)).toContain("The current key stays in use until you confirm")
		expect(
			keyHelp(
				summary({ web_key: { set: false, set_on: null, set_by: null, set_by_title: null } }),
				draftOf(settings),
			),
		).toBe("No key yet. Add one from FMCSA to turn checks on.")
	})
})

describe("the run panel (boards 168, 172-174)", () => {
	it("shows the last daily run", () => {
		const panel = runPanel(summary({ last_run: run() }), "admin@example.com")
		expect(panel.title).toBe("Last Run")
		expect(panel.state).toBe("Finished")
		expect(panel.tone).toBe("success")
		expect(panel.when).toContain("Daily Check")
		expect(panel.stats.map((s) => [s.label, s.value, s.note])).toEqual([
			["Checked", "212", "of 212 due"],
			["Changed", "2", "compliance changed"],
			["Failed", "1", "tried again tomorrow"],
		])
		expect(panel.progress).toBeNull()
	})
	it("shows a run of mine going, with progress", () => {
		const going = run({
			trigger: "Run Now",
			status: "Running",
			started_by: "me@example.com",
			due: 7,
			checked: 3,
		})
		const panel = runPanel(summary({ last_run: going, running: true }), "me@example.com")
		expect(panel.title).toBe("Run Now")
		expect(panel.when).toContain("by you · 3 of 7 checked")
		expect(panel.progress).toEqual({ done: 3, total: 7 })
		expect(panel.stats[1].note).toBe("so far")
	})
	it("names who started someone else's run", () => {
		const going = run({
			trigger: "Run Now",
			status: "Running",
			started_by: "priya@example.com",
			started_by_title: "Priya Nair",
		})
		expect(runPanel(summary({ last_run: going, running: true }), "me@example.com").when).toContain(
			"by Priya Nair",
		)
	})
	it("shows why a run stopped", () => {
		const stopped = run({
			status: "Stopped",
			checked: 0,
			failed: 0,
			stop_message: "FMCSA refused this server's network (403).",
		})
		const panel = runPanel(summary({ last_run: stopped }), "me@example.com")
		expect(panel.tone).toBe("danger")
		expect(panel.stop).toBe("FMCSA refused this server's network (403).")
		expect(panel.stats[2]).toEqual({ label: "Failed", value: "—", note: "run stopped" })
	})
	it("says when there is no run yet", () => {
		const panel = runPanel(summary(), "me@example.com")
		expect(panel.state).toBeNull()
		expect(panel.when).toBe("No run yet")
		expect(panel.stats).toEqual([])
	})
})

describe("Run Now", () => {
	it("needs the region on, a key and no run going", () => {
		expect(runBlocker(summary())).toBeNull()
		expect(runBlocker(summary({ running: true }))).toBe("A run is already going for this region")
		const off = { ...settings, enabled: 0 }
		const noKey = { set: false, set_on: null, set_by: null, set_by_title: null }
		expect(runBlocker(summary({ settings: off }))).toBe("Turn the region on and save first")
		expect(runBlocker(summary({ web_key: noKey }))).toBe("Add a web key and save first")
		expect(runBlocker(summary({ settings: off, web_key: noKey }))).toBe(
			"Turn the region on and add a web key, then save",
		)
	})
})

describe("region cards", () => {
	it("say the ids, the key and the daily check", () => {
		const card = {
			name: "US",
			region_name: "United States",
			regulator: "FMCSA",
			provider: "FMCSA QCMobile",
			enabled: 1 as const,
			web_key_set: false,
			recheck_daily: 1 as const,
			is_default: true,
		}
		expect(cardLine(card)).toBe("USDOT, MC · web key not set · re-checked daily")
	})
})

describe("polling under unsaved changes", () => {
	it("a tab with unsaved edits keeps the settings or policy its draft started from", () => {
		const mine = { ...summary(), policy: { modified: "p0" } } as unknown as RegionSummary
		const theirs = {
			...summary({ modified: "2026-12-18 12:00:00", settings: { ...settings, freshness_hours: 48 } }),
			policy: { modified: "p1" },
		} as unknown as RegionSummary
		const policyOnly = keepingBaselines(mine, theirs, { settings: false, policy: true })
		expect(policyOnly.policy).toBe(mine.policy) // a Block another admin saved isn't counted as this user's revert
		expect([policyOnly.modified, policyOnly.settings.freshness_hours]).toEqual(["2026-12-18 12:00:00", 48])
		const settingsOnly = keepingBaselines(mine, theirs, { settings: true, policy: false })
		expect([settingsOnly.modified, settingsOnly.settings]).toEqual([mine.modified, mine.settings])
		expect(settingsOnly.policy).toBe(theirs.policy)
	})

	it("takes the run and the counts, keeping the settings and version the draft came from", () => {
		const mine = summary()
		const theirs = summary({
			modified: "2026-12-20 15:30:00",
			settings: { ...settings, freshness_hours: 6 },
			last_run: run({ status: "Running", checked: 4 }),
			running: true,
			affected: { active_with_id: 212, out_of_date: 3, blocked_by_registry: 2, due_next_run: 3 },
		})
		const merged = withProgress(mine, theirs)
		expect(merged.modified).toBe(mine.modified)
		expect(merged.settings.freshness_hours).toBe(24)
		expect(merged.last_run?.checked).toBe(4)
		expect(merged.running).toBe(true)
		expect(merged.affected.out_of_date).toBe(3)
	})
})

describe("region reads", () => {
	it("a poll while a picked region loads doesn't start, so the picked region's answer still applies", () => {
		const gate = readGate()
		const picked = gate.start(false) as number
		expect(gate.start(true)).toBeNull()
		expect(gate.current(picked)).toBe(true)
		gate.end(picked)
		const poll = gate.start(true) as number
		expect(gate.current(poll)).toBe(true)
		expect(gate.current(picked)).toBe(false)
	})
})
