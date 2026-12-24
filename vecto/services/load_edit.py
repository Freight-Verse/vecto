# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Edit a Load Order's details and stops (brief 0013): one rule set for Desk, the SPA, MCP and chat.

Details and stops are editable until the load is dispatched (ADR-0009, `guards.details_editable`); status
moves through `load_lifecycle`. The registry runs commits once per idempotency key (ADR-0003); this module
previews and applies.
"""

import frappe
from frappe import _
from frappe.utils import (
	cstr,
	formatdate,
	get_datetime,
	get_system_timezone,
	get_url_to_form,
	getdate,
	now_datetime,
)
from frappe.utils.messages import clear_last_message

from vecto.services.guards import DETAIL_FIELDS, STOP_FIELDS, details_editable
from vecto.services.load import default_currency
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.status import category_of, error
from vecto.services.time_zones import LocalTimeError, iso, location_zones, to_local, to_system

# Fields with their own door keep the code of the guard that would refuse them.
OWN_DOOR = {"status": "USE_LIFECYCLE", "load_number": "NUMBER_FIXED"}


def update_load(
	load_name: str,
	changes: dict,
	*,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Preview (dry run) or apply changes to a Load Order's details and stops.

	Returns {ok, dry_run, replayed, load, modified, preview: {changes, money, notifications}, errors:
	[{code, message, hint, field}]}. Nothing is written when `ok` is false or `dry_run` is true.
	"""
	if not frappe.db.exists("Load Order", load_name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load_name))
	if not frappe.has_permission("Load Order", "write", load_name):
		raise frappe.PermissionError(_("Not permitted to edit Load Order {0}").format(load_name))

	doc = frappe.get_doc("Load Order", load_name)
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"load": doc.name,
		"modified": cstr(doc.modified),
		"preview": None,
		"warnings": [],
		"errors": [],
	}

	changes = dict(changes or {})
	time_errors = []
	if isinstance(changes.get("stops"), list):
		changes["stops"], time_errors = _stops_to_system(doc, changes["stops"])
	errors = time_errors + _check(doc, changes, modified)
	if errors:
		result["errors"] = errors
		return result

	diff = _local_times(doc, _apply(doc, changes))
	result["preview"] = preview(changes=diff)
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change: the values match the load."))]
		return result
	result["warnings"] = _stop_warnings(doc, diff)

	mark = realtime_mark()
	frappe.db.savepoint("load_edit")
	try:
		doc.save()
	except frappe.ValidationError as e:
		rollback_quietly("load_edit", mark)
		clear_last_message()  # the error goes back in `errors`, not as a server message
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The load couldn't be saved."))]
		return result

	if dry_run:
		# The save ran every validation; undo it so a dry run writes nothing.
		rollback_quietly("load_edit", mark)
		result["ok"] = True
		return result

	result["ok"] = True
	result["modified"] = cstr(doc.modified)
	return result


# The New Load dialog (brief 0016, canvas boards 39 and 40).
CREATE_FIELDS = (
	"shipper",
	"load_type",
	"origin",
	"destination",
	"pickup_date",
	"delivery_date",
	"commodity",
	"weight",
	"po_number",
	"sell_rate",
	"currency",
)
NUMBER_FIELDS = ("weight", "sell_rate")


