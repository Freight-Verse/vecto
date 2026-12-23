# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""What each load still lacks for its next step (brief 0032).

Fixed checks per status category, computed when read and stored nowhere. Rules use the status category, never a
status name (ADR-0006). Missing items inform only: nothing here refuses a status change (Anupam, 2026-12-22; blocking
belongs to transition rules, #6). The predicates Home's Needs Attention shares (`lacks_carrier`, `pickup_due`,
`pickup_overdue`, `lacks_customer_invoice`) live here so each rule is written once.
"""

from datetime import datetime

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, formatdate, get_datetime, getdate, now_datetime

from vecto.exceptions import VectoError
from vecto.services import carrier as carrier_service
from vecto.services.status import STATUS_CATEGORIES
from vecto.services.tendering import OPEN as OPEN_TENDERS

MAX_LOADS = 50
SEVERITIES = ("danger", "warning")  # most urgent first
# The next category on the main path; Closed and Cancelled have none.
NEXT = {c: STATUS_CATEGORIES[i + 1] for i, c in enumerate(STATUS_CATEGORIES[:-2])}
ON_CARRIER = ("Covered", "Dispatched", "In Transit")  # a carrier is committed to the load
UNCONFIRMED = ("Needed", "Requested")  # appointment categories still to book

LOAD_FIELDS = [
	"name",
	"load_number",
	"status",
	"shipper",
	"equipment_type",
	"sell_rate",
	"buy_rate",
	"assigned_carrier",
	"pod_received",
	"pickup_date",
	"delivery_date",
]


# --- reading --------------------------------------------------------------------------------------------------
def missing(load: str) -> dict:
	"""{load, load_number, category, next_category, items: [{code, severity, message, fix: {tab, action, carrier}}],
	count} for one load the user may read; danger first."""
	if (
		not load
		or not frappe.db.exists("Load Order", load)
		or not frappe.has_permission("Load Order", "read", load)
	):
		raise VectoError("LOAD_NOT_FOUND", _("Load {0} not found").format(load))
	return missing_many([load])[load]


def missing_many(loads: list[str]) -> dict:
	"""{load: as `missing`} for the loads the user may read, in a fixed number of queries; others are left out."""
	if not loads or not frappe.has_permission("Load Order", "read"):
		return {}
	rows = frappe.get_list(
		"Load Order", filters={"name": ["in", list(loads)]}, fields=LOAD_FIELDS, limit_page_length=0
	)
	facts = _Facts(rows)
	return {row.name: _result(row, facts) for row in rows}


def items_to_enforce(load: str, changes: dict | None = None) -> list[dict]:
	"""The load's items for a transition rule (brief 0034), not for display: every check runs whatever the user may
	read (a rule binds everyone who can move the load; only whether a tender, carrier or invoice exists is used), on
	the load with `changes` applied (what the action will set, e.g. the carrier a tender accept assigns). The caller
	checks write permission on the load."""
	rows = frappe.get_all("Load Order", filters={"name": load}, fields=LOAD_FIELDS)
	if not rows:
		return []
	rows[0].update(changes or {})
	return _result(rows[0], _Facts(rows, enforce=True))["items"]


class _Facts:
	"""What the checks read about the loads, in bulk: statuses, stops, tenders, carriers and invoices. `enforce`
	skips the read-permission gates (see items_to_enforce)."""

	def __init__(self, rows: list, enforce: bool = False):
		names = [r.name for r in rows]
		self.categories = dict(frappe.get_all("Load Status", fields=["name", "category"], as_list=True))
		for row in rows:
			row.category = self.categories.get(row.status)
		self.stops = _stops(names)
		appointments = dict(frappe.get_all("Appointment Status", fields=["name", "category"], as_list=True))
		for stops in self.stops.values():
			for s in stops:
				s.appointment_category = appointments.get(s.appointment_status)
		pickup_due(rows, self.stops)
		self.open_tenders = _open_tenders([r.name for r in rows if r.category == "Tendering"], enforce)
		on = [r for r in rows if r.category in ON_CARRIER and r.assigned_carrier]
		self.carriers = _carriers({r.assigned_carrier for r in on}, enforce)
		billed = [r.name for r in rows if r.category in ("Delivered", "Billing")]
		self.no_invoice = _lacks("Sales Invoice", billed, enforce)
		self.no_bill = _lacks("Purchase Invoice", billed, enforce)
		self.now = now_datetime()


def _stops(names: list[str]) -> dict:
	"""{load: [stops in sequence]}. The caller read the loads with the user's permissions."""
	if not names:
		return {}
	stop = frappe.qb.DocType("Load Stop Detail")
	rows = (
		frappe.qb.from_(stop)
		.select(
			stop.parent,
			stop.name,
			stop.sequence,
			stop.stop_type,
			stop.location,
			stop.scheduled_datetime,
			stop.window_start,
			stop.window_end,
			stop.actual_datetime,
			stop.appointment_status,
		)
		.where(stop.parenttype == "Load Order")
		.where(stop.parent.isin(names))
		.orderby(stop.sequence)
		.run(as_dict=True)
	)
	out: dict = {}
	for row in rows:
		out.setdefault(row.parent, []).append(row)
	return out


