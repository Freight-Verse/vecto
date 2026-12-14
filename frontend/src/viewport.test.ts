import { describe, expect, it } from "vitest"
import { OVERLAY_PANELS_BELOW, isNarrow, navCollapsed } from "./viewport"

describe("viewport", () => {
	it("treats widths below 1024 as narrow", () => {
		expect(isNarrow(768)).toBe(true)
		expect(isNarrow(1023)).toBe(true)
		expect(isNarrow(1024)).toBe(false)
	})

	it("starts the sidebar collapsed on narrow screens and keeps the saved choice on wide ones", () => {
		expect(navCollapsed(false, true, false)).toBe(true)
		expect(navCollapsed(false, true, true)).toBe(false)
		expect(navCollapsed(true, false, true)).toBe(true)
		expect(navCollapsed(false, false, false)).toBe(false)
	})
	it("overlays side panels below 1366 px (canvas board 61)", () => {
		expect(OVERLAY_PANELS_BELOW).toBe(1366)
	})
})