def create_load(values: dict, *, dry_run: bool = True) -> dict:
	"""Preview (dry run) or create a Draft Load Order with a Pickup and a Delivery stop.

	A dry run checks and previews without inserting, so no document number is used (ADR-0008). Returns {ok,
	dry_run, replayed, load, load_number, url, preview, errors: [{code, message, hint, field}]}.
	"""
	if not frappe.has_permission("Load Order", "create"):
		raise frappe.PermissionError(_("Not permitted to create Load Orders"))
	values = {k: (None if v == "" else v) for k, v in (values or {}).items()}
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"load": None,
		"load_number": None,
		"url": None,
		"preview": None,
		"customer_credit": None,
		"warnings": [],
		"errors": [],
	}
	errors = [
		_error("FIELD_NOT_EDITABLE", _("{0} can't be set here.").format(field), field=field)
		for field in values
		if field not in CREATE_FIELDS
	]
	meta = frappe.get_meta("Load Order")
	if "currency" not in values or values["currency"] is None:
		values["currency"] = default_currency(values.get("shipper"))
	for field in CREATE_FIELDS:
		if field in NUMBER_FIELDS and values.get(field) is not None:
			try:
				if float(values[field]) < 0:
					raise ValueError
			except TypeError, ValueError:
				errors.append(
					_error(
						"INVALID_NUMBER",
						_("{0}: enter a number, like 40000.").format(_(meta.get_label(field))),
						field=field,
					)
				)
				continue
		errors += _check_value(meta, field, values.get(field), field)
	pickup, delivery = values.get("pickup_date"), values.get("delivery_date")
	if pickup and delivery and getdate(delivery) < getdate(pickup):
		errors.append(
			_error(
				"DELIVERY_BEFORE_PICKUP",
				_("Delivery can't be before pickup ({0}).").format(formatdate(pickup)),
				field="delivery_date",
			)
		)
	if errors:
		result["errors"] = errors
		return result

	result["preview"] = preview(
		changes=[
			field_change("Load Order", None, field, None, values[field])
			for field in CREATE_FIELDS
			if values.get(field) is not None
		]
	)
	from vecto.services.customer import credit_status  # customer reads loads, which import this module

	result["customer_credit"] = credit_status(values.get("shipper"))  # warn only (brief 0021)
	from vecto.services.facility import (
		stop_warnings,
	)  # facility edits through record_edit, which imports this module

	result["warnings"] = stop_warnings(  # warn only (brief 0035): the facility is closed that day
		[
			{
				"sequence": 1,
				"stop_type": "Pickup",
				"location": values.get("origin"),
				"day": values.get("pickup_date"),
			},
			{
				"sequence": 2,
				"stop_type": "Delivery",
				"location": values.get("destination"),
				"day": values.get("delivery_date"),
			},
		]
	)
	if dry_run:
		result["ok"] = True
		return result

	doc = frappe.get_doc(
		{
			"doctype": "Load Order",
			**{field: values.get(field) for field in CREATE_FIELDS},
			"stops": [
				{"sequence": 1, "stop_type": "Pickup", "location": values["origin"]},
				{"sequence": 2, "stop_type": "Delivery", "location": values["destination"]},
			],
		}
	)
	doc.insert()  # status: the Draft category's default; weight unit: TMS Settings (controller)
	result.update(
		ok=True, load=doc.name, load_number=doc.load_number, url=get_url_to_form("Load Order", doc.name)
	)
	return result


# Driver, vehicle and trailer can change until the load is delivered (brief 0017).
DISPATCH_LOCKED_FROM = ("Delivered", "Billing", "Closed", "Cancelled")


def _dispatch_errors(status: str, doc, driver: str | None, vehicle: str | None) -> list[dict]:
	"""Why this driver and vehicle can't be set on the load; `status` is the saved one."""
	if category_of(status) in DISPATCH_LOCKED_FROM:
		return [
			_error(
				"DISPATCH_LOCKED",
				_("{0} is {1}: dispatch details are fixed.").format(doc.load_number, status),
			)
		]
	if not doc.assigned_carrier:
		return [_error("NO_CARRIER", _("Assign a carrier through a tender first."))]
	return [
		_error(code, _("{0} doesn't belong to the assigned carrier.").format(_(doctype)), field=field)
		for field, value, doctype, code in (
			("driver", driver, "TMS Driver", "NOT_CARRIER_DRIVER"),
			("vehicle", vehicle, "TMS Vehicle", "NOT_CARRIER_VEHICLE"),
		)
		if value and frappe.db.get_value(doctype, value, "carrier") != doc.assigned_carrier
	]


def check_dispatch(doc) -> None:
	"""Load Order validate: the rules of `assign_dispatch` for a load saved without it (Desk, REST, MCP's generic
	tools). Only what changed is checked."""
	before = doc.get_doc_before_save()
	changed = {
		f: doc.get(f)
		for f in ("assigned_driver", "assigned_vehicle", "trailer_number")
		if _norm(doc.get(f)) != _norm(before.get(f) if before else None)
	}
	if not changed:
		return
	errors = _dispatch_errors(
		before.status if before else doc.status,
		doc,
		changed.get("assigned_driver"),
		changed.get("assigned_vehicle"),
	)
	if errors:
		frappe.throw(errors[0]["message"], title=errors[0]["code"])


