# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Invoices carry `vecto_main_of` (install.MAIN_KEY): the load of an open main invoice, unique, so two requests can't
both make a load's invoice. The field is made here (after_migrate makes it too, but after the patches) and filled in for
invoices made before it: the first open main invoice of each load and kind."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from vecto.install import MAIN_KEY


def execute():
	if not frappe.db.has_column("Sales Invoice", "vecto_load_order"):
		return  # a site without Vecto's invoice fields yet: setup_billing makes them, all empty
	create_custom_fields({"Sales Invoice": [MAIN_KEY], "Purchase Invoice": [MAIN_KEY]}, update=True)
	for doctype in ("Sales Invoice", "Purchase Invoice"):
		filters = {"vecto_load_order": ["is", "set"], "docstatus": ["<", 2]}
		if frappe.db.has_column(
			doctype, "vecto_supplemental"
		):  # v0.1.1 has none: every invoice was a main one
			filters["vecto_supplemental"] = 0
		first = {}
		for row in frappe.get_all(
			doctype, filters=filters, fields=["name", "vecto_load_order"], order_by="creation asc"
		):
			first.setdefault(row.vecto_load_order, row.name)
		taken = set(frappe.get_all(doctype, filters={"vecto_main_of": ["is", "set"]}, pluck="vecto_main_of"))
		for load, invoice in first.items():
			if load not in taken:
				frappe.db.set_value(doctype, invoice, "vecto_main_of", load, update_modified=False)
