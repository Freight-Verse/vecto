# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Dispatch Board (brief 0036): a day's pickups by state, loads that need a carrier, carriers' free trucks (Carrier
Capacity, posted by hand) and the company's own drivers.

Reads go through `get_list`, so the board shows only loads the user may read. Tenders are sent with `tendering`,
status moves with `load_lifecycle`; this module adds no rules of its own beyond matching trucks to loads.
"""

from datetime import date, datetime

import frappe
from frappe import _
from frappe.utils import add_days, add_to_date, cint, cstr, flt, get_datetime, getdate, now_datetime, nowdate

from vecto.exceptions import VectoError
from vecto.services import carrier as carrier_service
from vecto.services import load_missing, record_edit, tendering
from vecto.services import margin as margin_bands
from vecto.services.record_edit import RecordSpec, Table
from vecto.services.time_zones import abbreviation, iso, location_zones, to_local
from vecto.services.titles import add_titles

MAX_LOADS = 200  # a day's pickups on one board
DAYS_AHEAD = 5  # today and the next five days (board 43)
NEEDS_CARRIER = tendering.TENDERABLE_FROM  # no accepted carrier yet (Draft, Planning, Tendering)
COVERED = ("Covered",)
LEFT_OUT = ("Cancelled",)
# Timeline states (board 43 legend). Fixed words; the status names shown with them are data (ADR-0006).
STATES = ("no_carrier", "tender_pending", "covered", "dispatched", "problem")
LOAD_FIELDS = [
	"name",
	"load_number",
	"status",
	"shipper",
	"origin",
	"destination",
	"assigned_carrier",
	"equipment_type",
	"dispatcher",
	"pickup_date",
	"miles",
	"total_sell",
	"total_buy",
	"buy_rate",
	"rate_override",
	"currency",
	"load_type",
]


def category_of(status: str | None) -> str | None:
	"""A status's category, from one read of Load Status per request (a board has many loads)."""
	cached = getattr(frappe.local, "vecto_status_categories", None)
	if cached is None or (status and status not in cached):
		frappe.local.vecto_status_categories = dict(
			frappe.get_all("Load Status", fields=["name", "category"], as_list=True)
		)  # configuration vocabulary every load user reads (status.get_status)
	return frappe.local.vecto_status_categories.get(status)


# --- the board --------------------------------------------------------------------------------------------------
def board(day: str | date | None = None, mine: bool = False) -> dict:
	"""{day, days, counts, shown, truncated, needs_carrier, timeline, can_tender} for loads picking up on `day`
	(default today). Counts cover the whole day; the cards and rows, the first MAX_LOADS by load number (`truncated`).
	Problems are counted among the loads shown, since What's Missing is worked out for those."""
	day = _day(day)
	statuses = _day_statuses(day, mine)
	loads = _loads(day, mine)
	names = [row.name for row in loads]
	first = _first_pickups(names)
	tenders = _pending_tenders(names)
	missing = load_missing.missing_many(names)
	problems = {
		name: next((i for i in m["items"] if i["severity"] == "danger"), None) for name, m in missing.items()
	}
	needs = [row for row in loads if category_of(row.status) in NEEDS_CARRIER]
	needs.sort(key=lambda r: (first.get(r.name, {}).get("at") or datetime.max, r.load_number or ""))
	cards = [_card(row, first.get(row.name), tenders.get(row.name), problems.get(row.name)) for row in loads]
	return {
		"day": str(day),
		"days": [str(add_days(nowdate(), i)) for i in range(DAYS_AHEAD + 1)],
		"counts": {
			"pickups": len(statuses),
			"needs_carrier": sum(1 for s in statuses if category_of(s) in NEEDS_CARRIER),
			"not_dispatched": sum(1 for s in statuses if category_of(s) in COVERED),
			"problems": sum(1 for c in cards if c["state"] == "problem"),
		},
		"shown": len(loads),
		"truncated": len(statuses) > len(loads),
		"needs_carrier": _needs_carrier(needs, first, tenders),
		"timeline": _timeline(cards),
		"can_tender": bool(frappe.has_permission("Tender", "create")),
	}


