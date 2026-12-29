# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Reports (brief 0043): margin, carrier scorecards, on-time and receivables aging.

- Loads: those in a delivered status category (Delivered, Billing, Closed) whose delivery date is in the range,
  read through `frappe.get_list`, so a user limited to some shippers sees only theirs. One currency per report;
  loads in other currencies are counted in `left_out`, never converted.
- On time: a stop's actual arrival no later than its window end (else window start, else scheduled time) plus the
  On-Time Grace setting. Stops without an arrival aren't counted; every figure carries its n.
- Carrier grade: from on-time delivery, against the three scorecard settings.
- Receivables aging: ERPNext submitted Sales Invoices with an outstanding amount, as of now, for TMS Finance, TMS
  Admins and System Managers.
"""

from datetime import date, timedelta
from itertools import pairwise
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import (
	add_days,
	cint,
	flt,
	get_datetime,
	get_system_timezone,
	getdate,
	now_datetime,
	nowdate,
)

from vecto.exceptions import VectoError

PERIODS = ("30d", "90d", "year", "custom")
MAX_DAYS = 731  # two years
DELIVERED = ("Delivered", "Billing", "Closed")
MIN_SCORECARD_LOADS = 5
TOP = 10
MAX_WEEKS = 26
GRACE_DEFAULT = 30
GRADE_DEFAULTS = (95.0, 90.0, 80.0)  # excellent, good, watch
AGING_ROLES = {"TMS Finance", "TMS Admin", "System Manager"}
REPORT_ROLES = AGING_ROLES | {"Account Manager", "Dispatcher"}  # margin, scorecards and on-time (brief 0043)
BUCKETS = ("current", "1_30", "31_60", "61_90", "over_90")
NO_REASON = "No Reason"

LOAD_FIELDS = [
	"name",
	"load_number",
	"shipper",
	"assigned_carrier",
	"origin",
	"destination",
	"delivery_date",
	"currency",
	"total_sell",
	"total_buy",
	"margin",
	"miles",
]


# --- settings ---------------------------------------------------------------------------------------------------
def grace_minutes() -> int:
	"""TMS Settings `on_time_grace_minutes`; a stored 0 is a real choice, the default when never saved."""
	value = frappe.db.get_singles_dict("TMS Settings").get("on_time_grace_minutes")
	return GRACE_DEFAULT if value in (None, "") else cint(value)


def grade_limits() -> tuple[float, float, float]:
	"""(excellent_from, good_from, watch_from), each its default when never saved."""
	stored = frappe.db.get_singles_dict("TMS Settings")
	fields = ("scorecard_excellent_from", "scorecard_good_from", "scorecard_watch_from")
	return tuple(
		default if stored.get(f) in (None, "") else flt(stored.get(f))
		for f, default in zip(fields, GRADE_DEFAULTS, strict=True)
	)


def validate_settings(doc) -> None:
	"""TMS Settings validate, by every door: grace from 0 to 1440 minutes, limits 0 to 100 and Excellent ≥ Good ≥
	Watch."""
	grace = doc.get("on_time_grace_minutes")
	if grace not in (None, "") and not 0 <= cint(grace) <= 1440:
		frappe.throw(_("On-Time Grace must be from 0 to 1440 minutes."), title="INVALID_VALUE")
	fields = ("scorecard_excellent_from", "scorecard_good_from", "scorecard_watch_from")
	value = [
		default if doc.get(f) in (None, "") else flt(doc.get(f))
		for f, default in zip(fields, GRADE_DEFAULTS, strict=True)
	]
	if any(not 0 <= v <= 100 for v in value):
		frappe.throw(_("Scorecard limits must be from 0 to 100."), title="INVALID_VALUE")
	if not value[0] >= value[1] >= value[2]:
		frappe.throw(_("Scorecard limits go Excellent ≥ Good ≥ Watch."), title="INVALID_GRADE_BANDS")


def grade(pct, limits: tuple[float, float, float] | None = None) -> str | None:
	"""excellent, good, watch or poor for an on-time delivery percent; None without one."""
	if pct is None:
		return None
	excellent, good, watch = limits or grade_limits()
	if pct >= excellent:
		return "excellent"
	if pct >= good:
		return "good"
	if pct >= watch:
		return "watch"
	return "poor"


# --- range, currency and loads ----------------------------------------------------------------------------------
def date_range(period: str | None = None, date_from=None, date_to=None) -> tuple[date, date]:
	"""(first, last) day, both included. 30 Days and 90 Days end today; This Year starts on 1 January."""
	period = period or "90d"
	if period not in PERIODS:
		raise VectoError("INVALID_RANGE", _("Pick 30 Days, 90 Days, This Year or Custom."))
	today = getdate(nowdate())
	if period == "30d":
		return add_days(today, -29), today
	if period == "90d":
		return add_days(today, -89), today
	if period == "year":
		return date(today.year, 1, 1), today
	first, last = _day(date_from), _day(date_to)
	if not first or not last:
		raise VectoError("INVALID_RANGE", _("Custom needs a From and a To date."))
	if first > last:
		raise VectoError("INVALID_RANGE", _("From can't be after To."))
	if (last - first).days + 1 > MAX_DAYS:
		raise VectoError("INVALID_RANGE", _("A range can be at most two years."))
	return first, last


def can_read_reports(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(REPORT_ROLES & set(frappe.get_roles(user)))


def _day(value) -> date | None:
	"""A whole YYYY-MM-DD date, or None. Not getdate: it reads None as today and "2026-01" as this day of January."""
	if isinstance(value, date):
		return value
	try:
		return date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
	except ValueError:
		return None


def _check_read() -> None:
	if not can_read_reports() or not frappe.has_permission("Load Order", "read"):
		raise frappe.PermissionError(_("Not permitted to read reports"))


def _precision(currency: str | None = None, doctype: str = "Load Order", field: str = "total_sell") -> int:
	"""The amount precision for the report's currency; a real 0 stays 0."""
	p = frappe.get_precision(doctype, field, currency=currency)
	return 2 if p is None else cint(p)


