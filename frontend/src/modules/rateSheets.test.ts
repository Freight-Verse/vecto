import { describe, expect, it } from "vitest"
import {
	bandRows,
	rowAmount,
	dieselText,
	endError,
	errorRowsCsv,
	importLabel,
	importResultText,
	laneArgs,
	lineDraft,
	lineErrors,
	lineValues,
	minChargeText,
	parseRate,
	percentText,
	priceBars,
	sheetSearchArgs,
	stepText,
	type ImportRow,
	type RateLine,
} from "./rateSheets"

const line: RateLine = {
	name: "l1",
	idx: 3,
	origin_type: "State",
	origin_value: "TX",
	destination_type: "State",
	destination_value: "GA",
	equipment_type: "Dry Van",
	mode: "FTL",
	base_rate: 2000,
	rate_unit: "Flat",
	min_charge: 0,
	used: 23,
}

describe("rate sheet list", () => {
	it("a status filter looks at every sheet, so an expired one is found from Active Sheets", () => {
		expect(sheetSearchArgs("active", [{ field: "status", op: "Is", value: "Expired" }])).toEqual({
			view: "all",
			status: "Expired",
		})
		expect(sheetSearchArgs("active", [{ field: "party_type", op: "Is", value: "" }])).toEqual({
			view: "active",
		})
	})
})

describe("rate lines", () => {
	it("checks each end by its own type, as typed", () => {
		expect(endError("Zip", "7524")).toBeTruthy()
		expect(endError("Zip", "75247")).toBeNull()
		expect(endError("State", "Tex")).toBeTruthy()
		expect(endError("State", "tx")).toBeNull()
		expect(endError("Zone", "")).toBeTruthy()
		expect(endError("Zone", "Texas Triangle")).toBeNull()
	})

	it("needs a rate above 0 and sends Min Charge only for Per Mile and Per CWT", () => {
		const d = { ...lineDraft(line), base_rate: "0" }
		expect(lineErrors(d).base_rate).toBeTruthy()
		const flat = { ...lineDraft(line), min_charge: "900" }
		expect(lineValues(flat).min_charge).toBe(0)
		const perMile = { ...lineDraft(line), rate_unit: "Per Mile", base_rate: "2.15", min_charge: "950" }
		expect(lineErrors(perMile)).toEqual({})
		expect(lineValues(perMile)).toMatchObject({ base_rate: 2.15, min_charge: 950, rate_unit: "Per Mile" })
	})

	it("stores a state upper case", () => {
		const d = { ...lineDraft(line), destination_value: "ga" }
		expect(lineValues(d).destination_value).toBe("GA")
	})

	it("reads amounts with commas only between groups of three", () => {
		expect(parseRate("2,100.50")).toBe(2100.5)
		expect(parseRate("$2.15")).toBe(2.15)
		expect(parseRate("12,50")).toBeNull()
		expect(parseRate("")).toBeNull()
	})

	it("shows no Min Charge on a Flat line", () => {
		expect(minChargeText({ ...line, min_charge: 900 }, "USD")).toBe("—")
		expect(minChargeText({ ...line, rate_unit: "Per Mile", min_charge: 950 }, "USD")).toContain("950")
	})
})

describe("Test a Lane", () => {
	it("waits for a valid zip or state at both ends and the equipment", () => {
		const o = { zip: "75247", state: "tx" }
		const d = { zip: "", state: "GA" }
		expect(laneArgs("RS-1", o, d, "", "FTL", "", "")).toBeNull()
		expect(laneArgs("RS-1", { zip: "752", state: "" }, d, "Dry Van", "FTL", "", "")).toBeNull()
		expect(laneArgs("RS-1", o, d, "Dry Van", "FTL", "820", "")).toEqual({
			name: "RS-1",
			origin_zip: "75247",
			origin_state: "TX",
			destination_zip: undefined,
			destination_state: "GA",
			equipment_type: "Dry Van",
			mode: "FTL",
			miles: 820,
		})
	})

	it("says which level matched and which a more specific line beat", () => {
		expect(stepText({ level: "State", state: "matched", lane: "TX → GA" })).toContain("TX → GA")
		expect(stepText({ level: "Zone", state: "not_checked", lane: "" })).toBe("Not checked")
		expect(stepText({ level: "State", state: "not_used", lane: "TX → GA" })).toContain("more specific")
	})
})

