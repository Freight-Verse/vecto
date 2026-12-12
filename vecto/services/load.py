# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Order helpers: totals and status log. Not whitelisted."""

import frappe
from frappe.utils import flt, now_datetime


def compute_load_totals(doc):
	"""Set total_sell, total_buy, margin, margin_pct unless rate_override is set."""
	if doc.rate_override:
		return

	customer_accessorials = 0
	carrier_accessorials = 0
	for row in doc.get("accessorials") or []:
		row.total = flt(row.quantity or 1) * flt(row.rate)
		if row.billable_to in (None, "", "Customer", "Both"):
			if row.billable_to != "Carrier":
				customer_accessorials += flt(row.total)
		if row.billable_to in ("Carrier", "Both"):
			carrier_accessorials += flt(row.total)

	doc.total_sell = flt(doc.sell_rate) + flt(doc.fsc_sell) + customer_accessorials
	doc.total_buy = flt(doc.buy_rate) + flt(doc.fsc_buy) + carrier_accessorials
	doc.margin = flt(doc.total_sell) - flt(doc.total_buy)
	if flt(doc.total_sell):
		doc.margin_pct = flt(doc.margin) / flt(doc.total_sell) * 100
	else:
		doc.margin_pct = 0


def status_log_row(doc) -> dict:
	"""Values for a Load Status Log row for the current status, with the lifecycle's notes and source."""
	change = doc.flags.get("status_change") or {}
	return {
		"timestamp": now_datetime(),
		"status": doc.status,
		"updated_by": frappe.session.user,
		"notes": change.get("notes"),
		"source": change.get("source") or "User",
		"idempotency_key": change.get("idempotency_key"),
	}


def append_status_log(doc):
	"""Append a read-only Load Status Log row for the current status (draft documents)."""
	doc.append("status_log", status_log_row(doc))


def resolve_load(ref: str | None) -> str | None:
	"""A Load Order ID from its ID or its load number (people and agents quote the number)."""
	if not ref or frappe.db.exists("Load Order", ref):
		return ref
	return frappe.db.get_value("Load Order", {"load_number": ref}, "name") or ref
