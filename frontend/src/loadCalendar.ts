// Calendar view (brief 0015 part 3): stops from vecto.api.load.stop_events as Frappe UI Calendar events.
import { __ } from "@/translate"

export type StopEvent = {
	stop: string
	load: string
	load_number: string
	stop_type: "Pickup" | "Delivery" | "Stop"
	location_title: string | null
	start: string // site time: where the event sits on the grid
	end: string
	// The same moments at the facility (brief 0018), for the label.
	time_zone?: string | null
	local_start?: string | null
	local_end?: string | null
	time_zone_abbr?: string | null
	appointment_status: string | null
	appointment_category: "Not Needed" | "Needed" | "Requested" | "Confirmed" | null
}

/** "08:00–10:00 CST": the facility's local time, shown on each event; the grid stays in site time. */
export function localLabel(s: StopEvent): string {
	if (!s.local_start || !s.time_zone_abbr) return ""
	const end = s.local_end ? `–${s.local_end.slice(11, 16)}` : ""
	return `${s.local_start.slice(11, 16)}${end} ${s.time_zone_abbr}`
}

/** Calendar events from stops: blue pickups, green deliveries, dashed until the appointment is Confirmed. */
export function toCalendarEvents(stops: StopEvent[]) {
	return stops.map((s) => ({
		id: s.stop,
		// When the facility's clock differs from the grid's, the title carries the local time ("L-00042 · 08:00 CST").
		title: s.local_start && s.local_start !== s.start ? `${s.load_number} · ${localLabel(s)}` : s.load_number,
		venue: [
			`${s.stop_type === "Pickup" ? __("Pickup") : __("Delivery")} · ${s.location_title || "—"}`,
			localLabel(s),
		]
			.filter(Boolean)
			.join(" · "),
		fromDate: s.start.slice(0, 10),
		toDate: s.end.slice(0, 10),
		fromTime: s.start.slice(11, 16),
		toTime: s.end.slice(11, 16),
		color: s.stop_type === "Pickup" ? "blue" : "green",
		isDraft: s.appointment_category !== "Confirmed",
		loadNumber: s.load_number,
	}))
}
