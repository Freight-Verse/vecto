# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Read models for Load Orders: search and a one-load summary. Permission-scoped to the current user."""

import base64
import json

import frappe
from frappe import _
from frappe.query_builder import Case, Interval
from frappe.query_builder.functions import Coalesce
from frappe.utils import (
	add_days,
	add_to_date,
	cint,
	flt,
	get_datetime,
	get_system_timezone,
	get_url_to_form,
	getdate,
)

from vecto.exceptions import VectoError
from vecto.services import billing, charges, load_lifecycle
from vecto.services import margin as margin_bands
from vecto.services.guards import details_editable
from vecto.services.load_edit import DISPATCH_LOCKED_FROM, STOP_TIME_FROM
from vecto.services.status import STATUS_CATEGORIES, category_of, get_status
from vecto.services.tendering import TENDERABLE_FROM, margin_at
from vecto.services.time_zones import abbreviation, iso, location_zones, to_local
from vecto.services.titles import add_titles, ids_matching, like_text

MAX_LIMIT = 50
SEARCH_FIELDS = [
	"name",
	"load_number",
	"status",
	"shipper",
	"origin",
	"destination",
	"pickup_date",
	"delivery_date",
	"assigned_carrier",
	"equipment_type",
	"miles",
	"weight",
	"weight_uom",
	"load_type",
	"dispatcher",
	"po_number",
	"total_sell",
	"total_buy",
	"margin",
	"margin_pct",
	"currency",
	"modified",
]
# Sortable fields (brief 0012). Link fields that hold UUIDs (shipper, carrier, locations) aren't sortable: their
# IDs don't sort like the names people see.
SORTABLE = {
	"load_number",
	"status",
	"pickup_date",
	"delivery_date",
	"equipment_type",
	"load_type",
	"po_number",
	"weight",
	"miles",
	"total_sell",
	"total_buy",
	"margin",
	"margin_pct",
	"modified",
}
DEFAULT_SORT = [{"field": "modified", "dir": "desc"}]
# Group By (brief 0012): rows of one group come back together, so a page shows whole groups in order.
GROUPABLE = {"status", "shipper", "assigned_carrier", "equipment_type", "load_type"}


def _filters(
	*,
	query: str | None = None,
	status: list[str] | None = None,
	status_category: str | list[str] | None = None,
	status_category_not: list[str] | None = None,
	shipper: str | None = None,
	shipper_not: list[str] | None = None,
	carrier: str | None = None,
	carrier_assigned: bool | None = None,
	load_type: str | None = None,
	equipment_type: str | None = None,
	pickup_from: str | None = None,
	pickup_to: str | None = None,
	costed: bool | None = None,
) -> tuple[list, list]:
	"""(filters, or_filters) for the load filters search and summary share, so they always agree."""
	filters = []
	if status:
		filters.append(["status", "in", list(status)])  # Load Status names as data (Kanban columns)
	if status_category:
		filters.append(["status", "in", _statuses_in(status_category)])
	if status_category_not:
		filters.append(["status", "not in", _statuses_in(status_category_not)])
	if shipper:
		filters.append(["shipper", "=", shipper])
	if shipper_not:
		filters.append(["shipper", "not in", list(shipper_not)])
	if carrier:
		filters.append(["assigned_carrier", "=", carrier])
	if carrier_assigned is not None:
		filters.append(["assigned_carrier", "is", "set" if carrier_assigned else "not set"])
	if load_type:
		filters.append(["load_type", "=", load_type])
	if equipment_type:
		filters.append(["equipment_type", "=", equipment_type])
	if pickup_from:
		filters.append(["pickup_date", ">=", getdate(pickup_from)])
	if pickup_to:
		filters.append(["pickup_date", "<=", getdate(pickup_to)])
	if costed is not None:
		filters.append(["total_buy", ">" if costed else "<=", 0])
	return filters, (text_filters(query) if query else [])


