// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { nextTick } from "vue"
import { lastUpdate, pollSeconds, resetPoll, onPoll, setPollInterval } from "./poll"
import { connect, OFFLINE_AFTER_MS, realtimeUrl, resetRealtime, status, type SocketLike } from "./socket"
import { resetSubscriptions, watchDoc, watchDoctype, type Change } from "./subscriptions"
import { createRefresher, REFRESH_GAP_MS } from "./throttle"
import { startLive } from "./live"

type Handler = (...args: unknown[]) => void
function fakeSocket() {
	const handlers = new Map<string, Handler[]>()
	const emitted: unknown[][] = []
	const socket = {
		on(event: string, callback: Handler) {
			handlers.set(event, [...(handlers.get(event) ?? []), callback])
		},
		emit(...args: unknown[]) {
			emitted.push(args)
		},
		disconnect() {},
		fire(event: string, ...args: unknown[]) {
			for (const callback of handlers.get(event) ?? []) callback(...args)
		},
		emitted,
	}
	connect(() => socket as unknown as SocketLike)
	return socket
}

let visibility: DocumentVisibilityState = "visible"
function setVisibility(value: DocumentVisibilityState) {
	visibility = value
	document.dispatchEvent(new Event("visibilitychange"))
}

beforeEach(() => {
	vi.useFakeTimers()
	visibility = "visible"
	Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visibility })
})
afterEach(() => {
	resetRealtime()
	resetSubscriptions()
	resetPoll()
	vi.useRealTimers()
})

describe("the connection", () => {
	it("goes to the site's namespace, on the realtime port only on a dev server", () => {
		const location = { protocol: "https:", hostname: "tms.example.com", origin: "https://tms.example.com" }
		expect(realtimeUrl(location, "tms.example.com")).toBe("https://tms.example.com/tms.example.com")
		const dev = { protocol: "http:", hostname: "localhost", origin: "http://localhost:8000" }
		expect(realtimeUrl(dev, "localhost.v16", 9005)).toBe("http://localhost:9005/localhost.v16")
	})

	it("is live once connected, and offline only after 10 s without a connection", () => {
		const socket = fakeSocket()
		expect(status.value).toBe("connecting")
		socket.fire("connect")
		expect(status.value).toBe("live")
		socket.fire("disconnect")
		expect(status.value).toBe("connecting")
		vi.advanceTimersByTime(OFFLINE_AFTER_MS - 1)
		expect(status.value).toBe("connecting")
		vi.advanceTimersByTime(1)
		expect(status.value).toBe("offline")
		socket.fire("connect")
		expect(status.value).toBe("live")
	})
})

describe("rooms", () => {
	it("joins a DocType's room once for all its watchers and leaves after the last", () => {
		const socket = fakeSocket()
		const seen: Change[] = []
		const stopA = watchDoctype("Load Order", (c) => seen.push(c))
		const stopB = watchDoctype("Load Order", (c) => seen.push(c))
		expect(socket.emitted).toEqual([["doctype_subscribe", "Load Order"]])
		socket.fire("list_update", { doctype: "Load Order", name: "L1", user: "dana@example.com" })
		socket.fire("list_update", { doctype: "Carrier", name: "C1" })
		expect(seen).toHaveLength(2)
		expect(seen[0]).toEqual({
			event: "list_update",
			doctype: "Load Order",
			name: "L1",
			user: "dana@example.com",
		})
		stopA()
		expect(socket.emitted).toHaveLength(1)
		stopB()
		expect(socket.emitted.at(-1)).toEqual(["doctype_unsubscribe", "Load Order"])
	})

	it("hears a record's saves and comments, and joins its rooms again after a reconnect", () => {
		const socket = fakeSocket()
		const seen: Change[] = []
		watchDoc("Load Order", "L1", (c) => seen.push(c))
		watchDoctype("Carrier", () => {})
		socket.fire("doc_update", { doctype: "Load Order", name: "L1", modified: "2026-12-21 10:00:00" })
		socket.fire("doc_update", { doctype: "Load Order", name: "L2", modified: "x" })
		socket.fire("docinfo_update", { doc: { reference_doctype: "Load Order", reference_name: "L1" } })
		expect(seen.map((c) => c.event)).toEqual(["doc_update", "docinfo_update"])
		expect(seen[0].modified).toBe("2026-12-21 10:00:00")
		socket.emitted.length = 0
		socket.fire("connect")
		expect(socket.emitted).toEqual([
			["doctype_subscribe", "Carrier"],
			["doc_subscribe", "Load Order", "L1"],
		])
	})
})

