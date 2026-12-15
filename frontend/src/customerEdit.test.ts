import { describe, expect, it, vi } from "vitest"
import { createCustomerSave, customerChanges, customerDraft, newAddress, newContact } from "./customerEdit"
import { creditWarningText } from "./modules/customers"
import type { CustomerDetail } from "./types"

const customer = {
	name: "c1",
	shipper_name: "Bluewater Beverages",
	customer_code: "BLU",
	phone: null,
	email: null,
	billing_address_line_1: null,
	billing_city: "Atlanta",
	billing_state: "GA",
	billing_zip: null,
	credit_limit: 30000,
	payment_terms: "Net 30",
	contacts: [{ name: "r1", contact_name: "Dana Ortiz", phone: null, email: null, role: null }],
	shipping_addresses: [
		{
			name: "a1",
			label: "Main",
			address_line_1: "1 Dock Rd",
			city: null,
			state: null,
			zip: null,
			is_default: 1,
		},
	],
} as unknown as CustomerDetail

describe("customerChanges", () => {
	it("sends only changed fields, and a table as its full list when any row changed", () => {
		const original = customerDraft(customer)
		const draft = customerDraft(customer)
		expect(customerChanges(original, draft)).toEqual({})
		draft.fields.billing_city = "Macon"
		draft.contacts[0].role = "Dispatch"
		draft.contacts.push({ ...newContact(), contact_name: "Priya Nair" })
		expect(customerChanges(original, draft)).toEqual({
			billing_city: "Macon",
			contacts: [
				{ name: "r1", contact_name: "Dana Ortiz", role: "Dispatch", phone: null, email: null },
				{ contact_name: "Priya Nair", role: null, phone: null, email: null },
			],
		})
	})

	it("treats empty text as unchanged null, and a removed address as a table change", () => {
		const original = customerDraft(customer)
		const draft = customerDraft(customer)
		draft.fields.phone = ""
		expect(customerChanges(original, draft)).toEqual({})
		draft.shipping_addresses.splice(0, 1)
		draft.shipping_addresses.push({ ...newAddress(), address_line_1: "2 Dock Rd" })
		expect(customerChanges(original, draft).shipping_addresses).toEqual([
			{ label: null, address_line_1: "2 Dock Rd", city: null, state: null, zip: null, is_default: 0 },
		])
	})
})

describe("createCustomerSave", () => {
	it("previews and commits through vecto.api.customer.update with one key, and flags a stale form", async () => {
		const send = vi.fn().mockResolvedValue({ ok: true, preview: { changes: [] } })
		const { createRecordSave } = await import("./loadEdit")
		const save = createRecordSave(
			"vecto.api.customer.update",
			{ customer_id: "c1" },
			"CUSTOMER_CHANGED",
			send,
		)
		await save.runPreview({ billing_city: "Macon" }, "m1")
		await save.confirm("m1")
		expect(send.mock.calls.map((c) => [c[0], c[1].customer_id, c[1].dry_run])).toEqual([
			["vecto.api.customer.update", "c1", true],
			["vecto.api.customer.update", "c1", false],
		])
		expect(send.mock.calls[1][1].idempotency_key).toBeTruthy()
		const { ApiError } = await import("./api")
		const stale = createRecordSave(
			"vecto.api.customer.update",
			{ customer_id: "c1" },
			"CUSTOMER_CHANGED",
			vi.fn().mockRejectedValue(new ApiError([{ code: "CUSTOMER_CHANGED", message: "changed" }])),
		)
		await stale.runPreview({ billing_city: "Macon" }, "m1")
		expect(stale.state.conflict).toBe(true)
		expect(createCustomerSave("c1").state.step).toBe("idle")
	})
})

describe("creditWarningText", () => {
	it("warns near or over the limit only", () => {
		expect(creditWarningText({ status: "near", percent: 92.4 })).toBe(
			"Open loads and unpaid invoices are at 92% of the credit limit.",
		)
		expect(creditWarningText({ status: "over", percent: 104 })).toContain("104%")
		expect(creditWarningText({ status: "good", percent: 40 })).toBe("")
		expect(creditWarningText({ status: "none", percent: null })).toBe("")
		expect(creditWarningText(null)).toBe("")
	})
})
