import { describe, expect, it } from "vitest"
import { formatDate } from "@/list/format"
import {
	exportFileName,
	hasMeasured,
	picksFromQuery,
	refreshGate,
	watchedDoctypes,
	barWidth,
	csvFor,
	moneyOrDash,
	currentReport,
	reportKey,
	laneText,
	type AgingCustomer,
	currencyOptions,
	delayText,
	headText,
	rangeText,
	reportArgs,
	seriesLabel,
	type AgingReport,
	type CarriersReport,
	type Head,
	type MarginReport,
} from "./reports"

const head: Head = {
	range: { from: "2026-09-22", to: "2026-12-20", period: "90d", basis: "delivery_date" },
	currency: "USD",
	currencies: [
		{ currency: "USD", count: 11 },
		{ currency: "CAD", count: 2 },
	],
	left_out: { count: 2, currencies: ["CAD"] },
}

describe("reports", () => {
	it("sends the range, and nothing while a custom range is incomplete or backwards", () => {
		expect(reportArgs("90d", null, null, null)).toEqual({ period: "90d" })
		expect(reportArgs("30d", "2026-01-01", "2026-02-01", "USD")).toEqual({ period: "30d", currency: "USD" })
		expect(reportArgs("custom", "2026-01-01", null, null)).toBeNull()
		expect(reportArgs("custom", "2026-02-01", "2026-01-01", null)).toBeNull()
		expect(reportArgs("custom", "2026-1-1", "2026-02-01", null)).toBeNull()
		expect(reportArgs("custom", "2026-01-01", "2026-01-01", "CAD")).toEqual({
			period: "custom",
			date_from: "2026-01-01",
			date_to: "2026-01-01",
			currency: "CAD",
		})
	})

	it("states the range, the currency and what was left out", () => {
		const sep22 = formatDate("2026-09-22").replace(/\s\d{4}$/, "") // the locale's month name
		const range = `${sep22} – ${formatDate("2026-12-20")}`
		expect(rangeText("2026-09-22", "2026-12-20")).toBe(range)
		expect(range).toMatch(/^22 Sep\S* – 20 Dec 2026$/)
		expect(rangeText("2025-12-01", "2026-01-31")).toBe("1 Dec 2025 – 31 Jan 2026")
		expect(headText("margin", head as MarginReport)).toBe(
			`${range} · by delivery date · USD · 2 in CAD left out`,
		)
		const aging = {
			...head,
			left_out: { count: 0, currencies: [] },
			as_of: "2026-12-20T06:00:00-06:00",
			company: "Demo LLC",
		}
		expect(headText("aging", aging as unknown as AgingReport)).toBe(
			`Balances as of 20 Dec 2026, 06:00 from ERPNext · Days to Pay uses ${range} · USD · Demo LLC`,
		)
	})

	it("offers the range's currencies, the report's own first when the range has none", () => {
		expect(currencyOptions(head)).toEqual(["USD", "CAD"])
		expect(
			currencyOptions({ ...head, currency: "INR", currencies: [{ currency: "USD", count: 3 }] }),
		).toEqual(["INR", "USD"])
		expect(currencyOptions(null)).toEqual([])
	})

	it("scales bars to the largest value and draws nothing for zero or less", () => {
		expect(barWidth(50, [100, 50, 0])).toBe(50)
		expect(barWidth(100, [100, 50])).toBe(100)
		expect(barWidth(0, [100, 0])).toBe(0)
		expect(barWidth(-20, [100, -20])).toBe(0)
		expect(barWidth(5, [0, 0])).toBe(0)
		expect(barWidth(0.1, [1000, 0.1])).toBe(1) // a sliver stays visible
	})

	it("writes delays and chart labels the way the boards do", () => {
		expect(delayText(108)).toBe("1 h 48 min")
		expect(delayText(35)).toBe("35 min")
		expect(delayText(120)).toBe("2 h")
		expect(delayText(null)).toBe("—")
		expect(seriesLabel("2026-10-12", "week")).toBe("12 Oct")
		expect(seriesLabel("2026-10-01", "month")).toBe("Oct 2026")
	})

	it("exports each report's table with plain numbers and its currency", () => {
		const margin = {
			...head,
			kpis: { revenue: 0, margin: 0, margin_pct: null, loads: 0, margin_per_load: null },
			customers: [
				{ shipper: "S1", title: "Acme, Inc", loads: 2, revenue: 1000, margin: 200.5, margin_pct: 20.1 },
			],
			lanes: [
				{
					origin: { city: "Joliet", state: "IL" },
					destination: { city: "Phoenix", state: "AZ" },
					loads: 1,
					revenue: 500,
					margin: 90,
					margin_pct: 18,
				},
			],
		} as unknown as MarginReport
		const m = csvFor("margin", margin)
		// Both tables on screen: the lanes come after the customers.
		expect(m.csv.split(/\r?\n/).filter(Boolean)).toEqual([
			"Table,Name,Loads,Revenue,Margin,Margin %,Currency",
			'Customer,"Acme, Inc",2,1000,200.5,20.1,USD',
			`Lane,${laneText(margin.lanes[0])},1,500,90,18,USD`,
		])
		const carriers = {
			...head,
			kpis: {
				carriers_used: 1,
				on_time_delivery: { pct: 90, n: 10 },
				tender_acceptance: { pct: null, n: 0 },
			},
			min_loads: 5,
			limits: { excellent: 95, good: 90, watch: 80 },
			carriers: [
				{
					carrier: "C1",
					title: "Ridgeline",
					loads: 6,
					on_time_pickup: { pct: 100, n: 6 },
					on_time_delivery: { pct: null, n: 0 },
					tender_acceptance: { pct: 80, n: 5 },
					check_calls: { pct: 50, n: 6 },
					cost_per_mile: null,
					grade: null,
				},
			],
		} as CarriersReport
		const c = csvFor("carriers", carriers)
		expect(c.csv.split(/\r?\n/)[1]).toBe("Ridgeline,6,100,,80,50,,USD,—")
	})

	it("exports aging with the 61+ column the screen shows", () => {
		const row = {
			customer: "S1",
			title: "Acme",
			current: 10,
			"1_30": 0,
			"31_60": 0,
			"61_90": 100.1,
			over_90: 0.2,
			total: 110.3,
			over_60: 100.3, // the server's sum, at the currency's precision
		} satisfies AgingCustomer
		const aging = {
			...head,
			as_of: "2026-12-20 06:00:00",
			company: "Demo LLC",
			kpis: {},
			buckets: [],
			customers: [row],
		} as unknown as AgingReport
		const lines = csvFor("aging", aging).csv.split(/\r?\n/)
		expect(lines[0]).toBe("Customer,Current,1–30,31–60,61+,Total,Currency")
		expect(lines[1]).toBe("Acme,10,0,0,100.3,110.3,USD")
		expect(moneyOrDash(0.49, "USD")).toBe("$0.49") // cents show: a balance under a unit isn't $0
		expect(moneyOrDash(0, "USD")).toBe("—")
	})

	it("shows and exports only the report for what is picked now", () => {
		const a = reportKey("margin", { period: "90d", currency: "USD" })
		const b = reportKey("margin", { period: "30d", currency: "USD" })
		expect(currentReport({ x: 1 }, a, a)).toEqual({ x: 1 })
		expect(currentReport({ x: 1 }, a, b)).toBeNull() // the period changed and the new one hasn't come
		expect(currentReport({ x: 1 }, a, reportKey("aging", { period: "90d", currency: "USD" }))).toBeNull()
		expect(currentReport({ x: 1 }, a, reportKey("margin", null))).toBeNull() // Custom, dates not set
	})

	it("refreshes aging on ERPNext invoices and payments, the other reports on loads", () => {
		expect(watchedDoctypes("aging")).toEqual(
			expect.arrayContaining(["Sales Invoice", "Payment Entry", "Journal Entry"]),
		)
		expect(watchedDoctypes("aging")).not.toContain("Load Order")
		for (const tab of ["margin", "carriers", "on_time"] as const)
			expect(watchedDoctypes(tab)).toEqual(["Load Order", "Tender", "Load Event", "Load Exception"])
	})

	it("runs one more fetch after a slow report instead of dropping it for each live change", () => {
		const gate = refreshGate()
		expect(gate.start("a")).toBe(true)
		expect(gate.start("a")).toBe(false)
		expect(gate.start("a")).toBe(false)
		expect(gate.finish()).toBe(true) // one queued refresh, not two
		expect(gate.start("a")).toBe(true)
		expect(gate.finish()).toBe(false)
		// A different pick always starts its own request.
		expect(gate.start("a")).toBe(true)
		expect(gate.start("b")).toBe(true)
		expect(gate.finish()).toBe(false)
	})

	it("reads the picks from the URL, with defaults for anything missing or unknown", () => {
		expect(
			picksFromQuery({
				tab: "aging",
				period: "custom",
				from: "2026-01-01",
				to: "2026-02-01",
				currency: "EUR",
			}),
		).toEqual({
			tab: "aging",
			period: "custom",
			from: "2026-01-01",
			to: "2026-02-01",
			currency: "EUR",
			ai: false,
			report: undefined,
		})
		expect(picksFromQuery({ tab: "nope" })).toEqual({
			tab: "margin",
			period: "90d",
			from: undefined,
			to: undefined,
			currency: null,
			ai: false,
			report: undefined,
		})
		// From Vecto AI, with the saved report it has open.
		expect(picksFromQuery({ tab: "ai", report: "r1" })).toMatchObject({ ai: true, report: "r1" })
	})

	it("shows the on-time chart only when some period has a measured delivery, 0% included", () => {
		expect(hasMeasured([])).toBe(false)
		expect(hasMeasured([{ n: 0 }, { n: 0 }])).toBe(false)
		expect(hasMeasured([{ n: 0 }, { n: 3 }])).toBe(true)
	})

	it("names an aging export by its balance date, other exports by their range", () => {
		const range = { range: { from: "2025-01-01", to: "2025-12-31" } }
		expect(exportFileName("aging", { ...range, as_of: "2026-12-29 10:15:00" } as never, "aging")).toBe(
			"aging-as-of-2026-12-29.csv",
		)
		expect(exportFileName("margin", range as never, "margin")).toBe("margin-2025-01-01-2025-12-31.csv")
	})
})
