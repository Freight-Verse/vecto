import { describe, expect, it } from "vitest"
import {
	facilityColumns,
	facilitySearchArgs,
	formatWait,
	hourCells,
	hoursChanges,
	scheduleText,
	zoneName,
} from "./facilities"
import type { FacilityHours } from "@/types"

const day = (
	d: string,
	rf: string | null,
	rt: string | null,
	sf: string | null = rf,
	st: string | null = rt,
) => ({ day: d, receiving_from: rf, receiving_to: rt, shipping_from: sf, shipping_to: st }) as FacilityHours

// Board 82's Acme DC.
const ACME = [
	...["Monday", "Tuesday", "Wednesday", "Thursday"].map((d) => day(d, "06:00", "18:00", "06:00", "20:00")),
	day("Friday", "06:00", "16:00", "06:00", "18:00"),
	day("Saturday", "08:00", "11:30", "08:00", "12:00"),
]

describe("facility columns", () => {
	it("have stable namespaced IDs in the board 81 order", () => {
		const cols = facilityColumns()
		expect(cols.every((c) => c.key.startsWith("vecto.facility.list."))).toBe(true)
		expect(cols.slice(0, 8).map((c) => c.label)).toEqual([
			"Facility",
			"Type",
			"City",
			"Customer",
			"Time Zone",
			"Appointments",
			"Average Wait",
			"Over Free Time",
		])
	})
})

describe("formatting", () => {
	it("writes waits as board 81 does", () => {
		expect(formatWait(112)).toBe("1 h 52 min")
		expect(formatWait(58)).toBe("58 min")
		expect(formatWait(185)).toBe("3 h 05 min")
		expect(formatWait(120)).toBe("2 h")
		expect(formatWait(null)).toBe("—")
	})
	it("names a time zone without its IANA path", () => {
		expect(zoneName("America/Chicago")).toBe("Central")
		expect(zoneName("America/Phoenix")).toBe("Mountain")
		expect(zoneName(null)).toBe("—")
	})
})

describe("hours", () => {
	it("reads the week as runs of days", () => {
		expect(scheduleText(ACME, "receiving")).toBe(
			"Mon–Thu 06:00–18:00 · Fri 06:00–16:00 · Sat 08:00–11:30 · Sun closed",
		)
		expect(scheduleText(ACME, "shipping")).toBe(
			"Mon–Thu 06:00–20:00 · Fri 06:00–18:00 · Sat 08:00–12:00 · Sun closed",
		)
		expect(scheduleText([day("Friday", "22:00", "02:00")], "receiving")).toBe(
			"Mon–Thu closed · Fri 22:00–02:00 (next day) · Sat–Sun closed",
		)
	})
	it("marks receiving dark and shipping-only light, past midnight into the next day", () => {
		const grid = hourCells(ACME)
		expect(grid[0].cells.slice(5, 8)).toEqual(["", "receiving", "receiving"])
		expect(grid[0].cells.slice(17, 21)).toEqual(["receiving", "shipping", "shipping", ""])
		expect(grid[6].cells.every((c) => c === "")).toBe(true)
		const late = hourCells([day("Sunday", "22:00", "02:00", null, null)])
		expect(late[6].cells.slice(21, 24)).toEqual(["", "receiving", "receiving"])
		expect(late[0].cells.slice(0, 3)).toEqual(["receiving", "receiving", ""]) // Monday, from Sunday night
	})
	it("lists what changes per day and kind", () => {
		const after = ACME.map((r) => (r.day === "Friday" ? { ...r, receiving_to: "17:00" } : r))
		expect(hoursChanges(ACME, after)).toEqual([
			{ label: "Fri Receiving", from: "06:00–16:00", to: "06:00–17:00" },
		])
	})
})

describe("search args", () => {
	it("turns conditions into the tool's arguments", () => {
		const types = ["Terminal", "Warehouse", "Port"]
		expect(
			facilitySearchArgs(
				[
					{ field: "location_type", op: "Is Not", value: ["Port"] },
					{ field: "customer", op: "Is", value: "s1" },
				],
				types,
			),
		).toEqual({ location_type: ["Terminal", "Warehouse"], customer: "s1" })
		expect(facilitySearchArgs([{ field: "location_type", op: "Is Not", value: types }], types)).toEqual({
			location_type: [],
		})
	})
})