describe("the refresher", () => {
	it("refreshes at most once per 2 s, merging a burst", () => {
		const run = vi.fn()
		const refresher = createRefresher(run)
		for (let i = 0; i < 20; i++) refresher.notify()
		vi.advanceTimersByTime(0)
		expect(run).toHaveBeenCalledTimes(1)
		for (let i = 0; i < 20; i++) refresher.notify()
		vi.advanceTimersByTime(REFRESH_GAP_MS - 1)
		expect(run).toHaveBeenCalledTimes(1)
		vi.advanceTimersByTime(1)
		expect(run).toHaveBeenCalledTimes(2)
		expect(refresher.stale.value).toBe(false)
	})

	it("waits while the tab is hidden, then refreshes once", () => {
		const run = vi.fn()
		const refresher = createRefresher(run)
		setVisibility("hidden")
		refresher.notify()
		refresher.notify()
		vi.advanceTimersByTime(10_000)
		expect(run).not.toHaveBeenCalled()
		setVisibility("visible")
		vi.advanceTimersByTime(0)
		expect(run).toHaveBeenCalledTimes(1)
	})

	it("holds while the user is busy and stays stale, then catches up", () => {
		const run = vi.fn()
		let busy = true
		const refresher = createRefresher(run, { busy: () => busy })
		refresher.notify()
		vi.advanceTimersByTime(10_000)
		expect(run).not.toHaveBeenCalled()
		expect(refresher.stale.value).toBe(true)
		busy = false
		vi.advanceTimersByTime(REFRESH_GAP_MS)
		expect(run).toHaveBeenCalledTimes(1)
		expect(refresher.stale.value).toBe(false)
	})

	it("runs at once when the user asks, and never after it stops", () => {
		const run = vi.fn()
		const refresher = createRefresher(run, { busy: () => true })
		refresher.notify()
		refresher.flush()
		expect(run).toHaveBeenCalledTimes(1)
		refresher.stop()
		refresher.notify()
		vi.advanceTimersByTime(10_000)
		expect(run).toHaveBeenCalledTimes(1)
	})
})

describe("polling", () => {
	it("ticks on the interval only while offline and visible, and once after a reconnect", async () => {
		const socket = fakeSocket()
		setPollInterval(20)
		const tick = vi.fn()
		onPoll(tick)
		socket.fire("connect")
		await nextTick()
		vi.advanceTimersByTime(60_000)
		expect(tick).not.toHaveBeenCalled() // live: no polling

		socket.fire("disconnect")
		vi.advanceTimersByTime(OFFLINE_AFTER_MS)
		await nextTick()
		vi.advanceTimersByTime(20_000)
		expect(tick).toHaveBeenCalledTimes(1)
		setVisibility("hidden")
		vi.advanceTimersByTime(60_000)
		expect(tick).toHaveBeenCalledTimes(1)
		setVisibility("visible") // back: current data at once
		expect(tick).toHaveBeenCalledTimes(2)

		socket.fire("connect")
		await nextTick()
		expect(tick).toHaveBeenCalledTimes(3) // events sent while it was down are lost: read once more
		vi.advanceTimersByTime(60_000)
		expect(tick).toHaveBeenCalledTimes(3)
	})

	it("says how often it polls and when screens last caught up, for the connection status", async () => {
		const socket = fakeSocket()
		setPollInterval(30)
		expect(pollSeconds.value).toBe(30)
		onPoll(() => {})
		socket.fire("connect")
		await nextTick()
		expect(lastUpdate.value).toBeNull()
		vi.setSystemTime(new Date(2026, 11, 22, 12, 58))
		socket.fire("disconnect") // screens were current until now
		expect(lastUpdate.value?.getMinutes()).toBe(58)
		vi.advanceTimersByTime(OFFLINE_AFTER_MS)
		await nextTick()
		vi.advanceTimersByTime(30_000)
		expect(lastUpdate.value?.getTime()).toBe(new Date(2026, 11, 22, 12, 58, 40).getTime())
	})

	it("never polls faster than every 15 s", async () => {
		fakeSocket()
		setPollInterval(1)
		const tick = vi.fn()
		onPoll(tick)
		vi.advanceTimersByTime(OFFLINE_AFTER_MS)
		await nextTick()
		vi.advanceTimersByTime(14_999)
		expect(tick).not.toHaveBeenCalled()
		vi.advanceTimersByTime(1)
		expect(tick).toHaveBeenCalledTimes(1)
	})
})

describe("a live read", () => {
	it("uses only the modes it declares, and skips changes its filter refuses", async () => {
		const socket = fakeSocket()
		socket.fire("connect")
		const run = vi.fn()
		const live = startLive(run, {
			doc: { doctype: "Load Order", name: "L1" },
			modes: ["realtime"],
			filter: (c) => c.modified !== "mine",
		})
		socket.fire("doc_update", { doctype: "Load Order", name: "L1", modified: "mine" })
		vi.advanceTimersByTime(0)
		expect(run).not.toHaveBeenCalled()
		socket.fire("doc_update", { doctype: "Load Order", name: "L1", modified: "theirs" })
		vi.advanceTimersByTime(0)
		expect(run).toHaveBeenCalledTimes(1)
		live.stop()
		expect(socket.emitted.at(-1)).toEqual(["doc_unsubscribe", "Load Order", "L1"])

		const none = vi.fn()
		startLive(none, { doctypes: ["Carrier"], modes: [] })
		socket.fire("list_update", { doctype: "Carrier", name: "C1" })
		vi.advanceTimersByTime(OFFLINE_AFTER_MS + 120_000)
		expect(none).not.toHaveBeenCalled()
	})

	it("counts the records that changed while it waited, and starts again after it runs", () => {
		const socket = fakeSocket()
		socket.fire("connect")
		let busy = true
		const run = vi.fn()
		const live = startLive(run, { doctypes: ["Load Order"], modes: ["realtime"], busy: () => busy })
		for (const name of ["L1", "L2", "L1", "L3"]) socket.fire("list_update", { doctype: "Load Order", name })
		vi.advanceTimersByTime(10_000)
		expect(run).not.toHaveBeenCalled()
		expect(live.held.value).toBe(3) // "3 loads updated"
		expect(live.stale.value).toBe(true)
		live.flush() // Refresh
		expect(run).toHaveBeenCalledTimes(1)
		expect(live.held.value).toBe(0)
		busy = false
		live.stop()
	})
})
