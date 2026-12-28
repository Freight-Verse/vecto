# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Exceptions (brief 0042 part 2): loads at risk, opened by a rules job from data Vecto has, or by hand.

- Exception Type and Exception Reason are vocabulary (ADR-0006): rules use the type's fixed `rule` and the reason's
  fixed `category`, never their names.
- The rules job opens at most one open exception per load, rule and stop: the database refuses a second through the
  unique `open_key`. It closes an exception by itself, with the reason in the Cleared category, when the cause is gone.
- Assign, Snooze and Resolve go through this service; a save in Desk or the REST API may change only the note, and a
  plain insert opens a manual type as a new Open exception (rules 10).
"""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, cstr, get_datetime, get_system_timezone, now_datetime

from vecto.services import tracking
from vecto.services.facility import DEFAULT_FREE_TIME
from vecto.services.load import resolve_load
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.status import category_of
from vecto.services.time_zones import iso, location_zones, to_local

DOCTYPE = "Load Exception"
TYPE_DOCTYPE = "Exception Type"
REASON_DOCTYPE = "Exception Reason"
RULES = (
	"late_pickup",
	"late_delivery",
	"missed_appointment",
	"check_call_overdue",
	"carrier_fell_off",
	"detention",
	"pod_missing",
	"manual",
)
SEVERITIES = ("Critical", "Warning", "Info")
COLORS = ("Blue", "Cyan", "Green", "Yellow", "Orange", "Red", "Pink", "Purple", "Gray")
REASON_CATEGORIES = ("Carrier", "Shipper", "Receiver", "Weather", "Internal", "Other", "Cleared")
CLEARED = "Cleared"
OPEN = ("Open", "Snoozed")
DEFAULT_POD_HOURS = 24
MAX_SNOOZE_MINUTES = 7 * 24 * 60
# Load status categories each rule looks at.
NOT_STARTED = ("Planning", "Tendering", "Covered", "Dispatched")
MOVING = ("Dispatched", "In Transit")
CLOSED_LOADS = ("Closed", "Cancelled")
# A plain save may change only these; the rest goes through assign, snooze and resolve.
PLAIN_EDITABLE = {"note"}
FRAMEWORK = {"modified", "modified_by", "idx", "docstatus"}
SERVICE_FIELDS = (
	"status",
	"assigned_to",
	"snoozed_until",
	"resolved_at",
	"resolved_by",
	"reason",
	"open_key",
	"cause_at",
	"stop",
)


class ExceptionError(frappe.ValidationError):
	"""A Load Exception rule failed on a save outside this service."""


# Saves by every door ------------------------------------------------------------------------------------------------
def validate_exception(doc) -> None:
	"""Runs on every save. The service sets `flags.via_exceptions`; anything else is a plain save."""
	kind = frappe.db.get_value(
		TYPE_DOCTYPE,
		doc.exception_type,
		["rule", "severity", "act_within_minutes", "is_active"],
		as_dict=True,
	)
	if not kind:
		frappe.throw(_("Pick an exception type."), ExceptionError)
	if doc.is_new():
		doc.rule = kind.rule
		doc.severity = kind.severity
		if not doc.flags.get("via_exceptions"):
			_reset_plain_insert(doc, kind)
		doc.opened_at = doc.opened_at or now_datetime()
		doc.act_by = _later(doc.opened_at, cint(kind.act_within_minutes))  # elapsed, across clock changes
		return
	if doc.flags.get("via_exceptions"):
		return
	before = doc.get_doc_before_save()
	if not before:
		return
	changed = [
		f.fieldname
		for f in doc.meta.fields
		if f.fieldname not in PLAIN_EDITABLE | FRAMEWORK
		and cstr(doc.get(f.fieldname)) != cstr(before.get(f.fieldname))
	]
	if changed:
		frappe.throw(
			_("Only the note changes here. Use Assign, Snooze or Resolve. Changed: {0}").format(
				", ".join(changed)
			),
			ExceptionError,
		)


def _reset_plain_insert(doc, kind) -> None:
	"""A plain insert opens a manual exception, new and unassigned: the job opens the rule types."""
	if not kind.is_active:
		frappe.throw(_("{0} is not active.").format(doc.exception_type), ExceptionError)
	if kind.rule != "manual":
		frappe.throw(
			_("{0} is opened by Vecto's rules; open a manual type by hand.").format(doc.exception_type),
			ExceptionError,
		)
	if not doc.flags.get("ignore_permissions") and not frappe.has_permission(
		"Load Order", "read", doc.load_order
	):
		frappe.throw(_("You can't read that load."), frappe.PermissionError)
	if category_of(frappe.db.get_value("Load Order", doc.load_order, "status")) in CLOSED_LOADS:
		frappe.throw(_("That load is closed."), ExceptionError)
	for field in SERVICE_FIELDS:
		doc.set(field, None)
	doc.status = "Open"
	doc.opened_at = now_datetime()


# Vocabulary ---------------------------------------------------------------------------------------------------------
def _active_types() -> dict:
	"""The active type per rule: {rule: {name, severity, act_within_minutes}} (the first by sequence)."""
	out = {}
	for row in frappe.get_all(
		TYPE_DOCTYPE,
		filters={"is_active": 1},
		fields=["name", "rule", "severity", "act_within_minutes", "color"],
		order_by="sequence asc, name asc",
	):
		out.setdefault(row.rule, row)
	return out


def check_reason(doc) -> None:
	"""Exception Reason validate, by every door: the only Cleared reason keeps its category."""
	if doc.is_new():
		return
	before = doc.get_doc_before_save()
	if before and before.category == CLEARED and doc.category != CLEARED and not _other_cleared(doc.name):
		frappe.throw(
			_("This is the only Cleared reason; Vecto needs one to close exceptions."), ExceptionError
		)


def check_reason_delete(doc) -> None:
	"""Exception Reason on_trash, by every door: the only Cleared reason can't be deleted."""
	if doc.category == CLEARED and not _other_cleared(doc.name):
		frappe.throw(
			_("This is the only Cleared reason; Vecto needs one to close exceptions."), ExceptionError
		)


