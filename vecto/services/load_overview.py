# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Home's read models (brief 0025): load counts per stage, today's stops, and what needs attention.

Attention items come from fixed rules, computed when read and stored nowhere: an item goes away when its cause is
fixed. Rules use the status category, never a status name (ADR-0006), and cover only what the user may read.
"""

from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, get_datetime, getdate, now_datetime

from vecto.exceptions import VectoError
from vecto.services import carrier as carrier_service
from vecto.services.load_query import stop_start
from vecto.services.status import STATUS_CATEGORIES
from vecto.services.tendering import OPEN as OPEN_TENDERS
from vecto.services.tendering import TENDERABLE_FROM
from vecto.services.titles import add_titles

MAX_LIMIT = 50
MOVING = ("Covered", "Dispatched", "In Transit")  # a carrier is committed to the load
SEVERITIES = ("danger", "warning")  # most urgent first
DEFAULTS = {"attention_pickup_hours": 24, "attention_uninvoiced_days": 3}


def overview() -> dict:
	"""{by_category: [{category, count}], today: {date, pickups, deliveries, at_risk}} for the loads the user may read."""
	categories = _categories()
	counts = dict.fromkeys(STATUS_CATEGORIES, 0)
	for row in frappe.get_list(
		"Load Order", fields=["status", {"COUNT": "name", "as": "count"}], group_by="status"
	):
		if categories.get(row.status) in counts:
			counts[categories[row.status]] += cint(row.count)

	now = now_datetime()
	stops = _stops_on(getdate(now), categories)
	return {
		"by_category": [{"category": c, "count": n} for c, n in counts.items()],
		"today": {
			"date": str(getdate(now)),
			"pickups": stops["Pickup"],
			"deliveries": stops["Delivery"],
			"at_risk": len(_pickup_items(_active_loads(categories), now)),
		},
	}


def attention(limit: int = 10) -> dict:
	"""{items, total}: loads and carriers with a problem, most urgent first. See the rules in brief 0025."""
	limit = cint(limit)
	if not 1 <= limit <= MAX_LIMIT:
		raise VectoError("INVALID_LIMIT", _("The limit must be between 1 and {0}.").format(MAX_LIMIT))
	now = now_datetime()
	categories = _categories()
	loads = _active_loads(categories)
	found = _pickup_items(loads, now) + _carrier_items(loads, now) + _uninvoiced_items(categories, now)
	found.sort(key=lambda i: (SEVERITIES.index(i["severity"]), i["when"]))
	shown = found[:limit]
	add_titles([i["row"] for i in shown if i["row"]])
	return {"items": [_shape(i) for i in shown], "total": len(found)}


# --- loads and stops ------------------------------------------------------------------------------------------
def _categories() -> dict:
	return dict(frappe.get_all("Load Status", fields=["name", "category"], as_list=True))


def _loads_in(wanted: tuple, categories: dict, **filters) -> list:
	"""Every load the user may read in these categories, with its `category`."""
	statuses = [s for s, c in categories.items() if c in wanted]
	if not statuses:
		return []
	rows = frappe.get_list(
		"Load Order",
		filters={"status": ["in", statuses], **filters},
		fields=[
			"name",
			"load_number",
			"status",
			"shipper",
			"origin",
			"destination",
			"assigned_carrier",
			"pickup_date",
			"delivery_date",
		],
		limit_page_length=0,
	)
	for row in rows:
		row.category = categories[row.status]
	return rows


def _active_loads(categories: dict) -> list:
	"""Loads before delivery, each with `pickup_at`: when its first pickup is due, or None."""
	loads = _loads_in((*TENDERABLE_FROM, *MOVING), categories)
	due = _pickup_times([row.name for row in loads])
	for row in loads:
		row.pickup_at = due.get(row.name)
		if not row.pickup_at and row.pickup_date:
			# A date alone isn't late until the day is over.
			row.pickup_at = get_datetime(add_days(getdate(row.pickup_date), 1))
	return loads


def _pickup_times(names: list[str]) -> dict:
	"""{load: start of its first Pickup stop}. The caller read the loads with the user's permissions."""
	if not names:
		return {}
	stop = frappe.qb.DocType("Load Stop Detail")
	rows = (
		frappe.qb.from_(stop)
		.select(stop.parent, stop_start(stop).as_("start"))
		.where(stop.parenttype == "Load Order")
		.where(stop.parent.isin(names))
		.where(stop.stop_type == "Pickup")
		.orderby(stop.sequence)
		.run(as_dict=True)
	)
	out: dict = {}
	for row in rows:
		out.setdefault(row.parent, row.start and get_datetime(row.start))
	return out


