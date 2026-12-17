import { describe, expect, it } from "vitest"
import { wantsNewTab } from "./links"

const click = (init: Partial<MouseEvent>) =>
	({ metaKey: false, ctrlKey: false, shiftKey: false, button: 0, ...init }) as MouseEvent

describe("wantsNewTab", () => {
	it("follows the browser conventions", () => {
		expect(wantsNewTab(click({}))).toBe(false)
		expect(wantsNewTab(click({ metaKey: true }))).toBe(true)
		expect(wantsNewTab(click({ ctrlKey: true }))).toBe(true)
		expect(wantsNewTab(click({ shiftKey: true }))).toBe(true)
		expect(wantsNewTab(click({ button: 1 }))).toBe(true)
	})
})