def _day(value) -> date:
	if not value:
		return getdate(nowdate())
	try:
		return getdate(value)
	except Exception:
		raise VectoError(
			"INVALID_DATE", _("{0} isn't a date.").format(value), _("Use an ISO 8601 date, e.g. 2026-12-23.")
		) from None


def _filters(day: date, mine: bool, categories: tuple | None = None) -> dict:
	"""The day's loads the user may read: Cancelled left out, or only the statuses of `categories`."""
	if not frappe.has_permission("Load Order", "read"):
		raise frappe.PermissionError(_("Not permitted to read loads"))
	filters = {"pickup_date": day}
	if categories:
		filters["status"] = [
			"in",
			frappe.get_all("Load Status", filters={"category": ["in", categories]}, pluck="name") or [""],
		]
	else:
		left_out = frappe.get_all("Load Status", filters={"category": ["in", LEFT_OUT]}, pluck="name")
		if left_out:
			filters["status"] = ["not in", left_out]
	if mine:
		filters["dispatcher"] = frappe.session.user
	return filters


def _day_statuses(day: date, mine: bool) -> list[str]:
	"""Every load's status on the day, uncapped, for the counts: one column, so a busy day stays cheap."""
	return frappe.get_list("Load Order", filters=_filters(day, mine), pluck="status", limit_page_length=0)


def _loads(day: date, mine: bool, categories: tuple | None = None) -> list:
	rows = frappe.get_list(
		"Load Order",
		filters=_filters(day, mine, categories),
		fields=LOAD_FIELDS,
		order_by="load_number asc",
		limit_page_length=MAX_LOADS,
	)
	return _places(add_titles(rows))


def _places(rows: list) -> list:
	"""Each load's origin and destination as "Dallas, TX" (board 43), else the facility's name."""
	names = list({n for row in rows for n in (row.origin, row.destination) if n})
	found = {
		r.name: ", ".join(p for p in (cstr(r.city).strip(), cstr(r.state).strip()) if p)
		for r in frappe.get_all(
			"TMS Location", filters={"name": ["in", names or [""]]}, fields=["name", "city", "state"]
		)
	}  # the places of loads read through get_list
	for row in rows:
		row.origin_place = found.get(row.origin) or row.origin_title
		row.destination_place = found.get(row.destination) or row.destination_title
	return rows


def _first_pickups(names: list[str]) -> dict:
	"""{load: {at (system), local, zone, abbr, hour, location}} for each load's first pickup stop with a window."""
	if not names:
		return {}
	stops = frappe.get_all(
		"Load Stop Detail",
		filters={"parent": ["in", names], "parenttype": "Load Order", "stop_type": "Pickup"},
		fields=["parent", "location", "window_start", "scheduled_datetime", "sequence"],
		order_by="sequence asc",
	)  # child rows of loads already read through get_list
	zones = location_zones([s.location for s in stops])
	out = {}
	for s in stops:
		at = s.window_start or s.scheduled_datetime
		if s.parent in out or not at:
			continue
		zone = zones.get(s.location)
		local = to_local(at, zone) if zone else get_datetime(at)
		out[s.parent] = {
			"at": get_datetime(at),
			"local": iso(local),
			"abbr": abbreviation(local, zone) if zone else None,
			"hour": local.strftime("%H:00"),
		}
	return out


def _pending_tenders(names: list[str]) -> dict:
	"""{load: the newest pending tender} the user may read."""
	if not names or not frappe.has_permission("Tender", "read"):
		return {}
	out = {}
	for t in add_titles(
		frappe.get_list(
			"Tender",
			filters={"load_order": ["in", names], "status": ["in", list(tendering.OPEN)]},
			fields=[
				"name",
				"tender_number",
				"load_order",
				"carrier",
				"offered_rate",
				"currency",
				"expiry_datetime",
			],
			order_by="creation desc",
			limit_page_length=0,
		),
		{"carrier": ("Carrier", "carrier_name")},
	):
		out.setdefault(t.load_order, t)
	return out


def _state(row, tender, problem) -> str:
	if problem:
		return "problem"
	category = category_of(row.status)
	if category in NEEDS_CARRIER:
		return "tender_pending" if tender else "no_carrier"
	return "covered" if category in COVERED else "dispatched"


