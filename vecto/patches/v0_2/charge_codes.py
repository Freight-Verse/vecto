# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0038: a load's charge names become charge codes (Accessorial). The default codes come first; any other name
already on a load gets a Flat code of its own, on the shared Accessorial Item, so every saved charge links one.
Existing charges were part of the agreed rate: planned and approved."""

import frappe


def execute():
	from vecto.install import _leaf, create_default_charge_codes

	uom = next((u for u in ("Nos", "Unit") if frappe.db.exists("UOM", u)), None)
	create_default_charge_codes(uom, _leaf("Item Group", "Services"))
	detail = frappe.qb.DocType("Load Accessorial Detail")
	names = (
		frappe.qb.from_(detail)
		.select(detail.accessorial)
		.where(detail.accessorial.isnotnull() & (detail.accessorial != ""))
		.distinct()
		.run(pluck=True)
	)
	for name in names:
		if not frappe.db.exists("Accessorial", name):
			frappe.get_doc(
				{
					"doctype": "Accessorial",
					"accessorial_name": name,
					"charge_type": "Flat",
					"billable_to": "Both",
					"is_active": 1,
				}
			).insert(ignore_permissions=True)  # migration runs as Administrator
	frappe.qb.update(detail).set(detail.planned, 1).where(detail.planned.isnull()).run()
	frappe.qb.update(detail).set(detail.approval, "Approved").where(
		detail.approval.isnull() | (detail.approval == "")
	).run()
