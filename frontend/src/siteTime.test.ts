// @vitest-environment happy-dom
import { describe, expect, it } from "vitest"
import { parseServerTime, siteZoneLabel } from "./siteTime"

describe("parseServerTime", () => {
	it("reads an offset-free server time in the site's zone", () => {
		// 10:14 in Chicago (UTC-6 in December) is 16:14 UTC, whatever the browser's zone.
		expect(parseServerTime("2026-12-30 10:14:00", "America/Chicago")?.toISOString()).toBe(
			"2026-12-30T16:14:00.000Z",
		)
		expect(parseServerTime("2026-12-30 10:14:00.123456", "Asia/Kolkata")?.toISOString()).toBe(
			"2026-12-30T04:44:00.123Z",
		)
	})

	it("drops microseconds rather than rounding into the next day", () => {
		expect(parseServerTime("2026-12-30 23:59:59.999999", "UTC")?.toISOString()).toBe(
			"2026-12-30T23:59:59.999Z",
		)
	})

	it("follows daylight saving time on either side of the change", () => {
		expect(parseServerTime("2027-03-13 12:00:00", "America/Chicago")?.toISOString()).toBe(
			"2027-03-13T18:00:00.000Z",
		)
		expect(parseServerTime("2027-03-15 12:00:00", "America/Chicago")?.toISOString()).toBe(
			"2027-03-15T17:00:00.000Z",
		)
	})

	it("reads a skipped hour with the offset from before, and a repeated hour as its first time, like Python", () => {
		// 02:30 doesn't exist on 14 Mar 2027 in Chicago (03:30 CDT); 01:30 happens twice on 7 Nov 2027 (the CDT one).
		expect(parseServerTime("2027-03-14 02:30:00", "America/Chicago")?.toISOString()).toBe(
			"2027-03-14T08:30:00.000Z",
		)
		expect(parseServerTime("2027-11-07 01:30:00", "America/Chicago")?.toISOString()).toBe(
			"2027-11-07T06:30:00.000Z",
		)
	})

	it("finds the first of a repeated hour far east too (Auckland, UTC+13 to +12)", () => {
		expect(parseServerTime("2027-04-04 02:30:00", "Pacific/Auckland")?.toISOString()).toBe(
			"2027-04-03T13:30:00.000Z",
		)
		expect(parseServerTime("2027-09-26 02:30:00", "Pacific/Auckland")?.toISOString()).toBe(
			"2027-09-25T14:30:00.000Z",
		)
	})

	it("keeps a value's own offset, and is empty for nothing or nonsense", () => {
		expect(parseServerTime("2026-12-30T10:14:00Z", "America/Chicago")?.toISOString()).toBe(
			"2026-12-30T10:14:00.000Z",
		)
		expect(parseServerTime("2026-12-30T10:14:00+05:30", "America/Chicago")?.toISOString()).toBe(
			"2026-12-30T04:44:00.000Z",
		)
		expect(parseServerTime(null)).toBeNull()
		expect(parseServerTime("soon", "America/Chicago")).toBeNull()
		for (const bad of [
			"2026-13-01 10:00:00",
			"2026-02-30 10:00:00",
			"2026-12-30 24:00:00",
			"2026-12-30 10:60:00",
		])
			expect(parseServerTime(bad, "UTC")).toBeNull()
	})

	it("reads it in the browser's zone when the site's isn't known", () => {
		expect(parseServerTime("2026-12-30 10:14:00", null)?.getTime()).toBe(
			new Date("2026-12-30T10:14:00").getTime(),
		)
	})
})

describe("stamps on a Chicago site", () => {
	it("moves a server time to the browser's zone but shows a typed time as written", async () => {
		const { formatStamp, formatWallStamp } = await import("@/list/format")
		window.vecto_boot = {
			...(window.vecto_boot ?? {}),
			time_zone: "America/Chicago",
		} as typeof window.vecto_boot
		const at = new Date("2026-12-30T16:14:00Z") // 10:14 in Chicago
		const browser = `${at.getHours().toString().padStart(2, "0")}:${at.getMinutes().toString().padStart(2, "0")}`
		expect(formatStamp("2026-12-30 10:14:00")).toContain(browser)
		const label = siteZoneLabel(at)
		// Shown as written, with the site's zone named when the browser is in another one.
		expect(formatWallStamp("2026-12-30 14:00:00")).toBe(
			label ? `30 Dec 2026, 14:00 ${label}` : "30 Dec 2026, 14:00",
		)
		expect(siteZoneLabel(at, "America/Chicago", "America/Los_Angeles")).toBe("CST")
		expect(siteZoneLabel(new Date("2027-07-01T12:00:00Z"), "America/Chicago", "America/Los_Angeles")).toBe(
			"CDT",
		)
		// Another zone with the same offset that day reads the same clock: no label.
		expect(siteZoneLabel(at, "America/Chicago", "America/Regina")).toBe("")
	})

	it("shows a typed time as written, even on a spring-forward night", async () => {
		const { formatWallStamp } = await import("@/list/format")
		expect(formatWallStamp("2027-03-14 02:30:00").startsWith("14 Mar 2027, 02:30")).toBe(true)
		window.vecto_boot = undefined
	})
})