def _delivered_statuses() -> list[str]:
	return frappe.get_all("Load Status", filters={"category": ["in", DELIVERED]}, pluck="name")


def _loads(first: date, last: date) -> list:
	statuses = _delivered_statuses()
	if not statuses:
		return []
	return frappe.get_list(
		"Load Order",
		filters={"status": ["in", statuses], "delivery_date": ["between", [first, last]]},
		fields=LOAD_FIELDS,
		order_by="delivery_date asc, name asc",
		limit_page_length=0,
	)


def company() -> str | None:
	"""The company Vecto bills in (TMS Settings), else ERPNext's default company."""
	from erpnext import get_default_company

	return frappe.db.get_single_value("TMS Settings", "default_company") or get_default_company()


def _company_currency() -> str | None:
	from erpnext import get_company_currency

	name = company()
	return (get_company_currency(name) if name else None) or frappe.db.get_default("currency")


def _pick(rows, currency: str | None, key: str = "currency") -> tuple[str | None, list, dict]:
	"""(currency, rows in it, {currencies: [{currency, count}], left_out: {count, currencies}})."""
	currency = currency or _company_currency()
	counts: dict[str, int] = {}
	for r in rows:
		counts[r.get(key) or ""] = counts.get(r.get(key) or "", 0) + 1
	kept = [r for r in rows if (r.get(key) or "") == (currency or "")]
	others = sorted(c for c in counts if c != (currency or "") and c)
	return (
		currency,
		kept,
		{
			"currencies": [{"currency": c, "count": n} for c, n in sorted(counts.items()) if c],
			"left_out": {"count": len(rows) - len(kept), "currencies": others},
		},
	)


def _head(first: date, last: date, period: str | None, currency: str | None, picked: dict) -> dict:
	return {
		"range": {"from": str(first), "to": str(last), "period": period or "90d", "basis": "delivery_date"},
		"currency": currency,
		"currencies": picked["currencies"],
		"left_out": picked["left_out"],
	}


