import type { Column } from "@/list/columns"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import { formatNumber } from "@/list/format"
import { __ } from "@/translate"
import type { FacilityHours, FacilityRow } from "@/types"

// The Facilities list (brief 0035, canvas board 81). "Facility" is the UI word for TMS Location. Every column has a
// stable, namespaced ID (ADR-0010), so layouts and extensions can hide, reorder or add columns.
export const FACILITY_LIST_PAGE = "facility-list"
const ID = "vecto.facility.list."
export const FACILITY_PINNED = [`${ID}name`]
export const FACILITY_HIDDEN: string[] = [`${ID}stops`, `${ID}on_time`]

/** "1 h 52 min", "58 min"; "—" when nothing was measured. */
export function formatWait(minutes: number | null | undefined): string {
	if (minutes === null || minutes === undefined) return "—"
	const m = Math.round(minutes)
	if (m < 60) return __("{0} min", [m])
	const rest = m % 60
	return rest
		? __("{0} h {1} min", [Math.floor(m / 60), String(rest).padStart(2, "0")])
		: __("{0} h", [m / 60])
}

export function formatPercent(value: number | null | undefined): string {
	return value === null || value === undefined ? "—" : `${Math.round(value)}%`
}

/** "Central" for America/Chicago (board 81); the IANA name when the browser has no generic name for it. */
export function zoneName(zone: string | null | undefined): string {
	if (!zone) return "—"
	try {
		const part = new Intl.DateTimeFormat("en-US", { timeZone: zone, timeZoneName: "longGeneric" })
			.formatToParts(new Date())
			.find((p) => p.type === "timeZoneName")?.value
		return part ? part.replace(/( Standard)? Time$/, "") : zone
	} catch {
		return zone
	}
}

export function facilityColumns(): Column<FacilityRow>[] {
	return [
		{
			key: `${ID}name`,
			label: __("Facility"),
			width: 190,
			kind: "id",
			sortField: "location_name",
			value: (r) => r.location_name,
		},
		{
			key: `${ID}type`,
			label: __("Type"),
			width: 100,
			kind: "text",
			sortField: "location_type",
			value: (r) => (r.location_type ? __(r.location_type) : null),
		},
		{
			key: `${ID}city`,
			label: __("City"),
			width: 130,
			kind: "text",
			sortField: "city",
			value: (r) => [r.city, r.state].filter(Boolean).join(", "),
		},
		{
			key: `${ID}customer`,
			label: __("Customer"),
			width: 150,
			kind: "text",
			sortField: "customer_title",
			value: (r) => r.customer_title,
		},
		{
			key: `${ID}time_zone`,
			label: __("Time Zone"),
			width: 96,
			kind: "text",
			sortField: "time_zone",
			value: (r) => zoneName(r.time_zone),
		},
		{
			key: `${ID}appointments`,
			label: __("Appointments"),
			width: 150,
			kind: "text",
			// Board 81: the delivery rule; pickups show in the preview and on the form.
			value: (r) =>
				r.delivery_appointments || r.pickup_appointments
					? __((r.delivery_appointments || r.pickup_appointments)!)
					: null,
		},
		{
			key: `${ID}wait`,
			label: __("Average Wait"),
			width: 110,
			align: "right",
			kind: "num",
			sortField: "average_wait_minutes",
			value: (r) => formatWait(r.average_wait_minutes),
		},
		{
			key: `${ID}over_free_time`,
			label: __("Over Free Time"),
			width: 120,
			align: "right",
			kind: "num",
			sortField: "over_free_time_pct",
			value: (r) => formatPercent(r.over_free_time_pct),
		},
		{
			key: `${ID}stops`,
			label: __("Stops (90 Days)"),
			width: 110,
			align: "right",
			kind: "num",
			sortField: "stops_90d",
			value: (r) => formatNumber(r.stops_90d),
		},
		{
			key: `${ID}on_time`,
			label: __("On-Time Arrivals"),
			width: 120,
			align: "right",
			kind: "num",
			sortField: "on_time_pct",
			value: (r) => formatPercent(r.on_time_pct),
		},
	]
}