def search_loads(
	*,
	sort: list[dict] | None = None,
	group_by: str | None = None,
	limit: int = 20,
	cursor: str | None = None,
	**filter_args,
) -> dict:
	"""Load Orders the user can read. Returns {items, total, next_cursor, has_more}; newest change first by default.

	`filter_args` are the keyword filters of `_filters`.
	"""
	limit = max(1, min(cint(limit) or 20, MAX_LIMIT))
	offset = _decode_cursor(cursor)
	filters, or_filters = _filters(**filter_args)

	rows = frappe.get_list(
		"Load Order",
		filters=filters,
		or_filters=or_filters,
		fields=SEARCH_FIELDS,
		order_by=_order_by(sort, group_by),
		limit_start=offset,
		limit_page_length=limit + 1,
	)
	counted = frappe.get_list(
		"Load Order", filters=filters, or_filters=or_filters, fields=[{"COUNT": "name", "as": "total"}]
	)
	total = counted[0].total if counted else 0
	has_more = len(rows) > limit
	categories = _categories()
	rows = add_titles(rows[:limit])
	names = _full_names({row.dispatcher for row in rows if row.dispatcher})
	return {
		"items": [_list_item(row, categories, names) for row in rows],
		"total": total,
		"next_cursor": _encode_cursor(offset + limit) if has_more else None,
		"has_more": has_more,
	}


# Group titles for summary groups whose key is a link to a UUID-named record (ADR-0008).
SUMMARY_TITLES = {
	"shipper": ("Shipper", "shipper_name"),
	"assigned_carrier": ("Carrier", "carrier_name"),
}


def summarize_loads(*, group_by: str = "shipper", **filter_args) -> dict:
	"""Counts and money per group over every filtered load the user can read (Report, Kanban columns).

	Returns {groups: [{key, title, count, total_sell, total_buy, margin, margin_pct}], total: {count,
	total_sell, total_buy, margin, margin_pct}}; groups by total_sell, largest first.
	"""
	if group_by not in GROUPABLE:
		raise VectoError(
			"INVALID_GROUP_BY",
			_("Can't group by {0}").format(group_by),
			_("Group by one of: {0}").format(", ".join(sorted(GROUPABLE))),
		)
	filters, or_filters = _filters(**filter_args)
	rows = frappe.get_list(
		"Load Order",
		filters=filters,
		or_filters=or_filters,
		fields=[
			group_by,
			"currency",
			{"COUNT": "name", "as": "count"},
			{"SUM": "total_sell", "as": "total_sell"},
			{"SUM": "total_buy", "as": "total_buy"},
		],
		group_by=f"{group_by}, currency",
	)
	titles = {}
	if group_by in SUMMARY_TITLES:
		doctype, field = SUMMARY_TITLES[group_by]
		keys = list({r[group_by] for r in rows if r[group_by]})
		titles = dict(
			frappe.get_all(doctype, filters={"name": ["in", keys]}, fields=["name", field], as_list=True)
		)
	by_key: dict = {}
	for r in rows:
		by_key.setdefault(r[group_by], []).append(r)
	groups = [
		_money_group({"key": key, "title": titles.get(key, key)}, parts) for key, parts in by_key.items()
	]
	groups.sort(key=lambda g: max((c["total_sell"] for c in g["by_currency"]), default=0), reverse=True)
	return {"groups": groups, "total": _money_group({}, rows)}


def _money_group(out: dict, parts: list) -> dict:
	"""Money for a set of (currency, count, total_sell, total_buy) rows, never converted (brief 0018):
	`by_currency` has one entry per currency, largest sell first. The flat totals are set when every row shares
	one currency (`currency`); with mixed currencies they are None, because the sums would mean nothing."""
	per: dict = {}
	for p in parts:
		c = per.setdefault(p["currency"], {"count": 0, "total_sell": 0, "total_buy": 0})
		c["count"] += cint(p["count"])
		c["total_sell"] += flt(p["total_sell"])
		c["total_buy"] += flt(p["total_buy"])
	by_currency = sorted(
		(_money_row({"currency": cur}, v) for cur, v in per.items()), key=lambda c: -c["total_sell"]
	)
	out["count"] = sum(c["count"] for c in by_currency)
	out["by_currency"] = by_currency
	if len(by_currency) == 1:
		single = by_currency[0]
		out.update({k: single[k] for k in ("currency", "total_sell", "total_buy", "margin", "margin_pct")})
	elif not by_currency:
		out.update(currency=None, total_sell=0, total_buy=0, margin=0, margin_pct=0)
	else:
		out.update(currency=None, total_sell=None, total_buy=None, margin=None, margin_pct=None)
	return out


