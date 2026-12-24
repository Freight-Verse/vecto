# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Statuses from the Settings screen (brief 0037).

Names, colors and labels are the business's own; each status belongs to one fixed category, and rules read the
category (ADR-0006). A status that loads use keeps its category: renaming goes through Frappe's rename, so loads,
logs and transition rules follow. Statuses are turned off, never deleted, here.
"""

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_datetime
from frappe.utils.messages import clear_last_message

from vecto.services import settings
from vecto.services.load_edit import _check_value, _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.record_edit import _same
from vecto.services.status import STATUS_CATEGORIES as CATEGORIES

FIELDS = (
	"status_name",
	"category",
	"color",
	"sequence",
	"is_default_for_category",
	"is_active",
	"billable_cancellation",
	"customer_label",
	"carrier_label",
	"description",
)


def statuses() -> dict:
	"""Every Load Status in category order, then sequence: {statuses: [{name, ...fields, loads}], categories,
	can_edit}. `loads` counts the loads with that status now."""
	rows = frappe.get_list(
		"Load Status",
		fields=["name", "modified", *FIELDS],
		order_by="sequence asc, status_name asc",
		limit_page_length=0,
	)
	used = _loads_by_status([r.name for r in rows])
	order = {c: i for i, c in enumerate(CATEGORIES)}
	rows.sort(key=lambda r: (order.get(r.category, len(order)), cint(r.sequence), r.status_name))
	return {
		"statuses": [
			{**r, "modified": cstr(r.modified), "loads": used.get(r.name, 0), "in_use": r.name in used}
			for r in rows
		],
		"categories": list(CATEGORIES),
		"can_edit": settings.can_manage() and bool(frappe.has_permission("Load Status", "write")),
	}


def save(status: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Add a status (`status` empty) or change one, preview first. A changed `status_name` renames the status.

	Returns {ok, dry_run, replayed, status, modified, preview, errors}."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"status": status or None,
		"modified": None,
		"preview": None,
		"errors": [],
	}
	ptype = "write" if status else "create"
	if not (settings.can_manage() and frappe.has_permission("Load Status", ptype)):
		result["errors"] = [
			_error(
				"NOT_PERMITTED", _("You can't change Load Statuses."), _("Ask a TMS Admin or System Manager.")
			)
		]
		return result
	if status and not frappe.db.exists("Load Status", status):
		result["errors"] = [_error("NOT_FOUND", _("Load Status {0} not found.").format(status))]
		return result
	values = dict(values or {})
	doc = frappe.get_doc("Load Status", status) if status else frappe.new_doc("Load Status")
	if status:
		result["modified"] = cstr(doc.modified)
		if modified and get_datetime(modified) != get_datetime(doc.modified):
			result["errors"] = [
				_error(
					"RECORD_CHANGED",
					_("{0} was changed by someone else after you opened it.").format(status),
					_("Reload Load Statuses, then make your change again."),
				)
			]
			return result
	errors = _check(doc, values, creating=not status)
	if errors:
		result["errors"] = errors
		return result

	new_name = cstr(values.pop("status_name", None) or "").strip() or doc.status_name
	renaming = bool(status) and new_name != status
	diff = []
	if renaming:
		diff.append(field_change("Load Status", status, "status_name", status, new_name))
	elif not status:
		doc.status_name = new_name
		if not values.get("sequence"):  # a new status goes last unless given a place
			values["sequence"] = (
				cint(frappe.get_all("Load Status", fields=[{"MAX": "sequence", "as": "top"}])[0].top) + 1
			)
		diff.append(field_change("Load Status", None, "added", None, new_name))
	for field in FIELDS[1:]:
		if field in values and not _same(doc.meta, field, doc.get(field), values[field]):
			if status:
				diff.append(field_change("Load Status", status, field, doc.get(field), values[field]))
			doc.set(field, values[field])
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	loads = _loads_by_status([status]).get(status, 0) if renaming else 0
	notes = [_("{0} loads move to the new name; their history keeps it too.").format(loads)] if loads else []
	result["preview"] = preview(changes=diff, notifications=notes)

	mark = realtime_mark()
	frappe.db.savepoint("load_status_save")
	try:
		doc.insert() if not status else doc.save()
		if renaming:
			# Frappe's rename updates every link: loads, the status log and transition rules.
			frappe.rename_doc("Load Status", status, new_name, force=False, merge=False, show_alert=False)
	except frappe.ValidationError as e:
		rollback_quietly("load_status_save", mark)
		clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The status couldn't be saved."))]
		return result
	if dry_run:
		rollback_quietly("load_status_save", mark)
		result["ok"] = True
		return result
	name = new_name if (renaming or not status) else status
	result.update(ok=True, status=name, modified=cstr(frappe.db.get_value("Load Status", name, "modified")))
	return result


def reorder(order: list[str], *, dry_run: bool = True) -> dict:
	"""Put the statuses in a new order (boards 29a, 29b). `order` names every status once. A status moves only
	within its category: each category hands its own sequence numbers, lowest first, to its statuses in the new
	order, so the category order never changes. Returns {ok, dry_run, replayed, changed, preview, errors}."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"changed": [],
		"preview": None,
		"errors": [],
	}
	if not (settings.can_manage() and frappe.has_permission("Load Status", "write")):
		result["errors"] = [
			_error(
				"NOT_PERMITTED", _("You can't change Load Statuses."), _("Ask a TMS Admin or System Manager.")
			)
		]
		return result
	rows = frappe.get_all("Load Status", fields=["name", "category", "sequence"], limit_page_length=0)
	order = [cstr(n) for n in (order or [])]
	if len(order) != len(set(order)) or set(order) != {r.name for r in rows}:
		result["errors"] = [
			_error(
				"INVALID_ORDER",
				_("The order must name every Load Status once."),
				_("Reload Load Statuses: one may have been added or renamed since."),
				field="order",
			)
		]
		return result
	new_sequence = sequences_for(rows, order)
	changed = [
		r for r in sorted(rows, key=lambda r: order.index(r.name)) if new_sequence[r.name] != cint(r.sequence)
	]
	if not changed:
		result["errors"] = [_error("NO_CHANGE", _("The order is the same."))]
		return result
	result["changed"] = [r.name for r in changed]
	result["preview"] = preview(
		changes=[
			field_change("Load Status", r.name, "sequence", cint(r.sequence), new_sequence[r.name])
			for r in changed
		],
		notifications=[
			_("Loads keep their status; lists, the Status field and Change Status show the new order.")
		],
	)
	mark = realtime_mark()
	frappe.db.savepoint("load_status_reorder")
	try:
		for r in changed:
			doc = frappe.get_doc("Load Status", r.name)
			doc.sequence = new_sequence[r.name]
			doc.save()
	except frappe.ValidationError as e:
		rollback_quietly("load_status_reorder", mark)
		clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The order couldn't be saved."))]
		return result
	if dry_run:
		rollback_quietly("load_status_reorder", mark)
	result["ok"] = True
	return result


