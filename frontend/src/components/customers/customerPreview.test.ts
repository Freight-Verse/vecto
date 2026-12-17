// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		Button: dc({
			props: { label: String },
			emits: ["click"],
			setup:
				(p, { emit, attrs }) =>
				() =>
					h("button", { ...attrs, onClick: () => emit("click") }, p.label),
		}),
	}
})

import CustomerPreview from "./CustomerPreview.vue"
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
	credit_used: 10500,
	credit_percent: 105,
	credit_status: "over",
	open_loads: 4,
	revenue_90d: 42000,
	last_pickup: null,
	url: "",
}

describe("CustomerPreview", () => {
	it("shows credit at a glance with a full meter when over the limit", () => {
		const w = mount(CustomerPreview, { props: { row, overlay: false, canCreateLoad: true } })
		expect(w.find("aside").attributes("aria-label")).toBe("Preview of Bluewater Beverages")
		expect(w.text()).toContain("Over Limit")
		expect(w.text()).toContain("BLUE · Dallas, TX · Net 30")
		expect(w.find('[role="meter"]').attributes("aria-valuenow")).toBe("105")
		expect(w.find('[role="meter"] div').attributes("style")).toContain("width: 100%")
	})

	it("offers New Load only with permission, and emits the row", async () => {
		const w = mount(CustomerPreview, { props: { row, overlay: false, canCreateLoad: true } })
		await w
			.findAll("button")
			.find((b) => b.text() === "New Load")!
			.trigger("click")
		expect(w.emitted("new-load")?.[0]).toEqual([row])
		const noCreate = mount(CustomerPreview, { props: { row, overlay: false, canCreateLoad: false } })
		expect(noCreate.findAll("button").map((b) => b.text())).not.toContain("New Load")
	})

	it("hides the meter for a customer without a limit", () => {
		const none = { ...row, credit_limit: null, credit_percent: null, credit_status: "none" as const }
		const w = mount(CustomerPreview, { props: { row: none, overlay: false, canCreateLoad: false } })
		expect(w.find('[role="meter"]').exists()).toBe(false)
		expect(w.text()).toContain("No Limit")
	})
})