STOP_TYPES_BY_FIELD = {"both": ("Pickup", "Delivery"), "pickup": ("Pickup",), "delivery": ("Delivery",)}
MAX_CALENDAR_LOADS = 500


def stop_start(stop):
	"""When a stop starts, as a query expression: its appointment window, else its scheduled time."""
	return Coalesce(stop.window_start, stop.scheduled_datetime)


def stop_events(*, start: str, end: str, date_field: str = "both", **filter_args) -> dict:
	"""Pickup and delivery stops on the calendar between `start` and `end` (inclusive dates), for the loads
	matching the search filters that the user can read (Calendar view, brief 0015).

	A stop's time is its appointment window; without one, its scheduled time (one hour). `start` and `end` are
	in the site time zone (the calendar grid); `local_start`, `local_end` and `time_zone_abbr` are the facility's. Returns {events: [...], truncated} where truncated is true when more than 500 loads matched.
	"""
	if date_field not in STOP_TYPES_BY_FIELD:
		raise VectoError(
			"INVALID_DATE_FIELD",
			_("Unknown date field {0}").format(date_field),
			_("Use one of: {0}").format(", ".join(STOP_TYPES_BY_FIELD)),
		)
	start_dt = get_datetime(getdate(start))
	end_dt = add_days(get_datetime(getdate(end)), 1)  # end date inclusive
	if end_dt <= start_dt:
		raise VectoError("INVALID_RANGE", _("The end date is before the start date."))
	filters, or_filters = _filters(**filter_args)
	loads = frappe.get_list(
		"Load Order",
		filters=filters,
		or_filters=or_filters,
		fields=["name", "load_number", "status"],
		limit_page_length=MAX_CALENDAR_LOADS + 1,
	)
	truncated = len(loads) > MAX_CALENDAR_LOADS
	loads = {row.name: row for row in loads[:MAX_CALENDAR_LOADS]}
	if not loads:
		return {"events": [], "truncated": False}

	# Child rows of loads the user may read (checked above): one query for every stop in the range.
	stop = frappe.qb.DocType("Load Stop Detail")
	when = stop_start(stop)
	# Same end as the events below: the window's end, else an hour after the start.
	until = (
		Case()
		.when(stop.window_start.isnotnull() & stop.window_end.isnotnull(), stop.window_end)
		.else_(when + Interval(hours=1))
	)
	rows = (
		frappe.qb.from_(stop)
		.select(
			stop.name,
			stop.parent,
			stop.stop_type,
			stop.location,
			stop.window_start,
			stop.window_end,
			stop.scheduled_datetime,
			stop.appointment_status,
		)
		.where(stop.parenttype == "Load Order")
		.where(stop.parent.isin(list(loads)))
		.where(stop.stop_type.isin(list(STOP_TYPES_BY_FIELD[date_field])))
		# Overlap with the range, so a window that started the evening before still shows the next morning.
		.where(when < end_dt)
		.where(until > start_dt)
		.orderby(when)
		.run(as_dict=True)
	)
	rows = add_titles(rows, {"location": ("TMS Location", "location_name")})
	categories = dict(frappe.get_all("Appointment Status", fields=["name", "category"], as_list=True))
	zones = location_zones([r.location for r in rows])
	zones[None] = get_system_timezone()
	events = []
	for r in rows:
		begin = r.window_start or r.scheduled_datetime
		finish = r.window_end if r.window_start and r.window_end else add_to_date(begin, hours=1)
		load = loads[r.parent]
		events.append(
			{
				"stop": r.name,
				"load": load.name,
				"load_number": load.load_number,
				"status": load.status,
				"stop_type": r.stop_type,
				"location": r.location,
				"location_title": r.location_title,
				"start": str(begin),
				"end": str(finish),
				# The grid uses site time; the label uses the facility's (brief 0018).
				"time_zone": zones.get(r.location),
				"local_start": iso(to_local(begin, zones.get(r.location))),
				"local_end": iso(to_local(finish, zones.get(r.location))),
				"time_zone_abbr": abbreviation(to_local(begin, zones.get(r.location)), zones.get(r.location)),
				"appointment_status": r.appointment_status,
				"appointment_category": categories.get(r.appointment_status),
			}
		)
	return {"events": events, "truncated": truncated}