def _titles(doctype: str, field: str, names: set) -> dict:
	"""{name: title} for the records the user may read; the rest aren't named."""
	names = {n for n in names if n}
	if not names or not frappe.has_permission(doctype, "read"):
		return {}
	rows = frappe.get_list(
		doctype, filters={"name": ["in", list(names)]}, fields=["name", field], limit_page_length=0
	)
	return {r.name: r.get(field) for r in rows}


def _pct(part: int, whole: int) -> float | None:
	return flt(part * 100.0 / whole, 1) if whole else None


def _share(part: int, whole: int) -> dict:
	return {"pct": _pct(part, whole), "n": whole}


# --- margin (board 96) ------------------------------------------------------------------------------------------
def margin(period: str | None = None, date_from=None, date_to=None, currency: str | None = None) -> dict:
	"""Revenue, margin and loads for delivered loads in the range, by customer and by lane."""
	_check_read()
	first, last = date_range(period, date_from, date_to)
	currency, loads, picked = _pick(_loads(first, last), currency)
	p = _precision(currency)
	revenue = flt(sum(flt(r.total_sell) for r in loads), p)
	total = flt(sum(flt(r.margin) for r in loads), p)

	by_shipper: dict[str, dict] = {}
	for r in loads:
		row = by_shipper.setdefault(r.shipper or "", {"loads": 0, "revenue": 0.0, "margin": 0.0})
		row["loads"] += 1
		row["revenue"] += flt(r.total_sell)
		row["margin"] += flt(r.margin)
	names = _titles("Shipper", "shipper_name", set(by_shipper))
	customers = [
		{
			"shipper": s if s in names else None,
			"title": names.get(s) or (_("A customer you can't open") if s else _("No Customer")),
			"loads": v["loads"],
			"revenue": flt(v["revenue"], p),
			"margin": flt(v["margin"], p),
			"margin_pct": _pct_amount(v["margin"], v["revenue"]),
		}
		for s, v in by_shipper.items()
	]
	customers.sort(key=lambda c: (-c["margin"], c["title"]))

	places = _places({r.origin for r in loads} | {r.destination for r in loads})
	by_lane: dict[tuple, dict] = {}
	for r in loads:
		key = (places.get(r.origin) or "", places.get(r.destination) or "")
		row = by_lane.setdefault(key, {"loads": 0, "revenue": 0.0, "margin": 0.0})
		row["loads"] += 1
		row["revenue"] += flt(r.total_sell)
		row["margin"] += flt(r.margin)
	lanes = [
		{
			"origin": o or None,
			"destination": d or None,
			"loads": v["loads"],
			"revenue": flt(v["revenue"], p),
			"margin": flt(v["margin"], p),
			"margin_pct": _pct_amount(v["margin"], v["revenue"]),
		}
		for (o, d), v in by_lane.items()
	]
	lanes.sort(
		key=lambda lane: (-lane["loads"], -lane["revenue"], lane["origin"] or "", lane["destination"] or "")
	)

	return {
		**_head(first, last, period, currency, picked),
		"kpis": {
			"revenue": revenue,
			"margin": total,
			"margin_pct": _pct_amount(total, revenue),
			"loads": len(loads),
			"margin_per_load": flt(total / len(loads), p) if loads else None,
		},
		"customers": customers[:TOP],
		"lanes": lanes[:TOP],
	}


def _pct_amount(part, whole) -> float | None:
	return flt(flt(part) * 100.0 / flt(whole), 1) if flt(whole) else None


def _places(locations: set) -> dict:
	"""{location: "City, ST"}; a location without a city shows its name."""
	locations = {loc for loc in locations if loc}
	if not locations or not frappe.has_permission("TMS Location", "read"):
		return {}
	rows = frappe.get_list(
		"TMS Location",
		filters={"name": ["in", list(locations)]},
		fields=["name", "location_name", "city", "state"],
		limit_page_length=0,
	)
	return {
		r.name: ", ".join(x for x in (r.city, r.state) if x) if r.city else (r.location_name or r.name)
		for r in rows
	}


# --- stops and on time ------------------------------------------------------------------------------------------
def _utc(value):
	return get_datetime(value).replace(tzinfo=ZoneInfo(get_system_timezone())).astimezone(ZoneInfo("UTC"))


