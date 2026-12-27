# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Order helpers: totals and status log. Not whitelisted."""

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, now_datetime


def compute_load_totals(doc):
	"""Set total_sell, total_buy, margin, margin_pct. With rate_override the totals are typed in; only unplanned
	charges approved since (brief 0038) move them, by their amount, so the load agrees with its invoices."""
	from vecto.services.charges import amounts

	for row in doc.get("accessorials") or []:
		row.total, row.carrier_total = amounts(row)
	if cint(doc.rate_override):  # cint: "0" from an API call is off, as the database will store it
		_add_late_charges(doc)
		return

	customer_accessorials = 0
	carrier_accessorials = 0
	for row in doc.get("accessorials") or []:
		if (row.get("approval") or "Approved") != "Approved":
			continue  # pending and rejected charges count nowhere (brief 0038)
		customer_accessorials += flt(row.total)
		carrier_accessorials += flt(row.carrier_total)

	doc.total_sell = flt(doc.sell_rate) + flt(doc.fsc_sell) + customer_accessorials
	doc.total_buy = flt(doc.buy_rate) + flt(doc.fsc_buy) + carrier_accessorials
	doc.margin = flt(doc.total_sell) - flt(doc.total_buy)
	if flt(doc.total_sell):
		doc.margin_pct = flt(doc.margin) / flt(doc.total_sell) * 100
	else:
		doc.margin_pct = 0


def _late_charges(doc) -> tuple[float, float]:
	"""(customer, carrier) totals of the approved unplanned charges: those a typed-in total can't have included."""
	from vecto.services.charges import amounts

	sell = buy = 0.0
	for row in (doc.get("accessorials") if doc else None) or []:
		planned = row.get("planned")
		if (planned is None or planned) or (row.get("approval") or "Approved") != "Approved":
			continue
		customer, carrier = amounts(row)
		sell += customer
		buy += carrier
	return sell, buy


def _add_late_charges(doc) -> None:
	before = doc.get_doc_before_save()
	if not before or not cint(before.get("rate_override")):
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


# Status categories where a stop's actual times record (briefs 0032, 0035), however the load is saved.
STOP_TIME_FROM = ("In Transit", "Delivered", "Billing")
ACTUAL_FIELDS = ("actual_datetime", "actual_departure")


def _moment(value):
	return get_datetime(value) if value else None


def validate_stops(doc):
	"""An appointment window must not end before it starts; the planned time follows the window's start, also when
	the window moves. Actual times follow the Record Actual Time rules on every save (Desk, REST, the generic tools):
	they change only from In Transit on, never in the future, and departure isn't before arrival."""
	from vecto.services.status import category_of

	before = None if doc.is_new() else doc.get_doc_before_save()
	old = {s.name: s for s in (before.get("stops") if before else None) or []}
	category = category_of(doc.status)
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
		was = old.get(stop.name)
		moved = was and _moment(was.window_start) != _moment(stop.window_start)
		# A planned time that followed the old window follows the new one; one entered apart from it stays.
		followed = (
			was
			and (not was.scheduled_datetime or _moment(was.scheduled_datetime) == _moment(was.window_start))
			and _moment(stop.scheduled_datetime)
			== _moment(was.scheduled_datetime)  # not set in this same edit
		)
		if moved and followed:
			stop.scheduled_datetime = stop.window_start
		elif stop.window_start and not stop.scheduled_datetime:
			stop.scheduled_datetime = stop.window_start
		changed = [f for f in ACTUAL_FIELDS if _moment(stop.get(f)) != _moment(was.get(f) if was else None)]
		if not changed:
			continue
		# A pickup arrival can be entered while Dispatched; the Record Actual Time action starts at In Transit.
		if category not in ("Dispatched", *STOP_TIME_FROM):  # set or cleared: a closed load's times stay
			frappe.throw(
				_("Stop {0}: actual times record once the load is in transit.").format(stop.idx),
				title="STOP_TIME_NOT_YET",
			)
		if any(stop.get(f) and get_datetime(stop.get(f)) > now_datetime() for f in changed):
			frappe.throw(
				_("Stop {0}: an actual time can't be in the future.").format(stop.idx), title="TIME_IN_FUTURE"
			)
		if (
			stop.actual_datetime
			and stop.actual_departure
			and get_datetime(stop.actual_departure) < get_datetime(stop.actual_datetime)
		):
			frappe.throw(
				_("Stop {0}: departure can't be before arrival.").format(stop.idx),
				title="DEPARTURE_BEFORE_ARRIVAL",
			)