def _stops_on(day, categories: dict) -> dict:
	"""{Pickup, Delivery}: stops that start on `day` (site time), on loads the user may read that aren't cancelled."""
	counts = {"Pickup": 0, "Delivery": 0}
	stop = frappe.qb.DocType("Load Stop Detail")
	start = stop_start(stop)
	stops = (
		frappe.qb.from_(stop)
		.select(stop.parent, stop.stop_type)
		.where(stop.parenttype == "Load Order")
		.where(stop.stop_type.isin(list(counts)))
		.where(start >= get_datetime(day))
		.where(start < get_datetime(add_days(day, 1)))
		.run(as_dict=True)
	)
	if not stops:
		return counts
	cancelled = [s for s, c in categories.items() if c == "Cancelled"]
	readable = set(
		frappe.get_list(
			"Load Order",
			filters=[["name", "in", list({s.parent for s in stops})], ["status", "not in", cancelled]],
			pluck="name",
			limit_page_length=0,
		)
	)
	for s in stops:
		if s.parent in readable:
			counts[s.stop_type] += 1
	return counts


# --- rules ----------------------------------------------------------------------------------------------------
def _setting(field: str) -> int:
	# 0 is a valid setting, and get_single_value returns 0 for an unset Int too: look at what is stored.
	value = frappe.db.get_singles_dict("TMS Settings").get(field)
	return DEFAULTS[field] if value in (None, "") else cint(value)


def _pickup_items(loads: list, now: datetime) -> list[dict]:
	"""NO_CARRIER and NOT_DISPATCHED: at most one per load, so their number is the loads at risk."""
	soon = now + timedelta(hours=_setting("attention_pickup_hours"))
	items = []
	for row in loads:
		if not row.pickup_at:
			continue
		late = row.pickup_at <= now
		if row.category in TENDERABLE_FROM and not row.assigned_carrier and row.pickup_at <= soon:
			if late:
				text = _("{0} has no carrier and was due for pickup {1} ago")
			else:
				text = _("{0} has no carrier and picks up in {1}")
			items.append(
				_item("NO_CARRIER", "danger" if late else "warning", row.pickup_at, text, "tender", row, now)
			)
		elif row.category == "Covered" and late:
			text = _("{0} was due for pickup {1} ago and isn't dispatched")
			items.append(_item("NOT_DISPATCHED", "danger", row.pickup_at, text, "tender", row, now))
	return items