def _card(row, first, tender, problem) -> dict:
	return {
		"load": row.name,
		"load_number": row.load_number,
		"status": row.status,
		"status_category": category_of(row.status),
		"state": _state(row, tender, problem),
		"problem": problem["message"] if problem else None,
		"origin_title": row.origin_title,
		"destination_title": row.destination_title,
		"origin_place": row.origin_place,
		"destination_place": row.destination_place,
		"carrier": row.assigned_carrier,
		"carrier_title": row.assigned_carrier_title,
		"tender_carrier_title": tender.carrier_title if tender else None,
		"tender_expires": iso(tender.expiry_datetime) if tender else None,
		"hour": first["hour"] if first else None,
		"pickup_local": first["local"] if first else None,
	}


def _timeline(cards: list[dict]) -> list[dict]:
	"""Hours from the first to the last pickup, empty hours included (board 43); loads without a time last."""
	hours = sorted({c["hour"] for c in cards if c["hour"]})
	rows = []
	if hours:
		start, end = int(hours[0][:2]), int(hours[-1][:2])
		for h in range(start, end + 1):
			label = f"{h:02d}:00"
			rows.append({"hour": label, "cards": [c for c in cards if c["hour"] == label]})
	untimed = [c for c in cards if not c["hour"]]
	if untimed:
		rows.append({"hour": None, "cards": untimed})
	return rows


def target_buy(sell) -> float | None:
	"""The most a carrier can be paid and the margin still be Good (TMS Settings, brief 0033)."""
	if flt(sell) <= 0:
		return None
	return flt(flt(sell) * (1 - margin_bands.limits()[1] / 100), 2)


def target_offer(row) -> float | None:
	"""The linehaul to offer so the total buy is `target_buy`: a tender's offer is the linehaul, and the load's fuel
	and carrier charges come on top. A load whose totals are typed in (rate override) keeps its total buy, so the
	target is offered as is."""
	target = target_buy(row.total_sell)
	if target is None or cint(row.rate_override):
		return target
	extras = flt(row.total_buy) - flt(row.buy_rate)  # fuel and carrier charges, as the load has them now
	return max(flt(target - extras, 2), 0)