def _other_cleared(name: str) -> bool:
	return bool(frappe.db.exists(REASON_DOCTYPE, {"category": CLEARED, "name": ["!=", name]}))


def _cleared_reason() -> str | None:
	return frappe.db.get_value(
		REASON_DOCTYPE, {"category": CLEARED}, "name", order_by="is_active desc, sequence asc"
	)


def pod_due_hours() -> int:
	value = frappe.db.get_single_value("TMS Settings", "pod_due_hours")
	return cint(value) if cint(value) > 0 else DEFAULT_POD_HOURS


# The rules job ------------------------------------------------------------------------------------------------------
def run_rules(now=None) -> dict:
	"""Every 5 minutes: open what the rules find, close what they no longer find, wake snoozed ones. One transaction
	per load, so a failure keeps the others. Idempotent: a second run changes nothing.

	An exception holds its `open_key` until its cause is gone, also after someone resolves it: resolving doesn't
	bring it back while the same cause lasts. A rule whose types are all off opens nothing, but its exceptions still
	clear. {opened, refreshed, closed, released, woke}."""
	now = get_datetime(now) if now else now_datetime()
	types = _active_types()
	wanted = _find([r for r in RULES if r != "manual"], now)
	held = frappe.get_all(
		DOCTYPE,
		filters={"open_key": ["is", "set"]},
		fields=[
			"name",
			"status",
			"open_key",
			"load_order",
			"title",
			"detail",
			"cause_at",
			"stop",
			"resolved_at",
		],
	)
	have = {r.open_key: r for r in held}
	reason = _cleared_reason()
	# One pass groups the work by load: {load: {open: [spec], refresh: [(row, spec)], close: [row], release: [row]}}.
	work: dict = {}

	def todo(load):
		return work.setdefault(load, {"open": [], "refresh": [], "close": [], "release": []})

	for key, spec in wanted.items():
		row = have.get(key)
		if not row:
			if spec["rule"] in types:
				todo(spec["load"])["open"].append(spec)
		elif row.status in OPEN and _stale(row, spec):
			todo(spec["load"])["refresh"].append((row, spec))
		elif row.status not in OPEN and _new_occurrence(row, spec):
			# resolved, and now another stop is at risk or a later deadline passed: a new cause, a new exception
			todo(spec["load"])["release"].append(row)
			if spec["rule"] in types:
				todo(spec["load"])["open"].append(spec)
	for key, row in have.items():
		if key in wanted:
			continue
		if row.status in OPEN:
			if reason:
				todo(row.load_order)["close"].append(row)
		else:
			todo(row.load_order)["release"].append(row)  # resolved by hand; the cause is gone now
	counts = {"opened": 0, "refreshed": 0, "closed": 0, "released": 0, "woke": 0}
	for load in sorted(work):
		jobs = work[load]
		done = dict.fromkeys(counts, 0)  # counted only once the load's changes are kept
		frappe.db.savepoint("exception_rules")
		try:
			for row in jobs["release"]:  # first, so a new occurrence can take the key
				done["released"] += _release(row.name)
			for spec in jobs["open"]:
				done["opened"] += _open_from_rule(spec, types[spec["rule"]], now)
			for row, spec in jobs["refresh"]:
				done["refreshed"] += _refresh(row.name, spec)
			for row in jobs["close"]:
				done["closed"] += _clear(row.name, reason, now)
		except Exception:
			frappe.db.rollback(save_point="exception_rules")
			frappe.log_error(title=_("Exception rules failed for {0}").format(load))
			continue
		frappe.db.commit()  # one load at a time
		for k, v in done.items():
			counts[k] += v
	for name in frappe.get_all(
		DOCTYPE, filters={"status": "Snoozed", "snoozed_until": ["<=", now]}, pluck="name"
	):
		doc = frappe.get_doc(DOCTYPE, name, for_update=True)
		if doc.status != "Snoozed" or not doc.snoozed_until or get_datetime(doc.snoozed_until) > now:
			continue
		doc.status = "Open"
		doc.snoozed_until = None
		doc.flags.via_exceptions = True
		doc.save(ignore_permissions=True)  # the scheduler job wakes it (ADR-0002: system action)
		counts["woke"] += 1
		frappe.db.commit()
	return counts


def _new_occurrence(row, spec: dict) -> bool:
	"""A cause that isn't the one someone resolved: another stop, or a later cause than the resolved one's that also
	began after the resolve (the next check call's deadline, a later ETA). The same ETA stays resolved."""
	if row.stop and cstr(row.stop) != cstr(spec.get("stop")):
		return True
	if not spec.get("cause_at") or not row.resolved_at:
		return False
	cause = get_datetime(spec["cause_at"])
	return cause > get_datetime(row.resolved_at) and (not row.cause_at or cause > get_datetime(row.cause_at))


def _later(value, minutes: int):
	"""Elapsed minutes after a stored time, across clock changes, as a stored (system-time) datetime."""
	return _system((tracking._utc(value) + timedelta(minutes=minutes)).isoformat())


def _stale(row, spec: dict) -> bool:
	"""The cause moved on (a new ETA, a longer delay): the open exception shows what is true now."""
	return (
		cstr(row.title) != cstr(spec["title"][:140])
		or cstr(row.detail) != cstr(spec.get("detail"))
		or cstr(row.stop) != cstr(spec.get("stop"))
		or (get_datetime(row.cause_at) if row.cause_at else None)
		!= (get_datetime(spec["cause_at"]) if spec.get("cause_at") else None)
	)


def _refresh(name: str, spec: dict) -> int:
	"""Update what the cause says; who has it, its snooze and when it opened stay."""
	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if doc.status not in OPEN:
		return 0
	doc.title = spec["title"][:140]
	doc.detail = spec.get("detail")
	doc.stop = spec.get("stop")
	doc.cause_at = spec.get("cause_at")
	doc.flags.via_exceptions = True
	doc.save(ignore_permissions=True)  # the scheduler job updates it (ADR-0002: system action)
	return 1


