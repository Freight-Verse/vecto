import { describe, expect, it } from "vitest"
import { CREDIT, CUSTOMER_FILTER_FIELDS, customerColumns, customerSearchArgs } from "./customers"
import type { CustomerRow } from "@/types"

const row: CustomerRow = {
	name: "c1",
	shipper_name: "Bluewater Beverages",
	customer_code: "BLUE",
	billing_city: "Dallas",
	billing_state: "TX",
	payment_terms: "Net 30",
	erpnext_customer: null,
	currency: "USD",
	credit_limit: 10000,
	credit_used: 9200,
	credit_percent: 92,
	credit_status: "near",
	open_loads: 3,
	revenue_90d: 42000,
	last_pickup: "2026-12-14",
	url: "",
}

describe("customer columns", () => {
	it("have stable namespaced IDs in the canvas order (board 45)", () => {
		const cols = customerColumns()
		expect(cols.every((c) => c.key.startsWith("vecto.customer.list."))).toBe(true)
		expect(cols.map((c) => c.label)).toEqual([
			"Customer Name",
			"Code",
			"Credit",
			"Billing City",
			"Payment Terms",
			"Open Loads",
			"Credit Used",
			"Credit Limit",
			"Revenue (90 Days)",
			"Last Pickup",
		])
	})

	it("show the credit badge with its tone, and money in the customer's currency", () => {
		const cols = Object.fromEntries(customerColumns().map((c) => [c.key.split(".").pop(), c]))
		expect(cols.credit.value(row)).toBe("Near Limit")
		expect(cols.credit.tone?.(row)).toBe("warning")
		expect(cols.city.value(row)).toBe("Dallas, TX")
		expect(String(cols.credit_used.value(row))).toContain("9,200")
		expect(cols.credit_limit.value({ ...row, credit_limit: null })).toBeNull()
	})
})

describe("customerSearchArgs", () => {
	it("passes credit keys, and Is Not as the other statuses (none left: an empty list)", () => {
		expect(customerSearchArgs([{ field: "credit_status", op: "Is", value: ["near", "over"] }])).toEqual({
			credit_status: ["near", "over"],
		})
		expect(customerSearchArgs([{ field: "credit_status", op: "Is Not", value: ["good"] }])).toEqual({
			credit_status: ["near", "over", "none"],
		})
		expect(
			customerSearchArgs([{ field: "credit_status", op: "Is Not", value: ["good", "near", "over", "none"] }]),
		).toEqual({ credit_status: [] })
	})

	it("passes payment terms and city, and ignores incomplete conditions", () => {
		expect(
			customerSearchArgs([
				{ field: "payment_terms", op: "Is", value: "Net 30" },
				{ field: "billing_city", op: "Is", value: "Dallas" },
				{ field: "billing_city", op: "Is", value: "" },
			]),
		).toEqual({ payment_terms: "Net 30", billing_city: "Dallas" })
	})

	it("saves credit keys and shows their labels, so a language change keeps the filter", () => {
		const credit = CUSTOMER_FILTER_FIELDS.find((f) => f.key === "credit_status")
		expect(credit?.input).toEqual({
			kind: "multi",
			options: ["good", "near", "over", "none"],
			labels: Object.fromEntries(Object.entries(CREDIT).map(([k, v]) => [k, v.label])),
		})
	})
})