def _needs_carrier(rows: list, first: dict, tenders: dict) -> list[dict]:
	docs = [frappe.get_doc("Load Order", row.name) for row in rows]  # read through get_list above
	options = tendering.carrier_options_many(docs, limit=None) if docs else {}
	equipment = {row.name: row.equipment_type for row in rows}
	best = {name: _best(opts, equipment.get(name)) for name, opts in options.items()}
	figures = carrier_service.figures([b["carrier"] for b in best.values() if b])
	now = now_datetime()
	out = []
	for row in rows:
		pick = first.get(row.name)
		tender = tenders.get(row.name)
		match = best.get(row.name)
		target = target_buy(row.total_sell)
		item = {
			"load": row.name,
			"load_number": row.load_number,
			"status": row.status,
			"origin_title": row.origin_title,
			"destination_title": row.destination_title,
			"origin_place": row.origin_place,
			"destination_place": row.destination_place,
			"shipper_title": row.shipper_title,
			"equipment_type": row.equipment_type,
			"miles": flt(row.miles) or None,
			"pickup_local": pick["local"] if pick else None,
			"pickup_abbr": pick["abbr"] if pick else None,
			"due_minutes": int((pick["at"] - now).total_seconds() // 60) if pick else None,
			"currency": row.currency,
			"total_sell": flt(row.total_sell),
			"target_buy": target,
			"match": None,
			"tender": None,
		}
		if match:
			f = figures.get(match["carrier"], {})
			item["match"] = {
				"carrier": match["carrier"],
				"carrier_title": match["carrier_title"],
				"compliance": match["compliance"],
				"compliance_reasons": match["compliance_reasons"],
				"lane_loads": match["lane_loads"],
				"on_time_pct": f.get("on_time_pct"),
				# The carrier's last rate on this lane, else the target (brief 0036 decision 4).
				"offer": match["last_offer"] or target_offer(row),
			}
		if tender:
			item["tender"] = {
				"tender": tender.name,
				"tender_number": tender.tender_number,
				"carrier": tender.carrier,
				"carrier_title": tender.carrier_title,
				"offered_rate": flt(tender.offered_rate),
				"currency": tender.currency,
				"expires": iso(tender.expiry_datetime),
			}
		out.append(item)
	return out


def _best(options: list[dict], equipment: str | None) -> dict | None:
	"""The first carrier that may take the load: not blocked and with the load's equipment. A load that names no
	equipment falls back to a carrier that has run the lane; one that names it never gets a carrier without it."""
	open_ = [o for o in options if o["compliance"] != "blocked"]
	return next((o for o in open_ if o["has_equipment"]), None) or (
		None if equipment else next((o for o in open_ if o["lane_loads"]), None)
	)


# --- own fleet ----------------------------------------------------------------------------------------------------
def fleet(day: str | date | None = None) -> dict:
	"""{drivers: [{driver, driver_name, phone, state (available, on_trip), trip}], vehicles, can_plan} for company
	drivers (no carrier) and the day's trips."""
	day = _day(day)
	if not frappe.has_permission("TMS Driver", "read"):
		return {"drivers": [], "vehicles": [], "can_plan": False}
	drivers = frappe.get_list(
		"TMS Driver",
		filters={"carrier": ["is", "not set"], "status": "Active"},
		fields=["name", "driver_name", "phone"],
		order_by="driver_name asc",
		limit_page_length=0,
	)
	vehicles = (
		frappe.get_list(
			"TMS Vehicle",
			filters={"carrier": ["is", "not set"], "status": "Active"},
			fields=["name", "plate_number", "vehicle_type"],
			order_by="plate_number asc",
			limit_page_length=0,
		)
		if frappe.has_permission("TMS Vehicle", "read")
		else []
	)
	trips = {}
	if drivers and frappe.has_permission("Trip", "read"):
		rows = add_titles(
			frappe.get_list(
				"Trip",
				# The day's trips, and trips from earlier days still on the road (In Progress).
				# Completed trips leave the driver free.
				filters={
					"trip_date": ["<=", day],
					"status": ["!=", "Completed"],
					"driver": ["in", [d.name for d in drivers]],
				},
				or_filters={"trip_date": day, "status": "In Progress"},
				fields=["name", "trip_number", "status", "driver", "vehicle"],
				order_by="creation asc",
				limit_page_length=0,
			),
			{"vehicle": ("TMS Vehicle", "plate_number")},
		)
		loads = frappe.get_all(
			"Trip Sheet Detail",
			filters={"parent": ["in", [t.name for t in rows] or [""]], "parenttype": "Trip"},
			fields=["parent", "load_order"],
			order_by="sequence asc",
		)  # child rows of trips read through get_list
		numbers = dict(
			frappe.get_all(
				"Load Order",
				filters={"name": ["in", [r.load_order for r in loads] or [""]]},
				fields=["name", "load_number"],
				as_list=True,
			)
		)  # load numbers of loads on the user's trips: display names only
		for t in rows:
			# An In Progress trip wins over a Planned one: that driver is on the road.
			if t.driver not in trips or t.status == "In Progress":
				trips[t.driver] = {
					"trip": t.name,
					"trip_number": t.trip_number,
					"status": t.status,
					"vehicle": t.vehicle,
					"vehicle_title": t.vehicle_title,
					"loads": [numbers.get(r.load_order) for r in loads if r.parent == t.name],
				}
	busy = _committed("vehicle", [v.name for v in vehicles], day)
	return {
		"day": str(day),
		"drivers": [
			{
				"driver": d.name,
				"driver_name": d.driver_name,
				"phone": d.phone,
				"state": "on_trip" if trips.get(d.name, {}).get("status") == "In Progress" else "available",
				"trip": trips.get(d.name),
			}
			for d in drivers
		],
		"vehicles": [
			{
				"vehicle": v.name,
				"plate_number": v.plate_number,
				"vehicle_type": v.vehicle_type,
				# The trip it's committed to that day (its number only when the user may read it), or null when free
				"busy_on": _trip_title(busy[v.name]) if v.name in busy else None,
			}
			for v in vehicles
		],
		"can_plan": bool(frappe.has_permission("Trip", "create")),
	}


TRIP_SPEC = RecordSpec(
	doctype="Trip",
	key="trip",
	noun="trip",
	title_field="trip_number",
	fields=("status", "trip_date", "driver", "vehicle", "notes"),
	tables={"loads": Table("Trip Sheet Detail", ("sequence", "load_order"), "load_order")},
)


def plan_trip(
	load: str, driver: str, vehicle: str | None = None, *, notes: str | None = None, dry_run: bool = True
) -> dict:
	"""A Planned Trip for one of the company's drivers carrying `load`, dated on its pickup. The load's status and
	carrier don't change (brief 0036 open question). Returns {ok, dry_run, replayed, trip, url, preview, errors}."""
	if not frappe.db.exists("Load Order", load) or not frappe.has_permission("Load Order", "read", load):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load))
	if not frappe.has_permission("Trip", "create"):
		# Before the conflict checks: they would tell someone who can't plan which trip holds a driver.
		raise frappe.PermissionError(_("Not permitted to plan trips"))
	errors = []
	if frappe.db.get_value("TMS Driver", driver, "carrier"):
		errors.append(
			{
				"code": "NOT_OWN_DRIVER",
				"message": _("Only the company's own drivers go on a trip from the Dispatch Board."),
				"hint": _("Pick a driver with no carrier, or tender the load to the carrier."),
				"field": "driver",
			}
		)
	if vehicle and frappe.db.get_value("TMS Vehicle", vehicle, "carrier"):
		errors.append(
			{
				"code": "NOT_OWN_VEHICLE",
				"message": _("Only the company's own vehicles go on a trip from the Dispatch Board."),
				"hint": _("Pick a vehicle with no carrier."),
				"field": "vehicle",
			}
		)
	day = getdate(frappe.db.get_value("Load Order", load, "pickup_date") or nowdate())
	for field, value, code, what in (
		("driver", driver, "DRIVER_BUSY", _("driver")),
		("vehicle", vehicle, "VEHICLE_BUSY", _("vehicle")),
	):
		busy = _committed(field, [value], day).get(value) if value else None
		if busy:
			errors.append(
				{
					"code": code,
					"message": _("The {0} is already on {1}.").format(what, _trip_title(busy)),
					"hint": _("Pick another {0}, or finish or cancel that trip first.").format(what),
					"field": field,
				}
			)
	if errors:
		return {
			"ok": False,
			"dry_run": bool(dry_run),
			"replayed": False,
			"trip": None,
			"url": None,
			"preview": None,
			"errors": errors,
		}
	values = {
		"status": "Planned",
		"trip_date": str(day),
		"driver": driver,
		"vehicle": vehicle,
		"notes": notes,
		"loads": [{"sequence": 1, "load_order": load}],
	}
	return _busy_from_key(
		record_edit.create(
			TRIP_SPEC, {k: v for k, v in values.items() if v not in (None, "")}, dry_run=dry_run
		)
	)


