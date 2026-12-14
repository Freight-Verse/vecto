// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		Button: dc({
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit, slots }) =>
				() =>
					h("button", { disabled: p.disabled, onClick: () => emit("click") }, [
						slots.prefix?.(),
						p.label,
						slots.default?.(),
					]),
		}),
		Dropdown: dc({
			props: { options: Array },
			setup:
				(p, { slots }) =>
				() =>
					h("div", [
						slots.default?.(),
						...(
							p.options as { options: { label: string; disabled?: boolean; onClick: () => void }[] }[]
						).flatMap((g) =>
							g.options.map((o) =>
								h("button", { "data-menu": o.label, disabled: o.disabled, onClick: o.onClick }, o.label),
							),
						),
					]),
		}),
	}
})
vi.mock("frappe-ui/charts", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		BarChart: dc({
			props: { data: Array },
			setup: (p) => () => h("div", { "data-chart": JSON.stringify(p.data) }),
		}),
	}
})

const get = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (...a: unknown[]) => get(...a),
}))

import ReportView from "./ReportView.vue"
import ViewSwitcher from "@/components/list/ViewSwitcher.vue"

// The summary's money shape (brief 0018): flat fields only when one currency covers the group.
type Part = [string, number, number, number]
function money(parts: Part[]) {
	const by_currency = parts.map(([currency, count, sell, buy]) => ({
		currency,
		count,
		total_sell: sell,
		total_buy: buy,
		margin: sell - buy,
		margin_pct: Math.round(((sell - buy) / sell) * 1000) / 10,
	}))
	const one = by_currency.length === 1 ? by_currency[0] : null
	return {
		count: by_currency.reduce((n, p) => n + p.count, 0),
		currency: one?.currency ?? null,
		total_sell: one?.total_sell ?? null,
		total_buy: one?.total_buy ?? null,
		margin: one?.margin ?? null,
		margin_pct: one?.margin_pct ?? null,
		by_currency,
	}
}

const row = (n: string, shipper: string, sell: number, buy: number) => ({
	name: n,
	load_number: n,
	shipper,
	shipper_title: shipper,
	origin_title: "A",
	destination_title: "B",
	delivery_date: "2026-12-16",
	total_sell: sell,
	total_buy: buy,
	margin: sell - buy,
	margin_pct: ((sell - buy) / sell) * 100,
})

describe("ReportView", () => {
	it("orders groups by the summary, puts each load under its customer, and totals every match", async () => {
		get.mockImplementation(async (method: string, args: Record<string, unknown>) => {
			expect(args.costed).toBe(true)
			if (method === "vecto.api.load.summary")
				return {
					groups: [
						{ key: "s2", title: "Big Co", ...money([["USD", 1, 900, 600]]) },
						{ key: "s1", title: "Small Co", ...money([["USD", 2, 300, 200]]) },
					],
					total: money([["USD", 3, 1200, 800]]),
				}
			return {
				items: [row("L-1", "s1", 100, 50), row("L-2", "s1", 200, 150), row("L-3", "s2", 900, 600)],
				next_cursor: null,
			}
		})
		const w = mount(ReportView, { props: { searchArgs: { query: "x" }, currency: "USD" } })
		await flushPromises()
		const lines = w.findAll("tbody tr").map((r) => r.text().replace(/\s+/g, " "))
		expect(lines[0]).toContain("Big Co · 1")
		expect(lines[1]).toContain("L-3")
		expect(lines[2]).toContain("Small Co · 2")
		expect(w.find("tfoot").text()).toContain("Total · 3 Loads")
		expect(w.find("tfoot").text()).toContain("$1,200")

		await w
			.findAll("button")
			.find((b) => b.text() === "Show Chart")!
			.trigger("click")
		expect(JSON.parse(w.find("[data-chart]").attributes("data-chart")!)).toEqual([
			{ customer: "Big Co", margin: 300 },
			{ customer: "Small Co", margin: 100 },
		])
		await w.findAll("tbody tr")[1].trigger("click")
		expect(w.emitted("preview")?.[0][0]).toMatchObject({ load_number: "L-3" })
	})

	it("shows each currency's total, converts nothing, and turns the chart off", async () => {
		get.mockImplementation(async (method: string) =>
			method === "vecto.api.load.summary"
				? {
						groups: [
							{
								key: "s1",
								title: "Mixed Co",
								...money([
									["USD", 1, 1000, 800],
									["EUR", 1, 700, 500],
								]),
							},
						],
						total: money([
							["USD", 1, 1000, 800],
							["EUR", 1, 700, 500],
						]),
					}
				: {
						items: [
							{ ...row("L-1", "s1", 1000, 800), currency: "USD" },
							{ ...row("L-2", "s1", 700, 500), currency: "EUR" },
						],
						next_cursor: null,
					},
		)
		const w = mount(ReportView, { props: { searchArgs: {}, currency: "USD" } })
		await flushPromises()
		const lines = w.findAll("tbody tr").map((r) => r.text().replace(/\s+/g, " "))
		expect(lines[2]).toContain("€700")
		expect(w.find("tfoot").text()).toContain("$1,000 · €700")
		expect(w.find("tfoot").text()).not.toContain("1,700")
		expect(
			w
				.findAll("button")
				.find((b) => b.text() === "Show Chart")!
				.attributes("disabled"),
		).toBeDefined()
	})
})

describe("ViewSwitcher", () => {
	it("shows the current view and offers only built views", async () => {
		const views = [
			{ key: "list", label: "List View", icon: "viewList" as const, ready: true },
			{ key: "report", label: "Report View", icon: "viewReport" as const, ready: true },
			{ key: "kanban", label: "Kanban View", icon: "viewKanban" as const, ready: false },
		]
		const w = mount(ViewSwitcher, { props: { views, modelValue: "report" } })
		expect(w.find("button").text()).toContain("Report View")
		expect(w.find('[data-menu="Kanban View · Coming Soon"]').attributes("disabled")).toBeDefined()
		await w.find('[data-menu="List View"]').trigger("click")
		expect(w.emitted("update:modelValue")?.[0]).toEqual(["list"])
	})
})
