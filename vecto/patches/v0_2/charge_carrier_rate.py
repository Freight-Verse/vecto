# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0038 part 2: a charge bills the customer its `rate` and pays the carrier its `carrier_rate`. Before, one rate
was both: a charge on the carrier side gets that rate as its carrier rate, and a Carrier-only charge no customer rate.
Each row's two totals follow. Amounts don't change, so the loads' totals and invoices stay as they are."""

import frappe
from frappe.query_builder.functions import Coalesce


def execute():
	detail = frappe.qb.DocType("Load Accessorial Detail")
	qty = Coalesce(detail.quantity, 1)
	(
		frappe.qb.update(detail)
		.set(detail.carrier_rate, detail.rate)
		.where(detail.billable_to.isin(["Carrier", "Both"]) & (Coalesce(detail.carrier_rate, 0) == 0))
		.run()
	)
	frappe.qb.update(detail).set(detail.rate, 0).where(detail.billable_to == "Carrier").run()
	frappe.qb.update(detail).set(detail.carrier_rate, 0).where(
		detail.billable_to.notin(["Carrier", "Both"]) | detail.billable_to.isnull()
	).run()
	(
		frappe.qb.update(detail)
		.set(detail.total, qty * Coalesce(detail.rate, 0))
		.set(detail.carrier_total, qty * Coalesce(detail.carrier_rate, 0))
		.run()
	)
