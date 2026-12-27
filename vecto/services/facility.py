# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Facilities (brief 0035): search, one facility, create and edit, hours and the stop warnings.

"Facility" is the UI word for the TMS Location DocType. Hours are one weekly schedule in the facility's time zone:
per day, receiving and shipping from and to times; a "to" earlier than "from" runs past midnight, and a day with no row is
closed. A facility with no hours rows has unknown hours, so nothing warns about them. The figures count the stops of
loads the user may read, scheduled in the last 90 days up to now; wait is actual departure minus actual arrival.
"""

from datetime import datetime, time, timedelta

import frappe
from frappe import _
from frappe.utils import add_days, cint, cstr, flt, get_datetime, get_url_to_form, getdate, now_datetime

from vecto.exceptions import VectoError
from vecto.services import load_activity, load_query, record_edit
from vecto.services.record_edit import RecordSpec, Table
from vecto.services.sorting import sort_key
from vecto.services.status import category_of
from vecto.services.time_zones import location_zones, to_local
from vecto.services.titles import like_text

DOCTYPE = "TMS Location"
MAX_LIMIT = 50
RECENT_DAYS = 90
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
HOURS_FIELDS = ("receiving_from", "receiving_to", "shipping_from", "shipping_to")
DEFAULT_FREE_TIME = 120  # minutes, the field's default
SORTABLE = {
	"location_name",
	"location_type",
	"city",
	"customer_title",
	"time_zone",
	"stops_90d",
	"average_wait_minutes",
	"over_free_time_pct",
	"on_time_pct",
}
DEFAULT_SORT = [{"field": "location_name", "dir": "asc"}]

SPEC = RecordSpec(
	doctype=DOCTYPE,
	key="facility",
	noun="facility",
	title_field="location_name",
	fields=(
		"location_name",
		"location_type",
		"shipper",
		"address_line_1",
		"city",
		"state",
		"zip_code",
		"time_zone",
		"latitude",
		"longitude",
		"holiday_list",
		"pickup_appointments",
		"delivery_appointments",
		"booking_method",
		"booking_notice_hours",
		"free_time_minutes",
		"late_after_minutes",
		"dock_notes",
		"notes",
	),
	tables={
		"hours": Table("TMS Location Hours Detail", ("day", *HOURS_FIELDS), "day"),
		"contacts": Table(
			"TMS Location Contact Detail", ("contact_name", "role", "phone", "email"), "contact_name"
		),
	},
	signed=("latitude", "longitude"),
	conflict_code="FACILITY_CHANGED",
)


# --- validation (the DocType's validate) -----------------------------------------------------------------------
def validate_location(doc) -> None:
	"""One hours row per day, from and to set together, coordinates on the globe. Rows are kept in weekday order."""
	seen = set()
	for row in doc.get("hours") or []:
		if row.day in seen:
			frappe.throw(_("Hours: {0} is listed twice. Keep one row per day.").format(_(row.day)))
		seen.add(row.day)
		for start, end, label in (
			("receiving_from", "receiving_to", _("receiving")),
			("shipping_from", "shipping_to", _("shipping")),
		):
			if _has(row.get(start)) != _has(row.get(end)):
				frappe.throw(
					_("Hours: {0} {1} needs both a from and a to time, or neither.").format(_(row.day), label)
				)
			# Equal ends could mean closed or all day; refuse them, so the grid and the stop warnings agree.
			if _has(row.get(start)) and _minutes(row.get(start)) == _minutes(row.get(end)):
				frappe.throw(
					_(
						"Hours: {0} {1} opens and closes at the same time. For all day, use 00:00 to 23:59."
					).format(_(row.day), label)
				)
	if doc.get("hours"):
		ordered = sorted(doc.hours, key=lambda r: DAYS.index(r.day) if r.day in DAYS else 7)
		for i, row in enumerate(ordered, start=1):
			row.idx = i
		doc.hours = ordered
	for field, limit in (("latitude", 90), ("longitude", 180)):
		value = doc.get(field)
		if value not in (None, "") and abs(flt(value)) > limit:
			frappe.throw(_("{0} must be between -{1} and {1}.").format(_(doc.meta.get_label(field)), limit))


# --- search and get --------------------------------------------------------------------------------------------
def text_filters(query: str) -> list:
	"""What a facility is found by, as `or_filters`; shared by the list and Search Everything."""
	like = f"%{like_text(query)}%"
	return [["location_name", "like", like], ["city", "like", like], ["zip_code", "like", like]]


def search_facilities(
	*,
	query: str | None = None,
	customer: str | None = None,
	location_type: list[str] | None = None,
	state: str | None = None,
	sort: list[dict] | None = None,
	limit: int = 20,
	cursor: str | None = None,
) -> dict:
	"""Facilities the user can read, with board 81's columns. Returns {items, total, next_cursor, has_more}.

	Figures are computed for every match so they can be sorted; facilities are hundreds or a few thousand.
	"""
	limit = max(1, min(cint(limit) or 20, MAX_LIMIT))
	offset = load_query._decode_cursor(cursor)
	types = [t for t in (frappe.get_meta(DOCTYPE).get_field("location_type").options or "").split("\n") if t]
	unknown = [t for t in location_type or [] if t not in types]
	if unknown:
		raise VectoError(
			"INVALID_FILTER",
			_("Unknown location type {0}").format(", ".join(unknown)),
			_("Use one of: {0}").format(", ".join(types)),
		)
	sort = sort or DEFAULT_SORT
	for part in sort:
		if part.get("field") not in SORTABLE or part.get("dir", "asc") not in ("asc", "desc"):
			raise VectoError(
				"INVALID_SORT",
				_("Can't sort by {0}").format(part.get("field")),
				_("Sort by one of: {0}").format(", ".join(sorted(SORTABLE))),
			)
	filters = {}
	if customer:
		filters["shipper"] = customer
	if location_type is not None:  # [] is a filter too: no type allowed, no facility
		filters["location_type"] = ["in", location_type or [""]]
	if state:
		filters["state"] = state
	rows = frappe.get_list(
		DOCTYPE,
		filters=filters,
		or_filters=text_filters(query) if query else None,
		fields=[*_LIST_FIELDS],
		limit_page_length=0,
	)
	figures = _figures(rows)
	titles = _customer_titles({r.shipper for r in rows if r.shipper})
	items = [_list_item(row, figures[row.name], titles) for row in rows]
	for part in reversed(sort):
		field, reverse = part["field"], part.get("dir", "asc") == "desc"
		# Empty values last whichever way the column is sorted.
		items.sort(key=lambda i: sort_key(i.get(field)), reverse=reverse)
		items.sort(key=lambda i: i.get(field) in (None, ""))
	page = items[offset : offset + limit]
	has_more = len(items) > offset + limit
	return {
		"items": page,
		"total": len(items),
		"next_cursor": load_query._encode_cursor(offset + limit) if has_more else None,
		"has_more": has_more,
	}


_LIST_FIELDS = (
	"name",
	"location_name",
	"location_type",
	"shipper",
	"city",
	"state",
	"zip_code",
	"time_zone",
	"pickup_appointments",
	"delivery_appointments",
	"free_time_minutes",
	"latitude",
	"longitude",
)


def get_facility(name: str) -> dict:
	"""One facility: details, hours, appointment rules, dock notes, contacts, upcoming holidays, the last 90 days,
	activity and whether the user may edit it."""
	_check_read(name)
	doc = frappe.get_doc(DOCTYPE, name)
	row = frappe._dict({f: doc.get(f) for f in _LIST_FIELDS})
	titles = _customer_titles({doc.shipper} if doc.shipper else set())
	figures = _figures([row])[name]
	return {
		**_list_item(row, figures, titles),
		"address_line_1": doc.address_line_1,
		"holiday_list": doc.holiday_list,
		"booking_method": doc.booking_method,
		"booking_notice_hours": doc.booking_notice_hours,
		"late_after_minutes": doc.late_after_minutes,
		"dock_notes": doc.dock_notes,
		"notes": doc.notes,
		"hours": [
			{"name": h.name, "day": h.day, **{f: hm(h.get(f)) for f in HOURS_FIELDS}} for h in doc.hours
		],
		"contacts": [
			{f: c.get(f) for f in ("name", "contact_name", "role", "phone", "email")} for c in doc.contacts
		],
		"holidays": upcoming_holidays(doc.holiday_list),
		"last_90_days": figures,
		"activity": load_activity.record_activity(DOCTYPE, name, limit=10),
		"modified": cstr(doc.modified),
		"editable": bool(frappe.has_permission(DOCTYPE, "write", name)),
	}


def create_facility(values: dict, *, dry_run: bool = True) -> dict:
	"""Preview (dry run) or create a facility. Returns {ok, dry_run, replayed, facility, url, preview, errors}."""
	return record_edit.create(SPEC, _clean(values), dry_run=dry_run)


def update_facility(name: str, changes: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Preview (dry run) or apply changes. Returns {ok, dry_run, replayed, facility, modified, url, preview,
	errors}."""
	return record_edit.update(SPEC, name, _clean(changes), modified=modified, dry_run=dry_run)