def _stops(loads: list) -> dict:
	"""{load: [stops in order]}, in one query."""
	names = [r.name for r in loads]
	if not names:
		return {}
	rows = frappe.get_all(
		"Load Stop Detail",
		filters={"parent": ["in", names], "parenttype": "Load Order"},
		fields=[
			"parent",
			"sequence",
			"idx",
			"stop_type",
			"window_start",
			"window_end",
			"scheduled_datetime",
			"actual_datetime",
			"actual_departure",
		],
		order_by="parent asc, sequence asc, idx asc",
	)
	out: dict[str, list] = {}
	for r in rows:
		out.setdefault(r.parent, []).append(r)
	return out


def stop_delay(stop, grace: int) -> int | None:
	"""Minutes late past the window end (0 when on time); None when the stop has no arrival or no time to meet.

	Late means past the deadline plus the grace; the delay counts from the deadline itself."""
	deadline = stop.window_end or stop.window_start or stop.scheduled_datetime
	if not stop.actual_datetime or not deadline:
		return None
	minutes = (_utc(stop.actual_datetime) - _utc(deadline)).total_seconds() / 60
	return 0 if minutes <= grace else max(1, round(minutes))  # a late stop never rounds to on time


def _first(stops: list, kind: str):
	return next((s for s in stops if s.stop_type == kind), None)


def _last(stops: list, kind: str):
	return next((s for s in reversed(stops) if s.stop_type == kind), None)


def _load_times(loads: list, grace: int) -> dict:
	"""{load: {pickup: delay|None, delivery: delay|None, delays: [late stop delays]}}."""
	stops = _stops(loads)
	out = {}
	for r in loads:
		rows = stops.get(r.name, [])
		pickup, delivery = _first(rows, "Pickup"), _last(rows, "Delivery")
		measured = [d for d in (stop_delay(s, grace) for s in rows) if d is not None]
		out[r.name] = {
			"pickup": stop_delay(pickup, grace) if pickup else None,
			"delivery": stop_delay(delivery, grace) if delivery else None,
			"delays": [d for d in measured if d > 0],
			"start": pickup and (pickup.actual_departure or pickup.actual_datetime),
			"end": delivery and delivery.actual_datetime,
		}
	return out


def _on_time_counts(times: list[dict], key: str) -> tuple[int, int]:
	measured = [t[key] for t in times if t[key] is not None]
	return sum(1 for d in measured if d == 0), len(measured)


def _on_time(times: list[dict], key: str) -> dict:
	return _share(*_on_time_counts(times, key))


# --- carrier scorecards (board 97) ------------------------------------------------------------------------------
def carriers(period: str | None = None, date_from=None, date_to=None, currency: str | None = None) -> dict:
	"""Per carrier with at least five delivered loads in the range: on-time pickup and delivery, tender acceptance,
	check calls on time, cost per mile and the grade."""
	_check_read()
	first, last = date_range(period, date_from, date_to)
	currency, loads, picked = _pick(_loads(first, last), currency)
	p = _precision(currency)
	grace, limits = grace_minutes(), grade_limits()
	times = _load_times(loads, grace)
	calls = _check_calls(loads, times)
	tenders = _tenders(first, last, currency)

	offers: dict[str, list] = {}  # grouped once, not rescanned per carrier
	for x in tenders:
		offers.setdefault(x.carrier, []).append(x)
	by_carrier: dict[str, list] = {}
	for r in loads:
		if r.assigned_carrier:
			by_carrier.setdefault(r.assigned_carrier, []).append(r)
	names = _titles("Carrier", "carrier_name", set(by_carrier))
	rows = []
	for carrier, mine in by_carrier.items():
		if len(mine) < MIN_SCORECARD_LOADS or carrier not in names:
			continue
		t = [times[r.name] for r in mine]
		on, n = _on_time_counts(t, "delivery")
		answered = offers.get(carrier, [])
		covered = [calls[r.name] for r in mine if r.name in calls]
		with_miles = [r for r in mine if flt(r.miles) > 0]
		miles = sum(flt(r.miles) for r in with_miles)
		rows.append(
			{
				"carrier": carrier,
				"title": names[carrier],
				"loads": len(mine),
				"on_time_pickup": _on_time(t, "pickup"),
				"on_time_delivery": _share(on, n),
				"tender_acceptance": _share(
					sum(1 for x in answered if x.status == "Accepted"), len(answered)
				),
				"check_calls": {
					"pct": _pct_amount(sum(c for c, _t in covered), sum(t for _c, t in covered)),
					"n": len(covered),
				},
				"cost_per_mile": flt(sum(flt(r.total_buy) for r in with_miles) / miles, p) if miles else None,
				"grade": grade(on * 100.0 / n if n else None, limits),  # unrounded, so 94.96% isn't Excellent
			}
		)
	rows.sort(key=lambda row: (-row["loads"], row["title"] or ""))
	all_times = list(times.values())
	return {
		**_head(first, last, period, currency, picked),
		"kpis": {
			"carriers_used": len(by_carrier),
			"on_time_delivery": _on_time(all_times, "delivery"),
			"tender_acceptance": _share(sum(1 for x in tenders if x.status == "Accepted"), len(tenders)),
		},
		"min_loads": MIN_SCORECARD_LOADS,
		"limits": dict(zip(("excellent", "good", "watch"), limits, strict=True)),
		"carriers": rows,
	}


