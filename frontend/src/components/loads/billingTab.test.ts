// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const passthrough = dc({
		setup:
			(_p, { slots }) =>
			() =>
				h("div", slots.default?.()),
	})
	return {
		// Like Frappe UI: `label` wins over aria-label; slot text is shown as is.
		Button: dc({
			inheritAttrs: false,
			props: { label: String },
			emits: ["click"],
			setup:
				(p, { emit, attrs, slots }) =>
				() =>
					h(
						"button",
						{ "aria-label": p.label ?? attrs["aria-label"], onClick: () => emit("click") },
						p.label ?? slots.default?.(),
					),
		}),
		TextInput: passthrough,
		TabButtons: passthrough,
		DatePicker: passthrough,
		toast: { success: vi.fn() },
	}
})

import LoadBillingTab from "./LoadBillingTab.vue"
import type { LoadSummary } from "@/types"

const base = {
	name: "id-1",
	load_number: "L-00042",
	status: "Delivered",
	currency: "USD",
	total_sell: 2300,
	total_buy: 1800,
	margin: 500,
	assigned_carrier: "c1",
	can_invoice: true,
	can_bill_carrier: true,
	can_open_invoices: true,
	invoices: [],
} as unknown as LoadSummary

function render(over: Partial<LoadSummary>) {
	return mount(LoadBillingTab, {
		props: { load: { ...base, ...over } as LoadSummary },
		global: { stubs: { WritePreviewDialog: true } },
	})
}

describe("LoadBillingTab", () => {
	it("shows people without invoice access a summary: no party, no link", () => {
		const w = render({
			can_invoice: false,
			can_bill_carrier: false,
			can_open_invoices: false,
			invoices: [
				{
					doctype: "Sales Invoice",
					name: "ACC-SINV-3",
					status: "Unpaid",
					docstatus: 1,
					party: null,
					posting_date: "2026-12-14",
					grand_total: 2300,
					outstanding_amount: 2300,
					currency: "USD",
					url: null,
					summary_only: true,
				},
			],
		})
		const row = w.findAll("tbody tr")[0]
		expect(row.text()).toContain("ACC-SINV-3")
		expect(row.find("a").exists()).toBe(false)
		expect(w.text()).toContain("A summary of this load's invoices")
	})

	it("offers both drafts once delivered, and lists each side's invoices", () => {
		const w = render({})
		// Short labels under headers that already name the invoice; the accessible name says which.
		expect(w.findAll("button").map((b) => b.text())).toEqual(["Create", "Create"])
		expect(w.findAll("button").map((b) => b.attributes("aria-label"))).toEqual([
			"Create customer invoice",
			"Create carrier bill",
		])
		const listed = render({
			can_invoice: false,
			invoices: [
				{
					doctype: "Sales Invoice",
					name: "ACC-SINV-1",
					status: "Unpaid",
					docstatus: 1,
					party: "Acme",
					posting_date: "2026-12-14",
					grand_total: 2300,
					outstanding_amount: 2300,
					currency: "USD",
					url: "/desk/sales-invoice/ACC-SINV-1",
				},
			],
		})
		const rows = listed.findAll("tbody tr").map((r) => r.text().replace(/\s+/g, " "))
		expect(rows[0]).toContain("ACC-SINV-1")
		expect(rows[0]).toContain("$2,300.00")
		expect(rows[1]).toContain("No carrier bill yet.")
	})

	it("shows invoice amounts to the cent", () => {
		const w = render({
			invoices: [
				{
					doctype: "Sales Invoice",
					name: "ACC-SINV-2",
					status: "Partly Paid",
					docstatus: 1,
					party: "Acme",
					posting_date: "2026-12-14",
					grand_total: 2300.49,
					outstanding_amount: 0.49,
					currency: "USD",
					url: "/desk/sales-invoice/ACC-SINV-2",
				},
			],
		})
		const row = w.findAll("tbody tr")[0].text()
		expect(row).toContain("$2,300.49")
		expect(row).toContain("$0.49")
	})

	it("explains why the carrier bill waits when no carrier is assigned", () => {
		const w = render({ can_invoice: false, can_bill_carrier: false, assigned_carrier: null })
		expect(w.text()).toContain("Needs an assigned carrier")
	})
})
