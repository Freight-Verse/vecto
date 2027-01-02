// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils"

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
			emits: ["update:modelValue"],
			setup:
				(p, { emit }) =>
				() =>
					h(
						"div",
						{ "data-test": "tabs" },
						(p.options as { label: string; value: string }[]).map((o) =>
							h("span", { onClick: () => emit("update:modelValue", o.value) }, o.label),
						),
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
// The route, reactive as the router's, so a test can move to another URL while the page is open.
vi.mock("vue-router", async () => {
	const { reactive } = await import("vue")
	const route = reactive({ query: { tab: "aging", period: "90d" } as Record<string, string> })
	return { useRoute: () => route, useRouter: () => ({ replace: vi.fn() }), __route: route }
})
// @ts-expect-error the stand-in's handle on its route
import { __route as route } from "vue-router"
const query = {
	set value(q: Record<string, string>) {
		route.query = q
	},
}
vi.mock("@/components/reports/AiSavedReports.vue", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return { default: dc({ setup: () => () => h("div", { "data-part": "vecto.reports.ai" }) }) }
})
const useLive = vi.fn()
vi.mock("@/realtime", () => ({ useLive: (...a: unknown[]) => useLive(...a) }))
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

enableAutoUnmount(afterEach) // a page left mounted would follow the next test's route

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

	it("shows From Vecto AI once a report is shared with them while the page is open", async () => {
		get.mockReturnValue(new Promise(() => {}))
		const w = mount(Reports)
		await flushPromises()
		expect(w.find('[data-test="tabs"]').text()).not.toContain("From Vecto AI")
		const watcher = useLive.mock.calls.find(([, options]) =>
			JSON.stringify((options as () => unknown)()).includes("Vecto AI Saved Report"),
		)!
		saved.mockResolvedValue({
			items: [{ name: "r1" }],
			next_cursor: null,
			can_save: false,
			shareable_roles: [],
		})
		;(watcher[0] as () => void)()
		await flushPromises()
		expect(w.find('[data-test="tabs"]').text()).toContain("From Vecto AI")
	})

	it("opens From Vecto AI from its link without reading one of the four reports", async () => {
		query.value = { tab: "ai", report: "r1" }
		const w = mount(Reports)
		await flushPromises()
		expect(w.find('[data-part="vecto.reports.ai"]').exists()).toBe(true)
		expect(w.find('[data-test="tabs"]').text()).toContain("From Vecto AI")
		expect(get).not.toHaveBeenCalled()
	})

	it("keeps the other reports' range and currency after a visit to From Vecto AI", async () => {
		query.value = { tab: "margin", period: "custom", from: "2026-01-01", to: "2026-02-01", currency: "CAD" }
		get.mockRejectedValue(new ApiError([{ code: "ERROR", message: "Gateway timeout" }], undefined, 504))
		const w = mount(Reports)
		await flushPromises()
		query.value = { tab: "ai" } // its URL carries no range or currency
		await flushPromises()
		expect(w.find('[data-part="vecto.reports.ai"]').exists()).toBe(true)
		const reads = get.mock.calls.length
		await w
			.findAll('[data-test="tabs"] span')
			.find((s) => s.text() === "Margin")!
			.trigger("click")
		await flushPromises()
		const args = get.mock.calls.slice(reads).at(-1)![1]
		expect(args).toMatchObject({
			period: "custom",
			date_from: "2026-01-01",
			date_to: "2026-02-01",
			currency: "CAD",
		})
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
