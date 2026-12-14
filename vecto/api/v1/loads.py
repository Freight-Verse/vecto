# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 2 — Load Order API

import frappe
from frappe import _

from vecto.services.load_lifecycle import move_to_category
from vecto.services.status import category_of


@frappe.whitelist()
def tender_load(load_order, carrier, offered_rate=None):
	"""Deprecated Desk action: tender a load. Use vecto.api.tender.create (preview, idempotency) instead."""
	from vecto.services import tendering

	result = tendering.create_tender(
		load_order, carrier, float(offered_rate) if offered_rate else None, dry_run=False
	)
	if not result["ok"]:
		frappe.throw(result["errors"][0]["message"], frappe.ValidationError)
	return {"tender": result["tender"], "load": load_order, "status": "Pending"}