def _carrier_items(loads: list, now: datetime) -> list[dict]:
	"""CARRIER_COMPLIANCE: one item per carrier in review or blocked that is on a moving load or holds an open tender."""
	if not frappe.has_permission("Carrier", "read"):
		return []
	by_name = {row.name: row for row in loads}
	on: dict = {}  # carrier: {load names}
	for row in loads:
		if row.category in MOVING and row.assigned_carrier:
			on.setdefault(row.assigned_carrier, set()).add(row.name)
	if by_name and frappe.has_permission("Tender", "read"):
		for t in frappe.get_list(
			"Tender",
			filters={"status": ["in", OPEN_TENDERS], "load_order": ["in", list(by_name)]},
			fields=["carrier", "load_order"],
			limit_page_length=0,
		):
			on.setdefault(t.carrier, set()).add(t.load_order)
	if not on:
		return []
	names = dict(
		frappe.get_list(
			"Carrier",
			filters={"name": ["in", list(on)]},
			fields=["name", "carrier_name"],
			as_list=True,
			limit_page_length=0,
		)
	)
	items = []
	for carrier, state in carrier_service.compliance_map(list(names)).items():
		if state["state"] not in ("review", "blocked"):
			continue
		dates = [by_name[load].pickup_at for load in on[carrier] if by_name[load].pickup_at]
		if state["state"] == "blocked":
			text = _("{0} is blocked")
		else:
			text = _("{0} needs a compliance review")
		count = len(on[carrier])
		reason = next(r for r in state["reasons"] if not r["code"].endswith("_EXPIRING"))
		items.append(
			{
				"code": "CARRIER_COMPLIANCE",
				"severity": "danger",
				"when": min(dates, default=now),
				"message": "{} · {}".format(
					text.format(names[carrier]),
					_("on 1 load") if count == 1 else _("on {0} loads").format(count),
				),
				"detail": reason["message"],
				"action": "carrier",
				"row": None,
				"carrier": carrier,
				"carrier_title": names[carrier],
			}
		)
	return items


def _uninvoiced_items(categories: dict, now: datetime) -> list[dict]:
	"""NOT_INVOICED: for users who can create the invoice."""
	if not frappe.has_permission("Sales Invoice", "create"):
		return []
	last = add_days(getdate(now), -_setting("attention_uninvoiced_days"))
	loads = _loads_in(("Delivered",), categories, delivery_date=["<=", last])
	if not loads:
		return []
	# Only whether an invoice exists; its figures aren't returned, so no per-invoice permission check.
	invoiced = set(
		frappe.get_all(
			"Sales Invoice",
			filters={"vecto_load_order": ["in", [row.name for row in loads]], "docstatus": ["<", 2]},
			pluck="vecto_load_order",
		)
	)
	items = []
	for row in loads:
		if row.name in invoiced:
			continue
		days = date_diff(getdate(now), row.delivery_date)
		if days == 0:
			text = _("{0} was delivered today and isn't invoiced")
		else:
			text = _("{0} was delivered {1} ago and isn't invoiced")
		when = get_datetime(row.delivery_date)
		items.append(
			{
				**_item("NOT_INVOICED", "warning", when, text, "billing", row, now),
				"message": text.format(row.load_number, _days(days)),
			}
		)
	return items


def _item(code: str, severity: str, when: datetime, text: str, action: str, row, now: datetime) -> dict:
	return {
		"code": code,
		"severity": severity,
		"when": when,
		"message": text.format(row.load_number, _duration(abs(when - now))),
		"action": action,
		"row": row,
	}


def _days(days: int) -> str:
	return _("1 day") if days == 1 else _("{0} days").format(days)


def _duration(span: timedelta) -> str:
	"""How long, in the largest unit that reads well: 40 min, 19 h, 3 days."""
	minutes = int(span.total_seconds() // 60)
	if minutes < 60:
		return _("{0} min").format(minutes)
	if minutes < 48 * 60:
		return _("{0} h").format(minutes // 60)
	return _days(minutes // (24 * 60))


def _shape(item: dict) -> dict:
	row = item["row"]
	detail = item.get("detail")
	if row:
		lane = " → ".join(p for p in (row.origin_title, row.destination_title) if p)
		detail = " · ".join(p for p in (lane, row.shipper_title) if p)
	return {
		"code": item["code"],
		"severity": item["severity"],
		"message": item["message"],
		"detail": detail,
		"action": item["action"],
		"load": row.name if row else None,
		"load_number": row.load_number if row else None,
		"carrier": item.get("carrier"),
		"carrier_title": item.get("carrier_title"),
	}
