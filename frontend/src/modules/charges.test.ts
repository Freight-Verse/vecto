import { describe, expect, it } from "vitest"
import {
	ageText,
	chargeTotals,
	codeSummary,
	countedAs,
	hoursText,
	pendingAmount,
	pendingSearchArgs,
	quantityText,
	rateLines,
	sideChoices,
	totalLines,
	type ChargeCode,
	type LoadCharge,
	type PendingRow,
} from "./charges"

const charge = (over: Partial<LoadCharge>): LoadCharge => ({
	name: "r1",
	accessorial: "Detention",
	description: null,
	quantity: 2.25,
	unit: "Hour",
	rate: 60,
	carrier_rate: 50,
	sell: 135,
	buy: 112.5,
	billable_to: "Both",
	planned: false,
	approval: "Pending",
	approval_note: null,
	approved_by: null,
	added_by: null,
	receipt: null,
	receipt_name: null,
	sales_invoice: null,
	purchase_invoice: null,
	why_pending: "limit",
	...over,
})
const code = (over: Partial<ChargeCode>): ChargeCode => ({
	name: "Detention",
	accessorial_name: "Detention",
	item: null,
	charge_type: "Per Unit",
	unit: "Hour",
	quantity_from: "Hours at Stop",
	free_quantity: 2,
	default_amount: 60,
	default_carrier_amount: 50,
	billable_to: "Both",
	needs_receipt: 0,
	auto_approve_limit: 100,
	is_active: 1,
	description: null,
	modified: "",
	...over,
})

describe("charges", () => {
	it("shows both sides of a charge as board 219 does", () => {
		expect(rateLines(charge({}), "USD")).toEqual({ first: "2.25 h × $60.00", second: "Carrier × $50.00" })
		expect(totalLines(charge({}), "USD")).toEqual({ first: "$135.00", second: "Carrier $112.50" })
		const layover = charge({
			billable_to: "Carrier",
			quantity: 1,
			unit: "Day",
			rate: 0,
			carrier_rate: 200,
			sell: 0,
			buy: 200,
		})
		expect(rateLines(layover, "USD")).toEqual({ first: "1 day × $200.00", second: null })
		expect(totalLines(layover, "USD")).toEqual({ first: "$200.00", second: "Carrier" })
		const assist = charge({ billable_to: "Customer", quantity: 1, unit: null, rate: 50, sell: 50, buy: 0 })
		expect(rateLines(assist, "USD").first).toBe("1 × $50.00")
		expect(totalLines(assist, "USD")).toEqual({ first: "$50.00", second: "Customer" })
	})

	it("offers the server's sides, one side only for a percent of linehaul", () => {
		const sides = ["Customer", "Carrier", "Both"]
		expect(sideChoices(sides, false).map((o) => o.value)).toEqual(sides)
		expect(sideChoices(sides, true).map((o) => o.value)).toEqual(["Customer", "Carrier"])
		expect(sideChoices(undefined, false)).toEqual([])
	})

	it("works out a new charge's totals per side", () => {
		expect(chargeTotals(2.25, 60, 50, "Both")).toEqual({ sell: 135, buy: 112.5 })
		expect(chargeTotals(1, 50, 40, "Customer")).toEqual({ sell: 50, buy: 0 })
		expect(chargeTotals(1, 50, 40, "Carrier")).toEqual({ sell: 0, buy: 40 })
	})

	it("describes a code under the picker", () => {
		expect(codeSummary(code({}), "USD")).toBe(
			"Per hour after 2h free time at a stop · default $60.00 / carrier $50.00 per hour · no receipt needed · approved automatically up to $100.00",
		)
		expect(
			codeSummary(
				code({
					charge_type: "Flat",
					quantity_from: "Entered",
					unit: null,
					billable_to: "Customer",
					default_amount: 50,
					needs_receipt: 1,
					auto_approve_limit: 0,
				}),
				"USD",
			),
		).toBe("Flat · default $50.00 · needs a receipt · always needs approval")
		expect(countedAs(code({}))).toBe("Per Hour")
		expect(countedAs(code({ charge_type: "Flat" }))).toBe("Flat")
	})

	it("formats quantities, hours and age", () => {
		expect(quantityText(2.25, "Hour")).toBe("2.25 h")
		expect(quantityText(2, "Stop")).toBe("2 stops")
		expect(hoursText(4 + 10 / 60)).toBe("4h 10m")
		expect(hoursText(2)).toBe("2h")
		// The server sends the moment with its offset, so the browser's own zone doesn't matter.
		const now = new Date("2026-12-24T18:00:00Z")
		expect(ageText("2026-12-20T12:00:00-06:00", now)).toBe("4d")
		expect(ageText("2026-12-24T10:00:00-06:00", now)).toBe("2h")
		expect(ageText("2026-12-24T17:30:00+00:00", now)).toBe("30m")
	})

	it("shows Charges to Approve amounts and turns filters into arguments", () => {
		const row = { quantity: 1, unit: "Stop", sell: 75, buy: 50, billable_to: "Both" } as PendingRow
		expect(pendingAmount(row, "USD")).toBe("1 stop · $75.00 / carrier $50.00")
		expect(pendingAmount({ ...row, unit: null, billable_to: "Customer" }, "USD")).toBe("$75.00")
		expect(
			pendingSearchArgs([
				{ field: "reason", op: "Is", value: "receipt" },
				{ field: "carrier", op: "Is", value: "c1" },
				{ field: "carrier", op: "Is", value: "" },
			]),
		).toEqual({ reason: "receipt", carrier: "c1" })
	})
})