def assign_dispatch(
	load_name: str,
	*,
	driver: str | None = None,
	vehicle: str | None = None,
	trailer_number: str | None = None,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Preview (dry run) or set the load's driver, vehicle and trailer. Driver and vehicle must belong to the
	assigned carrier. Returns {ok, dry_run, replayed, load, modified, preview, errors}."""
	if not frappe.db.exists("Load Order", load_name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load_name))
	if not frappe.has_permission("Load Order", "write", load_name):
		raise frappe.PermissionError(_("Not permitted to edit Load Order {0}").format(load_name))
	doc = frappe.get_doc("Load Order", load_name)
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"load": doc.name,
		"modified": cstr(doc.modified),
		"preview": None,
		"errors": [],
	}
	errors = []
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		errors.append(
			_error(
				"LOAD_CHANGED",
				_("{0} was changed by someone else after you opened it.").format(doc.load_number),
			)
		)
	else:
		errors = _dispatch_errors(doc.status, doc, driver, vehicle)
	if errors:
		result["errors"] = errors
		return result
	wanted = {"assigned_driver": driver, "assigned_vehicle": vehicle, "trailer_number": trailer_number}
	diff = [
		field_change("Load Order", doc.name, f, doc.get(f), v)
		for f, v in wanted.items()
		if v is not None and _norm(doc.get(f)) != _norm(v)
	]
	result["preview"] = preview(changes=diff)
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	if dry_run:
		result["ok"] = True
		return result
	for change in diff:
		doc.set(change["field"], change["to"] or None)
	doc.save()
	result.update(ok=True, modified=cstr(doc.modified))
	return result


POD_FROM = ("Delivered", "Billing")  # status categories where a POD can be received


def mark_pod_received(
	load_name: str, *, received: bool = True, modified: str | None = None, dry_run: bool = True
) -> dict:
	"""Preview (dry run) or set the load's POD Received flag (brief 0032), once it is Delivered or in Billing.
	Returns {ok, dry_run, replayed, load, modified, preview, errors}."""
	doc, result = _write_start(load_name, modified, dry_run)
	if result["errors"]:
		return result
	if category_of(doc.status) not in POD_FROM:
		result["errors"] = [
			_error(
				"POD_NOT_DELIVERED",
				_("{0} is {1}: a POD is received once the load is delivered.").format(
					doc.load_number, doc.status
				),
			)
		]
		return result
	value = 1 if received else 0
	diff = (
		[]
		if doc.pod_received == value
		else [field_change("Load Order", doc.name, "pod_received", doc.pod_received, value)]
	)
	result["preview"] = preview(changes=diff)
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	if dry_run:
		result["ok"] = True
		return result
	doc.pod_received = value
	doc.save()
	result.update(ok=True, modified=cstr(doc.modified))
	return result


STOP_TIME_FROM = (
	"In Transit",
	"Delivered",
	"Billing",
)  # status categories where a stop's actual time records


def record_stop_time(
	load_name: str,
	*,
	stop: str,
	actual: str | None = None,
	departure: str | None = None,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Preview (dry run) or record when a truck actually arrived at a stop and, optionally, left it (briefs 0032,
	0035), from In Transit on. Times are local at the stop's facility; give either or both. Departure can't be before
	arrival. Returns {ok, dry_run, replayed, load, modified, preview, errors}."""
	doc, result = _write_start(load_name, modified, dry_run)
	if result["errors"]:
		return result
	row = next((s for s in doc.stops if s.name == stop), None)
	if category_of(doc.status) not in STOP_TIME_FROM:
		code, message = (
			"STOP_TIME_NOT_YET",
			_("{0} is {1}: actual times record once the load is in transit.").format(
				doc.load_number, doc.status
			),
		)
	elif not row:
		code, message = "STOP_NOT_FOUND", _("{0} has no stop {1}.").format(doc.load_number, stop)
	elif not actual and not departure:
		code, message = "REQUIRED", _("Give the actual arrival time, the departure time or both.")
	else:
		code = message = None
	if code:
		result["errors"] = [_error(code, message)]
		return result
	zone = location_zones([row.location])[row.location]
	values = {}
	for arg, field, value in (
		("actual", "actual_datetime", actual),
		("departure", "actual_departure", departure),
	):
		if not value:
			continue
		try:
			values[field] = to_system(value, zone)
		except LocalTimeError as e:
			result["errors"] = [_local_time_error(e.code, row.idx, field, value, zone)]
			return result
		except ValueError:
			values[field] = None
		if not values[field]:
			result["errors"] = [
				_error("INVALID_TIME", _("Give the actual time as YYYY-MM-DD HH:MM."), field=arg)
			]
			return result
		if values[field] > now_datetime():
			result["errors"] = [
				_error("TIME_IN_FUTURE", _("An actual time can't be in the future."), field=arg)
			]
			return result
	arrived = values.get("actual_datetime") or row.actual_datetime
	left = values.get("actual_departure") or row.actual_departure
	if arrived and left and get_datetime(left) < get_datetime(arrived):
		result["errors"] = [
			_error(
				"DEPARTURE_BEFORE_ARRIVAL",
				_("Departure can't be before arrival ({0}).").format(iso(to_local(arrived, zone))),
				field="departure",
			)
		]
		return result
	diff = []
	for field, value in values.items():
		before = iso(to_local(row.get(field), zone)) if row.get(field) else None
		after = iso(to_local(value, zone))
		if before != after:
			diff.append(field_change("Load Stop Detail", row.name, field, before, after))
	result["preview"] = preview(changes=diff)
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	if dry_run:
		result["ok"] = True
		return result
	for field, value in values.items():
		row.set(field, value)
	doc.save()
	result.update(ok=True, modified=cstr(doc.modified))
	return result


STOP_TIMING = ("location", "stop_type", "window_start", "window_end")


def _stop_warnings(doc, diff: list[dict]) -> list[dict]:
	"""Facility hours warnings (brief 0035) for the stops this edit adds or re-times. Warn only."""
	touched = {c["name"] for c in diff if c["doctype"] == "Load Stop Detail" and c["field"] in STOP_TIMING}
	rows = [row for row in doc.stops if row.is_new() or row.name in touched]
	if not rows:
		return []
	from vecto.services.facility import (
		stop_warnings,
	)  # facility edits through record_edit, which imports this module

	return stop_warnings(rows)


def _write_start(load_name: str, modified: str | None, dry_run: bool):
	"""The load and an empty write result; LOAD_CHANGED when the caller's `modified` is out of date."""
	if not frappe.db.exists("Load Order", load_name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load_name))
	if not frappe.has_permission("Load Order", "write", load_name):
		raise frappe.PermissionError(_("Not permitted to edit Load Order {0}").format(load_name))
	doc = frappe.get_doc("Load Order", load_name)
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"load": doc.name,
		"modified": cstr(doc.modified),
		"preview": None,
		"errors": [],
	}
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		result["errors"] = [
			_error(
				"LOAD_CHANGED",
				_("{0} was changed by someone else after you opened it.").format(doc.load_number),
				_("Reload the load, then try again."),
			)
		]
	return doc, result