def _key(load: str, rule: str) -> str:
	"""One open exception per load and rule (brief 0042); a stop rule names its earliest stop."""
	return f"{load}|{rule}"


def _open_from_rule(spec: dict, kind, now) -> int:
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"load_order": spec["load"],
			"exception_type": kind.name,
			"title": spec["title"][:140],
			"detail": spec.get("detail"),
			"stop": spec.get("stop"),
			"cause_at": spec.get("cause_at"),
			"opened_at": now,
			"status": "Open",
			"open_key": _key(spec["load"], spec["rule"]),
		}
	)
	doc.flags.via_exceptions = True
	frappe.db.savepoint("exception_open")
	try:
		doc.insert(ignore_permissions=True)  # the scheduler job opens it (ADR-0002: system action)
	except frappe.UniqueValidationError:
		frappe.db.rollback(save_point="exception_open")  # another run opened it first
		return 0
	return 1


def _release(name: str) -> int:
	"""A resolved exception gives up its key once its cause is gone: the next occurrence opens a new one."""
	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if doc.status in OPEN or not doc.open_key:
		return 0
	doc.open_key = None
	doc.flags.via_exceptions = True
	doc.save(ignore_permissions=True)  # the scheduler job (ADR-0002: system action)
	return 1


def _clear(name: str, reason: str, now) -> int:
	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if doc.status not in OPEN or not doc.open_key:
		return 0
	doc.status = "Resolved"
	doc.resolved_at = now
	doc.resolved_by = None
	doc.reason = reason
	doc.open_key = None
	doc.snoozed_until = None
	doc.flags.via_exceptions = True
	doc.save(ignore_permissions=True)  # the scheduler job closes it (ADR-0002: system action)
	return 1


def _find(rules: list[str], now) -> dict:
	"""What each rule finds now: {open_key: {load, rule, stop, title, detail, cause_at}}. A few queries in all."""
	categories = {r.name: r.category for r in frappe.get_all("Load Status", fields=["name", "category"])}
	loads = frappe.get_all(
		"Load Order",
		filters={
			"status": ["in", [s for s, c in categories.items() if c not in ("Draft", *CLOSED_LOADS)] or [""]]
		},
		fields=["name", "status", "pod_received", "assigned_carrier"],
	)
	for load in loads:
		load.category = categories.get(load.status)
	if not loads:
		return {}
	by_name = {load.name: load for load in loads}
	stops = frappe.get_all(
		"Load Stop Detail",
		filters={"parenttype": "Load Order", "parent": ["in", list(by_name)]},
		fields=[
			"name",
			"parent",
			"sequence",
			"idx",
			"stop_type",
			"location",
			"window_start",
			"window_end",
			"scheduled_datetime",
			"actual_datetime",
			"actual_departure",
			"appointment_status",
		],
		order_by="parent asc, sequence asc, idx asc",
	)
	by_load: dict[str, list] = {}
	for s in stops:
		by_load.setdefault(s.parent, []).append(s)
	locations = {s.location for s in stops if s.location}
	places = tracking._places(locations)
	zones = location_zones(list(locations))
	confirmed = set(frappe.get_all("Appointment Status", filters={"category": "Confirmed"}, pluck="name"))
	found: dict = {}

	def add(load, rule, title, detail=None, stop=None, cause_at=None):
		if _key(load, rule) in found:
			return  # stops come in order: the earliest one stands for the load
		found[_key(load, rule)] = {
			"load": load,
			"rule": rule,
			"stop": stop,
			"title": title,
			"detail": detail,
			"cause_at": cause_at,
		}

	def when(s, value):
		zone = zones.get(s.location) or get_system_timezone()
		return frappe.utils.format_datetime(to_local(value, zone), "EEE d MMM, HH:mm")

	for load in loads:
		for s in by_load.get(load.name, []):
			end = s.window_end or s.scheduled_datetime
			if s.actual_datetime or not end or get_datetime(end) > now:
				continue
			place = places.get(s.location) or _("the stop")
			has_appointment = s.appointment_status in confirmed
			if (
				"missed_appointment" in rules
				and has_appointment
				and load.category in (*NOT_STARTED, "In Transit")
			):
				add(
					load.name,
					"missed_appointment",
					_("Missed appointment at {0}").format(place),
					_("{0} appointment ended {1}").format(_(s.stop_type), when(s, end)),
					s.name,
					end,
				)
			elif (
				"late_pickup" in rules
				and s.stop_type == "Pickup"
				and not has_appointment
				and load.category in (*NOT_STARTED, "In Transit")  # a second pickup on the way counts too
			):
				add(
					load.name,
					"late_pickup",
					_("Truck not at pickup in {0}").format(place),
					_("Pickup window ended {0}").format(when(s, end)),
					s.name,
					end,
				)

	if "detention" in rules:
		free = dict(
			frappe.get_all(
				"TMS Location",
				filters={"name": ["in", list(locations) or [""]]},
				fields=["name", "free_time_minutes"],
				as_list=True,
			)
		)
		for load in loads:
			if load.category not in (*MOVING, "Delivered"):  # delivered with the truck still at the dock
				continue
			for s in by_load.get(load.name, []):
				if not s.actual_datetime or s.actual_departure:
					continue
				minutes = (
					DEFAULT_FREE_TIME if free.get(s.location) in (None, "") else cint(free.get(s.location))
				)
				over = _later(s.actual_datetime, minutes)
				if over > now:
					continue
				place = places.get(s.location) or _("the stop")
				add(
					load.name,
					"detention",
					_("At {0} past free time").format(place),
					_("Arrived {0}; free time {1} min").format(when(s, s.actual_datetime), minutes),
					s.name,
					over,
				)

	in_transit = [load.name for load in loads if load.category == "In Transit"]
	if in_transit and ("check_call_overdue" in rules or "late_delivery" in rules):
		calls = frappe.get_all(
			"Load Event",
			filters={"load_order": ["in", in_transit], "category": tracking.CHECK_CALL},
			fields=["load_order", "event_time", "eta", "eta_stop"],
			order_by="event_time desc, creation desc",
		)
		latest: dict = {}
		etas: dict = {}
		for c in calls:
			latest.setdefault(c.load_order, c.event_time)
			if c.eta and c.eta_stop:
				etas.setdefault((c.load_order, c.eta_stop), c.eta)
		hours = tracking.every_hours()
		for name in in_transit:
			load_stops = by_load.get(name, [])
			if "check_call_overdue" in rules:
				since = latest.get(name) or tracking._left_pickup(load_stops)
				# no check call and no pickup time: due now, as the Tracking tab shows it
				due = _system(tracking._after(since, hours)) if since else now
				if due <= now:
					add(
						name,
						"check_call_overdue",
						_("Check call overdue"),
						_("No check call in {0} h").format(hours),
						None,
						due if since else None,  # a fixed cause time, so the job doesn't rewrite it every run
					)
			if "late_delivery" in rules:
				nxt = next((s for s in load_stops if not s.actual_datetime), None)
				eta = nxt and etas.get((name, nxt.name))
				if nxt and nxt.stop_type == "Delivery" and eta and nxt.window_end:
					late = (tracking._utc(eta) - tracking._utc(nxt.window_end)).total_seconds() / 60
					if late > 0:
						add(
							name,
							"late_delivery",
							_("ETA {0}, window ends {1}").format(when(nxt, eta), when(nxt, nxt.window_end)),
							_("{0} min late at {1}").format(
								round(late), places.get(nxt.location) or _("the stop")
							),
							nxt.name,
							eta,
						)

	if "carrier_fell_off" in rules:
		back = [load.name for load in loads if load.category in ("Planning", "Tendering")]
		if back:
			accepted = frappe.get_all(
				"Tender",
				filters={"load_order": ["in", back], "status": "Accepted"},
				fields=["load_order", "carrier", "response_datetime"],
				order_by="response_datetime desc",
			)
			names = dict(
				frappe.get_all(
					"Carrier",
					filters={"name": ["in", list({t.carrier for t in accepted}) or [""]]},
					fields=["name", "carrier_name"],
					as_list=True,
				)
			)
			for t in accepted:
				add(
					t.load_order,
					"carrier_fell_off",
					_("{0} fell off the load").format(names.get(t.carrier) or t.carrier),
					_("The load is back in planning; tender it again."),
					None,
					t.response_datetime,  # which accept fell through: a later one is a new occurrence
				)

	if "pod_missing" in rules:
		hours = pod_due_hours()
		for load in loads:
			if load.category != "Delivered" or load.pod_received:
				continue
			load_stops = by_load.get(load.name, [])
			last = load_stops[-1] if load_stops else None
			delivered = last and (last.actual_departure or last.actual_datetime)
			if not delivered:
				continue
			due = _later(delivered, hours * 60)
			if due > now:
				continue
			add(
				load.name,
				"pod_missing",
				_("POD missing"),
				_("Delivered {0}; no POD after {1} h").format(when(last, delivered), hours),
				None,
				due,
			)
	return found


