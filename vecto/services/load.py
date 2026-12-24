# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Order helpers: totals and status log. Not whitelisted."""

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, now_datetime


def compute_load_totals(doc):
	"""Set total_sell, total_buy, margin, margin_pct. With rate_override the totals are typed in; only unplanned
	charges approved since (brief 0038) move them, by their amount, so the load agrees with its invoices."""
	if doc.rate_override:
		_add_late_charges(doc)
		return

	customer_accessorials = 0
	carrier_accessorials = 0
	for row in doc.get("accessorials") or []:
		row.total = flt(row.quantity or 1) * flt(row.rate)
		if (row.get("approval") or "Approved") != "Approved":
			continue  # pending and rejected charges count nowhere (brief 0038)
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


def _late_charges(doc) -> tuple[float, float]:
	"""(customer, carrier) totals of the approved unplanned charges: those a typed-in total can't have included."""
	sell = buy = 0.0
	for row in (doc.get("accessorials") if doc else None) or []:
		planned = row.get("planned")
		if (planned is None or planned) or (row.get("approval") or "Approved") != "Approved":
			continue
		amount = flt(row.quantity or 1) * flt(row.rate)
		if row.billable_to in (None, "", "Customer", "Both"):
			sell += amount
		if row.billable_to in ("Carrier", "Both"):
			buy += amount
	return sell, buy


def _add_late_charges(doc) -> None:
	before = doc.get_doc_before_save()
	if not before or not before.get("rate_override"):
		return  # the override was just set: the typed totals stand
	now, then = _late_charges(doc), _late_charges(before)
	if now == then:
		return
	doc.total_sell = flt(doc.total_sell) + now[0] - then[0]
	doc.total_buy = flt(doc.total_buy) + now[1] - then[1]
	doc.margin = flt(doc.total_sell) - flt(doc.total_buy)
	doc.margin_pct = flt(doc.margin) / flt(doc.total_sell) * 100 if flt(doc.total_sell) else 0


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


def resolve_loads(refs: list[str]) -> list[str]:
	"""`resolve_load` for many references in one query, in order; unknown ones are kept as given."""
	refs = [r for r in refs if r]
	if not refs:
		return []
	rows = frappe.get_all(
		"Load Order",
		or_filters={"name": ["in", refs], "load_number": ["in", refs]},
		fields=["name", "load_number"],
	)
	names = {r.name for r in rows}
	by_number = {r.load_number: r.name for r in rows}
	return [r if r in names else by_number.get(r, r) for r in refs]


def apply_load_defaults(doc):
	"""Weight carries a unit (AGENTS §4): default it from TMS Settings when the load has a weight but no unit.
	Money carries a currency: default it from the customer (brief 0018)."""
	if flt(doc.weight) and not doc.weight_uom:
		doc.weight_uom = frappe.db.get_single_value("TMS Settings", "default_weight_uom") or None
	if not doc.currency:
		doc.currency = default_currency(doc.shipper)


def default_currency(shipper: str | None) -> str | None:
	"""The shipper's ERPNext Customer billing currency when set, else the site currency (brief 0018). Only the
	currency code is read, to default a field the user can see and change."""
	customer = frappe.db.get_value("Shipper", shipper, "erpnext_customer") if shipper else None
	currency = frappe.db.get_value("Customer", customer, "default_currency") if customer else None
	return currency or frappe.db.get_default("currency")


def apply_lane_from_stops(doc):
	"""Origin is the first Pickup stop's location and Destination the last Delivery stop's (DECISION_LOG
	2026-12-14). A load without such stops keeps the Origin and Destination it was given."""
	stops = sorted(doc.stops or [], key=lambda s: (s.sequence or 0, s.idx or 0))
	pickups = [s.location for s in stops if s.stop_type == "Pickup" and s.location]
	deliveries = [s.location for s in stops if s.stop_type == "Delivery" and s.location]
	if pickups:
		doc.origin = pickups[0]
	if deliveries:
		doc.destination = deliveries[-1]


def validate_stops(doc):
	"""An appointment window must not end before it starts; the planned time follows the window's start."""
	for stop in doc.stops or []:
		if (
			stop.window_start
			and stop.window_end
			and get_datetime(stop.window_end) < get_datetime(stop.window_start)
		):
			frappe.throw(
				_("Stop {0}: the window ends before it starts.").format(stop.idx),
				title=_("Invalid Appointment Window"),
			)
		if stop.window_start and not stop.scheduled_datetime:
			stop.scheduled_datetime = stop.window_start
