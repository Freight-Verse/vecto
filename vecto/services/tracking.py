# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Tracking (brief 0042 part 1): a load's events (check calls, arrivals, delays), its progress through the stops, the
ETA from the latest check call and when the next check call is due.

Events are immutable rows (PHASE_SPEC: "everything is an event"); their kind is a Load Event Type whose fixed
category the rules use (ADR-0006). Stop actual times stay on the stops and change through `load_edit.record_stop_time`.
"""

from datetime import timedelta
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_datetime, get_system_timezone, now_datetime

from vecto.services.load import resolve_load
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.status import category_of
from vecto.services.time_zones import LocalTimeError, abbreviation, iso, location_zones, to_local, to_system

DOCTYPE = "Load Event"
TYPE_DOCTYPE = "Load Event Type"
CATEGORIES = ("Check Call", "Arrival", "Departure", "Delay", "Note")
# Last contact is any report of where the truck is; "next due" and the ETA come from check calls only.
CONTACT = ("Check Call", "Arrival", "Departure")
CHECK_CALL = "Check Call"
LOG_FROM = ("Dispatched", "In Transit", "Delivered")  # load status categories where events are logged
DUE_IN = ("In Transit",)  # where a check call is due on a cadence
DEFAULT_EVERY_HOURS = 2
EVENT_FIELDS = (
	"load_order",
	"event_type",
	"category",
	"source",
	"event_time",
	"location_text",
	"stop",
	"eta",
	"eta_stop",
	"notes",
)
MAX_EVENTS = 200


# --- every door ---------------------------------------------------------------------------------------------------
def validate_event(doc) -> None:
	"""Load Event validate, from the service, Desk, REST or the generic tools: a row is never changed after it is
	logged; a new one names an active type of this load's, stops of this load, and no time in the future."""
	if not doc.is_new():
		before = doc.get_doc_before_save()
		changed = [f for f in EVENT_FIELDS if before and cstr(before.get(f)) != cstr(doc.get(f))]
		if changed:
			frappe.throw(
				_("A load event isn't changed after it's logged; log a new one instead."),
				frappe.ValidationError,
			)
		return
	if not doc.flags.ignore_permissions and not frappe.has_permission("Load Order", "read", doc.load_order):
		frappe.throw(_("Not permitted to read {0}").format(doc.load_order), frappe.PermissionError)
	status = frappe.db.get_value("Load Order", doc.load_order, "status")
	if category_of(status) not in LOG_FROM:
		frappe.throw(
			_("{0} is {1}: events are logged from dispatch to delivery.").format(doc.load_order, status),
			frappe.ValidationError,
		)
	kind = frappe.db.get_value(TYPE_DOCTYPE, doc.event_type, ["category", "is_active"], as_dict=True)
	if not kind or not kind.is_active:
		frappe.throw(_("Pick an active event type."), frappe.ValidationError)
	doc.category = kind.category  # what the event meant when it was logged
	stops = dict(
		frappe.get_all(
			"Load Stop Detail",
			filters={"parent": doc.load_order, "parenttype": "Load Order"},
			fields=["name", "actual_datetime"],
			as_list=True,
		)
	)
	for field in ("stop", "eta_stop"):
		if doc.get(field) and doc.get(field) not in stops:
			frappe.throw(_("{0} isn't a stop of this load.").format(doc.get(field)), frappe.ValidationError)
	if not cstr(doc.location_text).strip() and not cstr(doc.notes).strip():
		frappe.throw(_("Give where the truck is or a note."), frappe.ValidationError)
	if bool(doc.eta) != bool(doc.eta_stop):
		frappe.throw(_("An ETA names the stop it is for."), frappe.ValidationError)
	if doc.eta and doc.category != CHECK_CALL:
		frappe.throw(_("An ETA is given on a check call."), frappe.ValidationError)
	if doc.eta_stop and stops.get(doc.eta_stop):
		frappe.throw(_("The truck already reached that stop."), frappe.ValidationError)
	if not doc.event_time:
		doc.event_time = now_datetime()
	if get_datetime(doc.event_time) > now_datetime():
		frappe.throw(_("An event can't be in the future."), frappe.ValidationError)


# --- read ---------------------------------------------------------------------------------------------------------
def every_hours() -> int:
	"""TMS Settings `check_call_every_hours`; the default when never saved."""
	value = frappe.db.get_single_value("TMS Settings", "check_call_every_hours")
	return cint(value) if value not in (None, "", 0) else DEFAULT_EVERY_HOURS


def _utc(value):
	"""A stored (system-time) datetime as an aware UTC moment, so differences count elapsed time."""
	return get_datetime(value).replace(tzinfo=ZoneInfo(get_system_timezone())).astimezone(ZoneInfo("UTC"))