def _tenders(first: date, last: date, currency: str | None) -> list:
	"""Offers in the report's currency answered (accepted or rejected) in the range; none when the user can't read
	tenders."""
	if not frappe.has_permission("Tender", "read"):
		return []
	rows = frappe.get_list(
		"Tender",
		filters={
			"status": ["in", ["Accepted", "Rejected"]],
			"response_datetime": ["between", [f"{first} 00:00:00", f"{last} 23:59:59.999999"]],
			"currency": currency,
		},
		fields=["name", "carrier", "status", "load_order"],
		limit_page_length=0,
	)
	# Tender has no shipper: only offers on loads the user may read count.
	readable = (
		set(
			frappe.get_list(
				"Load Order",
				filters={"name": ["in", list({r.load_order for r in rows if r.load_order})]},
				pluck="name",
				limit_page_length=0,
			)
		)
		if rows
		else set()
	)
	return [r for r in rows if r.load_order in readable]


def _check_calls(loads: list, times: dict) -> dict:
	"""{load: (covered seconds, in-transit seconds)}: from leaving the pickup to reaching the delivery, each gap
	between check calls covers at most Check Calls Every, so a long silence counts by its length. Loads without both
	ends aren't counted."""
	from vecto.services import tracking

	moving = {r.name: times[r.name] for r in loads if times[r.name]["start"] and times[r.name]["end"]}
	if not moving or not frappe.has_permission("Load Event", "read"):
		return {}
	every = tracking.every_hours() * 3600
	events = frappe.get_list(
		"Load Event",
		filters={"load_order": ["in", list(moving)], "category": tracking.CHECK_CALL},
		fields=["load_order", "event_time"],
		order_by="event_time asc",
		limit_page_length=0,
	)
	by_load: dict[str, list] = {}
	for e in events:
		by_load.setdefault(e.load_order, []).append(_utc(e.event_time))
	out = {}
	for name, t in moving.items():
		start, end = _utc(t["start"]), _utc(t["end"])
		if end <= start:
			continue
		points = [start, *(x for x in by_load.get(name, []) if start < x < end), end]
		gaps = [(b - a).total_seconds() for a, b in pairwise(points)]
		out[name] = (sum(min(g, every) for g in gaps), sum(gaps))
	return out