describe("Import Lines", () => {
	const row = (kind: ImportRow["kind"], extra: Partial<ImportRow> = {}): ImportRow => ({
		row: 2,
		kind,
		line_idx: 1,
		old_rate: 2100,
		error: null,
		origin_type: "Zip",
		origin_value: "75247",
		destination_type: "Zip",
		destination_value: "30318",
		equipment_type: "Dry Van",
		mode: "FTL",
		base_rate: 2150,
		rate_unit: "Flat",
		min_charge: null,
		...extra,
	})

	it("names each row's result", () => {
		expect(importResultText(row("update"), "USD")).toMatch(/Updates line 1: .*2,100.* → .*2,150/)
		expect(importResultText(row("same"), "USD")).toBe("Same as line 1")
		expect(importResultText(row("new"), "USD")).toBe("New line")
		expect(importResultText(row("error", { error: "Zip: 5 digits" }), "USD")).toBe("Zip: 5 digits")
	})

	it("counts only what it writes, and the rows it skips", () => {
		expect(importLabel({ new: 29, update: 9, same: 6, error: 0 })).toBe("Import 38 Lines")
		expect(importLabel({ new: 30, update: 5, same: 0, error: 3 })).toBe("Import 35 Lines, Skip 3")
		expect(importLabel({ new: 1, update: 0, same: 0, error: 0 })).toBe("Import 1 Line")
	})

	it("downloads only the error rows, and a cell can't run as a formula", () => {
		const csv = errorRowsCsv([
			row("new"),
			row("error", { row: 7, origin_value: "=HYPERLINK(1)", error: "Zip: 5 digits" }),
		])
		const lines = csv.split("\r\n")
		expect(lines).toHaveLength(2)
		expect(lines[1]).toContain("'=HYPERLINK(1)")
		expect(lines[1]).toContain("Zip: 5 digits")
	})
})

describe("Fuel Surcharge", () => {
	it("refuses overlapping bands and sorts them", () => {
		expect(
			bandRows([
				{ low: "3.20", high: "3.39", rate: "13.5" },
				{ low: "3.00", high: "3.19", rate: "12" },
			]),
		).toEqual({
			rows: [
				{ diesel_price_low: 3, diesel_price_high: 3.19, surcharge_rate: 12 },
				{ diesel_price_low: 3.2, diesel_price_high: 3.39, surcharge_rate: 13.5 },
			],
			error: null,
		})
		expect(
			bandRows([
				{ low: "3.00", high: "3.20", rate: "12" },
				{ low: "3.20", high: "3.39", rate: "13" },
			]).error,
		).toBeTruthy()
		expect(bandRows([{ low: "3.40", high: "3.20", rate: "12" }]).error).toBeTruthy()
		expect(bandRows([{ low: "", high: "3.20", rate: "12" }]).error).toBeTruthy()
	})

	it("shows diesel with its third decimal only when it has one, and percents as given", () => {
		expect(dieselText(3.71)).toBe("$3.71")
		expect(dieselText(3.715)).toBe("$3.715")
		expect(percentText(13.5)).toBe("13.5%")
		expect(percentText(null)).toBe("—")
	})

	it("draws the weeks oldest first, the highest full height", () => {
		const bars = priceBars([
			{ price_date: "2026-12-08", price: 3.71, source: null },
			{ price_date: "2026-10-06", price: 3.92, source: null },
		])
		expect(bars.map((b) => b.date)).toEqual(["2026-10-06", "2026-12-08"])
		expect(bars[0].height).toBe(1)
		expect(bars[1].height).toBeCloseTo(0.4)
	})

	it("shows a refused row's amounts as the file had them", () => {
		expect(rowAmount(2100, "USD")).toBe("$2,100.00")
		expect(rowAmount("2,1OO", "USD")).toBe("2,1OO")
		expect(rowAmount(null, "USD")).toBe("—")
	})
})