def _after(value, hours: int) -> str:
	"""`hours` elapsed after a stored (system-time) moment, as ISO 8601 with its offset: counted on UTC, so a
	daylight saving change in between doesn't shorten or lengthen it."""
	return (_utc(value) + timedelta(hours=hours)).astimezone(ZoneInfo(get_system_timezone())).isoformat()


def _offset(value) -> str | None:
	"""A stored (system-time) datetime as ISO 8601 with the system offset, so the browser reads the exact moment."""
	if not value:
		return None
	return get_datetime(value).replace(tzinfo=ZoneInfo(get_system_timezone())).isoformat()


def get(load_ref: str) -> dict:
	"""A load's tracking: {load, load_number, status, category, stops, eta, events, last_contact, next_due,
	every_hours, can_log, event_types, sources}. Stop times are local at their facility with its zone; event times
	carry their offset."""
	name = resolve_load(load_ref)
	if not name or not frappe.db.exists("Load Order", name):
		frappe.throw(_("Load {0} not found").format(load_ref), frappe.DoesNotExistError)
	if not frappe.has_permission("Load Order", "read", name) or not frappe.has_permission(DOCTYPE, "read"):
		frappe.throw(_("Not permitted to read the tracking of {0}").format(load_ref), frappe.PermissionError)
	load = frappe.get_doc("Load Order", name)
	category = category_of(load.status)
	stops = sorted(load.stops, key=lambda s: (cint(s.sequence), s.idx))
	zones = location_zones([s.location for s in stops])
	places = _places({s.location for s in stops})
	events = frappe.get_list(
		DOCTYPE,
		filters={"load_order": name},
		fields=[
			"name",
			"event_type",
			"category",
			"source",
			"event_time",
			"location_text",
			"stop",
			"eta",
			"eta_stop",
			"notes",
			"owner",
			"creation",
		],
		order_by="event_time desc, creation desc",
		limit_page_length=MAX_EVENTS,
	)
	names = _user_names({e.owner for e in events})
	by_stop = {s.name: s for s in stops}
	# Both read past the events shown: a long history of notes keeps the ETA and the last contact.
	# The ETA is for the next stop not reached; ETAs logged for later stops wait until theirs is next.
	next_stop = next((s.name for s in stops if not s.actual_datetime), None)
	eta_rows = (
		frappe.get_list(
			DOCTYPE,
			filters={
				"load_order": name,
				"category": CHECK_CALL,
				"eta": ["is", "set"],
				"eta_stop": next_stop,
			},
			fields=["name", "eta", "eta_stop"],
			order_by="event_time desc, creation desc",
			limit_page_length=1,
		)
		if next_stop
		else []
	)
	eta = _eta(eta_rows, by_stop, zones)
	contact = frappe.get_list(
		DOCTYPE,
		filters={"load_order": name, "category": ["in", CONTACT]},
		fields=["event_time"],
		order_by="event_time desc",
		limit_page_length=1,
	)
	contact = contact[0].event_time if contact else None
	last_call = frappe.get_list(
		DOCTYPE,
		filters={"load_order": name, "category": CHECK_CALL},
		fields=["event_time"],
		order_by="event_time desc",
		limit_page_length=1,
	)
	hours = every_hours()
	next_due = None
	if category in DUE_IN:
		since = (last_call[0].event_time if last_call else None) or _left_pickup(stops)
		next_due = _after(since, hours) if since else _offset(now_datetime())
	current = next((s.name for s in stops if not s.actual_datetime), None)
	return {
		"load": name,
		"load_number": load.load_number,
		"status": load.status,
		"category": category,
		"stops": [_stop(s, zones, places, current) for s in stops],
		"eta": eta,
		"events": [_event(e, names, by_stop, zones) for e in events],
		"last_contact": _offset(contact),
		"next_due": next_due,
		"every_hours": hours,
		"can_log": category in LOG_FROM and bool(frappe.has_permission(DOCTYPE, "create")),
		"event_types": event_types(),
		"sources": _sources(),
	}


def event_types() -> list[dict]:
	"""Active event types in category order, then sequence: [{name, category}]."""
	rows = frappe.get_all(
		TYPE_DOCTYPE,
		filters={"is_active": 1},
		fields=["name", "category", "sequence"],
		order_by="sequence asc, name asc",
	)
	order = {c: i for i, c in enumerate(CATEGORIES)}
	return [
		{"name": r.name, "category": r.category}
		for r in sorted(rows, key=lambda r: (order.get(r.category, 99), cint(r.sequence), r.name))
	]


def _sources() -> list[str]:
	return [s for s in (frappe.get_meta(DOCTYPE).get_field("source").options or "").split("\n") if s]