def _money_row(out: dict, row) -> dict:
	precision = frappe.get_precision("Load Order", "total_sell") or 2
	sell, buy = flt(row["total_sell"], precision), flt(row["total_buy"], precision)
	margin = flt(sell - buy, precision)
	out.update(
		count=cint(row["count"]),
		total_sell=sell,
		total_buy=buy,
		margin=margin,
		margin_pct=flt(margin / sell * 100, 2) if sell else 0,
	)
	return out


def _statuses_in(categories: str | list[str]) -> list[str]:
	"""Load Status names in the given fixed categories (ADR-0006: never status names in rules)."""
	wanted = [categories] if isinstance(categories, str) else list(categories)
	unknown = [c for c in wanted if c not in STATUS_CATEGORIES]
	if unknown:
		raise VectoError(
			"UNKNOWN_CATEGORY",
			_("Unknown status category {0}").format(", ".join(unknown)),
			_("Use one of: {0}").format(", ".join(STATUS_CATEGORIES)),
		)
	return frappe.get_all("Load Status", filters={"category": ["in", wanted]}, pluck="name") or [""]


def text_filters(query: str) -> list:
	"""What a load is found by, as `or_filters`; shared by the list and Search Everything."""
	like = f"%{like_text(query)}%"
	or_filters = [["load_number", "like", like], ["po_number", "like", like], ["name", "=", query]]
	shippers = ids_matching("Shipper", "shipper_name", query)
	locations = ids_matching("TMS Location", "location_name", query)
	carriers = ids_matching("Carrier", "carrier_name", query)
	if shippers:
		or_filters.append(["shipper", "in", shippers])
	if locations:
		or_filters += [["origin", "in", locations], ["destination", "in", locations]]
	if carriers:
		or_filters.append(["assigned_carrier", "in", carriers])
	return or_filters


def _order_by(sort: list[dict] | None, group_by: str | None = None) -> str:
	"""SQL ORDER BY from allow-listed fields only; the group field first; `name` last keeps pages stable."""
	parts = []
	if group_by:
		if group_by not in GROUPABLE:
			raise VectoError(
				"INVALID_GROUP_BY",
				_("Can't group by {0}").format(group_by),
				_("Group by one of: {0}.").format(", ".join(sorted(GROUPABLE))),
			)
		parts.append(f"`tabLoad Order`.`{group_by}` asc")
	for item in sort or DEFAULT_SORT:
		field, direction = item.get("field"), str(item.get("dir") or "asc").lower()
		if field not in SORTABLE or direction not in ("asc", "desc"):
			raise VectoError(
				"INVALID_SORT",
				_("Can't sort by {0} {1}").format(field, direction),
				_("Sort by one of: {0}; dir asc or desc.").format(", ".join(sorted(SORTABLE))),
			)
		parts.append(f"`tabLoad Order`.`{field}` {direction}")
	return ", ".join([*parts, "`tabLoad Order`.`name` desc"])


def _full_names(users: set) -> dict:
	if not users:
		return {}
	return dict(
		frappe.get_all(
			"User", filters={"name": ["in", list(users)]}, fields=["name", "full_name"], as_list=True
		)
	)


def _list_item(row, categories: dict, names: dict) -> dict:
	item = _item(row, categories)
	item.update(
		{
			"load_type": row.load_type,
			"dispatcher": row.dispatcher,
			"dispatcher_title": names.get(row.dispatcher) or row.dispatcher,
			"po_number": row.po_number,
			"total_sell": row.total_sell,
			"total_buy": row.total_buy,
			"margin": row.margin,
			"margin_pct": row.margin_pct,
			"currency": row.currency,
			"modified": row.modified,
		}
	)
	return item


