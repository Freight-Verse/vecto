// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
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
		TabButtons: dc({
			props: { options: Array },
			setup: (p) => () =>
				h(
					"div",
					{ "data-test": "tabs" },
					(p.options as { label: string }[]).map((o) => h("span", o.label)),
				),
		}),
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
const query = vi.hoisted(() => ({ value: { tab: "aging", period: "90d" } as Record<string, string> }))
vi.mock("vue-router", () => ({
	useRoute: () => ({ query: query.value }),
	useRouter: () => ({ replace: vi.fn() }),
}))
vi.mock("@/components/reports/AiSavedReports.vue", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return { default: dc({ setup: () => () => h("div", { "data-part": "vecto.reports.ai" }) }) }
})
vi.mock("@/realtime", () => ({ useLive: vi.fn() }))
// The report the page shows; the From Vecto AI list is answered on its own (`saved`).
const get = vi.fn()
const saved = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<object>()),
	get: (method: string, ...a: unknown[]) =>
		method === "vecto.api.ai_reports.search" ? saved(method, ...a) : get(method, ...a),
}))

import Reports from "./Reports.vue"
import { ApiError } from "@/api"

describe("Reports page", () => {
	beforeEach(() => {
		get.mockReset()
		saved.mockReset()
		saved.mockResolvedValue({ items: [], next_cursor: null, can_save: false, shareable_roles: [] })
		query.value = { tab: "aging", period: "90d" }
	})

	it("shows From Vecto AI to someone who can save a report, and not to others", async () => {
		get.mockReturnValue(new Promise(() => {}))
		const tabs = async () => {
			const w = mount(Reports)
			await flushPromises()
			return w.find('[data-test="tabs"]').text()
		}
		expect(await tabs()).not.toContain("From Vecto AI")
		saved.mockResolvedValue({ items: [], next_cursor: null, can_save: true, shareable_roles: [] })
		expect(await tabs()).toContain("From Vecto AI")
		// Someone who can't chat but was shared a report sees it too.
		saved.mockResolvedValue({
			items: [{ name: "r1" }],
			next_cursor: null,
			can_save: false,
			shareable_roles: [],
		})
		expect(await tabs()).toContain("From Vecto AI")
	})

	it("opens From Vecto AI from its link without reading one of the four reports", async () => {
		query.value = { tab: "ai", report: "r1" }
		const w = mount(Reports)
		await flushPromises()
		expect(w.find('[data-part="vecto.reports.ai"]').exists()).toBe(true)
		expect(w.find('[data-test="tabs"]').text()).toContain("From Vecto AI")
		expect(get).not.toHaveBeenCalled()
	})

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
