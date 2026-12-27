// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { defineComponent, h, ref } from "vue"

vi.mock("@/api", async (orig) => ({ ...(await orig<typeof import("@/api")>()), get: vi.fn() }))

import { ApiError, get } from "@/api"
import { createDataLayer, provideDataLayer, provideDenied, useBlockData, type DataLayer } from "./data"
import { connect, resetRealtime, type SocketLike } from "@/realtime/socket"
import { resetSubscriptions } from "@/realtime/subscriptions"
import { resetPoll } from "@/realtime/poll"

const mocked = vi.mocked(get)
const args = (load: string) => ({ load })

describe("the data layer", () => {
	beforeEach(() => {
		mocked.mockReset()
	})

	it("makes one request for the same method and arguments, whatever their order, and caches it", async () => {
		mocked.mockResolvedValue({ n: 1 })
		const layer = createDataLayer()
		const a = layer.acquire("m", { x: 1, y: 2 })
		const b = layer.acquire("m", { y: 2, x: 1 })
		expect(b).toBe(a)
		await flushPromises()
		layer.release(a)
		layer.release(b)
		expect(layer.acquire("m", { x: 1, y: 2 }).state.data).toEqual({ n: 1 })
		expect(mocked).toHaveBeenCalledTimes(1)
		layer.clear() // another page
		layer.acquire("m", { x: 1, y: 2 })
		expect(mocked).toHaveBeenCalledTimes(2)
	})

	it("retries a network error once, and never a server answer", async () => {
		mocked.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce("ok")
		const layer = createDataLayer()
		const first = layer.acquire("m", args("1"))
		await flushPromises()
		expect(first.state).toMatchObject({ data: "ok", error: null, loading: false })

		mocked.mockReset()
		mocked.mockRejectedValue(new TypeError("Failed to fetch"))
		const offline = layer.acquire("m", args("2"))
		await flushPromises()
		expect(mocked).toHaveBeenCalledTimes(2)
		expect(offline.state.error?.errors[0].code).toBe("LOAD_FAILED")

		mocked.mockReset()
		mocked.mockRejectedValue(new ApiError([{ code: "NOPE", message: "no" }]))
		layer.acquire("m", args("3"))
		await flushPromises()
		expect(mocked).toHaveBeenCalledTimes(1)
	})

	it("aborts a request only when nobody waits for it", () => {
		mocked.mockReturnValue(new Promise(() => {}))
		const layer = createDataLayer()
		const a = layer.acquire("m", args("1"))
		layer.acquire("m", args("1"))
		const signal = mocked.mock.calls[0][2] as AbortSignal
		layer.release(a)
		expect(signal.aborted).toBe(false)
		layer.release(a)
		expect(signal.aborted).toBe(true)
	})

	it("refreshes what the page shows and drops what it no longer does", async () => {
		mocked.mockResolvedValue("x")
		const layer = createDataLayer()
		expect(layer.inUse.value).toBe(false)
		layer.acquire("m", args("shown"))
		const gone = layer.acquire("m", args("gone"))
		await flushPromises()
		layer.release(gone)
		mocked.mockClear()
		layer.refreshAll()
		layer.refreshAll() // already loading: not asked twice
		expect(mocked.mock.calls.map((c) => c[1])).toEqual([args("shown")])
		expect([layer.inUse.value, layer.loading.value]).toEqual([true, true])
		await flushPromises()
		expect(layer.loading.value).toBe(false)
	})

	it("drops the data when a refresh is refused", async () => {
		mocked.mockResolvedValueOnce("secret")
		const layer = createDataLayer()
		const entry = layer.acquire("m", args("1"))
		await flushPromises()
		mocked.mockRejectedValueOnce(new ApiError([{ code: "PermissionError", message: "no" }]))
		layer.refresh(entry)
		await flushPromises()
		expect(entry.state.data).toBeNull()
		expect(entry.state.error?.errors[0].code).toBe("PermissionError")
	})
})