def _open_tenders(names: list[str], enforce: bool = False) -> set | None:
	"""Loads with a tender waiting for an answer; None when the user can't read tenders (the check is left out)."""
	if not enforce and not frappe.has_permission("Tender", "read"):
		return None
	if not names:
		return set()
	return set(
		(frappe.get_all if enforce else frappe.get_list)(
			"Tender",
			filters={"load_order": ["in", names], "status": ["in", OPEN_TENDERS]},
			pluck="load_order",
			limit_page_length=0,
		)
	)


def _carriers(names: set, enforce: bool = False) -> dict | None:
	"""{carrier: {title, compliance}} for carriers the user may read; None when they can't read carriers."""
	if not enforce and not frappe.has_permission("Carrier", "read"):
		return None
	if not names:
		return {}
	titles = dict(
		(frappe.get_all if enforce else frappe.get_list)(
			"Carrier",
			filters={"name": ["in", list(names)]},
			fields=["name", "carrier_name"],
			as_list=True,
			limit_page_length=0,
		)
	)
	compliance = carrier_service.compliance_map(list(titles))  # only carriers the user may read
	return {name: {"title": titles[name], "compliance": compliance[name]} for name in titles}


def _lacks(doctype: str, names: list[str], enforce: bool = False) -> set | None:
	"""Loads with no `doctype` invoice that isn't cancelled; None when the user can't read that invoice type (the check
	is left out rather than reported missing)."""
	if not enforce and not frappe.has_permission(doctype, "read"):
		return None
	if not names:
		return set()
	# Only whether an invoice exists; no figures are returned, so no per-invoice permission check.
	has = set(
		frappe.get_all(
			doctype,
			filters={"vecto_load_order": ["in", names], "docstatus": ["<", 2]},
			pluck="vecto_load_order",
		)
	)
	return {n for n in names if n not in has}


# --- predicates shared with Needs Attention -------------------------------------------------------------------
def lacks_carrier(row) -> bool:
	return not row.assigned_carrier


def pickup_due(rows: list, stops: dict | None = None) -> None:
	"""Set `pickup_at` on each row: when its first pickup is due (its window, else its scheduled time), or for a
	pickup date alone the end of that day (a date isn't late until the day is over), or None."""
	stops = _stops([r.name for r in rows]) if stops is None else stops
	for row in rows:
		first = next((s for s in stops.get(row.name, []) if s.stop_type == "Pickup"), None)
		start = first and (first.window_start or first.scheduled_datetime)
		row.pickup_at = get_datetime(start) if start else None
		if not row.pickup_at and row.pickup_date:
			row.pickup_at = get_datetime(add_days(getdate(row.pickup_date), 1))


def pickup_overdue(row, now: datetime) -> bool:
	"""A Covered load whose first pickup time has passed: it should be dispatched by now."""
	return row.category == "Covered" and bool(row.pickup_at) and row.pickup_at <= now


def lacks_customer_invoice(names: list[str]) -> set | None:
	"""Loads with no Sales Invoice that isn't cancelled; None when the user can't read Sales Invoices."""
	return _lacks("Sales Invoice", names)


