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
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit, attrs, slots }) =>
				() =>
					h(
						"button",
						{
							"aria-label": p.label ?? attrs["aria-label"],
							disabled: p.disabled,
							onClick: () => emit("click"),
						},
						p.label ?? slots.default?.(),
					),
		}),
		TextInput: passthrough,
		Tooltip: passthrough,
		TabButtons: passthrough,
		DatePicker: passthrough,
		toast: { success: vi.fn() },
	}
})

import LoadBillingTab from "./LoadBillingTab.vue"
import type { LoadCharge, LoadCharges } from "@/modules/charges"
import type { LoadInvoice, LoadSummary } from "@/types"

const none = { count: 0, amount: 0, invoice: null, submitted: false, can_supplement: false }
const charges = (over: Partial<LoadCharges> = {}): LoadCharges => ({
	base: { sell_rate: 2050, buy_rate: 1700, fsc_sell: 250, fsc_buy: 150, rate_override: false },
	rows: [],
	pending: { count: 0, sell: 0, buy: 0 },
	uninvoiced: { sales: none, purchase: none },
	planned_now: false,
	can_add: true,
	can_approve: false,
	invoice_submit: "Save as Draft",
	...over,
})
const detention: LoadCharge = {
	name: "row-1",
	accessorial: "Detention",
	description: "Stop 2 · Dallas DC, 4h 10m at stop",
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
	added_by: "Marco D.",
	receipt: null,
	receipt_name: null,
	sales_invoice: null,
	purchase_invoice: null,
	why_pending: "limit",
}
const invoice = (over: Partial<LoadInvoice>): LoadInvoice => ({
	doctype: "Sales Invoice",
	name: "SINV-0412",
	status: "Partly Paid",
	docstatus: 1,
	party: "Acme",
	posting_date: "2026-12-14",
	grand_total: 2385,
	outstanding_amount: 1385,
	currency: "USD",
	url: "/desk/sales-invoice/SINV-0412",
	...over,
})

const base = {
	name: "id-1",
	load_number: "L-00042",
	status: "Delivered",
	currency: "USD",
	origin_title: "Chicago, IL",
	destination_title: "Dallas, TX",
	total_sell: 2300,
	total_buy: 1850,
	margin: 450,
	margin_pct: 19.6,
	assigned_carrier: "c1",
	can_invoice: true,
	can_bill_carrier: true,
	can_open_invoices: true,
	invoices: [],
	charges: charges(),
} as unknown as LoadSummary

function render(over: Partial<LoadSummary>) {
	return mount(LoadBillingTab, {
		props: { load: { ...base, ...over } as LoadSummary },
		global: {
			stubs: {
				WritePreviewDialog: true,
				AddChargeDialog: true,
				ChargeDecisionDialog: true,
				InvoiceDialog: true,
				Tooltip: true,
			},
		},
	})
}
const text = (w: ReturnType<typeof render>) => w.text().replace(/\s+/g, " ")