def _places(locations: set) -> dict:
	ids = [loc for loc in locations if loc]
	if not ids:
		return {}
	rows = frappe.get_all("TMS Location", filters={"name": ["in", ids]}, fields=["name", "city", "state"])
	return {r.name: ", ".join(p for p in (r.city, r.state) if p) or None for r in rows}


def _user_names(users: set) -> dict:
	ids = [u for u in users if u]
	if not ids:
		return {}
	return dict(
		frappe.get_all("User", filters={"name": ["in", ids]}, fields=["name", "full_name"], as_list=True)
	)


def _local(value, zone: str) -> str | None:
	return iso(to_local(value, zone)) if value else None


def _stop(s, zones: dict, places: dict, current: str | None) -> dict:
	zone = zones.get(s.location) or get_system_timezone()
	state = "done" if s.actual_departure or (s.actual_datetime and s.stop_type != "Pickup") else None
	if not state:
		state = "here" if s.actual_datetime else ("next" if s.name == current else "later")
	return {
		"name": s.name,
		"sequence": cint(s.sequence),
		"stop_type": s.stop_type,
		"location": s.location,
		"place": places.get(s.location),
		"zone": zone,
		"zone_abbr": abbreviation(to_local(s.window_end or s.window_start, zone), zone),
		"window_start": _local(s.window_start, zone),
		"window_end": _local(s.window_end, zone),
		"actual_arrival": _local(s.actual_datetime, zone),
		"actual_departure": _local(s.actual_departure, zone),
		# each time with its own abbreviation: a clock change between the window and the arrival shows (CST, CDT)
		"arrival_abbr": abbreviation(to_local(s.actual_datetime, zone), zone) if s.actual_datetime else None,
		"departure_abbr": abbreviation(to_local(s.actual_departure, zone), zone)
		if s.actual_departure
		else None,
		"state": state,
	}


def _left_pickup(stops) -> object:
	"""When the truck left (or reached) the first pickup: where the check call cadence starts without a check call."""
	pickup = next((s for s in stops if s.stop_type == "Pickup"), stops[0] if stops else None)
	return pickup and (pickup.actual_departure or pickup.actual_datetime)


def _eta(events, by_stop: dict, zones: dict) -> dict | None:
	"""The latest ETA logged for a stop not yet reached: {at (local), zone, stop, window_end, minutes_late}."""
	for e in events:
		stop = by_stop.get(e.eta_stop)
		if not e.eta or not stop or stop.actual_datetime:
			continue
		zone = zones.get(stop.location) or get_system_timezone()
		late = None
		if stop.window_end:
			late = round((_utc(e.eta) - _utc(stop.window_end)).total_seconds() / 60)
		return {
			"at": _local(e.eta, zone),
			"zone": zone,
			"zone_abbr": abbreviation(to_local(e.eta, zone), zone),
			"stop": stop.name,
			"window_end": _local(stop.window_end, zone),
			"minutes_late": late,
			"event": e.name,
		}
	return None


def _event(e, names: dict, by_stop: dict, zones: dict) -> dict:
	stop = by_stop.get(e.eta_stop)
	zone = (zones.get(stop.location) if stop else None) or get_system_timezone()
	return {
		"name": e.name,
		"event_type": e.event_type,
		"category": e.category,
		"source": e.source,
		"at": _offset(e.event_time),
		"location": e.location_text,
		"notes": e.notes,
		"stop": e.stop,
		"eta": _local(e.eta, zone),
		"eta_zone": zone if e.eta else None,
		"eta_zone_abbr": abbreviation(to_local(e.eta, zone), zone) if e.eta else None,
		"eta_stop": e.eta_stop,
		"by": names.get(e.owner) or e.owner,
	}


