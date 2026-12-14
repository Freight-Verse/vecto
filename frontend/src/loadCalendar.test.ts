import { describe, expect, it } from "vitest"
import { toCalendarEvents, type StopEvent } from "./loadCalendar"

const stop = (over: Partial<StopEvent>): StopEvent => ({
	stop: "s1",
	load: "id-1",
	load_number: "L-00042",
	stop_type: "Pickup",
	location_title: "Acme DC",
	start: "2026-12-14 08:00:00",
	end: "2026-12-14 10:00:00",
	appointment_status: "Booked",
	appointment_category: "Confirmed",
	...over,
})

describe("toCalendarEvents", () => {
	it("keeps the title to the load number when the facility's clock matches the grid", () => {
		const [event] = toCalendarEvents([
			stop({ local_start: "2026-12-14 08:00:00", local_end: "2026-12-14 10:00:00", time_zone_abbr: "IST" }),
		])
		expect(event.title).toBe("L-00042")
	})

	it("maps stops to timed events: blue pickups, green deliveries, dashed until confirmed", () => {
		const [pickup, delivery] = toCalendarEvents([
			stop({}),
			stop({
				stop: "s2",
				stop_type: "Delivery",
				location_title: "Store 214",
				appointment_category: "Requested",
			}),
		])
		expect(pickup).toMatchObject({
			id: "s1",
			title: "L-00042",
			venue: "Pickup · Acme DC",
			fromDate: "2026-12-14",
			toDate: "2026-12-14",
			fromTime: "08:00",
			toTime: "10:00",
			color: "blue",
			isDraft: false,
			loadNumber: "L-00042",
		})
		expect(delivery).toMatchObject({ color: "green", isDraft: true, venue: "Delivery · Store 214" })
	})

	it("labels each event with the facility's local time while the grid stays in site time", () => {
		const [event] = toCalendarEvents([
			stop({
				start: "2026-12-14 19:30:00",
				end: "2026-12-14 21:30:00",
				time_zone: "America/Chicago",
				local_start: "2026-12-14 08:00:00",
				local_end: "2026-12-14 10:00:00",
				time_zone_abbr: "CST",
			}),
		])
		expect(event).toMatchObject({
			title: "L-00042 · 08:00–10:00 CST",
			fromTime: "19:30",
			toTime: "21:30",
			venue: "Pickup · Acme DC · 08:00–10:00 CST",
		})
	})

	it("keeps a window that runs past midnight on both days", () => {
		const [e] = toCalendarEvents([stop({ start: "2026-12-14 22:00:00", end: "2026-12-15 02:00:00" })])
		expect([e.fromDate, e.toDate, e.fromTime, e.toTime]).toEqual([
			"2026-12-14",
			"2026-12-15",
			"22:00",
			"02:00",
		])
	})
})
