import { describe, expect, it } from "vitest"
import {
	approvedOf,
	billSearchArgs,
	liveBill,
	editsToSend,
	linesToSend,
	linesTotal,
	needsReason,
	parseAmount,
	carrierPayText,
	paymentText,
	signedAmount,
	skipText,
	stillUndecided,
	toApprove,
	type BillLine,
} from "./freightBills"

const line = (over: Partial<BillLine>): BillLine => ({
	name: "l1",
	line_type: "Linehaul",
	accessorial: null,
	charge: "Linehaul",
	description: null,
	billed: 1250,
	agreed: 1250,
	approved: 1250,
	check: "Matches",
	check_text: "",
	decision: null,
	reason: null,
	load_charge: null,
	...over,
})

describe("freight bills", () => {
	it("signs the difference and keeps cents (board 208a)", () => {
		expect(signedAmount(150, "USD")).toBe("+$150.00")
		expect(signedAmount(-3, "USD")).toBe("-$3.00")
		expect(signedAmount(0, "USD")).toBe("$0.00")
		expect(signedAmount(null, "USD")).toBe("—")
	})

	it("Carrier Pay tells a hidden payment from a draft invoice", () => {
		const paid = { status: "Paid", submitted: true, outstanding: 0, total: 1850 }
		expect(carrierPayText({ purchase_invoice: null, payment: null, currency: "USD" })).toBe(
			"Not approved yet",
		)
		expect(carrierPayText({ purchase_invoice: "PI-1", payment: null, currency: "USD" })).toBe(
			"Payment details follow Purchase Invoice access; ask Finance.",
		)
		expect(
			carrierPayText({ purchase_invoice: "PI-1", payment: { ...paid, submitted: false }, currency: "USD" }),
		).toBe("Draft: submitted in ERPNext")
		expect(carrierPayText({ purchase_invoice: "PI-1", payment: paid, currency: "USD" })).toBe(
			"Paid · $1,850.00",
		)
	})

	it("reads payment from the submitted invoice only (board 208b)", () => {
		const p = { status: "Partly Paid", submitted: true, outstanding: 950, total: 1850 }
		expect(paymentText(p, "USD")).toBe("Part Paid · $900.00 of $1,850.00 paid")
		expect(paymentText({ ...p, outstanding: 0 }, "USD")).toBe("Paid · $1,850.00")
		expect(paymentText({ ...p, outstanding: 1850 }, "USD")).toBe("Unpaid · $1,850.00 due")
		expect(paymentText({ ...p, submitted: false }, "USD")).toBeNull()
		expect(paymentText(null, "USD")).toBeNull()
		// In the invoice's own currency, whatever the bill page passes.
		expect(paymentText({ ...p, currency: "EUR" }, "USD")).toBe("Part Paid · €900.00 of €1,850.00 paid")
	})

	it("searches the chosen view; a status filter looks at every bill", () => {
		expect(billSearchArgs("to_review", [])).toEqual({ view: "to_review" })
		expect(
			billSearchArgs("to_review", [
				{ field: "status", op: "Is", value: "Posted" },
				{ field: "carrier", op: "Is", value: "" },
			]),
		).toEqual({ view: "all", status: "Posted" })
	})

	it("sends the lines as typed: blank ones dropped, half-filled ones kept for the server to name", () => {
		const lines = [
			{ charge: "Linehaul", billed: "1,700" },
			{ charge: "Fuel Surcharge", billed: "" },
			{ charge: "", billed: "" },
			{ charge: "", billed: "85" },
		]
		expect(linesToSend(lines)).toEqual([
			{ charge: "Linehaul", billed: 1700 },
			{ charge: "Fuel Surcharge", billed: null },
			{ charge: "", billed: 85 },
		])
		expect(linesTotal(lines)).toBe(1785)
		expect(parseAmount("$1,250.50")).toBe(1250.5)
		expect(parseAmount("abc")).toBeNull()
		// Commas only between groups of three: a mistyped amount is refused, never read as a different one.
		expect(parseAmount("12,50")).toBeNull()
		expect(parseAmount("1 2")).toBeNull()
		expect(parseAmount("1,2345")).toBeNull()
		expect(parseAmount("1,234,567.5")).toBe(1234567.5)
		expect(parseAmount(" 85 ")).toBe(85)
	})

	it("pays an accepted line as billed, a cut one nothing, else the typed amount (206b)", () => {
		const detention = line({
			name: "d",
			line_type: "Charge",
			charge: "Detention",
			billed: 150,
			agreed: null,
			approved: 0,
			check: "Not Agreed",
		})
		const fuel = line({
			name: "f",
			charge: "Fuel Surcharge",
			billed: 240,
			agreed: 200,
			approved: 200,
			check: "Over Agreed",
		})
		expect(approvedOf(detention, { decision: "Accepted" })).toBe(150)
		expect(approvedOf(detention, { decision: "Cut" })).toBe(0)
		expect(approvedOf(fuel, { approved: "220" })).toBe(220)
		expect(approvedOf(fuel, undefined)).toBe(200)
		const lines = [line({}), detention, fuel]
		expect(toApprove(lines, {})).toBe(1450)
		expect(stillUndecided(lines, {}).map((l) => l.name)).toEqual(["d"])
		expect(stillUndecided(lines, { d: { decision: "Cut" } })).toEqual([])
		expect(needsReason(fuel, { approved: "220" })).toBe(true)
		expect(needsReason(fuel, undefined)).toBe(false)
		expect(needsReason(detention, { decision: "Accepted" })).toBe(false) // no agreed amount to exceed
		expect(
			editsToSend(lines, { d: { decision: "Accepted" }, f: { approved: "220", reason: "Fuel index" } }),
		).toEqual([
			{ line: "d", decision: "Accepted" },
			{ line: "f", approved: 220, reason: "Fuel index" },
		])
	})

	it("says why Approve Matched skips a bill (211c)", () => {
		expect(skipText({ bill: "a", bill_number: "FB-1", code: "NOT_MATCHED", reason: "x" })).toBe(
			"Needs review on the bill",
		)
		expect(skipText({ bill: "a", bill_number: "FB-1", code: "OTHER", reason: "Because" })).toBe("Because")
	})
})

