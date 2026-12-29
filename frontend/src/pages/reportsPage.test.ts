// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"

// Stand-ins: Frappe UI parts, the router, live updates and the API, so the page mounts on its own.
vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const stub = dc({ setup: () => () => h("div") })
	return {
		Button: dc({
			props: { label: String },
			emits: ["click"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					h("button", { ...attrs, onClick: () => emit("click") }, p.label),
		}),
		DatePicker: stub,
		Select: stub,
		TabButtons: stub,
		Tooltip: dc({
			setup:
				(_p, { slots }) =>
				() =>
					h("span", slots.default?.()),
		}),
	}
})
vi.mock("frappe-ui/charts", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return { BarChart: dc({ setup: () => () => h("div") }) }
})
vi.mock("vue-router", () => ({
	useRoute: () => ({ query: { tab: "aging", period: "90d" } }),
	useRouter: () => ({ replace: vi.fn() }),
}))
vi.mock("@/realtime", () => ({ useLive: vi.fn() }))
const get = vi.fn()
vi.mock("@/api", async (orig) => ({ ...(await orig<object>()), get: (...a: unknown[]) => get(...a) }))

import Reports from "./Reports.vue"
import { ApiError } from "@/api"

describe("Reports page", () => {
	it("offers Retry after a failed read, and Retry reads the report again", async () => {
		get.mockRejectedValueOnce(new ApiError([{ code: "ERROR", message: "Gateway timeout" }], undefined, 504))
		get.mockReturnValue(new Promise(() => {}))
		const w = mount(Reports)
		await flushPromises()
		const retry = w.find('[data-part="vecto.reports.retry"]')
		expect(retry.exists()).toBe(true)
		expect(get).toHaveBeenCalledTimes(1)
		await retry.trigger("click")
		await flushPromises()
		expect(get).toHaveBeenCalledTimes(2)
		expect(get.mock.calls[1][0]).toBe(get.mock.calls[0][0])
	})
})
