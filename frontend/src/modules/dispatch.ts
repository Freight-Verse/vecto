// Dispatch Board (brief 0036, boards 43, 44, 110, 118, 119): types and the small rules the page shows.
import type { Tone } from "@/list/tones"
import type { ComplianceState } from "@/types"
import { __ } from "@/translate"

export type CardState = "problem" | "tender_pending" | "no_carrier" | "covered" | "dispatched"

export type BoardCard = {
	load: string
	load_number: string
	status: string
	status_category: string
	state: CardState
	problem: string | null
	origin_title: string | null
	destination_title: string | null
	origin_place: string | null // "Dallas, TX", else the facility's name
	destination_place: string | null
	carrier: string | null
	carrier_title: string | null
	tender_carrier_title: string | null
	tender_expires: string | null
	hour: string | null
	pickup_local: string | null
}

export type NeedsCarrier = {
	load: string
	load_number: string
	status: string
	origin_title: string | null
	destination_title: string | null
	origin_place: string | null // "Dallas, TX", else the facility's name
	destination_place: string | null
	shipper_title: string | null
	equipment_type: string | null
	miles: number | null
	pickup_local: string | null
	pickup_abbr: string | null
	due_minutes: number | null
	currency: string | null
	total_sell: number
	target_buy: number
	match: {
		carrier: string
		carrier_title: string
		compliance: ComplianceState
		compliance_reasons: string[]
		lane_loads: number
		on_time_pct: number | null
		offer: number
	} | null
	tender: {
		tender: string
		tender_number: string
		carrier: string
		carrier_title: string
		offered_rate: number
		currency: string | null
		expires: string | null
	} | null
}

export type Board = {
	day: string
	days: string[]
	counts: { pickups: number; needs_carrier: number; not_dispatched: number; problems: number }
	shown: number // cards and rows cover the first `shown` loads by load number; counts cover the whole day
	truncated: boolean
	needs_carrier: NeedsCarrier[]
	timeline: { hour: string | null; cards: BoardCard[] }[]
	can_tender: boolean
}

export type PostMatch = { load: string; load_number: string; offer: number; currency: string | null }

export type CapacityPost = {
	capacity: string
	carrier: string
	carrier_title: string
	compliance: ComplianceState | null
	compliance_reasons: string[]
	equipment_type: string | null
	trucks: number
	empty_city: string | null
	empty_state: string
	free_from: string
	posted: string
	notes: string | null
	modified: string
	fits: PostMatch[]
	near: PostMatch[]
}

export type Fleet = {
	day: string
	drivers: {
		driver: string
		driver_name: string
		phone: string | null
		state: "available" | "on_trip"
		trip: {
			trip: string
			trip_number: string | null
			status: string
			vehicle: string | null
			vehicle_title: string | null
			loads: string[]
		} | null
	}[]
	vehicles: { vehicle: string; plate_number: string; vehicle_type: string | null; busy_on: string | null }[]
	can_plan: boolean
}

/** The legend under Pickups by Time, in the board's order; the card's left edge takes the tone. */
export const STATES: Record<CardState, { label: string; tone: Tone }> = {
	no_carrier: { label: __("No Carrier"), tone: "warning" },
	tender_pending: { label: __("Tender Pending"), tone: "neutral" },
	covered: { label: __("Covered"), tone: "success" },
	dispatched: { label: __("Dispatched"), tone: "info" },
	problem: { label: __("Problem"), tone: "danger" },
}
export const LEGEND = Object.keys(STATES) as CardState[]

/** How soon the pickup is: "in 19 h", "in 1 d 1 h", "in 25 min", "overdue". */
export function dueText(minutes: number | null): string {
	if (minutes === null) return ""
	if (minutes < 0) return __("Overdue")
	if (minutes < 60) return __("in {0} min", [String(minutes)])
	const hours = Math.floor(minutes / 60)
	if (hours < 24) return __("in {0} h", [String(hours)])
	const days = Math.floor(hours / 24)
	const rest = hours % 24
	return rest ? __("in {0} d {1} h", [String(days), String(rest)]) : __("in {0} d", [String(days)])
}

/** Within a day: the board shows it in the warning colour. */
export const dueSoon = (minutes: number | null) => minutes !== null && minutes < 24 * 60

/** Day tabs: "Today · Mon 14", then "Tue 15". */
export function dayLabel(day: string, today: string): string {
	const date = new Date(`${day}T00:00:00`)
	const short = `${date.toLocaleDateString(undefined, { weekday: "short" })} ${date.getDate()}`
	return day === today ? __("Today · {0}", [short]) : short
}

/** "Mon 08:00" from the facility's local "YYYY-MM-DD HH:MM:SS". */
export function pickupText(local: string | null): string {
	if (!local) return __("No time")
	const date = new Date(local.replace(" ", "T"))
	return `${date.toLocaleDateString(undefined, { weekday: "short" })} ${local.slice(11, 16)}`
}

/** The second line of a Needs a Carrier row: customer, equipment and miles, whichever are known. */
export function laneMeta(row: NeedsCarrier): string {
	const miles = row.miles ? __("{0} mi", [Math.round(row.miles).toLocaleString()]) : ""
	return [row.shipper_title, row.equipment_type, miles].filter(Boolean).join(" · ")
}

/** The match line's facts after the carrier and offer. */
export function matchFacts(match: NonNullable<NeedsCarrier["match"]>): string {
	if (match.compliance === "review") return match.compliance_reasons[0] ?? __("Needs a compliance review")
	const parts = []
	if (match.on_time_pct !== null && match.on_time_pct !== undefined)
		parts.push(__("{0}% on time", [String(Math.round(match.on_time_pct))]))
	if (match.lane_loads) parts.push(__("{0} loads on this lane", [String(match.lane_loads)]))
	parts.push(match.compliance === "warning" ? __("Warning") : __("Compliant"))
	return parts.join(" · ")
}

/** A post's place line: "Empty in Dallas, TX". */
export function postPlace(post: CapacityPost): string {
	return __("Empty in {0}", [[post.empty_city, post.empty_state].filter(Boolean).join(", ")])
}

/** A post's details: equipment, when it's free, trucks. */
export function postFacts(post: CapacityPost, freeText: string): string {
	const parts = [post.equipment_type, __("free {0}", [freeText])]
	if (post.trucks > 1) parts.push(__("{0} trucks", [String(post.trucks)]))
	return parts.filter(Boolean).join(" · ")
}