def _committed(
	field: str,
	values: list,
	day: date,
	*,
	exclude: str | None = None,
	on_the_road: bool = False,
) -> dict:
	"""{driver or vehicle: trip} for those already committed on `day`: on a trip still In Progress (from any day), or
	on another open trip that day. Completed trips free them. Every trip counts, not only the user's: a truck on the
	road is busy whoever planned it. Show a trip with `_trip_title`, which names only trips the user may read.
	`on_the_road`: the trip being saved is In Progress, so any other In Progress trip counts, whatever its date."""
	values = [v for v in values if v]
	if not values:
		return {}
	trip = frappe.qb.DocType("Trip")
	running = trip.status == "In Progress"
	overlaps = (trip.trip_date == day) | (running if on_the_road else ((trip.trip_date <= day) & running))
	query = (
		frappe.qb.from_(trip)
		.select(trip[field], trip.name, trip.trip_number)
		.where(trip[field].isin(values) & (trip.status != "Completed") & overlaps)
		.orderby(trip.creation)
	)
	if exclude:
		query = query.where(trip.name != exclude)
	out = {}
	for row in query.run(as_dict=True):
		out.setdefault(row[field], frappe._dict(name=row.name, trip_number=row.trip_number))
	return out


def _trip_title(trip) -> str:
	"""A committed trip as the user may see it: its number when they may read it, else only that one exists."""
	try:
		readable = bool(trip) and frappe.has_permission("Trip", "read", trip.name)
	except frappe.DoesNotExistError:
		# Deleted since the conflict check read it: name no trip.
		readable = False
	return (trip.trip_number or trip.name) if readable else _("another trip")


