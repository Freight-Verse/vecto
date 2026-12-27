import { afterEach, expect, it, vi } from "vitest"
import { formatWindow } from "./format"

afterEach(() => {
	vi.unstubAllEnvs()
})

it("shows a window's facility time as written, even on the browser's daylight-saving change night", () => {
	vi.stubEnv("TZ", "America/New_York") // 02:30 doesn't exist here on 14 Mar 2027
	expect(formatWindow("2027-03-14 02:30:00", "2027-03-14 04:00:00", "MST")).toBe(
		"Sun 14 Mar, 02:30–04:00 MST",
	)
	expect(formatWindow("2027-03-14 23:30:00", "2027-03-15 01:15:00")).toBe(
		"Sun 14 Mar, 23:30 – Mon 15 Mar, 01:15",
	)
	expect(formatWindow("2027-03-14T02:30", null)).toBe("Sun 14 Mar, 02:30")
	expect(formatWindow("nonsense", null)).toBe("—")
})
