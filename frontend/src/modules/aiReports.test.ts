import { describe, expect, it } from "vitest"
import {
	barRows,
	comparable,
	rangeText,
	rowLabel,
	specToSave,
	valueText,
	whoText,
	type ReportResult,
	type ReportRow,
} from "./aiReports"

const row = (over: Partial<ReportRow> = {}): ReportRow => ({
	key: "k",
	label: "Northwind",
	value: 3,
	count: 3,
	currency: null,
	unit: null,
	...over,
})

function result(over: Partial<ReportResult> = {}): ReportResult {
	return {
		spec: {
			doctype: "Load Order",
			filters: [],
			date_field: "delivery_date",
			period: "30d",
			group_by: "assigned_carrier",
			measure: "count",
			show_as: "bar",
		},
		rows: [row(), row({ key: "b", label: "Acme", value: 1, count: 1 })],
		left_out: 0,
		total: 4,
		show_as: "bar",
		description: {
			data: "Loads",
			period: "Last 30 days",
			grouped_by: "Assigned Carrier",
			measure: "Count of loads",
		},
		columns: [
			{ key: "label", label: "Assigned Carrier" },
			{ key: "value", label: "Count of loads" },
		],
		currencies: [],
		units: [],
		range: { from: "2026-11-20", to: "2026-12-19" },
		...over,
	}
}

describe("Vecto AI reports", () => {
	it("reads a count, money in its currency and a weight with its unit", () => {
		expect(valueText(row({ value: 1200 }), "count")).toBe("1,200")
		expect(valueText(row({ value: 1200.5, currency: "USD" }), "sum")).toBe("$1,200.50")
		expect(valueText(row({ value: 44000, unit: "lb" }), "sum")).toBe("44,000 lb")
		expect(valueText(row({ value: null }), "avg")).toBe("—")
	})

	it("names the currency on each row only when the result has more than one", () => {
		const usd = row({ currency: "USD" })
		expect(rowLabel(usd, { rows: [usd, row({ currency: "USD" })] })).toBe("Northwind")
		const cad = row({ currency: "CAD" })
		expect(rowLabel(cad, { rows: [cad, usd] })).toBe("Northwind · CAD")
		// A weight with no unit is a group of its own, and says so.
		const none = row({ unit: null })
		expect(rowLabel(none, { rows: [none, row({ unit: "kg" })] })).toBe("Northwind · No Unit")
	})

	it("compares bars only within one currency and one unit", () => {
		expect(comparable(result())).toBe(true)
		expect(
			comparable(
				result({ currencies: ["CAD", "USD"], rows: [row({ currency: "CAD" }), row({ currency: "USD" })] }),
			),
		).toBe(false)
		expect(
			comparable(result({ units: ["kg", "lb"], rows: [row({ unit: "kg" }), row({ unit: "lb" })] })),
		).toBe(false)
		// `units` lists only units that are set: kilograms beside weights with no unit still aren't one scale.
		expect(comparable(result({ units: ["kg"], rows: [row({ unit: "kg" }), row({ unit: null })] }))).toBe(
			false,
		)
		// A bar can't show a loss: a negative value makes it a table.
		expect(comparable(result({ rows: [row({ value: -5 }), row({ value: 2 })] }))).toBe(false)
		expect(barRows(result())).toEqual([
			{ label: "Northwind", value: 3, text: "3" },
			{ label: "Acme", value: 1, text: "1" },
		])
	})

	it("saves a rolling range as asked, or the days it counted as fixed dates", () => {
		const r = result()
		expect(specToSave(r, true, "table")).toEqual({ ...r.spec, show_as: "table" })
		expect(specToSave(r, false, "bar")).toEqual({
			...r.spec,
			period: "custom",
			from: "2026-11-20",
			to: "2026-12-19",
		})
		// Without a date field there are no days to fix.
		const undated = result({ spec: { ...r.spec, date_field: undefined, period: undefined }, range: null })
		expect(specToSave(undated, false, "bar")).toEqual({ ...undated.spec, show_as: "bar" })
	})

	it("writes a range with the year once when both days are in it", () => {
		expect(rangeText({ from: "2026-11-20", to: "2026-12-19" })).toBe("20 Nov – 19 Dec 2026")
		expect(rangeText({ from: "2025-12-20", to: "2026-01-19" })).toBe("20 Dec 2025 – 19 Jan 2026")
		expect(rangeText(null)).toBe("")
	})

	it("says who can see a report", () => {
		expect(whoText({ only_me: true, roles: [], mine: true })).toBe("Only You")
		expect(whoText({ only_me: false, roles: ["Dispatcher", "TMS Admin"], mine: true })).toBe(
			"Dispatcher, TMS Admin",
		)
	})
})