def get_load(name: str) -> dict:
	"""One Load Order as a summary: lane, stops, totals, recent status history, allowed next statuses."""
	if not frappe.db.exists("Load Order", name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(name))
	if not frappe.has_permission("Load Order", "read", name):
		raise frappe.PermissionError(_("Not permitted to read Load Order {0}").format(name))

	doc = frappe.get_doc("Load Order", name)
	can_write = bool(frappe.has_permission("Load Order", "write", name))
	can_invoice = _can_bill(doc, "Sales Invoice")
	appointment = dict(frappe.get_all("Appointment Status", fields=["name", "category"], as_list=True))
	row = add_titles([doc.as_dict()])[0]
	out = _item(row, _categories())
	stops = add_titles(
		[s.as_dict() for s in sorted(doc.stops, key=lambda s: s.sequence or 0)],
		{"location": ("TMS Location", "location_name")},
	)
	places = _places({s.location for s in stops if s.location})
	zones = location_zones([s.location for s in stops])
	system_zone = get_system_timezone()
	out.update(
		{
			"modified": str(doc.modified),
			"creation": str(doc.creation),
			# Details and stops can be edited now: before Dispatched (ADR-0009) and with write permission.
			"editable": details_editable(doc.status) and frappe.has_permission("Load Order", "write", name),
			"dispatcher": doc.dispatcher,
			"dispatcher_title": _full_names({doc.dispatcher} - {None}).get(doc.dispatcher),
			"assigned_driver": doc.assigned_driver,
			"assigned_driver_title": row.get("assigned_driver_title"),
			"assigned_vehicle": doc.assigned_vehicle,
			"assigned_vehicle_title": row.get("assigned_vehicle_title"),
			# Contact data from the driver record: only for users who may read that driver.
			"assigned_driver_phone": frappe.db.get_value("TMS Driver", doc.assigned_driver, "phone")
			if doc.assigned_driver and frappe.has_permission("TMS Driver", "read", doc.assigned_driver)
			else None,
			"trailer_number": doc.trailer_number,
			"pod_received": doc.pod_received,
			# Record Actual Time on any stop (briefs 0032, 0035), also after the arrival, for the departure.
			"can_record_stop_time": can_write and category_of(doc.status) in STOP_TIME_FROM,
			# What this user can do on Tender and Dispatch now (brief 0017); the tools check again.
			"can_tender": can_write
			and bool(frappe.has_permission("Tender", "create"))
			and category_of(doc.status) in TENDERABLE_FROM,
			# Billing (brief 0020): what this user can invoice now; the tools check again.
			"can_invoice": can_invoice,
			# Why Create Sales Invoice is held (no POD, no customer rate; brief 0040); empty when it isn't.
			"invoice_blocked": billing.sales_blockers(doc) if can_invoice else [],
			"can_bill_carrier": _can_bill(doc, "Purchase Invoice"),
			"invoices": billing.load_invoices(doc.name),
			# Charges, approval and what's not invoiced yet (brief 0038 part 2).
			"charges": charges.load_charges(doc),
			# The customer's credit (brief 0021): warn only, nothing is blocked.
			"customer_credit": _customer_credit(doc.shipper),
			"can_submit_invoice": bool(frappe.has_permission("Sales Invoice", "submit")),
			"can_submit_bill": bool(frappe.has_permission("Purchase Invoice", "submit")),
			# Everyone who reads the load sees its invoices; without invoice access, as a summary.
			"can_open_invoices": bool(
				frappe.has_permission("Sales Invoice", "read")
				or frappe.has_permission("Purchase Invoice", "read")
			),
			"can_dispatch": can_write
			and bool(doc.assigned_carrier)
			and category_of(doc.status) not in DISPATCH_LOCKED_FROM,
			"load_type": doc.load_type,
			"commodity": doc.commodity,
			"pieces": doc.pieces,
			"po_number": doc.po_number,
			# The shipment order it was split from (brief 0045), by its number when the reader may open it.
			"shipment_order": doc.get("shipment_order"),
			"shipment_number": (
				frappe.db.get_value("Shipment Order", doc.shipment_order, "shipment_number")
				if doc.get("shipment_order")
				and frappe.has_permission("Shipment Order", "read", doc.shipment_order)
				else None
			),
			# Stop times are in the facility's own time zone (brief 0018), with its abbreviation at that time.
			"stops": [
				{
					"name": s.name,
					"time_zone": zones.get(s.location) or system_zone,
					"time_zone_abbr": abbreviation(
						to_local(
							s.window_start or s.scheduled_datetime, zones.get(s.location) or system_zone
						),
						zones.get(s.location) or system_zone,
					),
					"sequence": s.sequence,
					"stop_type": s.stop_type,
					"location": s.location,
					"location_title": s.location_title,
					"location_place": places.get(s.location),
					"scheduled_datetime": iso(
						to_local(s.scheduled_datetime, zones.get(s.location) or system_zone)
					),
					"window_start": iso(to_local(s.window_start, zones.get(s.location) or system_zone)),
					"window_end": iso(to_local(s.window_end, zones.get(s.location) or system_zone)),
					"appointment_status": s.appointment_status,
					"appointment_category": appointment.get(s.appointment_status),
					"actual_datetime": iso(to_local(s.actual_datetime, zones.get(s.location) or system_zone)),
					"actual_departure": iso(
						to_local(s.actual_departure, zones.get(s.location) or system_zone)
					),
					"contact_name": s.contact_name,
					"contact_phone": s.contact_phone,
					"instructions": s.instructions,
				}
				for s in stops
			],
			"total_sell": doc.total_sell,
			"total_buy": doc.total_buy,
			"margin": doc.margin,
			"margin_pct": doc.margin_pct,
			# Without a carrier cost the margin is the whole sell; no band until there is one (board 202).
			"margin_band": margin_bands.band(doc.margin, doc.total_sell) if flt(doc.total_buy) else None,
			"currency": doc.currency,
			"tenders": _tenders(doc),
			"trips": _trips(name),
			"recent_status_log": [
				{"timestamp": r.timestamp, "status": r.status, "source": r.source, "updated_by": r.updated_by}
				for r in sorted(doc.status_log, key=lambda r: r.timestamp or 0, reverse=True)[:5]
			],
			"allowed_transitions": _allowed(name),
			"blocked_transitions": load_lifecycle.blocked_transitions(name)
			if frappe.has_permission("Load Order", "write", name)
			else [],
			"missing": _missing(name),
		}
	)
	return out