def _check(doc, changes: dict, modified: str | None) -> list[dict]:
	if not details_editable(doc.status):
		return [
			_error(
				"LOAD_NOT_EDITABLE",
				_("{0} is {1}: its details are locked once a load is dispatched.").format(
					doc.load_number, doc.status
				),
				_("Change its status with vecto.api.load.transition."),
			)
		]
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		return [
			_error(
				"LOAD_CHANGED",
				_("{0} was changed by someone else after you opened it.").format(doc.load_number),
				_("Reload the load, then apply your changes again."),
			)
		]

	errors = []
	for field in changes:
		if field in OWN_DOOR:
			message = (
				_("Change the status with vecto.api.load.transition.")
				if field == "status"
				else _("The load number can't be changed once it is set.")
			)
			errors.append(_error(OWN_DOOR[field], message, field=field))
		elif field not in DETAIL_FIELDS and field != "stops":
			errors.append(
				_error("FIELD_NOT_EDITABLE", _("{0} can't be edited here.").format(field), field=field)
			)
	if errors:
		return errors

	meta = frappe.get_meta("Load Order")
	for field in DETAIL_FIELDS:
		if field in changes:
			errors += _check_value(meta, field, changes[field], field)
	if "stops" in changes:
		errors += _check_stops(doc, changes["stops"])
	return errors