describe("LoadBillingTab", () => {
	it("lists linehaul and fuel, then each charge with both sides and why it waits (board 219)", () => {
		const w = render({
			charges: charges({ rows: [detention], pending: { count: 1, sell: 135, buy: 112.5 } }),
		})
		const rows = w.findAll("[data-charge]").map((r) => r.text().replace(/\s+/g, " "))
		expect(rows[0]).toContain("Linehaul")
		expect(rows[0]).toContain("Chicago, IL → Dallas, TX")
		expect(rows[0]).toContain("Carrier × $1,700.00")
		expect(rows[1]).toContain("Fuel Surcharge")
		expect(rows[2]).toContain("2.25 h × $60.00")
		expect(rows[2]).toContain("Carrier × $50.00")
		expect(rows[2]).toContain("Carrier $112.50")
		expect(rows[2]).toContain("Pending")
		expect(rows[2]).toContain("Over the automatic limit")
		expect(text(w)).toContain("1 Pending")
		expect(text(w)).toContain("Pending · 1 charges, not counted")
		expect(text(w)).toContain("Sell $135.00 · Buy $112.50")
	})

	it("shows Approve and Reject only to approvers", () => {
		const pending = charges({ rows: [detention], pending: { count: 1, sell: 135, buy: 112.5 } })
		expect(render({ charges: pending }).find('[aria-label="Approve Detention"]').exists()).toBe(false)
		const finance = render({ charges: { ...pending, can_approve: true } })
		expect(finance.find('[aria-label="Approve Detention"]').exists()).toBe(true)
		expect(finance.find('[aria-label="Reject Detention"]').exists()).toBe(true)
	})

	it("offers a supplemental invoice once the side's invoice is submitted (board 223)", () => {
		const w = render({
			charges: charges({
				uninvoiced: {
					sales: { count: 2, amount: 185, invoice: "SINV-0412", submitted: true, can_supplement: true },
					purchase: none,
				},
			}),
		})
		expect(text(w)).toContain("2 approved charges, $185.00, aren't invoiced.")
		expect(text(w)).toContain("SINV-0412 is submitted, so they go on a supplemental invoice.")
		expect(w.find('[aria-label="Create supplemental customer invoice"]').exists()).toBe(true)
	})

	it("says nothing is charged yet when there are no rates or charges (board 219a)", () => {
		const w = render({
			charges: charges({
				base: { sell_rate: 0, buy_rate: 0, fsc_sell: 0, fsc_buy: 0, rate_override: false },
			}),
		})
		expect(text(w)).toContain("No charges yet")
		expect(w.findAll("[data-charge]")).toHaveLength(0)
	})

	it("shows totals entered by hand even with no charge lines", () => {
		const w = render({
			total_sell: 1800,
			total_buy: 1500,
			charges: charges({ base: { sell_rate: 0, buy_rate: 0, fsc_sell: 0, fsc_buy: 0, rate_override: true } }),
		})
		expect(w.findAll("[data-charge]")).toHaveLength(0)
		const totals = w.find('[data-part="vecto.load.billing.totals"]')
		expect(totals.exists()).toBe(true)
		expect(totals.text()).toContain("$1,800.00")
		expect(text(w)).toContain("The load's totals are entered by hand")
	})

	it("lists invoices with side, kind and payment; the summary has no links", () => {
		const w = render({
			invoices: [
				invoice({}),
				invoice({
					doctype: "Purchase Invoice",
					name: "PINV-0288",
					status: "Draft",
					docstatus: 0,
					grand_total: 1935,
					outstanding_amount: 1935,
					vecto_supplemental: 1,
				}),
			],
		})
		const rows = w
			.find('[data-part="vecto.load.billing.invoices"]')
			.findAll("tbody tr")
			.map((r) => r.text().replace(/\s+/g, " "))
		expect(rows[0]).toContain("Customer")
		expect(rows[0]).toContain("Part Paid · $1,000.00 received")
		expect(rows[1]).toContain("Supplemental")
		expect(rows[1]).toContain("Unpaid")
		const summary = render({
			can_open_invoices: false,
			invoices: [invoice({ url: null, party: null, summary_only: true })],
		})
		expect(summary.find('[data-part="vecto.load.billing.invoices"] tbody a').exists()).toBe(false)
		expect(text(summary)).toContain("A summary of this load's invoices")
	})

	it("holds Create Sales Invoice with what is missing, and offers Mark POD Received (boards 209, 209a)", async () => {
		const w = render({
			invoice_blocked: [
				{ code: "NO_POD", message: "L-00042 has no POD yet" },
				{ code: "NO_CUSTOMER_RATE", message: "L-00042 has no customer rate" },
			],
		})
		const panel = w.find('[data-part="vecto.load.billing.blocked"]')
		expect(panel.text()).toContain("Missing for Billing")
		expect(panel.text()).toContain("No proof of delivery")
		expect(panel.text()).toContain("No customer rate")
		const sales = w.findAll("button").find((b) => b.text() === "Create Sales Invoice")!
		expect(sales.attributes("disabled")).toBeDefined()
		await panel
			.findAll("button")
			.find((b) => b.text() === "Mark POD Received")!
			.trigger("click")
		expect(w.emitted("markPod")).toHaveLength(1)
		expect(render({}).find('[data-part="vecto.load.billing.blocked"]').exists()).toBe(false)
	})

	it("offers the invoice buttons the server allows", () => {
		const labels = (w: ReturnType<typeof render>) => w.findAll("button").map((b) => b.text())
		expect(labels(render({}))).toEqual(["Add Charge", "Create Sales Invoice", "Create Carrier Invoice"])
		expect(
			labels(render({ can_invoice: false, can_bill_carrier: false, charges: charges({ can_add: false }) })),
		).toEqual([])
	})
})