def _missing(name: str) -> dict | None:
	"""What the load lacks for its next step (brief 0032), so the page and preview refresh it with the load."""
	from vecto.services.load_missing import (
		missing_many,
	)  # load_missing reads tendering, which reads this module

	found = missing_many([name]).get(name)
	return found and {k: found[k] for k in ("next_category", "items", "count")}


def _customer_credit(shipper: str | None) -> dict | None:
	from vecto.services.customer import credit_status  # customer reads loads through this module

	return credit_status(shipper)


def _places(locations: set) -> dict:
	"""'City, ST' per TMS Location, for the stops table."""
	if not locations:
		return {}
	rows = frappe.get_all(
		"TMS Location", filters={"name": ["in", list(locations)]}, fields=["name", "city", "state"]
	)
	return {r.name: ", ".join(p for p in (r.city, r.state) if p) or None for r in rows}


def _tenders(load) -> list[dict]:
	"""The load's tenders the user may read, newest first, each with the load's margin and band at its rate and its
	counter history, oldest first (brief 0033)."""
	rows = frappe.get_list(
		"Tender",
		filters={"load_order": load.name},
		fields=["name", "tender_number", "carrier", "offered_rate", "status", "expiry_datetime", "creation"],
		order_by="creation desc",
	)
	created = {r.name: r.pop("creation") for r in rows}
	counters: dict = {}
	if rows:
		# The rows of tenders read above with the user's permissions.
		for c in add_titles(
			frappe.get_all(
				"Tender Counter Detail",
				filters={"parenttype": "Tender", "parent": ["in", [r.name for r in rows]]},
				fields=["parent", "idx", "rate", "side", "countered_at", "countered_by", "notes"],
				order_by="idx asc",
			),
			{"countered_by": ("User", "full_name")},
		):
			parent = c.pop("parent")
			# `tendering.counter` records the original offer as row 1, at the tender's creation, only when the tender
			# had a rate; a tender made without one starts with a counter.
			c["is_offer"] = c.pop("idx") == 1 and c.countered_at == created[parent]
			counters.setdefault(parent, []).append(c)
	bounds = margin_bands.limits()
	for row in rows:
		amount = pct = None
		if row.offered_rate:
			_total, amount, pct = margin_at(load, row.offered_rate)
		row.update(
			margin=amount,
			margin_pct=pct,
			margin_band=margin_bands.band(amount, load.total_sell, bounds) if row.offered_rate else None,
			counters=counters.get(row.name, []),
		)
	return add_titles(rows, {"carrier": ("Carrier", "carrier_name")})