# --- the checks -----------------------------------------------------------------------------------------------
def _item(
	code: str,
	severity: str,
	message: str,
	tab: str,
	action: str | None = None,
	carrier=None,
	detail=None,
	stop=None,
) -> dict:
	"""`detail` is the line under the message; `_result` fills in "Needed for <next category>" when it's None."""
	return {
		"code": code,
		"severity": severity,
		"message": message,
		"detail": detail,
		"fix": {"tab": tab, "action": action, "carrier": carrier, "stop": stop},
	}


def _stop_word(stop) -> str:
	return _("Stop {0} ({1})").format(cint(stop.sequence), _(stop.stop_type))


def _planning(row, f: _Facts, stops: list) -> list:
	items = []
	if not row.shipper:
		items.append(_item("NO_SHIPPER", "danger", _("No customer"), "details"))
	for kind, code in (("Pickup", "NO_PICKUP"), ("Delivery", "NO_DELIVERY")):
		if not any(s.stop_type == kind and s.location for s in stops):
			message = (
				_("No pickup stop with a location")
				if kind == "Pickup"
				else _("No delivery stop with a location")
			)
			items.append(_item(code, "danger", message, "details"))
	for s in stops:
		if s.stop_type in ("Pickup", "Delivery") and not (
			s.scheduled_datetime or s.window_start or s.window_end
		):
			items.append(
				_item(
					"STOP_NOT_TIMED",
					"warning",
					_("{0} has no time or window").format(_stop_word(s)),
					"details",
				)
			)
	if not row.equipment_type:
		items.append(_item("NO_EQUIPMENT", "warning", _("No equipment type"), "details"))
	return items


def _sell(row) -> list:
	return [] if flt(row.sell_rate) > 0 else [_item("NO_SELL_RATE", "warning", _("No sell rate"), "details")]


def _tendering(row, f: _Facts, stops: list) -> list:
	items = []
	if lacks_carrier(row):
		items.append(_item("NO_CARRIER", "warning", _("No carrier"), "tender", "tender"))
	if f.open_tenders is not None and row.name not in f.open_tenders:
		items.append(
			_item("NO_OPEN_TENDER", "warning", _("No tender waiting for an answer"), "tender", "tender")
		)
	return items


def _carrier(row, f: _Facts, stops: list, eligibility: bool) -> list:
	if f.carriers is None or row.assigned_carrier not in f.carriers:
		return []
	c = f.carriers[row.assigned_carrier]
	state = c["compliance"]["state"]
	items = []
	if eligibility and state in ("blocked", "review"):
		action = {"blocked": "Block", "review": "Review"}[state]
		reason = next((r for r in c["compliance"]["reasons"] if r["action"] == action), None)
		text = _("{0} is Blocked") if state == "blocked" else _("{0} needs a compliance review")
		message = text.format(c["title"]) + (f": {reason['message']}" if reason else "")
		items.append(
			_item(
				"CARRIER_NOT_ELIGIBLE",
				"danger",
				message,
				"tender",
				"carrier",
				row.assigned_carrier,
				c["title"],
			)
		)
	delivery = _delivery_day(row, stops)
	today = getdate(f.now)
	if delivery:
		for kind, label in (("auto", _("auto liability")), ("cargo", _("cargo insurance"))):
			expiry = c["compliance"]["insurance"][kind]["expiry"]
			# Already expired is a compliance reason (Block or Review), not this item.
			if expiry and today <= getdate(expiry) < delivery:
				items.append(
					_item(
						"INSURANCE_ENDS_BEFORE_DELIVERY",
						"danger",
						_("{0}'s {1} ends on {2}, before delivery").format(
							c["title"], label, formatdate(expiry)
						),
						"tender",
						"carrier",
						row.assigned_carrier,
						_("{0} · delivery {1}").format(c["title"], formatdate(delivery)),
					)
				)
	return items


def _delivery_day(row, stops: list):
	"""The last delivery's day: its scheduled time, else its window end, else the load's delivery date."""
	last = next((s for s in reversed(stops) if s.stop_type == "Delivery"), None)
	when = last and (last.scheduled_datetime or last.window_end or last.window_start)
	return getdate(when or row.delivery_date) if (when or row.delivery_date) else None


def _appointments(stops: list) -> list:
	return [
		_item(
			"APPOINTMENT_NOT_CONFIRMED",
			"warning",
			_("{0}: appointment not confirmed").format(_stop_word(s)),
			"details",
		)
		for s in stops
		if not s.actual_datetime and s.appointment_category in UNCONFIRMED
	]