describe("live reads (brief 0031)", () => {
	type Handler = (data: unknown) => void
	let fire: (event: string, data: unknown) => void
	beforeEach(() => {
		mocked.mockReset()
		vi.useFakeTimers()
		const handlers = new Map<string, Handler[]>()
		fire = (event, data) => handlers.get(event)?.forEach((h) => h(data))
		connect(
			() =>
				({
					on: (event: string, h: Handler) => handlers.set(event, [...(handlers.get(event) ?? []), h]),
					emit: () => {},
					disconnect: () => {},
				}) as unknown as SocketLike,
		)
		fire("connect", undefined)
	})
	afterEach(() => {
		resetRealtime()
		resetSubscriptions()
		resetPoll()
		vi.useRealTimers()
	})

	it("reads again quietly when a record of its DocTypes changes, keeping the data on screen meanwhile", async () => {
		mocked.mockResolvedValueOnce("before")
		const layer = createDataLayer()
		const entry = layer.acquire("m", args("1"), { doctypes: ["Load Order"] })
		await vi.runAllTimersAsync()
		let answer: (v: unknown) => void = () => {}
		mocked.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)) as never)
		fire("list_update", { doctype: "Carrier", name: "C1" })
		fire("list_update", { doctype: "Load Order", name: "L1" })
		fire("list_update", { doctype: "Load Order", name: "L2" })
		await vi.advanceTimersByTimeAsync(0)
		expect(mocked).toHaveBeenCalledTimes(2)
		expect(entry.state).toMatchObject({ data: "before", loading: false })
		answer("after")
		await vi.advanceTimersByTimeAsync(0)
		expect(entry.state.data).toBe("after")
	})

	it("a manual refresh during a quiet read wins, whichever answer comes last", async () => {
		mocked.mockResolvedValueOnce("first")
		const layer = createDataLayer()
		const entry = layer.acquire("m", args("1"), { doctypes: ["Load Order"] })
		await vi.runAllTimersAsync()
		let quiet: (v: unknown) => void = () => {}
		mocked.mockImplementationOnce(() => new Promise((resolve) => (quiet = resolve)) as never)
		mocked.mockResolvedValue("manual")
		fire("list_update", { doctype: "Load Order", name: "L1" })
		await vi.advanceTimersByTimeAsync(0)
		layer.refresh(entry) // the page's Refresh, while the quiet read is out
		await vi.advanceTimersByTimeAsync(0)
		expect(entry.state.data).toBe("manual")
		quiet("stale")
		await vi.advanceTimersByTimeAsync(0)
		expect(entry.state.data).toBe("manual")
	})

	it("keeps the data when a quiet read fails on the network, and drops a read nobody shows", async () => {
		mocked.mockResolvedValueOnce("kept")
		const layer = createDataLayer()
		const entry = layer.acquire("m", args("1"), { doctypes: ["Load Order"] })
		await vi.runAllTimersAsync()
		mocked.mockRejectedValue(new TypeError("Failed to fetch"))
		fire("list_update", { doctype: "Load Order", name: "L1" })
		await vi.advanceTimersByTimeAsync(0)
		expect(entry.state).toMatchObject({ data: "kept", error: null, loading: false })

		layer.release(entry)
		mocked.mockClear()
		await vi.advanceTimersByTimeAsync(2000)
		fire("list_update", { doctype: "Load Order", name: "L1" })
		await vi.advanceTimersByTimeAsync(2000)
		expect(mocked).not.toHaveBeenCalled()
		expect(layer.inUse.value).toBe(false)
	})

	it("keeps a change that arrives during a read, and reads again once that read is done", async () => {
		let answer: (v: unknown) => void = () => {}
		mocked.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)) as never)
		const layer = createDataLayer()
		const entry = layer.acquire("m", args("1"), { doctypes: ["Load Order"] })
		fire("list_update", { doctype: "Load Order", name: "L1" }) // saved after the first read began
		await vi.advanceTimersByTimeAsync(0)
		expect(mocked).toHaveBeenCalledTimes(1)
		mocked.mockResolvedValueOnce("new")
		answer("old")
		await vi.advanceTimersByTimeAsync(2000)
		expect(mocked).toHaveBeenCalledTimes(2)
		expect(entry.state.data).toBe("new")
	})

	it("never reads again on its own when the block's component declares no refresh modes", async () => {
		mocked.mockResolvedValue("x")
		const layer = createDataLayer()
		layer.acquire("m", args("1"), { doctypes: ["Load Order"], modes: [] })
		await vi.runAllTimersAsync()
		fire("list_update", { doctype: "Load Order", name: "L1" })
		await vi.advanceTimersByTimeAsync(5000)
		expect(mocked).toHaveBeenCalledTimes(1)
	})
})

describe("useBlockData", () => {
	beforeEach(() => {
		mocked.mockReset()
	})

	it("reads again when the arguments change, ignores the old answer and reports a refusal to the block", async () => {
		const answers: Record<string, { resolve: (v: unknown) => void; reject: (e: unknown) => void }> = {}
		mocked.mockImplementation(
			(_m, a) => new Promise((resolve, reject) => (answers[String(a?.load)] = { resolve, reject })) as never,
		)
		const load = ref<string | null>(null)
		const denied = vi.fn()
		const Reader = defineComponent(() => {
			const { data, loading } = useBlockData<string>("m", () => (load.value ? args(load.value) : null))
			return () => h("p", loading.value ? "loading" : (data.value ?? "nothing"))
		})
		let layer: DataLayer | undefined
		const w = mount(
			defineComponent(() => {
				layer = provideDataLayer()
				provideDenied(denied)
				return () => h(Reader)
			}),
		)
		expect(layer).toBeDefined()
		expect(w.text()).toBe("nothing")
		expect(mocked).not.toHaveBeenCalled()
		load.value = "A"
		await flushPromises()
		expect(w.text()).toBe("loading")
		load.value = "B"
		await flushPromises()
		expect((mocked.mock.calls[0][2] as AbortSignal).aborted).toBe(true)
		answers.B.resolve("load B")
		answers.A.resolve("load A")
		await flushPromises()
		expect(w.text()).toBe("load B")
		expect(denied).not.toHaveBeenCalled()
		load.value = "C"
		await flushPromises()
		answers.C.reject(new ApiError([{ code: "PermissionError", message: "no" }]))
		await flushPromises()
		expect(denied).toHaveBeenCalledTimes(1)
	})
})
