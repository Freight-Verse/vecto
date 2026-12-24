# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0038: charges billed before this release are marked as on their load's invoice, so a supplemental invoice
never bills them again. Before it, each side had one invoice that held all its charges with a rate."""

import frappe

SIDES = (
	("Sales Invoice", "sales_invoice", ("Customer", "Both", "", None)),
	("Purchase Invoice", "purchase_invoice", ("Carrier", "Both")),
)


def execute():
	if not frappe.db.has_column("Sales Invoice", "vecto_load_order"):
		return
	detail = frappe.qb.DocType("Load Accessorial Detail")
	for doctype, field, sides in SIDES:
		invoices = frappe.get_all(
			doctype,
			filters={"vecto_load_order": ["is", "set"], "docstatus": ["<", 2]},
			fields=["name", "vecto_load_order"],
			order_by="creation asc",
		)
		first = {}
		for inv in invoices:
			first.setdefault(inv.vecto_load_order, inv.name)
		for load, invoice in first.items():
			side = detail.billable_to.isin([s for s in sides if s is not None])
			if None in sides:  # an empty Billable To ("" or NULL) was the customer's
				side = side | detail.billable_to.isnull()
			(
				frappe.qb.update(detail)
				.set(detail[field], invoice)
				.where(
					(detail.parent == load)
					& (detail.parenttype == "Load Order")
					& (detail[field].isnull() | (detail[field] == ""))
					& (detail.rate != 0)
					& side
				)
				.run()
			)