def _can_bill(doc, doctype: str) -> bool:
	if not frappe.has_permission(doctype, "create"):
		return False
	status = get_status(doc.status)
	if not status:
		return False
	if doctype == "Sales Invoice":
		allowed = billing.may_sales_invoice(status) and (
			status.category not in billing.REINVOICE_FROM
			or frappe.has_permission("Load Order", "write", doc.name)
		)  # invoicing from Billing needs load write, as billing.sales_invoice checks
	else:
		allowed = status.category in billing.PURCHASE_FROM and bool(doc.assigned_carrier)
	return allowed and not billing.open_invoices(doctype, doc.name)


def _trips(load_name: str) -> list[dict]:
	"""Trips carrying the load that the user may read; none for a role without Trip access (Account Manager)."""
	if not frappe.has_permission("Trip", "read"):
		return []
	parents = frappe.get_all(
		"Trip Sheet Detail", filters={"load_order": load_name, "parenttype": "Trip"}, pluck="parent"
	)
	if not parents:
		return []
	return frappe.get_list(
		"Trip", filters={"name": ["in", parents]}, fields=["name", "trip_number", "status", "trip_date"]
	)


def _item(row, categories: dict) -> dict:
	"""IDs plus display names: agents and people read the `*_title` fields and the load number."""
	return {
		"name": row.name,
		"load_number": row.load_number,
		"status": row.status,
		"status_category": categories.get(row.status),
		"shipper": row.shipper,
		"shipper_title": row.shipper_title,
		"origin": row.origin,
		"origin_title": row.origin_title,
		"destination": row.destination,
		"destination_title": row.destination_title,
		"pickup_date": row.pickup_date,
		"delivery_date": row.delivery_date,
		"assigned_carrier": row.assigned_carrier,
		"assigned_carrier_title": row.assigned_carrier_title,
		"equipment_type": row.get("equipment_type"),
		"miles": row.get("miles"),
		"weight": row.get("weight"),
		"weight_uom": row.get("weight_uom"),
		"url": get_url_to_form("Load Order", row.name),
	}


def _categories() -> dict:
	return dict(frappe.get_all("Load Status", fields=["name", "category"], as_list=True))


def _allowed(name: str) -> list[dict]:
	"""Allowed next statuses, or [] when the user can read but not write the load."""
	if not frappe.has_permission("Load Order", "write", name):
		return []
	return load_lifecycle.allowed_transitions(name)


def _encode_cursor(offset: int) -> str:
	return base64.urlsafe_b64encode(json.dumps({"o": offset}).encode()).decode()


def _decode_cursor(cursor: str | None) -> int:
	if not cursor:
		return 0
	try:
		return max(0, int(json.loads(base64.urlsafe_b64decode(cursor.encode()))["o"]))
	except Exception:
		raise VectoError(
			"INVALID_CURSOR", _("The cursor is not valid"), _("Pass next_cursor from the last page.")
		) from None