DAY_KEYS = (("driver", "driver_day_key", "DRIVER_BUSY"), ("vehicle", "vehicle_day_key", "VEHICLE_BUSY"))
# Held while a trip is In Progress, whatever its date: one trip on the road per driver and vehicle.
RUNNING_KEYS = (
	("driver", "driver_running_key", "DRIVER_BUSY"),
	("vehicle", "vehicle_running_key", "VEHICLE_BUSY"),
)


def check_trip(doc) -> None:
	"""Trip validate: a driver or vehicle is on one open trip a day, however the trip is saved (the Dispatch Board,
	Desk, REST, the generic tools). The check names the trip that holds them; two plans at the same moment, which
	can't see each other's trip, are kept apart by the unique driver-day and vehicle-day keys (`set_day_keys`)."""
	set_day_keys(doc)
	if doc.status == "Completed":
		return
	before = None if doc.is_new() else doc.get_doc_before_save()
	if before and all(
		cstr(doc.get(f)) == cstr(before.get(f)) for f in ("driver", "vehicle", "trip_date", "status")
	):
		return
	day = getdate(doc.trip_date or nowdate())
	for field, code, what in (
		("driver", "DRIVER_BUSY", _("driver")),
		("vehicle", "VEHICLE_BUSY", _("vehicle")),
	):
		value = doc.get(field)
		busy = (
			_committed(field, [value], day, exclude=doc.name, on_the_road=doc.status == "In Progress").get(
				value
			)
			if value
			else None
		)
		if busy:
			frappe.throw(
				_("The {0} is already on {1}.").format(what, _trip_title(busy)),
				frappe.ValidationError,
				title=code,
			)


def set_day_keys(doc, *, legacy: bool | None = None) -> None:
	"""An open trip holds "driver|day" and "vehicle|day", unique in the database, so a second open trip for the same
	driver or vehicle that day is refused on insert even when its request couldn't see the first. A Completed trip
	gives them up. An In Progress trip also holds "driver" and "vehicle" (RUNNING_KEYS), so two trips started at the
	same moment on different days can't both be on the road. A trip saved before the keys existed that shares one
	with a keyed trip stays unkeyed. The backfill patch passes legacy=True: a trip it loads has no before-save
	snapshot, but every trip it sees was saved before the keys existed."""
	for field, key, _code in DAY_KEYS + RUNNING_KEYS:
		if (field, key, _code) in RUNNING_KEYS:
			value = doc.get(field) if doc.status == "In Progress" else None
		else:
			value = f"{doc.get(field)}|{getdate(doc.trip_date)}" if doc.get(field) and doc.trip_date else None
		if doc.status == "Completed" or not value:
			doc.set(key, None)
			continue
		# Only a trip saved before the keys existed stays unkeyed when another holds its key; a new trip, or one
		# that held the key, takes it, and the database refuses a second holder.
		if legacy is None:
			before = None if doc.is_new() else doc.get_doc_before_save()
			old = before is not None and not before.get(key)
		else:
			old = legacy
		doc.set(key, None if old and _key_holder(key, value, doc.name) else value)


def check_merge(field: str, old: str, new: str) -> None:
	"""Merging two drivers or vehicles that both have open trips could double-book the one that's left: refuse it."""
	open_trips = {"status": ["!=", "Completed"]}
	if frappe.db.exists("Trip", {field: old, **open_trips}) and frappe.db.exists(
		"Trip", {field: new, **open_trips}
	):
		frappe.throw(
			_("Both have open trips. Complete or move them before merging."),
			title="DRIVER_BUSY" if field == "driver" else "VEHICLE_BUSY",
		)