def sequences_for(rows: list, order: list[str]) -> dict[str, int]:
	"""{status: sequence} for `order`: per category, the category's sequence numbers in ascending order go to its
	statuses in their new order. Tied numbers are raised just enough to be distinct, so the order can be saved."""
	position = {name: i for i, name in enumerate(order)}
	by_category: dict[str, list] = {}
	for r in rows:
		by_category.setdefault(r.category, []).append(r)
	out = {}
	for members in by_category.values():
		slots = _distinct(sorted(cint(r.sequence) for r in members))
		for slot, r in zip(slots, sorted(members, key=lambda r: position[r.name]), strict=True):
			out[r.name] = slot
	return out


def _distinct(slots: list[int]) -> list[int]:
	"""`slots` (ascending) with each tie raised to one more than the number before it: [10, 10, 20] → [10, 11, 20]."""
	out: list[int] = []
	for s in slots:
		out.append(max(s, out[-1] + 1) if out else s)
	return out


def _check(doc, values: dict, *, creating: bool) -> list[dict]:
	meta = frappe.get_meta("Load Status")
	errors = [
		_error("FIELD_NOT_EDITABLE", _("{0} can't be changed here.").format(f), field=f)
		for f in values
		if f not in FIELDS
	]
	if errors:
		return errors
	name = cstr(values.get("status_name", doc.status_name) or "").strip()
	if not name:
		return [_error("REQUIRED", _("Status Name is required."), field="status_name")]
	if name != doc.name and frappe.db.exists("Load Status", name):
		errors.append(
			_error("DUPLICATE", _("A status named {0} already exists.").format(name), field="status_name")
		)
	if creating and not values.get("category"):
		errors.append(_error("REQUIRED", _("Category is required."), field="category"))
	for field in ("category", "color"):
		if field in values:
			errors += _check_value(meta, field, values[field], field)
	if (
		not creating
		and "category" in values
		and values["category"] != doc.category
		and _loads_by_status([doc.name]).get(doc.name)
	):
		errors.append(
			_error(
				"CATEGORY_IN_USE",
				_("Loads use {0}, so its category stays {1}.").format(doc.name, doc.category),
				_("Rename it, turn it off, or add a new status in {0}.").format(values["category"]),
				field="category",
			)
		)
	return errors


def _loads_by_status(names: list[str]) -> dict:
	"""{status: loads with it}, for every load: whether a status is in use doesn't depend on who asks."""
	names = [n for n in names if n]
	if not names:
		return {}
	rows = frappe.get_all(
		"Load Order",
		filters={"status": ["in", names]},
		fields=["status", {"COUNT": "name", "as": "loads"}],
		group_by="status",
	)  # counts only, no load data: the in-use rule must see loads the admin can't read
	return {r.status: cint(r.loads) for r in rows}
