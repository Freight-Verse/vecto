# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Edit a draft Load Order's details and stops (brief 0013): one rule set for Desk, the SPA, MCP and chat.

Only drafts (docstatus 0) are editable: a submitted load keeps the fields Frappe allows on submit, and its
status moves through `load_lifecycle` (DECISION_LOG 2026-12-14). The registry runs commits once per
idempotency key (ADR-0003); this module previews and applies.
"""

import frappe
from frappe import _
from frappe.utils import cstr, get_datetime
from frappe.utils.messages import clear_last_message

from vecto.services.preview import field_change, preview
from vecto.services.status import error

# The Details grid of the Load Form (canvas board 11).
DETAIL_FIELDS = (
	"shipper",
	"po_number",
	"load_type",
	"commodity",
	"weight",
	"weight_uom",
	"pieces",
	"dispatcher",
	"equipment_type",
	"miles",
)
# The Stops table: order comes from the list, so `sequence` isn't sent.
STOP_FIELDS = (
	"stop_type",
	"location",
	"window_start",
	"window_end",
	"contact_name",
	"contact_phone",
	"appointment_status",
	"instructions",
)
# Fields with their own door keep the code of the guard that would refuse them.
OWN_DOOR = {"status": "USE_LIFECYCLE", "load_number": "NUMBER_FIXED"}


def update_load(
	load_name: str,
	changes: dict,
	*,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Preview (dry run) or apply changes to a draft Load Order's details and stops.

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
		"errors": [],
	}

	errors = _check(doc, changes or {}, modified)
	if errors:
		result["errors"] = errors
		return result

	diff = _apply(doc, changes or {})
	result["preview"] = preview(changes=diff)
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change: the values match the load."))]
		return result

	frappe.db.savepoint("load_edit")
	try:
		doc.save()
	except frappe.ValidationError as e:
		frappe.db.rollback(save_point="load_edit")
		clear_last_message()  # the error goes back in `errors`, not as a server message
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The load couldn't be saved."))]
		return result

	if dry_run:
		# The save ran every validation; undo it so a dry run writes nothing.
		frappe.db.rollback(save_point="load_edit")
		result["ok"] = True
		return result

	result["ok"] = True
	result["modified"] = cstr(doc.modified)
	return result


def _check(doc, changes: dict, modified: str | None) -> list[dict]:
	if doc.docstatus != 0:
		return [
			_error(
				"LOAD_NOT_EDITABLE",
				_("Only draft loads can be edited. {0} is submitted.").format(doc.load_number)
				if doc.docstatus == 1
				else _("Only draft loads can be edited. {0} is cancelled.").format(doc.load_number),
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


def _check_value(meta, field: str, value, label_path: str) -> list[dict]:
	df = meta.get_field(field)
	if df.reqd and value in (None, ""):
		return [_error("REQUIRED", _("{0} is required.").format(_(df.label)), field=label_path)]
	if df.fieldtype == "Link" and value and not frappe.db.exists(df.options, value):
		return [
			_error(
				"LINK_NOT_FOUND",
				_("{0}: {1} {2} not found.").format(_(df.label), _(df.options), value),
				field=label_path,
			)
		]
	if df.fieldtype == "Select" and value and value not in (df.options or "").split("\n"):
		return [
			_error(
				"INVALID_OPTION", _("{0}: {1} isn't an option.").format(_(df.label), value), field=label_path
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
