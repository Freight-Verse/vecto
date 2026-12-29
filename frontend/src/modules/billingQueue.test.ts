import { describe, expect, it } from "vitest"
import {
	createLine,
	invoiceLabel,
	rowInvoiceLabel,
	pageTotals,
	queueColumns,
	queueSearchArgs,
	skipLine,
	type QueueRow,
} from "./billingQueue"

const row = (over: Partial<QueueRow> = {}): QueueRow => ({
	name: "id-1",
	load_number: "L-00110",
	customer: "s1",
	customer_title: "Acme Retail",
	carrier: "c1",
	carrier_title: "Ridgeline Freight",
	delivered: "2026-12-19T15:30:00-06:00",
	pod_received: true,
	customer_rate: 1090,
	carrier_cost: 950,
	margin: 140,
	margin_percent: 12.8,
	currency: "USD",
	invoice_status: "ready",
	invoice: null,
	carrier_bill: "waiting",
	purchase_invoice: null,
	...over,
})

describe("billing queue", () => {
	it("shows the board's columns: the facility's delivery day, POD, money and the invoice state", () => {
		const cols = Object.fromEntries(queueColumns().map((c) => [c.key.split(".").pop(), c]))
		const r = row()
		expect(cols.delivered.value(r)).toBe("Sat 19 Dec") // the facility's date, not the browser's
		expect(cols.documents.value(r)).toBe("POD Received")
		expect(cols.documents.value(row({ pod_received: false }))).toBe("POD Missing")
		expect(cols.customer_rate.value(r)).toBe("$1,090")
		expect(cols.margin_percent.value(r)).toBe("12.8%")
		expect(cols.margin_percent.value(row({ margin_percent: null }))).toBe("—")
		const drafted = row({ invoice_status: "draft", invoice: "SINV-0413" })
		expect(cols.invoice_status.value(drafted)).toBe("Draft")
		expect(cols.invoice_status.title?.(drafted)).toBe("Draft · SINV-0413")
	})

	it("calls a submitted invoice Submitted: Vecto doesn't send it", () => {
		expect(invoiceLabel("submitted")).toBe("Submitted")
		expect(invoiceLabel("waiting_for_pod")).toBe("Waiting for POD")
		expect(rowInvoiceLabel({ invoice_status: "ready", invoice_cancelled: true })).toBe("Invoice Cancelled")
		expect(rowInvoiceLabel({ invoice_status: "ready" })).toBe("Ready to Invoice")
	})

	it("passes complete filters to the server", () => {
		expect(
			queueSearchArgs([
				{ field: "invoice_status", op: "Is", value: "ready" },
				{ field: "customer", op: "Is", value: "" },
			]),
		).toEqual({ invoice_status: "ready" })
	})

	it("totals the page per currency, never converted", () => {
		expect(pageTotals([row(), row({ customer_rate: 950, margin: 120 })])).toBe(
			"Page totals · Revenue $2,040 · Margin $260",
		)
		expect(pageTotals([row(), row({ currency: "CAD", customer_rate: 500, margin: 50 })])).toBe(
			"Page totals · Revenue $1,090 · CA$500 · Margin $140 · CA$50",
		)
		expect(pageTotals([])).toBe("")
	})

	it("words the preview's rows as the board does (210b)", () => {
		expect(
			createLine({
				load: "id",
				load_number: "L-00110",
				customer_title: "Acme Retail",
				amount: 1090,
				currency: "USD",
				submit: false,
			}),
		).toBe("Acme Retail · $1,090.00 · new draft Sales Invoice")
		expect(
			createLine({
				load: "id",
				load_number: "L-1",
				customer_title: "Acme Retail",
				amount: 0.49,
				currency: "USD",
				submit: true,
			}),
		).toBe("Acme Retail · $0.49 · new submitted Sales Invoice")
		expect(skipLine({ load: "id", load_number: "L-1", code: "NO_POD", reason: "x", invoice: null })).toBe(
			"No POD received",
		)
		expect(
			skipLine({
				load: "id",
				load_number: "L-1",
				code: "ALREADY_INVOICED",
				reason: "x",
				invoice: "SINV-0398",
			}),
		).toBe("Already invoiced · SINV-0398")
	})
})
