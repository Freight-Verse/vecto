// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { nextTick } from "vue"

const post = vi.fn().mockResolvedValue({})
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: vi.fn().mockResolvedValue({
		page: "load-list",
		layout: { version: 1, filters: [{ field: "load_type", op: "Is", value: "FTL" }], view: "list" },
		locked_paths: [],
		source: "User",
	}),
	post: (...a: unknown[]) => post(...a),
}))

import { usePageLayout } from "./pageLayout"

type L = { filters: unknown[]; view: string }
const normalize = (saved: Partial<L> | undefined): L => ({
	filters: saved?.filters ?? [],
	view: saved?.view ?? "list",
})

describe("usePageLayout.applyOnce", () => {
	beforeEach(() => {
		vi.useFakeTimers()
		post.mockClear()
	})
	afterEach(() => vi.useRealTimers())

	async function settle() {
		await nextTick()
		await vi.advanceTimersByTimeAsync(2000)
	}

	it("shows a link's filter without saving it over the user's own", async () => {
		const layout = usePageLayout<L>("load-list", normalize)
		await layout.load()
		const link = [{ field: "customer", op: "Is", value: "c1" }]
		layout.applyOnce({ filters: link })
		await settle()
		expect(layout.state.value.filters).toEqual(link)
		expect(post).not.toHaveBeenCalled()

		// Another change saves it, still with the user's own filters.
		layout.state.value = { ...layout.state.value, view: "kanban" }
		await settle()
		expect(post).toHaveBeenCalledTimes(1)
		expect(post.mock.calls[0][1].layout).toMatchObject({
			view: "kanban",
			filters: [{ field: "load_type", op: "Is", value: "FTL" }],
		})
	})

	it("saves the filter once the user changes it: then it's theirs", async () => {
		const layout = usePageLayout<L>("load-list", normalize)
		await layout.load()
		layout.applyOnce({ filters: [{ field: "customer", op: "Is", value: "c1" }] })
		await settle()
		const mine = [{ field: "customer", op: "Is Not", value: "c1" }]
		layout.state.value = { ...layout.state.value, filters: mine }
		await settle()
		expect(post.mock.calls.at(-1)?.[1].layout.filters).toEqual(mine)
	})
})