# People see the Shipper link as "Customer" (DECISION_LOG 2026-12-14); messages use the same word.
UI_LABELS = {"shipper": "Customer"}


def _label(df) -> str:
	return _(UI_LABELS.get(df.fieldname, df.label))


def _check_value(meta, field: str, value, label_path: str) -> list[dict]:
	df = meta.get_field(field)
	if df.reqd and value in (None, ""):
		return [_error("REQUIRED", _("{0} is required.").format(_label(df)), field=label_path)]
	if df.options == "Currency" and value and not frappe.db.get_value("Currency", value, "enabled"):
		return [
			_error(
				"INVALID_CURRENCY",
				_("{0} isn't an enabled currency.").format(value),
				_("Use an enabled ISO code, like USD."),
				field=label_path,
			)
		]
	if df.fieldtype == "Link" and value and not frappe.db.exists(df.options, value):
		return [
			_error(
				"LINK_NOT_FOUND",
				_("{0}: {1} {2} not found.").format(_label(df), _(df.options), value),
				field=label_path,
			)
		]
	if df.fieldtype == "Select" and value and value not in (df.options or "").split("\n"):
		return [
			_error(
				"INVALID_OPTION", _("{0}: {1} isn't an option.").format(_label(df), value), field=label_path
			)
		]
	return []


def _check_stops(doc, stops) -> list[dict]:
	if not isinstance(stops, list):
		return [_error("INVALID_STOPS", _("stops must be a list of stops."), field="stops")]
	existing = {row.name for row in doc.stops}
	meta = frappe.get_meta("Load Stop Detail")
	errors = []
	for i, stop in enumerate(stops, start=1):
		path = f"stops.{i}"
		if not isinstance(stop, dict):
			errors.append(_error("INVALID_STOPS", _("Stop {0} must be an object.").format(i), field=path))
			continue
		unknown = [k for k in stop if k not in STOP_FIELDS and k != "name"]
		if unknown:
			errors.append(
				_error(
					"FIELD_NOT_EDITABLE",
					_("Stop {0}: {1} can't be edited here.").format(i, ", ".join(unknown)),
					field=path,
				)
			)
			continue
		if stop.get("name") and stop["name"] not in existing:
			errors.append(_error("STOP_NOT_FOUND", _("Stop {0} isn't on this load.").format(i), field=path))
			continue
		for field in STOP_FIELDS:
			if field in stop:
				errors += _check_value(meta, field, stop[field], f"{path}.{field}")
		start, end = stop.get("window_start"), stop.get("window_end")
		if start and end and get_datetime(end) < get_datetime(start):
			errors.append(
				_error(
					"INVALID_WINDOW",
					_("Stop {0}: the window ends before it starts.").format(i),
					field=f"{path}.window_end",
				)
			)
	return errors


# Stop windows arrive and are previewed in the facility's time zone; they are stored in system time (brief 0018).
STOP_TIMES = ("window_start", "window_end")


def _stops_to_system(doc, stops: list) -> tuple[list, list[dict]]:
	"""Stop windows from facility-local to system time. A window that matches what the stop already has keeps its
	stored moment unchanged, so the repeated hour at the end of daylight saving can't shift it on a save."""
	current = {row.name: row for row in doc.stops}
	locations = [
		s.get("location") or (current[s["name"]].location if s.get("name") in current else None)
		for s in stops
		if isinstance(s, dict)
	]
	zones = location_zones(locations)
	out, errors = [], []
	for i, stop in enumerate(stops, start=1):
		if isinstance(stop, dict) and any(stop.get(f) for f in STOP_TIMES):
			row = current.get(stop.get("name"))
			location = stop.get("location") or (row.location if row else None)
			zone = zones.get(location) or get_system_timezone()
			stop = dict(stop)
			for field in STOP_TIMES:
				value = stop.get(field)
				if not value:
					continue
				stored = row.get(field) if row and row.location == location else None
				if stored and iso(to_local(stored, zone)) == _plain(value):
					stop[field] = iso(stored)
					continue
				try:
					stop[field] = iso(to_system(value, zone))
				except LocalTimeError as e:
					errors.append(_local_time_error(e.code, i, field, value, zone))
				except ValueError:
					pass  # left as given; the save reports the bad value
		out.append(stop)
	return out, errors