def _covered(row, f: _Facts, stops: list) -> list:
	items = _carrier(row, f, stops, eligibility=True)
	if pickup_overdue(row, f.now):
		items.append(
			_item(
				"NOT_DISPATCHED",
				"danger",
				_("Not dispatched, and the pickup time has passed"),
				"tender",
				"dispatch",
			)
		)
	if flt(row.buy_rate) <= 0:
		items.append(_item("NO_BUY_RATE", "warning", _("No buy rate"), "tender"))
	return items + _appointments(stops)


def _dispatched(row, f: _Facts, stops: list) -> list:
	return _carrier(row, f, stops, eligibility=False) + _appointments(stops)


def _in_transit(row, f: _Facts, stops: list) -> list:
	items = _carrier(row, f, stops, eligibility=False)
	return items + [
		_item(
			"NO_PICKUP_TIME",
			"warning",
			_("{0} has no actual pickup time").format(_stop_word(s)),
			"details",
			"stop_time",
			stop=s.name,
		)
		for s in stops
		if s.stop_type == "Pickup" and not s.actual_datetime
	]


def _billing(row, f: _Facts) -> list:
	items = []
	if f.no_invoice is not None and row.name in f.no_invoice:
		items.append(_item("NO_CUSTOMER_INVOICE", "danger", _("No customer invoice"), "billing", "invoice"))
	if f.no_bill is not None and row.name in f.no_bill:
		items.append(_item("NO_CARRIER_BILL", "warning", _("No carrier bill"), "billing", "bill"))
	return items


def _delivered(row, f: _Facts, stops: list) -> list:
	items = [
		_item(
			"NO_DELIVERY_TIME",
			"warning",
			_("{0} has no actual delivery time").format(_stop_word(s)),
			"details",
			"stop_time",
			stop=s.name,
		)
		for s in stops
		if s.stop_type == "Delivery" and not s.actual_datetime
	]
	if not row.pod_received:
		items.append(_item("NO_POD", "danger", _("No proof of delivery"), "details", "pod"))
	return items + _billing(row, f)


# Every item code, in the order the checks run; Load Status Transition rules pick from these (brief 0034).
CODES = (
	"NO_SHIPPER",
	"NO_PICKUP",
	"NO_DELIVERY",
	"NO_PICKUP_TIME",
	"NO_DELIVERY_TIME",
	"NO_EQUIPMENT",
	"NO_SELL_RATE",
	"NO_OPEN_TENDER",
	"NO_CARRIER",
	"NO_BUY_RATE",
	"CARRIER_NOT_ELIGIBLE",
	"INSURANCE_ENDS_BEFORE_DELIVERY",
	"APPOINTMENT_NOT_CONFIRMED",
	"NOT_DISPATCHED",
	"STOP_NOT_TIMED",
	"NO_POD",
	"NO_CUSTOMER_INVOICE",
	"NO_CARRIER_BILL",
)


# The default set (brief 0032). No driver or truck checks: a brokerage may never record them (Anupam, 2026-12-22).
CHECKS = {
	"Draft": lambda row, f, stops: _planning(row, f, stops) + _sell(row),
	"Planning": lambda row, f, stops: _planning(row, f, stops) + _sell(row),
	"Tendering": lambda row, f, stops: _sell(row) + _tendering(row, f, stops),
	"Covered": _covered,
	"Dispatched": _dispatched,
	"In Transit": _in_transit,
	"Delivered": _delivered,
	"Billing": lambda row, f, stops: _billing(row, f),
}


def _result(row, f: _Facts) -> dict:
	check = CHECKS.get(row.category)
	items = check(row, f, f.stops.get(row.name, [])) if check else []
	items.sort(key=lambda i: SEVERITIES.index(i["severity"]))  # stable: the table's order within a severity
	needed = _("Needed for {0}").format(_(NEXT[row.category])) if row.category in NEXT else None
	for i in items:
		i["detail"] = i["detail"] or needed
	return {
		"load": row.name,
		"load_number": row.load_number,
		"category": row.category,
		"next_category": NEXT.get(row.category),
		"items": items,
		"count": len(items),
	}