def _system(value) -> object:
	"""An ISO time with an offset as a naive datetime in the system time zone (how Frappe stores times)."""
	from zoneinfo import ZoneInfo

	moment = get_datetime(value)
	if moment.tzinfo:
		moment = moment.astimezone(ZoneInfo(get_system_timezone())).replace(tzinfo=None)
	return moment


# Reads --------------------------------------------------------------------------------------------------------------
def resolve(ref: str | None) -> str | None:
	"""A Load Exception ID from its ID or its number (X-0001)."""
	if not ref or frappe.db.exists(DOCTYPE, ref):
		return ref
	return frappe.db.get_value(DOCTYPE, {"exception_number": ref}, "name") or ref


def _offset(value) -> str | None:
	return tracking._offset(value) if value else None


def _filters(view: str | None, exception_type: str | None, owner: str | None, load: str | None) -> dict:
	filters: dict = {}
	if view in (None, "", "open"):
		filters["status"] = ["in", OPEN]
	elif view == "resolved":
		filters["status"] = "Resolved"
	elif view != "all":
		raise frappe.ValidationError(_("Pick a view: open, resolved or all."))
	if exception_type:
		filters["exception_type"] = exception_type
	if owner == "me":
		filters["assigned_to"] = frappe.session.user
	elif owner == "unassigned":
		filters["assigned_to"] = ["is", "not set"]
	elif owner:
		filters["assigned_to"] = owner
	if load:
		filters["load_order"] = resolve_load(load)
	return filters