# --- on-time (board 98) -----------------------------------------------------------------------------------------
def on_time(period: str | None = None, date_from=None, date_to=None, currency: str | None = None) -> dict:
	"""On-time pickup and delivery, late loads, the average delay, on-time delivery by week (by month past 26
	weeks) and late deliveries by cause, over the loads in one currency like the other reports."""
	_check_read()
	first, last = date_range(period, date_from, date_to)
	currency, loads, picked = _pick(_loads(first, last), currency)
	grace = grace_minutes()
	times = _load_times(loads, grace)
	all_times = list(times.values())
	delays = [d for t in all_times for d in t["delays"]]
	late = [r for r in loads if times[r.name]["delays"]]

	weeks = (
		(last - timedelta(days=last.weekday())) - (first - timedelta(days=first.weekday()))
	).days // 7 + 1
	monthly = weeks > MAX_WEEKS  # Monday weeks the range touches, not its length
	buckets: dict[date, list] = {}
	for r in loads:
		d = getdate(r.delivery_date)
		start = date(d.year, d.month, 1) if monthly else d - timedelta(days=d.weekday())
		buckets.setdefault(start, []).append(times[r.name])
	series = [{"start": str(s), **_on_time(buckets[s], "delivery")} for s in sorted(buckets)]

	late_delivery = [r.name for r in loads if (times[r.name]["delivery"] or 0) > 0]
	return {
		**_head(first, last, period, currency, picked),
		"grace_minutes": grace,
		"kpis": {
			"on_time_pickup": _on_time(all_times, "pickup"),
			"on_time_delivery": _on_time(all_times, "delivery"),
			"late_loads": len(late),
			"average_delay_minutes": round(sum(delays) / len(delays)) if delays else None,
		},
		"by": "month" if monthly else "week",
		"series": series,
		"causes": _causes(late_delivery),
	}


def _causes(loads: list[str]) -> list[dict]:
	"""Late deliveries by the category of the reason on the load's latest resolved exception; Cleared, unresolved
	or unreadable ones count as No Reason."""
	if not loads:
		return []
	reasons = {}
	if frappe.has_permission("Load Exception", "read"):
		rows = frappe.get_list(
			"Load Exception",
			filters={"load_order": ["in", loads], "status": "Resolved", "reason": ["is", "set"]},
			fields=["load_order", "reason", "resolved_at"],
			order_by="resolved_at asc",
			limit_page_length=0,
		)
		categories = (  # only reasons the user may read; the rest count as No Reason
			{
				r.name: r.category
				for r in frappe.get_list("Exception Reason", fields=["name", "category"], limit_page_length=0)
			}
			if frappe.has_permission("Exception Reason", "read")
			else {}
		)
		for r in rows:  # the latest wins; a latest Cleared one leaves No Reason
			category = categories.get(r.reason)
			if category and category != "Cleared":
				reasons[r.load_order] = category
			else:
				reasons.pop(r.load_order, None)
	counts: dict[str, int] = {}
	for name in loads:
		key = reasons.get(name, NO_REASON)
		counts[key] = counts.get(key, 0) + 1
	return [
		{"category": c, "count": n}
		for c, n in sorted(counts.items(), key=lambda x: (-x[1], x[0] == NO_REASON, x[0]))
	]


