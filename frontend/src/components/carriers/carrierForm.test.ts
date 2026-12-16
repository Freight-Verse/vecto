// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"

vi.mock("frappe-ui", async () => {
	const { h } = await import("vue")
	const input = (props: { modelValue?: unknown }) => h("input", { value: props.modelValue ?? "" })
	return { TextInput: input, Select: input, DatePicker: input }
})

import CarrierComplianceTab from "./CarrierComplianceTab.vue"
import type { CarrierDetail } from "@/types"

const carrier = {
	name: "c1",
	carrier_name: "Mesa Freight",
	compliance: "review",
	authority_status: "Active",
	safety_rating: "Satisfactory",
	status: "Inactive",
	auto_liability_amount: 1000000,
	auto_liability_expiry: "2027-10-01",
	cargo_insurance_amount: 100000,
	cargo_insurance_expiry: "2027-01-05",
	compliance_detail: {
		state: "review",
		reasons: [{ code: "CARRIER_INACTIVE", message: "The carrier is Inactive.", field: "status" }],
		insurance: {
			auto: { amount: 1000000, expiry: "2027-10-01", days_left: 290, state: "ok" },
			cargo: { amount: 100000, expiry: "2027-01-05", days_left: 20, state: "expiring" },
		},
		documents: [
			{ type: "W-9", required: true, has_expiry: false, on_file: true, expiry: null, state: "ok" },
			{
				type: "Carrier Agreement",
				required: true,
				has_expiry: false,
				on_file: false,
				expiry: null,
				state: "missing",
			},
			{
				type: "Operating Authority Letter",
				required: false,
				has_expiry: false,
				on_file: false,
				expiry: null,
				state: "not_on_file",
			},
		],
	},
} as unknown as CarrierDetail

describe("CarrierComplianceTab", () => {
	it("shows the state, its reasons and each check; documents not required and not on file are left out", () => {
		const w = mount(CarrierComplianceTab, {
			props: { carrier, editable: false, fieldErrors: {}, currency: "USD", draft: null },
		})
		expect(w.text()).toContain("Review")
		expect(w.text()).toContain("The carrier is Inactive.")
		expect(w.text()).toContain("Expires in 20 days")
		expect(w.text()).toContain("Missing")
		expect(w.text()).not.toContain("Operating Authority Letter")
		expect(w.text()).toContain("Only a Carrier Manager or TMS Admin can change compliance.")
		expect(w.find("input").exists()).toBe(false)
	})

	it("lets a carrier manager edit the compliance fields", () => {
		const draft = { fields: { authority_status: "Active" }, tables: {} }
		const w = mount(CarrierComplianceTab, {
			props: { carrier, editable: true, fieldErrors: {}, currency: "USD", draft: draft as never },
		})
		expect(w.findAll("input").length).toBe(7)
		expect(w.text()).not.toContain("Only a Carrier Manager")
	})
})
