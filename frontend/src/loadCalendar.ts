// Calendar view (brief 0015 part 3): stops from vecto.api.load.stop_events as Frappe UI Calendar events.
import { __ } from "@/translate"

export type StopEvent = {
	stop: string
	load: string
	load_number: string
	stop_type: "Pickup" | "Delivery" | "Stop"
	location_title: string | null
	start: string
	end: string
	appointment_status: string | null
	appointment_category: "Not Needed" | "Needed" | "Requested" | "Confirmed" | null
}

/** Calendar events from stops: blue pickups, green deliveries, dashed until the appointment is Confirmed. */
export function toCalendarEvents(stops: StopEvent[]) {
	return stops.map((s) => ({
		id: s.stop,
		title: s.load_number,
		venue: `${s.stop_type === "Pickup" ? __("Pickup") : __("Delivery")} · ${s.location_title || "—"}`,
		fromDate: s.start.slice(0, 10),
		toDate: s.end.slice(0, 10),
		fromTime: s.start.slice(11, 16),
		toTime: s.end.slice(11, 16),
		color: s.stop_type === "Pickup" ? "blue" : "green",
		isDraft: s.appointment_category !== "Confirmed",
		loadNumber: s.load_number,
	}))
}