def search(
	*,
	view: str | None = "open",
	exception_type: str | None = None,
	owner: str | None = None,
	load: str | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""Exceptions this user may read, most urgent first (act by, then opened, then number, so ties keep one order):
	{items, total, counts: [{exception_type, count}], next_cursor, has_more, can_open}. The counts are per type for the
	same view and owner, without the type filter (the workbench's left list)."""
	if not frappe.has_permission(DOCTYPE, "read"):
		raise frappe.PermissionError(_("Not permitted to read exceptions"))
	filters = _filters(view, exception_type, owner, load)
	total = cint(
		(frappe.get_list(DOCTYPE, filters=filters, fields=[{"COUNT": "name", "as": "total"}]) or [{}])[0].get(
			"total"
		)
	)
	counts = frappe.get_list(
		DOCTYPE,
		filters=_filters(view, None, owner, load),
		fields=["exception_type", {"COUNT": "name", "as": "count"}],
		group_by="exception_type",
		order_by="exception_type asc",
	)
	start = cint(cursor) if cursor else 0
	size = max(1, min(cint(limit) or 30, 50))
	rows = frappe.get_list(
		DOCTYPE,
		filters=filters,
		fields=[
			"name",
			"exception_number",
			"status",
			"load_order",
			"exception_type",
			"rule",
			"severity",
			"title",
			"detail",
			"cause_at",
			"opened_at",
			"act_by",
			"assigned_to",
			"snoozed_until",
			"resolved_at",
			"reason",
		],
		order_by="act_by asc, opened_at asc, exception_number asc",
		limit_start=start,
		limit_page_length=size,
	)
	items = _items(rows)
	more = start + len(items) < total
	return {
		"items": items,
		"total": total,
		"counts": [{"exception_type": c.exception_type, "count": cint(c.count)} for c in counts],
		"types": types(),
		"next_cursor": str(start + len(items)) if more else None,
		"has_more": more,
		"can_open": bool(frappe.has_permission(DOCTYPE, "create")),
	}


def _items(rows) -> list[dict]:
	loads = {r.load_order for r in rows}
	info = {
		load.name: load
		for load in frappe.get_list(
			"Load Order",
			filters={"name": ["in", list(loads) or [""]]},
			fields=["name", "load_number", "shipper", "assigned_carrier", "origin", "destination", "status"],
			limit_page_length=0,  # every load on the page (at most 50), whatever the default page length
		)
	}
	carriers = dict(
		frappe.get_all(
			"Carrier",
			filters={
				"name": ["in", [x.assigned_carrier for x in info.values() if x.assigned_carrier] or [""]]
			},
			fields=["name", "carrier_name"],
			as_list=True,
		)
	)
	shippers = dict(
		frappe.get_all(
			"Shipper",
			filters={"name": ["in", [x.shipper for x in info.values() if x.shipper] or [""]]},
			fields=["name", "shipper_name"],
			as_list=True,
		)
	)
	places = tracking._places({p for x in info.values() for p in (x.origin, x.destination)})
	names = tracking._user_names({r.assigned_to for r in rows})
	colors = {t["name"]: t["color"] for t in types()}
	out = []
	for r in rows:
		load = info.get(r.load_order)  # a load the user can't read shows only its exception's own fields
		out.append(
			{
				"name": r.name,
				"exception_number": r.exception_number,
				"status": r.status,
				"exception_type": r.exception_type,
				"color": colors.get(r.exception_type),
				"rule": r.rule,
				"severity": r.severity,
				"title": r.title,
				"detail": r.detail,
				"cause_at": _offset(r.cause_at),
				"opened_at": _offset(r.opened_at),
				"act_by": _offset(r.act_by),
				"snoozed_until": _offset(r.snoozed_until),
				"resolved_at": _offset(r.resolved_at),
				"reason": r.reason,
				"assigned_to": r.assigned_to,
				"assigned_to_name": names.get(r.assigned_to),
				"load": r.load_order if load else None,
				"load_number": load.load_number if load else None,
				"load_status": load.status if load else None,
				"carrier_name": carriers.get(load.assigned_carrier) if load else None,
				"shipper_name": shippers.get(load.shipper) if load else None,
				"lane": " → ".join(p for p in (places.get(load.origin), places.get(load.destination)) if p)
				if load
				else None,
			}
		)
	return out


def get(ref: str) -> dict:
	"""One exception with its load's recent events (the timeline), who it would email and the actions this user has."""
	name = resolve(ref)
	if not name or not frappe.db.exists(DOCTYPE, name):
		raise frappe.DoesNotExistError(_("Exception {0} not found").format(ref))
	if not frappe.has_permission(DOCTYPE, "read", name):
		raise frappe.PermissionError(_("Not permitted to read this exception"))
	doc = frappe.get_doc(DOCTYPE, name)
	row = frappe._dict(doc.as_dict())
	item = _items([row])[0]
	item.update({"note": doc.note, "modified": str(doc.modified), "resolved_by": doc.resolved_by})
	timeline = []
	if item["load"] and frappe.has_permission("Load Event", "read"):
		events = frappe.get_list(
			"Load Event",
			filters={"load_order": doc.load_order},
			fields=["name", "event_type", "category", "event_time", "location_text", "notes"],
			order_by="event_time desc, creation desc",
			limit_page_length=10,
		)
		timeline = [
			{
				"at": _offset(e.event_time),
				"text": " · ".join(p for p in (e.event_type, e.location_text, e.notes) if p),
			}
			for e in events
		]
	timeline.append({"at": _offset(doc.opened_at), "text": _("Exception opened: {0}").format(doc.title)})
	timeline.sort(key=lambda t: t["at"] or "")
	item["timeline"] = timeline
	item["recipients"] = _recipients(doc) if item["load"] else []
	item["can_email"] = _outgoing_account()
	item["actions"] = actions(doc)
	item["reasons"] = reasons()
	return item


def actions(doc) -> list[str]:
	if doc.status not in OPEN or not frappe.has_permission(DOCTYPE, "write", doc.name):
		return []
	out = ["assign", "snooze", "resolve"]
	if doc.assigned_to != frappe.session.user:
		out.insert(0, "assign_to_me")
	return out


def types() -> list[dict]:
	return [
		{
			"name": t.name,
			"rule": t.rule,
			"severity": t.severity,
			"color": t.color,
			"act_within_minutes": cint(t.act_within_minutes),
			"is_active": cint(t.is_active),
			"sequence": cint(t.sequence),
			"modified": str(t.modified),
		}
		for t in frappe.get_list(  # with the reader's permissions
			TYPE_DOCTYPE,
			fields=[
				"name",
				"rule",
				"severity",
				"color",
				"act_within_minutes",
				"is_active",
				"sequence",
				"modified",
			],
			order_by="sequence asc, name asc",
		)
	]


def reasons() -> list[dict]:
	return [
		{
			"name": r.name,
			"category": r.category,
			"is_active": cint(r.is_active),
			"sequence": cint(r.sequence),
			"modified": str(r.modified),
		}
		for r in frappe.get_list(  # with the reader's permissions
			REASON_DOCTYPE,
			fields=["name", "category", "is_active", "sequence", "modified"],
			order_by="sequence asc, name asc",
		)
	]


# Writes -------------------------------------------------------------------------------------------------------------
def _result(dry_run: bool) -> dict:
	return {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": []}


def _refuse(result: dict, code: str, message: str, hint: str | None = None, field: str | None = None) -> dict:
	result["errors"] = [_error(code, message, hint, field=field)]
	return result


def _start(ref: str, dry_run: bool, modified: str | None):
	"""The exception locked for an action, or a refusal: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, RESOLVED."""
	result = _result(dry_run)
	name = resolve(ref)
	if not name or not frappe.db.exists(DOCTYPE, name):
		return _refuse(result, "NOT_FOUND", _("Exception {0} not found.").format(ref)), None
	if not frappe.has_permission(DOCTYPE, "write", name):
		return _refuse(result, "NOT_PERMITTED", _("You can't work this exception.")), None
	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if not frappe.has_permission("Load Order", "read", doc.load_order):
		return _refuse(result, "NOT_PERMITTED", _("You can't read this exception's load.")), None
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		return (
			_refuse(
				result,
				"RECORD_CHANGED",
				_("Someone changed this exception since you opened it."),
				_("Reload it and try again."),
			),
			None,
		)
	if doc.status not in OPEN:
		return _refuse(result, "RESOLVED", _("{0} is already resolved.").format(doc.exception_number)), None
	result["exception"] = doc.name
	return result, doc


def _save(result: dict, doc, changes: list, dry_run: bool, after=None, notifications=None) -> dict:
	"""Save inside a savepoint; the dry run rolls back without telling open lists anything changed."""
	result["preview"] = preview(changes=changes, notifications=notifications or [])
	mark = realtime_mark()
	frappe.db.savepoint("exception_action")
	try:
		doc.flags.via_exceptions = True
		doc.save()
		extra = after() if after else None
	except frappe.ValidationError as e:
		rollback_quietly("exception_action", mark)
		frappe.clear_last_message()
		return _refuse(result, "VALIDATION", cstr(e))
	if dry_run:
		rollback_quietly("exception_action", mark)
	result["ok"] = True
	if not dry_run:
		result.update(extra or {})
		result["item"] = get(doc.name)
	return result


def open_exception(values: dict, *, dry_run: bool = True) -> dict:
	"""Open a manual exception by hand on a load. Codes: NOT_FOUND, NOT_PERMITTED, INVALID_TYPE, REQUIRED,
	LOAD_CLOSED, VALIDATION."""
	result = _result(dry_run)
	load = resolve_load(cstr(values.get("load")))
	if not load or not frappe.db.exists("Load Order", load):
		return _refuse(result, "NOT_FOUND", _("Load {0} not found.").format(values.get("load")), field="load")
	if not frappe.has_permission("Load Order", "read", load) or not frappe.has_permission(DOCTYPE, "create"):
		return _refuse(result, "NOT_PERMITTED", _("You can't open exceptions on this load."))
	kind = frappe.db.get_value(
		TYPE_DOCTYPE, cstr(values.get("exception_type")), ["name", "rule", "is_active"], as_dict=True
	)
	if not kind or not kind.is_active or kind.rule != "manual":
		return _refuse(
			result,
			"INVALID_TYPE",
			_("Pick an active manual exception type."),
			_("Vecto opens the rule types itself."),
			field="exception_type",
		)
	title = cstr(values.get("title")).strip()
	if not title:
		return _refuse(result, "REQUIRED", _("Give the exception a title."), field="title")
	if category_of(frappe.db.get_value("Load Order", load, "status")) in CLOSED_LOADS:
		return _refuse(result, "LOAD_CLOSED", _("That load is closed."), field="load")
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"load_order": load,
			"exception_type": kind.name,
			"title": title[:140],
			"detail": cstr(values.get("detail")).strip() or None,
			"note": cstr(values.get("note")).strip() or None,
			"status": "Open",
		}
	)
	changes = [
		field_change(DOCTYPE, "new", f, None, doc.get(f))
		for f in ("load_order", "exception_type", "title", "detail")
		if doc.get(f)
	]
	result["preview"] = preview(changes=changes)
	mark = realtime_mark()
	frappe.db.savepoint("exception_open_hand")
	try:
		doc.insert()
	except frappe.ValidationError as e:
		rollback_quietly("exception_open_hand", mark)
		frappe.clear_last_message()
		return _refuse(result, "VALIDATION", cstr(e))
	if dry_run:
		rollback_quietly("exception_open_hand", mark)
		result["ok"] = True
		return result
	result["ok"] = True
	result["exception"] = doc.name
	result["item"] = get(doc.name)
	return result


def assign(ref: str, user: str | None = None, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Assign to a user (default: me). Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, RESOLVED, INVALID_USER,
	NO_CHANGE, VALIDATION."""
	result, doc = _start(ref, dry_run, modified)
	if not doc:
		return result
	user = cstr(user).strip() or frappe.session.user
	enabled = frappe.db.get_value("User", user, "enabled")
	if not enabled or not frappe.has_permission(DOCTYPE, "write", doc.name, user=user):
		return _refuse(
			result,
			"INVALID_USER",
			_("{0} can't work this exception.").format(user),
			_("Pick a dispatcher who can open the load."),
			field="user",
		)
	if not frappe.has_permission("Load Order", "read", doc.load_order, user=user):
		return _refuse(result, "INVALID_USER", _("{0} can't read this load.").format(user), field="user")
	if doc.assigned_to == user:
		return _refuse(result, "NO_CHANGE", _("It is already assigned to {0}.").format(user))
	changes = [field_change(DOCTYPE, doc.name, "assigned_to", doc.assigned_to, user)]
	doc.assigned_to = user
	return _save(result, doc, changes, dry_run)


def snooze(ref: str, minutes: int = 60, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Snooze for some minutes: it stays open and counted and comes back when the time passes. Codes: NOT_FOUND,
	NOT_PERMITTED, RECORD_CHANGED, RESOLVED, INVALID_VALUE, VALIDATION."""
	result, doc = _start(ref, dry_run, modified)
	if not doc:
		return result
	minutes = cint(minutes)
	if minutes < 5 or minutes > MAX_SNOOZE_MINUTES:
		return _refuse(
			result,
			"INVALID_VALUE",
			_("Snooze between 5 minutes and 7 days."),
			field="minutes",
		)
	until = _later(now_datetime(), minutes)
	changes = [
		field_change(DOCTYPE, doc.name, "status", doc.status, "Snoozed"),
		field_change(DOCTYPE, doc.name, "snoozed_until", _offset(doc.snoozed_until), _offset(until)),
	]
	doc.status = "Snoozed"
	doc.snoozed_until = until
	return _save(result, doc, changes, dry_run)


def _recipients(doc) -> list[dict]:
	"""The customer contacts the resolve email can go to: the load's shipper's contacts with an email, then the
	shipper's own email. Empty when the user can't read the shipper."""
	shipper = frappe.db.get_value("Load Order", doc.load_order, "shipper")
	if not shipper or not frappe.has_permission("Shipper", "read", shipper):
		return []
	sdoc = frappe.get_doc("Shipper", shipper)
	out = [
		{"key": c.name, "name": c.contact_name or c.email, "email": c.email, "shipper": sdoc.shipper_name}
		for c in sdoc.contacts
		if c.email
	]
	if sdoc.email and not any(r["email"] == sdoc.email for r in out):
		out.append(
			{"key": "shipper", "name": sdoc.shipper_name, "email": sdoc.email, "shipper": sdoc.shipper_name}
		)
	return out


def _outgoing_account() -> bool:
	from frappe.email.doctype.email_account.email_account import EmailAccount

	try:
		sender = frappe.db.get_value("User", frappe.session.user, "email")
		return bool(EmailAccount.find_outgoing(match_by_email=sender, match_by_doctype="Load Order"))
	except Exception:
		return False


def _email_text(doc, load_number: str, note: str) -> tuple[str, str]:
	subject = _("Update on load {0}").format(load_number)
	lines = [_("Hello,"), "", _("An update on load {0}: {1}.").format(load_number, doc.title)]
	if note:
		lines += ["", note]
	return subject, "\n".join(lines)


def _confirm_token(*parts) -> str:
	import hashlib

	return hashlib.sha256("\x1f".join(cstr(p) for p in parts).encode()).hexdigest()[:16]


def resolve_exception(
	ref: str,
	reason: str,
	*,
	note: str | None = None,
	email_customer: bool = False,
	recipient: str | None = None,
	message: str | None = None,
	confirm: str | None = None,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Resolve with a reason; the note goes on the load's timeline. Emailing the customer is optional: the dry run
	returns the email and a `confirm` value the commit needs. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
	RESOLVED, REQUIRED, INVALID_REASON, NO_RECIPIENT, NO_EMAIL_ACCOUNT, PREVIEW_CHANGED, VALIDATION."""
	result, doc = _start(ref, dry_run, modified)
	if not doc:
		return result
	row = frappe.db.get_value(REASON_DOCTYPE, cstr(reason), ["name", "category", "is_active"], as_dict=True)
	if not cstr(reason).strip():
		return _refuse(result, "REQUIRED", _("Pick a reason."), field="reason")
	if not row or not row.is_active or row.category == CLEARED:
		return _refuse(
			result,
			"INVALID_REASON",
			_("Pick an active reason."),
			_("Cleared is set by Vecto when the cause is gone."),
			field="reason",
		)
	note = cstr(note).strip()
	load = frappe.db.get_value("Load Order", doc.load_order, ["name", "load_number", "status"], as_dict=True)
	email = None
	if email_customer:
		options = _recipients(doc)
		pick = (
			next((r for r in options if r["key"] == recipient), None) if recipient else (options or [None])[0]
		)
		if not pick:
			return _refuse(
				result,
				"NO_RECIPIENT",
				_("The customer has no contact with an email address you can read."),
				field="recipient",
			)
		if not _outgoing_account():
			return _refuse(
				result,
				"NO_EMAIL_ACCOUNT",
				_("No email account sends mail from this site."),
				_("Ask a System Manager to set up an outgoing Email Account."),
			)
		subject, body = _email_text(doc, load.load_number, note)
		body = cstr(message).strip() or body
		email = {"to": pick["email"], "name": pick["name"], "subject": subject, "message": body}
		token = _confirm_token(doc.name, doc.modified, pick["email"], subject, body)
		result["email"] = email
		result["confirm"] = token
		if not dry_run and cstr(confirm) != token:
			return _refuse(
				result,
				"PREVIEW_CHANGED",
				_("The email is no longer what the preview showed."),
				_("Preview again, then resolve with its confirm value."),
			)
	now = now_datetime()
	changes = [
		field_change(DOCTYPE, doc.name, "status", doc.status, "Resolved"),
		field_change(DOCTYPE, doc.name, "reason", doc.reason, row.name),
	]
	if note and note != cstr(doc.note):
		changes.append(field_change(DOCTYPE, doc.name, "note", doc.note, note))
	doc.status = "Resolved"
	doc.reason = row.name
	doc.resolved_at = now
	doc.resolved_by = frappe.session.user
	doc.snoozed_until = None  # the key stays until the cause is gone, so the same cause doesn't open it again
	if note:
		doc.note = note
	notifications = [_("Emails {0} ({1})").format(email["name"], email["to"])] if email else []

	def after():
		_note_on_timeline(doc, load, note or _("Resolved: {0}").format(row.name))
		if not email or dry_run:
			return None
		from frappe.core.doctype.communication.email import make

		out = make(
			doctype="Load Order",
			name=load.name,
			content=frappe.utils.escape_html(email["message"]).replace("\n", "<br>"),
			subject=email["subject"],
			recipients=email["to"],
			send_email=True,
		)
		# Frappe leaves out addresses it won't mail (unsubscribed, blocked): say so, don't claim it was sent.
		return {"communication": out.get("name"), "emails_not_sent_to": out.get("emails_not_sent_to") or []}

	return _save(result, doc, changes, dry_run, after=after, notifications=notifications)


def _note_on_timeline(doc, load, text: str) -> None:
	"""The resolve note as a Load Event when the load is tracked (Dispatched to Delivered) and a Note type is active;
	otherwise as a comment on the load, which the load page's Activity shows."""
	kind = frappe.db.get_value(
		tracking.TYPE_DOCTYPE, {"category": "Note", "is_active": 1}, "name", order_by="sequence asc"
	)
	body = _("{0} {1}: {2}").format(doc.exception_number, doc.title, text)
	if (
		kind
		and category_of(load.status) in tracking.LOG_FROM
		and frappe.has_permission("Load Event", "create")
	):
		frappe.get_doc(
			{
				"doctype": tracking.DOCTYPE,
				"load_order": load.name,
				"event_type": kind,
				"source": "Other",
				"event_time": now_datetime(),
				"notes": body[:1000],
			}
		).insert()
		return
	frappe.get_doc("Load Order", load.name).add_comment("Comment", frappe.utils.escape_html(body))


# Vocabulary saves (Settings → Exception Types and Exception Reasons) -------------------------------------------------
def vocab_options(doctype: str) -> dict:
	"""The values a save of this vocabulary accepts, for a form's pickers."""
	return {
		field: list(values) for field, values in VOCAB[doctype]["choices"].items()
	}  # "" for color: from severity


VOCAB = {
	TYPE_DOCTYPE: {
		"name_field": "exception_type_name",
		"fields": (
			"exception_type_name",
			"rule",
			"severity",
			"color",
			"act_within_minutes",
			"sequence",
			"is_active",
		),
		"choices": {"rule": RULES, "severity": SEVERITIES, "color": ("", *COLORS)},
		"required": ("exception_type_name", "rule", "severity"),
	},
	REASON_DOCTYPE: {  # LAST_CLEARED: the only Cleared reason keeps its category
		"name_field": "reason_name",
		"fields": ("reason_name", "category", "sequence", "is_active"),
		"choices": {"category": REASON_CATEGORIES},
		"required": ("reason_name", "category"),
	},
}


def save_vocab(
	doctype: str, name: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True
) -> dict:
	"""Create or change an Exception Type or Exception Reason; a new name renames it. Codes: NOT_PERMITTED,
	NOT_FOUND, RECORD_CHANGED, REQUIRED, INVALID_VALUE, DUPLICATE, NO_CHANGE, VALIDATION."""
	spec = VOCAB[doctype]
	result = _result(dry_run)
	if name:
		if not frappe.db.exists(doctype, name):
			return _refuse(result, "NOT_FOUND", _("{0} not found.").format(name))
		if not frappe.has_permission(doctype, "write", name):
			return _refuse(result, "NOT_PERMITTED", _("Only a TMS Admin changes these."))
		doc = frappe.get_doc(doctype, name)
		if modified and get_datetime(modified) != get_datetime(doc.modified):
			return _refuse(
				result, "RECORD_CHANGED", _("Someone changed this since you opened it."), _("Reload it.")
			)
	else:
		if not frappe.has_permission(doctype, "create"):
			return _refuse(result, "NOT_PERMITTED", _("Only a TMS Admin adds these."))
		doc = frappe.new_doc(doctype)
	errors = []
	clean = {}
	for field in spec["fields"]:
		if field not in values and name:
			continue
		value = values.get(field)
		if field in ("act_within_minutes", "sequence", "is_active"):
			value = cint(value) if value not in (None, "") else (1 if field == "is_active" else 0)
			if field == "act_within_minutes" and not 0 <= value <= MAX_SNOOZE_MINUTES:
				errors.append(_error("INVALID_VALUE", _("Act within 0 to 10080 minutes."), field=field))
			if field == "is_active":
				value = 1 if value else 0
		else:
			value = cstr(value).strip()
			if field in spec["choices"] and value not in spec["choices"][field]:
				errors.append(
					_error("INVALID_VALUE", _("Pick one of the {0} options.").format(_(field)), field=field)
				)
		clean[field] = value
	for field in spec["required"]:
		if not (clean.get(field) if field in clean else doc.get(field)):
			errors.append(
				_error("REQUIRED", _("{0} is required.").format(doc.meta.get_label(field)), field=field)
			)
	if (
		doctype == REASON_DOCTYPE
		and name
		and doc.category == CLEARED
		and clean.get("category", CLEARED) != CLEARED
		and not _other_cleared(doc.name)
	):
		errors.append(
			_error(
				"LAST_CLEARED",
				_(
					"This is the only Cleared reason; Vecto needs one to close exceptions whose cause is gone."
				),
				_("Add another Cleared reason first."),
				field="category",
			)
		)
	new_name = clean.get(spec["name_field"])
	if new_name and new_name != doc.name and frappe.db.exists(doctype, new_name):
		errors.append(
			_error("DUPLICATE", _("{0} already exists.").format(new_name), field=spec["name_field"])
		)
	if errors:
		result["errors"] = errors
		return result
	changes = [
		field_change(doctype, doc.name or "new", f, doc.get(f), v)
		for f, v in clean.items()
		if cstr(doc.get(f)) != cstr(v)
	]
	if name and not changes:
		return _refuse(result, "NO_CHANGE", _("Nothing to change."))
	result["preview"] = preview(changes=changes)
	mark = realtime_mark()
	frappe.db.savepoint("exception_vocab")
	try:
		rename = name and new_name and new_name != name
		doc.update({k: v for k, v in clean.items() if k != spec["name_field"] or not name})
		if name:
			doc.save()
			if rename:
				frappe.rename_doc(doctype, name, new_name, force=False)
				frappe.db.set_value(doctype, new_name, spec["name_field"], new_name, update_modified=False)
		else:
			doc.insert()
	except frappe.ValidationError as e:
		rollback_quietly("exception_vocab", mark)
		frappe.clear_last_message()
		return _refuse(result, "VALIDATION", cstr(e))
	if dry_run:
		rollback_quietly("exception_vocab", mark)
	result["ok"] = True
	result["name"] = (new_name if name and new_name else None) or doc.name
	return result
