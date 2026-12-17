import { describe, expect, it } from "vitest"
import { shortcutFor } from "./shortcuts"

const key = (
	k: string,
	extra: Partial<{ metaKey: boolean; ctrlKey: boolean; altKey: boolean; tag: string }> = {},
) => ({
	key: k,
	metaKey: !!extra.metaKey,
	ctrlKey: !!extra.ctrlKey,
	altKey: !!extra.altKey,
	target: extra.tag ? ({ tagName: extra.tag, isContentEditable: false } as unknown as EventTarget) : null,
})

describe("shortcutFor", () => {
	it("maps ⌘K / Ctrl+K, ⌘J / Ctrl+J and ?", () => {
		expect(shortcutFor(key("k", { metaKey: true }))).toBe("search")
		expect(shortcutFor(key("K", { ctrlKey: true }))).toBe("search")
		expect(shortcutFor(key("j", { metaKey: true }))).toBe("assistant")
		expect(shortcutFor(key("?"))).toBe("help")
	})

	it("ignores plain letters, Alt combos and ? while typing", () => {
		expect(shortcutFor(key("k"))).toBeNull()
		expect(shortcutFor(key("k", { metaKey: true, altKey: true }))).toBeNull()
		expect(shortcutFor(key("?", { tag: "INPUT" }))).toBeNull()
	})
})