# --- receivables aging (board 99) -------------------------------------------------------------------------------
def can_read_aging(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	return bool(AGING_ROLES & set(frappe.get_roles(user))) and bool(
		frappe.has_permission("Sales Invoice", "read", user=user)
	)


def aging(period: str | None = None, date_from=None, date_to=None, currency: str | None = None) -> dict:
	"""Open receivables by age past the due date, as of now, from ERPNext; Days to Pay over invoices fully paid in
	the range. TMS Finance, TMS Admins and System Managers."""
	if not can_read_aging():
		raise frappe.PermissionError(_("Only TMS Finance or a TMS Admin reads receivables aging."))
	first, last = date_range(period, date_from, date_to)
	company_name = company()
	if not company_name:  # never one sum over several companies
		raise VectoError(
			"NO_COMPANY",
			_("Set a default company to read receivables aging."),
			_("Settings → Vecto Settings → Default Company, or ERPNext's Global Defaults."),
		)
	today = getdate(nowdate())
	# as of today: an invoice posted for a later date isn't owed yet
	filters = {
		"docstatus": 1,
		"outstanding_amount": [">", 0],
		"company": company_name,
		"posting_date": ["<=", today],
	}
	fields = [
		"name",
		"customer",
		"customer_name",
		"party_account_currency",
		"due_date",
		"posting_date",
		"outstanding_amount",
	]
	invoices = frappe.get_list("Sales Invoice", filters=filters, fields=fields, limit_page_length=0)
	invoices = _as_of_today(invoices, filters, fields, _future_settlements(company_name, today))
	# The outstanding amount is in the receivable account's currency, not the invoice's (ERPNext).
	currency, invoices, picked = _pick(invoices, currency, key="party_account_currency")
	p = _precision(currency, "Sales Invoice", "outstanding_amount")

	totals = dict.fromkeys(BUCKETS, 0.0)
	customers: dict[str, dict] = {}
	over_60 = 0
	for inv in invoices:
		bucket = _bucket((today - getdate(inv.due_date or inv.posting_date)).days)
		amount = flt(inv.outstanding_amount)
		totals[bucket] += amount
		over_60 += bucket in ("61_90", "over_90")
		row = customers.setdefault(
			inv.customer,
			{
				"customer": inv.customer,
				"title": inv.customer_name or inv.customer,
				**dict.fromkeys(BUCKETS, 0.0),
			},
		)
		row[bucket] += amount
	rows = []
	for row in customers.values():
		row.update({b: flt(row[b], p) for b in BUCKETS})
		row["total"] = flt(sum(row[b] for b in BUCKETS), p)
		row["over_60"] = flt(row["61_90"] + row["over_90"], p)  # board 99's 61+ column
		rows.append(row)
	rows.sort(key=lambda r: (-r["total"], r["title"] or ""))
	top, rest = rows[:TOP], rows[TOP:]
	if rest:
		others = {
			"customer": None,
			"title": _("Others"),
			**{b: flt(sum(r[b] for r in rest), p) for b in BUCKETS},
		}
		others["total"] = flt(sum(others[b] for b in BUCKETS), p)
		others["over_60"] = flt(others["61_90"] + others["over_90"], p)
		top.append(others)
	open_total = flt(sum(totals.values()), p)
	overdue = flt(open_total - totals["current"], p)
	return {
		"range": {"from": str(first), "to": str(last), "period": period or "90d", "basis": "payment_date"},
		"as_of": now_datetime().replace(tzinfo=ZoneInfo(get_system_timezone())).isoformat(),
		"company": company_name,
		"currency": currency,
		"currencies": picked["currencies"],
		"left_out": picked["left_out"],
		"kpis": {
			"open": open_total,
			"overdue": overdue,
			"overdue_pct": _pct_amount(overdue, open_total),
			"days_to_pay": _days_to_pay(first, last, currency, company_name),
			"over_60": flt(totals["61_90"] + totals["over_90"], p),
			"over_60_invoices": over_60,
		},
		"buckets": [{"bucket": b, "amount": flt(totals[b], p)} for b in BUCKETS],
		"customers": top,
	}


def _future_settlements(company_name: str, today: date) -> dict:
	"""{invoice: amount} that payments, credit notes and journals dated after today took off its outstanding amount
	(ERPNext lowers it when they're submitted, whatever their date), in the receivable account's currency."""
	ple = frappe.qb.DocType("Payment Ledger Entry")
	from frappe.query_builder.functions import Sum

	rows = (
		frappe.qb.from_(ple)
		.select(ple.against_voucher_no, Sum(ple.amount_in_account_currency))
		.where(
			(ple.against_voucher_type == "Sales Invoice")
			& (ple.company == company_name)
			& (ple.posting_date > today)
			& (ple.delinked == 0)
			& (ple.voucher_no != ple.against_voucher_no)
		)
		.groupby(ple.against_voucher_no)
		.run()
	)
	return {name: -flt(amount) for name, amount in rows if flt(amount)}


def _as_of_today(invoices: list, filters: dict, fields: list, future: dict) -> list:
	"""Each invoice's balance as of today: its outstanding amount plus what later-dated entries took off. An
	invoice those entries settled in full is read back (through the user's permissions) and counted again."""
	if not future:
		return invoices
	have = {r.name for r in invoices}
	missing = [n for n in future if n not in have]
	if missing:
		again = {**filters, "name": ["in", missing]}
		again.pop("outstanding_amount", None)
		invoices = invoices + frappe.get_list(
			"Sales Invoice", filters=again, fields=fields, limit_page_length=0
		)
	for r in invoices:
		r.outstanding_amount = flt(r.outstanding_amount) + flt(future.get(r.name))
	return [r for r in invoices if flt(r.outstanding_amount) > 0]


def _bucket(days_past_due: int) -> str:
	if days_past_due <= 0:
		return "current"
	if days_past_due <= 30:
		return "1_30"
	if days_past_due <= 60:
		return "31_60"
	if days_past_due <= 90:
		return "61_90"
	return "over_90"


def _days_to_pay(first: date, last: date, currency: str | None, company: str | None) -> int | None:
	"""Average days from posting to the last Payment Entry, over invoices fully paid by a payment in the range,
	whatever their age. An invoice with a payment the user can't read is left out, so no payment date shows."""
	if not frappe.has_permission("Payment Entry", "read"):
		return None
	in_range = frappe.get_list(
		"Payment Entry",
		filters={"docstatus": 1, "posting_date": ["between", [first, last]]},
		pluck="name",
		limit_page_length=0,
	)
	if not in_range:
		return None
	ref, pe = frappe.qb.DocType("Payment Entry Reference"), frappe.qb.DocType("Payment Entry")
	candidates = {
		row[0]
		for row in frappe.qb.from_(ref)
		.select(ref.reference_name)
		.where((ref.reference_doctype == "Sales Invoice") & ref.parent.isin(in_range))
		.run()
	}
	if not candidates:
		return None
	filters = {
		"name": ["in", list(candidates)],
		"docstatus": 1,
		"outstanding_amount": 0,
		"is_return": 0,
		"party_account_currency": currency,
		"company": company,
		"posting_date": ["<=", min(last, getdate(nowdate()))],  # never a future invoice
	}
	paid = frappe.get_list(
		"Sales Invoice",
		filters=filters,
		fields=[
			"name",
			"posting_date",
			"currency",
			"party_account_currency",
			"grand_total",
			"rounded_total",
			"base_grand_total",
			"base_rounded_total",
		],
		limit_page_length=0,
	)
	if not paid:
		return None
	for r in paid:  # what was due, in the receivable account's currency (the allocations' currency)
		same = r.currency == r.party_account_currency
		r.due = (
			flt(r.rounded_total or r.grand_total) if same else flt(r.base_rounded_total or r.base_grand_total)
		)
	payments: dict[str, list] = {}
	for invoice, entry, posted, allocated in (
		frappe.qb.from_(ref)
		.join(pe)
		.on(pe.name == ref.parent)
		.select(ref.reference_name, pe.name, pe.posting_date, ref.allocated_amount)
		.where(
			(ref.reference_doctype == "Sales Invoice")
			& ref.reference_name.isin([r.name for r in paid])
			& (pe.docstatus == 1)
		)
		.run()
	):
		payments.setdefault(invoice, []).append((entry, getdate(posted), flt(allocated)))
	entries = {e for rows in payments.values() for e, *_rest in rows}
	readable = set(
		frappe.get_list(
			"Payment Entry", filters={"name": ["in", list(entries)]}, pluck="name", limit_page_length=0
		)
	)
	return average_days_to_pay(
		paid, payments, readable, first, last, _precision(currency, "Sales Invoice", "outstanding_amount")
	)


def average_days_to_pay(
	paid: list, payments: dict, readable: set, first: date, last: date, precision: int = 2
) -> int | None:
	"""Over invoices whose last payment is in the range: days from posting to it. Left out: an invoice with any
	payment the user can't read, and one that payments didn't settle in full (a credit note or journal entry did the
	rest), whose last payment isn't when it was paid."""
	days = []
	for r in paid:
		rows = payments.get(r.name) or []
		if not rows or any(e not in readable for e, _d, _a in rows):
			continue
		if flt(sum(a for _e, _d, a in rows), precision) < flt(r.get("due"), precision):
			continue
		last_paid = max(d for _e, d, _a in rows)
		if first <= last_paid <= last:
			days.append(
				max(0, (last_paid - getdate(r.posting_date)).days)
			)  # prepaid: paid on the day it posted
	return round(sum(days) / len(days)) if days else None