def rekey_trips(field: str, old: str, new: str) -> None:
	"""After a rename, put the new ID in the keys of the trips that hold one: Frappe renames the link but not the keys
	built from it. A trip that holds no key (saved before the keys existed) stays unkeyed. The new ID was unused, or
	check_merge found no open trip for it, so no key can clash."""
	for _field, key, _code in DAY_KEYS:
		if _field == field:
			for trip in frappe.get_all(
				"Trip", filters={field: new, key: ["is", "set"]}, fields=["name", key]
			):
				held_by, day = trip.get(key).rsplit("|", 1)  # an ID may itself hold "|"
				if held_by != old:  # the merge target's own keys stay
					continue
				value = f"{new}|{day}"
				frappe.db.set_value("Trip", trip.name, key, value, update_modified=False)
	for _field, key, _code in RUNNING_KEYS:
		if _field == field:
			for trip in frappe.get_all("Trip", filters={field: new, key: old}, pluck="name"):
				frappe.db.set_value("Trip", trip, key, new, update_modified=False)


def _key_holder(key: str, value: str, name: str | None) -> str | None:
	"""The other trip holding a day key, as this request's snapshot sees it."""
	return frappe.db.get_value("Trip", {key: value, "name": ["!=", name or ""]}, "name")


def _busy_from_key(result: dict) -> dict:
	"""plan_trip: a day key refused by the database (two plans at the same moment) as DRIVER_BUSY or VEHICLE_BUSY."""
	message = cstr((result.get("errors") or [{}])[0].get("message"))
	for field, key, code in DAY_KEYS + RUNNING_KEYS:
		if key in message:
			what = _("driver") if field == "driver" else _("vehicle")
			result["errors"] = [
				{
					"code": code,
					"message": _("The {0} is already on another trip that day.").format(what),
					"hint": _("Pick another {0}, or finish or cancel that trip first.").format(what),
					"field": field,
				}
			]
	return result


# --- carrier capacity (truck posts) -------------------------------------------------------------------------------
CAPACITY_SPEC = RecordSpec(
	doctype="Carrier Capacity",
	key="capacity",
	noun="truck post",
	title_field="carrier",
	fields=(
		"carrier",
		"equipment_type",
		"trucks",
		"empty_city",
		"empty_state",
		"free_from",
		"notes",
		"closed",
	),
	conflict_code="CAPACITY_CHANGED",
)


def validate_capacity(doc) -> None:
	"""The DocType's validate: at least one truck; city and state trimmed, the state upper case (TX); the free time
	read the way a browser sends it too (2026-12-23T06:00)."""
	doc.trucks = max(cint(doc.trucks) or 1, 1)
	if doc.free_from:
		doc.free_from = get_datetime(doc.free_from)
	doc.empty_city = cstr(doc.empty_city).strip() or None
	doc.empty_state = cstr(doc.empty_state).strip().upper()


def create_capacity(values: dict, *, dry_run: bool = True) -> dict:
	"""Preview (dry run) or post a carrier's free truck. Returns {ok, dry_run, replayed, capacity, url, preview,
	errors}."""
	return record_edit.create(CAPACITY_SPEC, dict(values or {}), dry_run=dry_run)