/** Filters for the list; location types come from the DocType (boot), never a list in code. */
export function facilityFilterFields(types: string[]): FilterField[] {
	return [
		{
			key: "customer",
			label: __("Customer"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Shipper", titleField: "shipper_name" },
		},
		{
			key: "location_type",
			label: __("Type"),
			ops: ["Is", "Is Not"],
			input: { kind: "multi", options: types, labels: Object.fromEntries(types.map((t) => [t, __(t)])) },
		},
		{ key: "state", label: __("State"), ops: ["Is"], input: { kind: "text" } },
	]
}

/** Search arguments for `vecto.api.facility.search`; incomplete conditions are ignored. */
export function facilitySearchArgs(conditions: Condition[], types: string[]): Record<string, unknown> {
	const args: Record<string, unknown> = {}
	for (const c of conditions.filter(isComplete)) {
		if (c.field === "location_type") {
			const picked = c.value as string[]
			// Is Not every type leaves none: [] asks the server for no facilities, not all of them.
			args.location_type = c.op === "Is" ? picked : types.filter((t) => !picked.includes(t))
		} else if (c.field === "customer") args.customer = c.value
		else if (c.field === "state") args.state = c.value
	}
	return args
}

export const FACILITY_SORTS: { field: string; label: string }[] = [
	{ field: "location_name", label: __("Facility") },
	{ field: "city", label: __("City") },
	{ field: "average_wait_minutes", label: __("Average Wait") },
	{ field: "over_free_time_pct", label: __("Over Free Time") },
	{ field: "stops_90d", label: __("Stops (90 Days)") },
]

export type FacilityGroup = { key: string; label: string; field: string; value: (r: FacilityRow) => string }
export const FACILITY_GROUPS: FacilityGroup[] = [
	{
		key: "customer",
		label: __("Customer"),
		field: "customer_title",
		value: (r) => r.customer_title || __("No Customer"),
	},
	{
		key: "type",
		label: __("Type"),
		field: "location_type",
		value: (r) => (r.location_type ? __(r.location_type) : __("No Type")),
	},
]

// --- hours (board 82) -------------------------------------------------------------------------------------------
export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"] as const
export type Day = (typeof DAYS)[number]
export type HoursKind = "receiving" | "shipping"
export const SHORT_DAY: Record<Day, string> = {
	Monday: __("Mon"),
	Tuesday: __("Tue"),
	Wednesday: __("Wed"),
	Thursday: __("Thu"),
	Friday: __("Fri"),
	Saturday: __("Sat"),
	Sunday: __("Sun"),
}

const toMinutes = (t: string | null | undefined) => {
	if (!t) return null
	const [h, m] = t.split(":").map(Number)
	return Number.isFinite(h) ? h * 60 + (m || 0) : null
}

/** One row per day, in weekday order; a day without a row comes back empty (closed). */
export function weekRows(rows: FacilityHours[]): FacilityHours[] {
	return DAYS.map(
		(day) =>
			rows.find((r) => r.day === day) ?? {
				day,
				receiving_from: null,
				receiving_to: null,
				shipping_from: null,
				shipping_to: null,
			},
	)
}

function windowText(row: FacilityHours, kind: HoursKind): string {
	const from = row[`${kind}_from`]
	const to = row[`${kind}_to`]
	if (!from || !to) return __("closed")
	const next = (toMinutes(to) ?? 0) < (toMinutes(from) ?? 0) ? ` ${__("(next day)")}` : ""
	return `${from.slice(0, 5)}–${to.slice(0, 5)}${next}`
}

/** "Mon–Thu 06:00–18:00 · Fri 06:00–16:00 · Sat 08:00–11:30 · Sun closed": runs of days with the same window. */
export function scheduleText(rows: FacilityHours[], kind: HoursKind): string {
	const runs: { from: Day; to: Day; text: string }[] = []
	for (const row of weekRows(rows)) {
		const text = windowText(row, kind)
		const last = runs[runs.length - 1]
		if (last && last.text === text) last.to = row.day as Day
		else runs.push({ from: row.day as Day, to: row.day as Day, text })
	}
	return runs
		.map(
			(r) => `${r.from === r.to ? SHORT_DAY[r.from] : `${SHORT_DAY[r.from]}–${SHORT_DAY[r.to]}`} ${r.text}`,
		)
		.join(" · ")
}

export type HourCell = "receiving" | "shipping" | ""

/** The week grid: per day, 24 cells, receiving (dark), shipping only (light) or closed. A window past midnight
 *  carries on into the next day's row. */
export function hourCells(rows: FacilityHours[]): { day: Day; cells: HourCell[] }[] {
	const week = weekRows(rows)
	const open = (kind: HoursKind) => {
		const hours = DAYS.map(() => new Set<number>())
		week.forEach((row, d) => {
			const from = toMinutes(row[`${kind}_from`])
			const to = toMinutes(row[`${kind}_to`])
			if (from === null || to === null) return
			const end = to < from ? to + 24 * 60 : to // equal ends are refused on save
			for (let h = Math.floor(from / 60); h * 60 < end; h++) hours[(d + Math.floor(h / 24)) % 7].add(h % 24)
		})
		return hours
	}
	const receiving = open("receiving")
	const shipping = open("shipping")
	return DAYS.map((day, d) => ({
		day,
		cells: Array.from({ length: 24 }, (_, h): HourCell =>
			receiving[d].has(h) ? "receiving" : shipping[d].has(h) ? "shipping" : "",
		),
	}))
}

/** What changes between two hours lists, per day and kind, for the save preview: [{label, from, to}]. */
export function hoursChanges(
	before: FacilityHours[],
	after: FacilityHours[],
): { label: string; from: string; to: string }[] {
	const a = weekRows(before)
	const b = weekRows(after)
	const out: { label: string; from: string; to: string }[] = []
	DAYS.forEach((day, i) => {
		for (const kind of ["receiving", "shipping"] as HoursKind[]) {
			const from = windowText(a[i], kind)
			const to = windowText(b[i], kind)
			if (from !== to)
				out.push({
					label: `${SHORT_DAY[day]} ${kind === "receiving" ? __("Receiving") : __("Shipping")}`,
					from,
					to,
				})
		}
	})
	return out
}