describe("tolerance", () => {
	it("allows the larger of the amount and the percent (board 212)", async () => {
		const { toleranceAllowance } = await import("./freightBills")
		expect(toleranceAllowance(1250, 25, 2)).toBe(25)
		expect(toleranceAllowance(3400, 25, 2)).toBe(68)
		expect(toleranceAllowance(200, 0, 0)).toBe(0)
	})
})

describe("amounts to approve", () => {
	it("holds Approve for a blank or malformed amount instead of paying 0", async () => {
		const { invalidAmounts } = await import("./freightBills")
		const lines = [line({ name: "a" }), line({ name: "b" })]
		expect(
			invalidAmounts(lines, { a: { approved: "" }, b: { approved: "12.3.4" } }).map((l) => l.name),
		).toEqual(["a", "b"])
		expect(invalidAmounts(lines, { a: { approved: "0" } })).toEqual([]) // an explicit 0 pays nothing
		expect(invalidAmounts(lines, { a: { approved: "", decision: "Cut" } })).toEqual([])
	})
})

it("a live read waits while the page holds decisions and the bill changed; otherwise it applies", () => {
	const seen = { modified: "2026-12-28 10:00:00" }
	const corrected = { modified: "2026-12-28 10:05:00" }
	expect(liveBill(seen, corrected, true)).toBe("hold")
	expect(liveBill(seen, corrected, false)).toBe("apply")
	expect(liveBill(seen, { ...seen }, true)).toBe("apply")
	expect(liveBill(null, corrected, true)).toBe("apply")
})