# --- write --------------------------------------------------------------------------------------------------------
def log_check_call(load_ref: str, values: dict, *, dry_run: bool = True) -> dict:
	"""Preview (dry run) or log a check call (or another event) on a load, from Dispatched to Delivered.

	values: event_type (default: the first active Check Call type), source, at (when it happened: ISO 8601; without
	an offset, system time; default now), location (text), notes, eta (local at the ETA stop's facility) and eta_stop
	(a stop row; default the next stop not reached). A location or a note is required.
	Returns {ok, dry_run, replayed, preview, event, tracking, errors}."""
	result = {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": []}
	values = values or {}
	name = resolve_load(load_ref)
	if not name or not frappe.db.exists("Load Order", name):
		result["errors"] = [_error("NOT_FOUND", _("Load {0} not found.").format(load_ref))]
		return result
	if not frappe.has_permission("Load Order", "read", name) or not frappe.has_permission(DOCTYPE, "create"):
		result["errors"] = [
			_error("NOT_PERMITTED", _("You can't log events on this load."), _("Ask a TMS Admin."))
		]
		return result
	load = frappe.get_doc("Load Order", name)
	if category_of(load.status) not in LOG_FROM:
		result["errors"] = [
			_error(
				"NOT_TRACKING",
				_("{0} is {1}: check calls are logged from dispatch to delivery.").format(
					load.load_number, load.status
				),
			)
		]
		return result
	event, errors = _event_doc(load, values)
	if errors:
		result["errors"] = errors
		return result
	labels = {}
	if event.eta_stop:
		row = next(s for s in load.stops if s.name == event.eta_stop)
		zone = location_zones([row.location])[row.location]
		place = _places({row.location}).get(row.location)
		labels = {
			"eta_stop": " · ".join(
				p for p in (_("Stop {0}").format(cint(row.sequence) or row.idx), _(row.stop_type), place) if p
			),
			"eta": _local(event.eta, zone),
		}
	result["preview"] = preview(
		changes=[
			field_change(DOCTYPE, "new", f, None, _shown(event, f, labels))
			for f in ("event_type", "source", "event_time", "location_text", "eta", "eta_stop", "notes")
			if event.get(f)
		]
	)
	mark = realtime_mark()
	frappe.db.savepoint("tracking_log")
	try:
		event.insert()
	except (frappe.ValidationError, frappe.PermissionError) as e:
		rollback_quietly("tracking_log", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e))]
		return result
	if dry_run:
		rollback_quietly("tracking_log", mark)
		result["ok"] = True
		return result
	result.update(ok=True, event=event.name, tracking=get(name))
	return result


def _shown(event, field: str, labels: dict):
	value = event.get(field)
	if field in ("event_time",):
		return _offset(value)
	return labels.get(field, value)


def _event_doc(load, values: dict):
	"""The new event from the values, or the errors: (doc, errors)."""
	errors = []
	kind = values.get("event_type") or next(
		(t["name"] for t in event_types() if t["category"] == "Check Call"), None
	)
	types = {t["name"]: t for t in event_types()}
	if kind not in types:
		errors.append(_error("INVALID_TYPE", _("Pick an active event type."), field="event_type"))
	source = values.get("source") or "Driver Call"
	if source not in _sources():
		errors.append(
			_error(
				"INVALID_VALUE", _("The source is one of {0}.").format(", ".join(_sources())), field="source"
			)
		)
	at = now_datetime()
	if values.get("at"):
		try:
			at = to_system(values["at"], get_system_timezone())
		except LocalTimeError, ValueError:
			at = None
		if not at:
			errors.append(_error("INVALID_TIME", _("Give the time as YYYY-MM-DD HH:MM."), field="at"))
		elif at > now_datetime():
			errors.append(_error("TIME_IN_FUTURE", _("A check call can't be in the future."), field="at"))
	location = cstr(values.get("location")).strip()
	notes = cstr(values.get("notes")).strip()
	if not location and not notes:
		errors.append(_error("REQUIRED", _("Give where the truck is or a note."), field="location"))
	stops = sorted(load.stops, key=lambda s: (cint(s.sequence), s.idx))
	eta = eta_stop = None
	if values.get("eta") and kind in types and types[kind]["category"] != CHECK_CALL:
		errors.append(_error("INVALID_VALUE", _("An ETA is given on a check call."), field="eta"))
	elif values.get("eta"):
		eta_stop = values.get("eta_stop") or next((s.name for s in stops if not s.actual_datetime), None)
		row = next((s for s in stops if s.name == eta_stop), None)
		if not row:
			errors.append(
				_error("STOP_NOT_FOUND", _("Pick a stop of this load for the ETA."), field="eta_stop")
			)
		elif row.actual_datetime:
			errors.append(_error("STOP_REACHED", _("The truck already reached that stop."), field="eta_stop"))
		else:
			zone = location_zones([row.location])[row.location]
			try:
				eta = to_system(values["eta"], zone)
			except LocalTimeError as e:
				errors.append(
					_error(e.code, _("That local time is ambiguous or doesn't exist."), field="eta")
				)
			except ValueError:
				errors.append(_error("INVALID_TIME", _("Give the ETA as YYYY-MM-DD HH:MM."), field="eta"))
	elif values.get("eta_stop"):
		errors.append(_error("REQUIRED", _("Give the ETA for that stop."), field="eta"))
	if errors:
		return None, errors
	return (
		frappe.get_doc(
			{
				"doctype": DOCTYPE,
				"load_order": load.name,
				"event_type": kind,
				"source": source,
				"event_time": at,
				"location_text": location or None,
				"notes": notes or None,
				"eta": eta,
				"eta_stop": eta_stop if eta else None,
			}
		),
		[],
	)
