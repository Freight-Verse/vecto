// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { defineComponent, h, ref } from "vue"

vi.mock("@/api", async (orig) => ({ ...(await orig<typeof import("@/api")>()), get: vi.fn() }))

import { ApiError, get } from "@/api"
import { createDataLayer, provideDataLayer, provideDenied, useBlockData, type DataLayer } from "./data"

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
