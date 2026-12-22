# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0032: a load with a POD attachment has its POD received."""

import frappe


def execute():
	load = frappe.qb.DocType("Load Order")
	(
		frappe.qb.update(load)
		.set(load.pod_received, 1)
		.where(load.pod_signature.isnotnull())
		.where(load.pod_signature != "")
	).run()
