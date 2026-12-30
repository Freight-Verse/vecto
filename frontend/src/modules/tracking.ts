import { parseServerTime } from "@/siteTime"
// A load's tracking (brief 0042 part 1, board 24): its stops in order, the ETA from the latest check call, the
// events newest first and when the next check call is due. The server works it all out; this file shapes the
// read for the Tracking tab.

import { formatShortTime, formatWindow } from "@/list/format"
import { __ } from "@/translate"

export type TrackingStop = {
	name: string
	sequence: number
	stop_type: string
	location: string
	place: string | null
	zone: string
	zone_abbr: string | null
	window_start: string | null
	window_end: string | null
	actual_arrival: string | null
	actual_departure: string | null
	arrival_abbr: string | null
	departure_abbr: string | null
	state: "done" | "here" | "next" | "later"
}

export type TrackingEta = {
	at: string
	zone: string
	zone_abbr: string | null
	stop: string
	window_end: string | null
	minutes_late: number | null
	event: string
}

export type TrackingEvent = {
	name: string
	event_type: string
	category: string
	source: string
	at: string
	location: string | null
	notes: string | null
	stop: string | null
	eta: string | null
	eta_zone: string | null
	eta_zone_abbr: string | null
	eta_stop: string | null
	by: string
}

export type Tracking = {
	load: string
	load_number: string
	status: string
	category: string
	stops: TrackingStop[]
	eta: TrackingEta | null
	events: TrackingEvent[]
	last_contact: string | null
	next_due: string | null
	every_hours: number
	can_log: boolean
	event_types: { name: string; category: string }[]
	sources: string[]
}

/** "45 min late", "1 h 05 min early", "on time": how the ETA sits against the stop's window end. */
export function lateness(minutes: number | null | undefined): string {
	if (minutes == null) return ""
	if (minutes === 0) return __("on time")
	const abs = Math.abs(minutes)
	const h = Math.floor(abs / 60)
	const m = abs % 60
	const span = h
		? m
			? __("{0} h {1} min", [h, String(m).padStart(2, "0")])
			: __("{0} h", [h])
		: __("{0} min", [m])
	return minutes > 0 ? __("{0} late", [span]) : __("{0} early", [span])
}

/** The ETA pill: "ETA Wed 16 Dec, 09:15 CST · 45 min early". */
export function etaText(eta: TrackingEta | null): string {
	if (!eta) return ""
	const late = lateness(eta.minutes_late)
	const when = formatWindow(eta.at, null, eta.zone_abbr)
	return late ? __("ETA {0} · {1}", [when, late]) : __("ETA {0}", [when])
}

/** Under a stop on the progress line: when it happened, else its window. */
export function stopTime(stop: TrackingStop): string {
	if (stop.actual_departure && stop.state === "done" && stop.stop_type === "Pickup")
		return formatWindow(stop.actual_departure, null, stop.departure_abbr ?? stop.zone_abbr)
	if (stop.actual_arrival) return formatWindow(stop.actual_arrival, null, stop.arrival_abbr ?? stop.zone_abbr)
	return formatWindow(stop.window_start, stop.window_end, stop.zone_abbr)
}

/** "Next due 14:00 · every 2 h", "Overdue since 14:00 · every 2 h", or "" when no check call is due. */
export function nextDueText(t: Pick<Tracking, "next_due" | "every_hours">, now: Date = new Date()): string {
	if (!t.next_due) return ""
	const due = parseServerTime(t.next_due) ?? new Date(NaN)
	const when = formatShortTime(t.next_due, now)
	const every = __("every {0} h", [t.every_hours])
	return due.getTime() <= now.getTime()
		? __("Overdue since {0} · {1}", [when, every])
		: __("Next due {0} · {1}", [when, every])
}

/** The stops a new ETA can be for: those not reached yet, labelled "Stop 2 · Delivery · Atlanta, GA" (the number tells
 * two stops in one city apart). */
export function etaStops(stops: TrackingStop[]): { label: string; value: string }[] {
	return stops
		.filter((s) => !s.actual_arrival)
		.map((s) => ({
			label: [__("Stop {0}", [s.sequence]), __(s.stop_type), s.place].filter(Boolean).join(" · "),
			value: s.name,
		}))
}
