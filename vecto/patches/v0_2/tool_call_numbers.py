# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0048: every existing Vecto Tool Call gets its audit number (A-00001…, in creation order), its mode and its
call time (its creation). Their
record and What Changed stay empty: earlier calls didn't keep them."""

import frappe

from vecto.services.numbering import ensure_sequences, next_number
from vecto.services.tool_audit import mode_for

BATCH = 500


def execute():
	frappe.reload_doc("vecto_agent", "doctype", "vecto_tool_call")
	frappe.reload_doc("vecto", "doctype", "tms_number_format")
	ensure_sequences()  # the new A- sequence: migrate creates it only after the patches
	while True:
		rows = frappe.get_all(
			"Vecto Tool Call",
			filters={"audit_number": ("is", "not set")},
			fields=["name", "tool", "status", "error_code", "dry_run"],
			order_by="creation asc, name asc",
			limit_page_length=BATCH,
		)
		if not rows:
			break
		for r in rows:
			# set_value: the rows are insert-only for people; their controller refuses any save.
			frappe.db.set_value(
				"Vecto Tool Call",
				r.name,
				{
					"audit_number": next_number("Vecto Tool Call"),
					"mode": mode_for(r.tool, r.status, r.error_code, r.dry_run),
				},
				update_modified=False,
			)
		frappe.db.commit()
	# Their call time is their creation: earlier rows were inserted right after the call.
	call = frappe.qb.DocType("Vecto Tool Call")
	frappe.qb.update(call).set(call.called_at, call.creation).where(call.called_at.isnull()).run()
	frappe.db.commit()
