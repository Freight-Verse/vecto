// @vitest-environment happy-dom
import { beforeEach, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

const get = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (...a: unknown[]) => get(...a),
}))

import { ApiError } from "@/api"
import { useSpace } from "./space"

beforeEach(() => {
	setActivePinia(createPinia())
	get.mockReset()
})

it("going back to the loaded Space drops a request for another one still going", async () => {
	const store = useSpace()
	get.mockResolvedValueOnce({ id: "vecto", pages: [] })
	await store.load("vecto")
	let fail!: (e: unknown) => void
	get.mockImplementationOnce(() => new Promise((_, reject) => (fail = reject)))
	const missing = store.load("missing")
	await store.load("vecto") // the user went back to /loads
	fail(new ApiError([{ code: "NOT_FOUND", message: "No such Space" }]))
	await missing
	expect(store.error).toBeNull()
	expect(store.loading).toBe(false)
	expect(store.space?.id).toBe("vecto")
})