def close_capacity(name: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Preview (dry run) or close a post: the truck is no longer free, so the board stops showing it."""
	return record_edit.update(CAPACITY_SPEC, name, {"closed": 1}, modified=modified, dry_run=dry_run)


def search_capacity(day: str | date | None = None, mine: bool = False) -> dict:
	"""{day, items: [{capacity, carrier, carrier_title, compliance, equipment_type, trucks, empty_city, empty_state,
	free_from, posted, notes, fits: [{load, load_number, offer}], near: [...]}], can_post} for open posts free by the
	end of `day`, posted in the last day (today), or free on `day` (later days). Blocked carriers are listed with no
	matches."""
	day = _day(day)
	if not frappe.has_permission("Carrier Capacity", "read"):
		return {"day": str(day), "items": [], "can_post": False}
	start = get_datetime(f"{day} 00:00:00")
	end = add_to_date(start, days=1)
	since = add_to_date(start, days=-1) if day == getdate(nowdate()) else start
	posts = add_titles(
		frappe.get_list(
			"Carrier Capacity",
			filters={"closed": 0, "free_from": ["between", [since, add_to_date(end, seconds=-1)]]},
			fields=[
				"name",
				"carrier",
				"equipment_type",
				"trucks",
				"empty_city",
				"empty_state",
				"free_from",
				"notes",
				"creation",
				"modified",
			],
			order_by="free_from asc",
			limit_page_length=0,
		),
		{"carrier": ("Carrier", "carrier_name")},
	)
	carriers = list({p.carrier for p in posts})
	# Every post's carrier is judged (a blocked carrier gets no matches, whoever looks), but its state and reasons are
	# shown only for carriers the user may read: compliance_map reads past permissions.
	states = carrier_service.compliance_map(carriers) if posts else {}
	readable = (
		set(frappe.get_list("Carrier", filters={"name": ["in", carriers]}, pluck="name", limit_page_length=0))
		if carriers
		else set()
	)
	needs = _open_loads(day, mine)
	items = []
	for p in posts:
		compliance = states.get(p.carrier, {})
		state = compliance.get("state")
		hidden = p.carrier not in readable  # no matches either: they would tell a blocked carrier apart
		fits, near = ([], []) if hidden or state == "blocked" else _matches(p, needs)
		if hidden:
			state, compliance = None, {}
		items.append(
			{
				"capacity": p.name,
				"carrier": p.carrier,
				"carrier_title": p.carrier_title,
				"compliance": state,
				"compliance_reasons": [r["message"] for r in compliance.get("reasons", [])],
				"equipment_type": p.equipment_type,
				"trucks": cint(p.trucks) or 1,
				"empty_city": p.empty_city,
				"empty_state": p.empty_state,
				"free_from": iso(p.free_from),
				"posted": iso(p.creation),
				"notes": p.notes,
				"modified": cstr(p.modified),
				"fits": fits,
				"near": near,
			}
		)
	return {
		"day": str(day),
		"items": items,
		"can_post": bool(frappe.has_permission("Carrier Capacity", "create")),
	}


def _open_loads(day: date, mine: bool) -> list[dict]:
	"""The day's loads that need a carrier, with their origin's city and state and first pickup time."""
	rows = _loads(day, mine, NEEDS_CARRIER)  # only these, so the cap counts loads that need a carrier
	if not rows:
		return []
	places = {
		r.name: r
		for r in frappe.get_all(
			"TMS Location",
			filters={"name": ["in", list({row.origin for row in rows if row.origin}) or [""]]},
			fields=["name", "city", "state"],
		)
	}  # origins of loads read through get_list
	first = _first_pickups([row.name for row in rows])
	out = []
	for row in rows:
		place = places.get(row.origin)
		out.append(
			{
				"load": row.name,
				"load_number": row.load_number,
				"equipment_type": row.equipment_type,
				"city": cstr(place.city).strip().lower() if place else "",
				"state": cstr(place.state).strip().upper() if place else "",
				"at": first.get(row.name, {}).get("at"),
				"offer": target_offer(row),
				"currency": row.currency,
			}
		)
	return out


def _matches(post, loads: list[dict]) -> tuple[list, list]:
	"""(fits, near): same equipment (when both name one) and free by the pickup; fits = same city and state as the
	load's origin, near = same state only."""
	fits, near = [], []
	for load in loads:
		if post.equipment_type and load["equipment_type"] and post.equipment_type != load["equipment_type"]:
			continue
		if load["at"] and get_datetime(post.free_from) > load["at"]:
			continue
		if load["state"] != cstr(post.empty_state).upper():
			continue
		entry = {
			"load": load["load"],
			"load_number": load["load_number"],
			"offer": load["offer"],
			"currency": load["currency"],
		}
		same_city = post.empty_city and load["city"] == cstr(post.empty_city).strip().lower()
		(fits if same_city else near).append(entry)
	return fits, near
