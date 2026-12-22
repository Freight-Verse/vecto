import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { clampPanelWidth, createLayoutSync, isLocked, toShell } from "./layoutSync"

describe("toShell", () => {
	it("takes known keys and falls back to defaults", () => {
		expect(toShell({ version: 1, nav: { collapsed: true }, chat: { open: "yes" }, extra: 1 })).toEqual({
			nav: { collapsed: true, folded: [] },
			chat: { open: false, fullScreen: false, width: 384 },
		})
		// Folded sidebar groups (board 196): names only
		expect(toShell({ nav: { folded: ["Operations", 3, null] } }).nav.folded).toEqual(["Operations"])
	})

	it("keeps the panel width within 300–640 px", () => {
		expect(toShell({ chat: { width: 500 } }).chat.width).toBe(500)
		expect(clampPanelWidth(100)).toBe(300)
		expect(clampPanelWidth(9000)).toBe(640)
		expect(clampPanelWidth("wide")).toBe(384)
	})
})

describe("isLocked", () => {
	it("matches a path and its children only", () => {
		expect(isLocked(["chat"], "chat.open")).toBe(true)
		expect(isLocked(["chat.open"], "chat.open")).toBe(true)
		expect(isLocked(["chat.open"], "chat.fullScreen")).toBe(false)
		expect(isLocked(["nav"], "navigation")).toBe(false)
	})
})

describe("createLayoutSync", () => {
	beforeEach(() => vi.useFakeTimers())
	afterEach(() => vi.useRealTimers())

	it("sends only the last change after the delay", async () => {
		const send = vi.fn().mockResolvedValue({})
		const sync = createLayoutSync(send, 1000)
		sync.schedule({ version: 1, n: 1 })
		sync.schedule({ version: 1, n: 2 })
		await vi.advanceTimersByTimeAsync(999)
		expect(send).not.toHaveBeenCalled()
		await vi.advanceTimersByTimeAsync(1)
		expect(send).toHaveBeenCalledOnce()
		expect(send).toHaveBeenCalledWith({ version: 1, n: 2 })
	})

	it("skips a save that matches what the server has", async () => {
		const send = vi.fn().mockResolvedValue({})
		const sync = createLayoutSync(send, 10)
		sync.baseline({ version: 1, n: 1 })
		sync.schedule({ version: 1, n: 1 })
		await vi.advanceTimersByTimeAsync(10)
		expect(send).not.toHaveBeenCalled()
	})

	it("retries the same layout after a failed save, and cancel drops a pending save", async () => {
		const send = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue({})
		const sync = createLayoutSync(send, 10)
		sync.schedule({ version: 1, n: 1 })
		await vi.advanceTimersByTimeAsync(10)
		sync.schedule({ version: 1, n: 1 })
		await vi.advanceTimersByTimeAsync(10)
		expect(send).toHaveBeenCalledTimes(2)
		sync.schedule({ version: 1, n: 3 })
		sync.cancel()
		await vi.advanceTimersByTimeAsync(10)
		expect(send).toHaveBeenCalledTimes(2)
	})
})
