import { describe, expect, it } from "vitest"
import { ref } from "vue"
import type { ActivityEvent } from "@/types"
import { changeLabel, eventKey, summarise, useLiveActivity } from "./liveActivity"

const status = (at: string, by: string, to: string): ActivityEvent => ({
	at,
	by,
	by_title: by === "dana" ? "Dana Whitfield" : "Me",
	kind: "status",
	status: to,
	source: null,
	notes: null,
})
const change = (at: string, by: string, label: string, to: string): ActivityEvent => ({
	at,
	by,
	by_title: by === "dana" ? "Dana Whitfield" : "Me",
	kind: "change",
	changes: [{ field: label.toLowerCase(), label, from: null, to, row: null }],
})
const comment = (at: string, by: string, text: string): ActivityEvent => ({
	at,
	by,
	by_title: "Priya Nair",
	kind: "comment",
	text,
})

const OLD = [comment("2026-12-22 09:41:00", "priya", "Tender sent")]

describe("live activity", () => {
	it("names a change in a few words, oldest first, the status from what the page shows", () => {
		const events = [
			change("2026-12-22 12:52:00", "dana", "Carrier", "Ridgeline Freight"),
			status("2026-12-22 12:51:00", "dana", "Covered"),
		]
		expect(summarise(events, "Covering")).toBe("Status Covering → Covered, Carrier Ridgeline Freight")
		expect(summarise([status("x", "dana", "Covered")])).toBe("Status → Covered")
	})

	it("names a stop's field by its number and an added or removed row by what it is", () => {
		const c = { field: "x", label: "Contact", from: null, to: "Dock 2", row: 2 }
		expect(changeLabel(c)).toBe("Stop 2 Contact")
		expect(changeLabel({ ...c, label: "Charge", row: null, event: "added", name: "Detention" })).toBe(
			"Charge Added: Detention",
		)
		expect(changeLabel({ ...c, label: "Charge", row: null, event: "removed", name: null })).toBe(
			"Charge Removed",
		)
		expect(changeLabel({ ...c, label: "Charge Detention Approval", row: null })).toBe(
			"Charge Detention Approval",
		)
	})

	it("marks what others did since the page opened as New until seen, never the user's own", () => {
		const activity = ref<ActivityEvent[] | null>([...OLD])
		const live = useLiveActivity(activity, () => "me")
		expect(live.fresh.value).toEqual([]) // read before the first activity arrives: must still update later
		live.applied(OLD)
		expect(live.fresh.value).toEqual([])

		const theirs = comment("2026-12-22 12:49:00", "priya", "Driver confirmed")
		const mine = change("2026-12-22 12:50:00", "me", "Pieces", "22")
		activity.value = [mine, theirs, ...OLD]
		expect(live.fresh.value).toEqual([theirs])
		expect(live.isNew(theirs)).toBe(true)
		expect(live.isNew(mine)).toBe(false)

		live.markSeen()
		expect(live.fresh.value).toEqual([])
	})

	it("tells about edits by others the load on screen doesn't have, until it's read again", () => {
		const activity = ref<ActivityEvent[] | null>([...OLD])
		const live = useLiveActivity(activity, () => "me")
		expect(live.notice("Covering")).toBeNull()
		live.applied(OLD)
		expect(live.notice("Covering")).toBeNull()

		const events = [
			change("2026-12-22 12:52:00", "dana", "Carrier", "Ridgeline Freight"),
			status("2026-12-22 12:51:00", "dana", "Covered"),
			comment("2026-12-22 12:49:00", "priya", "A comment changes nothing"),
			...OLD,
		]
		activity.value = events // only the activity was read: the user has unsaved edits
		const notice = live.notice("Covering")
		expect(notice?.by).toBe("Dana Whitfield")
		expect(notice?.summary).toBe("Status Covering → Covered, Carrier Ridgeline Freight")
		expect(notice?.events).toHaveLength(2)

		live.applied(events) // Reload, or Load Latest: the load on screen has them now
		expect(live.notice("Covered")).toBeNull()
	})

	it("starts again for another load, and keys an entry by when, who and what", () => {
		const activity = ref<ActivityEvent[] | null>([])
		const live = useLiveActivity(activity, () => "me")
		live.applied([])
		live.reset()
		activity.value = [...OLD]
		live.applied(OLD)
		expect(live.fresh.value).toEqual([]) // the first read is all seen
		expect(eventKey(OLD[0])).toBe("2026-12-22 09:41:00|priya|comment|Tender sent")
	})
})
