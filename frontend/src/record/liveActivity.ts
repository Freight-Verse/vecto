import { parseServerTime } from "@/siteTime"
import { computed, ref, type Ref } from "vue"
import { formatClock } from "@/list/format"
import { __ } from "@/translate"
import type { ActivityChange, ActivityEvent } from "@/types"

// What a record page shows about other people's work while it's open (brief 0031 part 2):
// - New marks (board 193): entries that arrived while the page was open, by someone else, until the user sees them.
// - The changed notice (board 192): edits and status changes by someone else that the record on screen doesn't
//   include yet, because the user has unsaved edits.
// Entries have no ID, so one is made from when, who and what.

export function eventKey(e: ActivityEvent): string {
	const what = e.kind === "status" ? e.status : e.kind === "comment" ? e.text : JSON.stringify(e.changes)
	return `${e.at}|${e.by ?? ""}|${e.kind}|${what}`
}

/** "Stop 2 Contact", "Charge Added: Detention", or the field's label. */
export function changeLabel(c: ActivityChange): string {
	if (c.event === "added")
		return c.name ? __("{0} Added: {1}", [c.label, c.name]) : __("{0} Added", [c.label])
	if (c.event === "removed")
		return c.name ? __("{0} Removed: {1}", [c.label, c.name]) : __("{0} Removed", [c.label])
	return c.row ? __("Stop {0} {1}", [c.row, c.label]) : c.label
}

/** "Status Covering → Covered, Carrier Ridgeline Freight" for the notice, oldest change first. */
export function summarise(events: ActivityEvent[], statusOnScreen?: string | null): string {
	const parts: string[] = []
	let status = statusOnScreen ?? null
	for (const e of [...events].reverse()) {
		if (e.kind === "status") {
			parts.push(
				status ? __("Status {0} → {1}", [__(status), __(e.status)]) : __("Status → {0}", [__(e.status)]),
			)
			status = e.status
		} else if (e.kind === "change") {
			for (const c of e.changes) {
				const label = changeLabel(c)
				parts.push(c.row || c.event ? label : `${label} ${String(c.to || "—")}`)
			}
		}
	}
	return parts.join(", ")
}

export type ChangedNotice = {
	by: string
	at: string
	time: string
	summary: string
	events: ActivityEvent[]
}

export function useLiveActivity(activity: Ref<ActivityEvent[] | null>, me: () => string) {
	/** Keys in the activity read with the record on screen. */
	const applied = ref(new Set<string>())
	/** Keys the user has seen. */
	const seen = ref(new Set<string>())
	/** The first activity of this record was read; reactive, so computeds read before it still update. */
	const primed = ref(false)

	const others = (e: ActivityEvent) => !!e.by && e.by !== me()

	/** The record on screen was read again (or first read): its activity is what it includes. */
	function applied_(events: ActivityEvent[]) {
		applied.value = new Set(events.map(eventKey))
		if (!primed.value) {
			seen.value = new Set(applied.value)
			primed.value = true
		}
	}

	/** Another record opened: start again. */
	function reset() {
		applied.value = new Set()
		seen.value = new Set()
		primed.value = false
	}

	const fresh = computed(() =>
		primed.value ? (activity.value ?? []).filter((e) => others(e) && !seen.value.has(eventKey(e))) : [],
	)
	const freshKeys = computed(() => new Set(fresh.value.map(eventKey)))

	function markSeen() {
		seen.value = new Set([...seen.value, ...(activity.value ?? []).map(eventKey)])
	}

	/** Edits and status changes by others the record on screen doesn't have, newest first. */
	const missing = computed(() =>
		primed.value
			? (activity.value ?? []).filter(
					(e) => e.kind !== "comment" && others(e) && !applied.value.has(eventKey(e)),
				)
			: [],
	)

	function notice(statusOnScreen?: string | null): ChangedNotice | null {
		const events = missing.value
		if (!events.length) return null
		const newest = events[0]
		const at = parseServerTime(newest.at) ?? new Date(NaN)
		return {
			by: newest.by_title || newest.by || "",
			at: newest.at,
			time: Number.isNaN(at.getTime()) ? "" : formatClock(at),
			summary: summarise(events, statusOnScreen),
			events,
		}
	}

	return {
		applied: applied_,
		reset,
		fresh,
		freshKeys,
		markSeen,
		missing,
		notice,
		isNew: (e: ActivityEvent) => freshKeys.value.has(eventKey(e)),
	}
}
