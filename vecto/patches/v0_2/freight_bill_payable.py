import frappe
from frappe.utils import flt

from vecto.services.billing import posted_tax


def execute():
	"""Existing freight bills get their tax and To Pay from their live Purchase Invoice (Approve didn't set taxes or
	turn rounding off before), else no tax. A draft invoice stops rounding, so it pays the approved lines and tax to the
	cent and passes the submit check; a submitted one keeps what it posted, and To Pay says so."""
	frappe.reload_doc("vecto_billing", "doctype", "freight_bill")
	for bill in frappe.get_all("Freight Bill", fields=["name", "approved_total", "purchase_invoice"]):
		tax, payable = 0.0, flt(bill.approved_total)
		invoice = None
		if bill.purchase_invoice and frappe.db.get_value(
			"Purchase Invoice", bill.purchase_invoice, "docstatus"
		) in (0, 1):
			invoice = frappe.get_doc("Purchase Invoice", bill.purchase_invoice)
			tax = flt(
				sum(
					posted_tax(t)
					for t in invoice.taxes
					if t.add_deduct_tax != "Deduct" and t.category in ("Total", "Valuation and Total")
				),
				2,
			)
			payable = flt(flt(bill.approved_total) + tax, 2)
			if invoice.docstatus == 0 and not invoice.disable_rounded_total:
				invoice.disable_rounded_total = 1
				invoice.flags.dont_auto_add_taxes = True
				frappe.db.savepoint("freight_bill_payable")
				try:
					invoice.save(ignore_permissions=True)  # a patch runs for the site, not a user
				except frappe.ValidationError:
					frappe.db.rollback(
						save_point="freight_bill_payable"
					)  # nothing half-saved goes with the rest
					frappe.clear_last_message()
					frappe.log_error(
						title=f"Freight bill {bill.name}: couldn't turn rounding off on {invoice.name}"
					)
			elif invoice.docstatus == 1:
				withheld = sum(
					posted_tax(t)
					for t in invoice.taxes
					if t.add_deduct_tax == "Deduct" and t.get("is_tax_withholding_account")
				)
				posted = (
					invoice.grand_total
					if invoice.disable_rounded_total or not invoice.rounded_total
					else invoice.rounded_total
				)
				payable = flt(posted + withheld, 2)  # what it posted, before withholding
		frappe.db.set_value(
			"Freight Bill",
			bill.name,
			{"tax": tax, "payable_total": payable},
			update_modified=False,
		)
