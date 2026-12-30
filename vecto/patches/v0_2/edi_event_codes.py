# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0047: the built-in Load Event Types get their X12 214 status codes, where none is set yet."""

import frappe

from vecto.install import DEFAULT_LOAD_EVENT_TYPES


def execute():
	frappe.reload_doc("vecto_tracking", "doctype", "load_event_type")
	for row in DEFAULT_LOAD_EVENT_TYPES:
		if not row.get("x12_status_code") or not frappe.db.exists("Load Event Type", row["event_type_name"]):
			continue
		current = frappe.db.get_value(
			"Load Event Type",
			row["event_type_name"],
			["x12_status_code", "x12_status_code_delivery"],
			as_dict=True,
		)
		if current.x12_status_code or current.x12_status_code_delivery:
			continue  # set by someone: keep theirs
		frappe.db.set_value(
			"Load Event Type",
			row["event_type_name"],
			{
				"x12_status_code": row["x12_status_code"],
				"x12_status_code_delivery": row.get("x12_status_code_delivery"),
			},
			update_modified=False,
		)
