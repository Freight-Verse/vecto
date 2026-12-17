# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 2 — Load Order API

import frappe

from vecto.api import tender as tender_api


@frappe.whitelist(methods=["POST"])
def tender_load(load_order, carrier, offered_rate=None, dry_run=True, idempotency_key=None):
	"""Deprecated: use vecto.api.tender.create. Same preview, idempotency key, audit and result as that tool."""
	return tender_api.create(
		load_order, carrier, offered_rate, dry_run=dry_run, idempotency_key=idempotency_key
	)