def _clean(values: dict) -> dict:
	"""Hours times as HH:MM:SS, so 06:00 and 06:00:00 are the same value; "" clears a time."""
	values = dict(values or {})
	if isinstance(values.get("hours"), list):
		# A row that isn't an object is kept as sent, so the check refuses it instead of the list losing it.
		values["hours"] = [
			{
				**row,
				**{f: _time_text(row[f]) for f in HOURS_FIELDS if f in row},
			}
			if isinstance(row, dict)
			else row
			for row in values["hours"]
		]
	return values


def _time_text(value) -> str | None:
	if value in (None, ""):
		return None
	text = cstr(value).strip()
	parts = text.split(":")
	try:
		h, m = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
	except ValueError:
		return text  # the DocType's Time field refuses it with its own message
	return f"{h:02d}:{m:02d}:00" if 0 <= h < 24 and 0 <= m < 60 else text


def hm(value) -> str | None:
	"""A Time value (timedelta from the database, time or text) as HH:MM."""
	if value in (None, ""):
		return None
	if isinstance(value, timedelta):
		minutes = int(value.total_seconds() // 60) % (24 * 60)
		return f"{minutes // 60:02d}:{minutes % 60:02d}"
	if isinstance(value, time):
		return value.strftime("%H:%M")
	return cstr(value)[:5]


def _has(value) -> bool:
	"""A Time value is set; midnight comes back from the database as timedelta(0), which is falsy."""
	return value not in (None, "")


def _minutes(value) -> int | None:
	text = hm(value)
	return int(text[:2]) * 60 + int(text[3:5]) if text else None


def _check_read(name: str) -> None:
	if not name or not frappe.db.exists(DOCTYPE, name):
		raise frappe.DoesNotExistError(_("Facility {0} not found").format(name))
	if not frappe.has_permission(DOCTYPE, "read", name):
		raise frappe.PermissionError(_("Not permitted to read facility {0}").format(name))


def _customer_titles(shippers: set) -> dict:
	if not shippers:
		return {}
	return dict(
		frappe.get_all(
			"Shipper", filters={"name": ["in", list(shippers)]}, fields=["name", "shipper_name"], as_list=True
		)
	)


def _list_item(row, figures: dict, titles: dict) -> dict:
	return {
		"name": row.name,
		"location_name": row.location_name,
		"location_type": row.location_type,
		"customer": row.shipper,
		"customer_title": titles.get(row.shipper) if row.shipper else None,
		"city": row.city,
		"state": row.state,
		"zip_code": row.zip_code,
		"time_zone": row.time_zone,
		"pickup_appointments": row.pickup_appointments,
		"delivery_appointments": row.delivery_appointments,
		"free_time_minutes": _free_time(row),
		"latitude": row.latitude,
		"longitude": row.longitude,
		"stops_90d": figures["stops"],
		"average_wait_minutes": figures["average_wait_minutes"],
		"over_free_time_pct": figures["over_free_time_pct"],
		"on_time_pct": figures["on_time_pct"],
		"url": get_url_to_form(DOCTYPE, row.name),
	}


def _free_time(row) -> int:
	value = row.get("free_time_minutes")
	return DEFAULT_FREE_TIME if value in (None, "") else cint(value)


# --- figures ---------------------------------------------------------------------------------------------------
def _figures(rows: list) -> dict:
	"""Per facility, from stops of loads the user may read scheduled in the last 90 days up to now (cancelled loads
	left out): {stops, waits, average_wait_minutes, over_free_time_pct, arrivals, on_time_pct}. Two queries."""
	empty = {
		"stops": 0,
		"waits": 0,
		"average_wait_minutes": None,
		"over_free_time_pct": None,
		"arrivals": 0,
		"on_time_pct": None,
	}
	out = {r.name: dict(empty) for r in rows}
	# A role that reads facilities but not loads still gets the facility screens.
	if not rows or not frappe.has_permission("Load Order", "read"):
		return out
	since, now = get_datetime(add_days(now_datetime(), -RECENT_DAYS)), now_datetime()
	stops = frappe.get_all(
		"Load Stop Detail",
		filters={"parenttype": "Load Order", "location": ["in", list(out)]},
		or_filters={
			"window_start": [">=", since],
			"scheduled_datetime": [">=", since],
			"actual_datetime": [">=", since],
		},
		fields=[
			"parent",
			"location",
			"window_start",
			"window_end",
			"scheduled_datetime",
			"actual_datetime",
			"actual_departure",
		],
	)  # only totals leave this function, and only for loads the user may read (below)
	loads = frappe.get_list(
		"Load Order",
		filters={"name": ["in", list({s.parent for s in stops}) or [""]]},
		fields=["name", "status"],
		limit_page_length=0,
	)
	readable = {l.name for l in loads if category_of(l.status) != "Cancelled"}
	free = {r.name: _free_time(r) for r in rows}
	acc = {name: {"stops": 0, "waits": [], "on_time": [0, 0]} for name in out}
	for s in stops:
		at = s.actual_datetime or s.window_start or s.scheduled_datetime
		if s.parent not in readable or not at or not (since <= get_datetime(at) <= now):
			continue
		a = acc[s.location]
		a["stops"] += 1
		if s.actual_datetime and s.actual_departure and s.actual_departure >= s.actual_datetime:
			a["waits"].append((s.actual_departure - s.actual_datetime).total_seconds() / 60)
		if s.actual_datetime and s.window_end:
			a["on_time"][1] += 1
			a["on_time"][0] += 1 if s.actual_datetime <= s.window_end else 0
	for name, a in acc.items():
		waits, (on_time, arrivals) = a["waits"], a["on_time"]
		out[name] = {
			"stops": a["stops"],
			"waits": len(waits),
			"average_wait_minutes": round(sum(waits) / len(waits)) if waits else None,
			"over_free_time_pct": flt(sum(1 for w in waits if w > free[name]) / len(waits) * 100, 1)
			if waits
			else None,
			"arrivals": arrivals,
			"on_time_pct": flt(on_time / arrivals * 100, 1) if arrivals else None,
		}
	return out


# --- holidays and stop warnings --------------------------------------------------------------------------------
def upcoming_holidays(holiday_list: str | None, days: int = 90) -> list[dict]:
	"""Holidays of the list from today on, weekly offs left out: [{date, description}]."""
	if not holiday_list:
		return []
	today = getdate()
	rows = frappe.get_all(
		"Holiday",
		filters={
			"parent": holiday_list,
			"parenttype": "Holiday List",
			"holiday_date": ["between", [today, add_days(today, days)]],
			"weekly_off": 0,
		},
		fields=["holiday_date", "description"],
		order_by="holiday_date asc",
	)  # rows of the list named on a facility the caller read
	return [
		{"date": cstr(r.holiday_date), "description": frappe.utils.strip_html(r.description or "")}
		for r in rows
	]


def stop_warnings(stops: list) -> list[dict]:
	"""Warnings for stops whose window falls when their facility is closed: a holiday of its Holiday List
	(FACILITY_HOLIDAY), a day without hours (FACILITY_CLOSED) or outside the day's receiving (delivery) or shipping
	(pickup) hours (OUTSIDE_HOURS). Warn only. `stops`: rows with idx or sequence, location, stop_type and
	window_start / window_end in system time, or a `day` (a date) when only the day is known."""
	located = [s for s in stops if s.get("location") and (s.get("window_start") or s.get("day"))]
	if not located:
		return []
	# Only facilities the user may read: a warning names the facility and its hours and holidays.
	info = {
		r.name: r
		for r in frappe.get_list(
			DOCTYPE,
			filters={"name": ["in", list({s.get("location") for s in located})]},
			fields=["name", "location_name", "holiday_list"],
			limit_page_length=0,
		)
	}
	locations = set(info)
	if not locations:
		return []
	hours = {}
	for h in frappe.get_all(
		"TMS Location Hours Detail",
		filters={"parenttype": DOCTYPE, "parent": ["in", list(locations)]},
		fields=["parent", "day", *HOURS_FIELDS],
	):
		hours.setdefault(h.parent, {})[h.day] = h
	lists = {r.holiday_list for r in info.values() if r.holiday_list}
	holidays = {}
	for h in frappe.get_all(
		"Holiday",
		filters={"parenttype": "Holiday List", "parent": ["in", list(lists) or [""]], "weekly_off": 0},
		fields=["parent", "holiday_date", "description"],
	):
		holidays[(h.parent, getdate(h.holiday_date))] = frappe.utils.strip_html(h.description or "")
	zones = location_zones(locations)
	out = []
	for stop in located:
		facility = info.get(stop.get("location"))
		if not facility:
			continue
		number = stop.get("sequence") or stop.get("idx")
		kind = {"Pickup": "shipping", "Delivery": "receiving"}.get(stop.get("stop_type"))
		moments = (
			[
				to_local(stop.get(f), zones[facility.name])
				for f in ("window_start", "window_end")
				if stop.get(f)
			]
			if stop.get("window_start")
			else [stop.get("day")]
		)
		warning = _closed(facility, hours.get(facility.name), holidays, moments, kind)
		if warning:
			code, message = warning
			out.append(
				{
					"code": code,
					"message": _("Stop {0}: {1}").format(number, message),
					"hint": _("Check the time with the facility, or pick another window."),
					"field": f"stops.{number}",
				}
			)
	return out


def _closed(facility, hours: dict | None, holidays: dict, moments: list, kind: str | None):
	"""(code, message) for the first moment the facility is closed, else None."""
	for moment in moments:
		day = getdate(moment)
		if facility.holiday_list and (facility.holiday_list, day) in holidays:
			name = holidays[(facility.holiday_list, day)]
			return "FACILITY_HOLIDAY", _("{0} is closed on {1}{2}.").format(
				facility.location_name, frappe.utils.formatdate(day), f" ({name})" if name else ""
			)
		if not hours:  # no hours entered: unknown, not closed
			continue
		weekday = DAYS[day.weekday()]
		row = hours.get(weekday) or {}
		previous = hours.get(DAYS[(day.weekday() - 1) % 7])
		timed = isinstance(moment, datetime) and kind
		if not any(_has(row.get(f)) for f in HOURS_FIELDS):
			# No hours of its own; the previous day's span past midnight may still cover the moment (or, for a
			# day-only check, the early hours of the day).
			carried = _open_at(row, previous, kind, moment) if timed else _carries_over(previous, kind)
			if carried:
				continue
			return "FACILITY_CLOSED", _("{0} is closed on {1}.").format(facility.location_name, _(weekday))
		if not timed:
			continue
		if not _open_at(row, previous, kind, moment):
			if _minutes(row.get(f"{kind}_from")) is None:
				return "OUTSIDE_HOURS", _("{0} has no {1} hours on {2}.").format(
					facility.location_name, _(kind), _(weekday)
				)
			return "OUTSIDE_HOURS", _("{0} is outside {1}'s {2} hours on {3} ({4} to {5}).").format(
				moment.strftime("%H:%M"),
				facility.location_name,
				_(kind),
				_(weekday),
				hm(row.get(f"{kind}_from")),
				hm(row.get(f"{kind}_to")),
			)
	return None


def _carries_over(previous, kind: str | None) -> bool:
	"""The previous day has a span (of `kind`, or any) that runs past midnight."""
	if not previous:
		return False
	for k in (kind,) if kind else ("receiving", "shipping"):
		start, end = _minutes(previous.get(f"{k}_from")), _minutes(previous.get(f"{k}_to"))
		if start is not None and end is not None and end < start:
			return True
	return False


def _open_at(row, previous, kind: str, moment: datetime) -> bool:
	"""Open at `moment` (local) by the day's span, or by the previous day's span running past midnight."""
	t = moment.hour * 60 + moment.minute
	start, end = _minutes(row.get(f"{kind}_from")), _minutes(row.get(f"{kind}_to"))
	if start is not None and end is not None:
		if start <= end and start <= t <= end:
			return True
		if end < start and t >= start:
			return True
	if previous:
		p_start, p_end = _minutes(previous.get(f"{kind}_from")), _minutes(previous.get(f"{kind}_to"))
		if p_start is not None and p_end is not None and p_end < p_start and t <= p_end:
			return True
	return False