def _plain(value) -> str | None:
	try:
		return iso(get_datetime(value))
	except Exception:
		return None


def _local_time_error(code: str, i: int, field: str, value, zone: str) -> dict:
	message = (
		_("Stop {0}: {1} happens twice in {2} (clocks go back).")
		if code == "AMBIGUOUS_TIME"
		else _("Stop {0}: {1} doesn't exist in {2} (clocks go forward).")
	).format(i, value, zone)
	return _error(
		code,
		message,
		_("Add the UTC offset to say which moment, like 2026-11-01 01:30:00-05:00, or pick another time."),
		field=f"stops.{i}.{field}",
	)


def _local_times(doc, diff: list[dict]) -> list[dict]:
	"""Preview stop windows in the facility's time zone, like the form shows them."""
	rows = {row.name: row.location for row in doc.stops}
	zones = location_zones(rows.values())
	for change in diff:
		if change["doctype"] == "Load Stop Detail" and change["field"] in STOP_TIMES:
			zone = zones.get(rows.get(change["name"])) or get_system_timezone()
			change["from"] = iso(to_local(change["from"], zone))
			change["to"] = iso(to_local(change["to"], zone))
	return diff


def _apply(doc, changes: dict) -> list[dict]:
	"""Set the changes on `doc` and return what differs, as preview changes."""
	diff = []
	for field in DETAIL_FIELDS:
		if field in changes and _norm(doc.get(field)) != _norm(changes[field]):
			diff.append(field_change("Load Order", doc.name, field, doc.get(field), changes[field]))
			doc.set(field, changes[field])
	if "stops" in changes:
		diff += _apply_stops(doc, changes["stops"])
	return diff


def _apply_stops(doc, stops: list[dict]) -> list[dict]:
	"""Rows with a `name` are kept and updated, rows without one are added, rows left out are removed."""
	before = {row.name: row for row in doc.stops}
	order_before = [row.name for row in sorted(doc.stops, key=lambda r: r.sequence or 0)]
	diff, rows = [], []
	for sequence, stop in enumerate(stops, start=1):
		row = before.get(stop.get("name")) if stop.get("name") else None
		if row is None:
			row = frappe.new_doc("Load Stop Detail", parent_doc=doc, parentfield="stops")
			diff.append(field_change("Load Stop Detail", None, "added", None, stop.get("location")))
		for field in STOP_FIELDS:
			if field in stop and _norm(row.get(field)) != _norm(stop[field]):
				if not row.is_new():
					diff.append(
						field_change("Load Stop Detail", row.name, field, row.get(field), stop[field])
					)
				row.set(field, stop[field])
		row.sequence = sequence
		rows.append(row)
	kept = {row.name for row in rows if not row.is_new()}
	for name in order_before:
		if name not in kept:
			diff.append(field_change("Load Stop Detail", name, "removed", before[name].location, None))
	order_after = [row.name for row in rows if not row.is_new()]
	if [n for n in order_before if n in kept] != order_after:
		diff.append(field_change("Load Order", doc.name, "stop_order", order_before, order_after))
	doc.set("stops", rows)
	return diff


def _norm(value):
	"""Compare form values with stored ones: '' and None match, numbers and datetimes by value."""
	if value in (None, ""):
		return None
	if isinstance(value, int | float):
		return float(value)
	text = cstr(value)
	try:
		return float(text)
	except ValueError:
		pass
	if len(text) >= 16 and text[4:5] == "-" and text[10:11] in (" ", "T"):
		return get_datetime(text)
	return text


def _error(code: str, message: str, hint: str | None = None, *, field: str | None = None) -> dict:
	return {**error(code, message, hint), "field": field}
