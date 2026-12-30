import { describe, expect, it } from "vitest"
import { parseServerTime } from "./siteTime"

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

	it("follows daylight saving time on either side of the change", () => {
		expect(parseServerTime("2027-03-13 12:00:00", "America/Chicago")?.toISOString()).toBe(
			"2027-03-13T18:00:00.000Z",
		)
		expect(parseServerTime("2027-03-15 12:00:00", "America/Chicago")?.toISOString()).toBe(
			"2027-03-15T17:00:00.000Z",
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
	})

	it("reads it in the browser's zone when the site's isn't known", () => {
		expect(parseServerTime("2026-12-30 10:14:00", undefined)?.getTime()).toBe(
			new Date("2026-12-30T10:14:00").getTime(),
		)
	})
})
