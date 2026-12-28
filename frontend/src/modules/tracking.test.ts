import { describe, expect, it } from "vitest"
import { etaStops, etaText, lateness, nextDueText, stopTime, type TrackingStop } from "./tracking"

const stop = (over: Partial<TrackingStop> = {}): TrackingStop => ({
	name: "s1",
	sequence: 1,
	stop_type: "Delivery",
	location: "loc",
	place: "Atlanta, GA",
	zone: "America/New_York",
	zone_abbr: "EST",
	window_start: "2026-12-16 08:00:00",
	window_end: "2026-12-16 12:00:00",
	actual_arrival: null,
	actual_departure: null,
	arrival_abbr: null,
	departure_abbr: null,
	state: "next",
	...over,
})

describe("tracking", () => {
	it("says how late or early the ETA is", () => {
		expect(lateness(45)).toBe("45 min late")
		expect(lateness(-65)).toBe("1 h 05 min early")
		expect(lateness(120)).toBe("2 h late")
		expect(lateness(0)).toBe("on time")
		expect(lateness(null)).toBe("")
	})

	it("reads the ETA as the facility's wall clock with its zone", () => {
		const text = etaText({
			at: "2026-12-16 09:15:00",
			zone: "America/New_York",
			zone_abbr: "EST",
			stop: "s1",
			window_end: "2026-12-16 10:00:00",
			minutes_late: -45,
			event: "e",
		})
		expect(text).toContain("09:15 EST")
		expect(text).toContain("45 min early")
		expect(etaText(null)).toBe("")
	})

	it("shows when a stop happened, else its window", () => {
		expect(stopTime(stop())).toContain("08:00–12:00 EST")
		expect(stopTime(stop({ actual_arrival: "2026-12-16 09:40:00", state: "here" }))).toContain("09:40 EST")
		const after = stop({ actual_arrival: "2027-03-14 09:40:00", arrival_abbr: "EDT", state: "here" })
		expect(stopTime(after)).toContain("09:40 EDT") // the arrival's own abbreviation, not the window's
		const left = stop({
			stop_type: "Pickup",
			actual_arrival: "2026-12-14 08:10:00",
			actual_departure: "2026-12-14 09:40:00",
			state: "done",
		})
		expect(stopTime(left)).toContain("09:40")
	})

	it("says when the next check call is due, or that it's overdue", () => {
		const now = new Date("2026-12-16T12:00:00Z")
		expect(nextDueText({ next_due: "2026-12-16T14:00:00Z", every_hours: 2 }, now)).toMatch(
			/^Next due .* · every 2 h$/,
		)
		expect(nextDueText({ next_due: "2026-12-16T11:00:00Z", every_hours: 2 }, now)).toMatch(/^Overdue since /)
		expect(nextDueText({ next_due: null, every_hours: 2 }, now)).toBe("")
	})

	it("offers only stops not reached for an ETA", () => {
		const got = etaStops([stop({ name: "a", actual_arrival: "2026-12-16 09:00:00" }), stop({ name: "b" })])
		expect(got).toEqual([{ label: "Stop 1 · Delivery · Atlanta, GA", value: "b" }])
	})
})
