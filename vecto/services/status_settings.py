# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Configurable statuses on the Settings screen: Load Statuses (brief 0037) and Freight Bill Statuses (brief 0040).

Names, colors and order are the business's own; each status belongs to one fixed category, and rules read the
category (ADR-0006). A status that records use keeps its category: renaming goes through Frappe's rename, so every
link follows. Statuses are turned off, never deleted, here. Each kind of status is one `Kind`; the rules are shared.
"""

from collections.abc import Callable
from dataclasses import dataclass

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_datetime
from frappe.utils.messages import clear_last_message

from vecto.services import settings
from vecto.services.load_edit import _check_value, _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.record_edit import _same


@dataclass(frozen=True)
class Kind:
	doctype: str  # the status DocType
	fields: tuple[str, ...]  # editable fields, status_name first
	categories: tuple[str, ...]  # the fixed categories, in screen order
	used_by: str  # the DocType whose `status` links here
	count_key: str  # the key the list counts users under ("loads", "bills")
	title: Callable[[], str]  # "Load Statuses", translated when called
	follow_note: Callable[[int], str]  # what a rename moves: "3 loads move to the new name…"
	order_note: Callable[[], str]  # what a new order changes


def statuses(kind: Kind) -> dict:
	"""Every status in category order, then sequence: {statuses: [{name, ...fields, modified, <count_key>, in_use}],
	categories, can_edit}. The count is how many records have that status now, over every record: it goes only to
	those who may change statuses (TMS Admin, System Manager), who read every record anyway. Others get None and
	in_use false, so a user who sees some records learns nothing about the rest."""
	if not frappe.has_permission(kind.doctype, "read"):
		frappe.throw(_("You can't read {0}.").format(kind.title()), frappe.PermissionError)
	rows = frappe.get_list(
		kind.doctype,
		fields=["name", "modified", *kind.fields],
		order_by="sequence asc, status_name asc",
		limit_page_length=0,
	)
	editor = can_edit(kind)
	used = _used(kind, [r.name for r in rows]) if editor else {}
	order = {c: i for i, c in enumerate(kind.categories)}
	rows.sort(key=lambda r: (order.get(r.category, len(order)), cint(r.sequence), r.status_name))
	return {
		"statuses": [
			{
				**r,
				"modified": cstr(r.modified),
				kind.count_key: used.get(r.name, 0) if editor else None,
				"in_use": r.name in used,
			}
			for r in rows
		],
		"categories": list(kind.categories),
		"can_edit": editor,
	}


def can_edit(kind: Kind) -> bool:
	return settings.can_manage() and bool(frappe.has_permission(kind.doctype, "write"))


def _not_permitted(kind: Kind) -> dict:
	return _error(
		"NOT_PERMITTED",
		_("You can't change {0}.").format(kind.title()),
		_("Ask a TMS Admin or System Manager."),
	)


def save(
	kind: Kind, status: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True
) -> dict:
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
	if not (settings.can_manage() and frappe.has_permission(kind.doctype, ptype)):
		result["errors"] = [_not_permitted(kind)]
		return result
	if status and not frappe.db.exists(kind.doctype, status):
		result["errors"] = [_error("NOT_FOUND", _("{0} {1} not found.").format(_(kind.doctype), status))]
		return result
	values = dict(values or {})
	doc = frappe.get_doc(kind.doctype, status) if status else frappe.new_doc(kind.doctype)
	if status:
		result["modified"] = cstr(doc.modified)
		if modified and get_datetime(modified) != get_datetime(doc.modified):
			result["errors"] = [
				_error(
					"RECORD_CHANGED",
					_("{0} was changed by someone else after you opened it.").format(status),
					_("Reload {0}, then make your change again.").format(kind.title()),
				)
			]
			return result
	errors = _check(kind, doc, values, creating=not status)
	if errors:
		result["errors"] = errors
		return result

	new_name = cstr(values.pop("status_name", None) or "").strip() or doc.status_name
	renaming = bool(status) and new_name != status
	diff = []
	if renaming:
		diff.append(field_change(kind.doctype, status, "status_name", status, new_name))
	elif not status:
		doc.status_name = new_name
		if not values.get("sequence"):  # a new status goes last unless given a place
			values["sequence"] = (
				cint(frappe.get_all(kind.doctype, fields=[{"MAX": "sequence", "as": "top"}])[0].top) + 1
			)
		diff.append(field_change(kind.doctype, None, "added", None, new_name))
	for field in kind.fields[1:]:
		if field not in values:
			continue
		if status and _same(doc.meta, field, doc.get(field), values[field]):
			continue
		# A new status lists every value it is created with (a new document already holds defaults, such as the
		# first category): the preview shows its category and whether it becomes the default.
		before = doc.get(field) if status else None
		diff.append(field_change(kind.doctype, status or None, field, before, values[field]))
		doc.set(field, values[field])
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	count = _used(kind, [status]).get(status, 0) if renaming else 0
	result["preview"] = preview(changes=diff, notifications=[kind.follow_note(count)] if count else [])

	mark = realtime_mark()
	frappe.db.savepoint("status_settings_save")
	try:
		doc.insert() if not status else doc.save()
		if renaming:
			# Frappe's rename updates every link: the records, their logs and rules that name the status.
			frappe.rename_doc(kind.doctype, status, new_name, force=False, merge=False, show_alert=False)
	except frappe.ValidationError as e:
		rollback_quietly("status_settings_save", mark)
		clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The status couldn't be saved."))]
		return result
	if dry_run:
		rollback_quietly("status_settings_save", mark)
		result["ok"] = True
		return result
	name = new_name if (renaming or not status) else status
	result.update(ok=True, status=name, modified=cstr(frappe.db.get_value(kind.doctype, name, "modified")))
	return result


def reorder(kind: Kind, order: list[str], *, dry_run: bool = True) -> dict:
	"""Put the statuses in a new order. `order` names every status once. A status moves only within its category:
	each category hands its own sequence numbers, lowest first, to its statuses in the new order, so the category
	order never changes. Returns {ok, dry_run, replayed, changed, preview, errors}."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"changed": [],
		"preview": None,
		"errors": [],
	}
	if not can_edit(kind):
		result["errors"] = [_not_permitted(kind)]
		return result
	rows = frappe.get_all(kind.doctype, fields=["name", "category", "sequence"], limit_page_length=0)
	order = [cstr(n) for n in (order or [])]
	if len(order) != len(set(order)) or set(order) != {r.name for r in rows}:
		result["errors"] = [
			_error(
				"INVALID_ORDER",
				_("The order must name every status once."),
				_("Reload {0}: one may have been added or renamed since.").format(kind.title()),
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
			field_change(kind.doctype, r.name, "sequence", cint(r.sequence), new_sequence[r.name])
			for r in changed
		],
		notifications=[kind.order_note()],
	)
	mark = realtime_mark()
	frappe.db.savepoint("status_settings_reorder")
	try:
		for r in changed:
			doc = frappe.get_doc(kind.doctype, r.name)
			doc.sequence = new_sequence[r.name]
			doc.save()
	except frappe.ValidationError as e:
		rollback_quietly("status_settings_reorder", mark)
		clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The order couldn't be saved."))]
		return result
	if dry_run:
		rollback_quietly("status_settings_reorder", mark)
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


def _check(kind: Kind, doc, values: dict, *, creating: bool) -> list[dict]:
	meta = frappe.get_meta(kind.doctype)
	errors = [
		_error("FIELD_NOT_EDITABLE", _("{0} can't be changed here.").format(f), field=f)
		for f in values
		if f not in kind.fields
	]
	if errors:
		return errors
	name = cstr(values.get("status_name", doc.status_name) or "").strip()
	if not name:
		return [_error("REQUIRED", _("Status Name is required."), field="status_name")]
	if name != doc.name and frappe.db.exists(kind.doctype, name):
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
		and _used(kind, [doc.name]).get(doc.name)
	):
		errors.append(
			_error(
				"CATEGORY_IN_USE",
				_("{0} is in use, so its category stays {1}.").format(doc.name, doc.category),
				_("Rename it, turn it off, or add a new status in {0}.").format(values["category"]),
				field="category",
			)
		)
	return errors


def keep_one_active(doctype: str, name: str, category: str) -> None:
	"""A category keeps one active status: a record moving into it takes its first active one. Called when `name`
	leaves the category's active statuses (turned off, moved or deleted), from Settings, Desk or REST alike.

	Every status of the category is locked in name order with a locking read, so two people turning off its last two
	statuses at once are served one after the other, and the second sees the first's change."""
	table = frappe.qb.DocType(doctype)
	rows = (
		frappe.qb.from_(table)
		.select(table.name, table.is_active)
		.where(table.category == category)
		.orderby(table.name)
		.for_update()
		.run(as_dict=True)
	)
	if not any(r.is_active and r.name != name for r in rows):
		frappe.throw(_("{0} is the last active status in category {1}.").format(name, category))


def other_default(doctype: str, name: str, category: str) -> str | None:
	"""Another default of the category, read with the category's statuses locked in name order (as keep_one_active
	does), so two people marking two statuses default at once are served one after the other."""
	table = frappe.qb.DocType(doctype)
	rows = (
		frappe.qb.from_(table)
		.select(table.name, table.is_default_for_category)
		.where(table.category == category)
		.orderby(table.name)
		.for_update()
		.run(as_dict=True)
	)
	return next((r.name for r in rows if r.is_default_for_category and r.name != name), None)


def refuse_merge(doctype: str, merge: bool) -> None:
	"""Statuses are renamed, never merged: a merge rewrites every linked record to another status, possibly in another
	category, without the checks a status change runs."""
	if merge:
		frappe.throw(
			_("{0} records can't be merged. Rename the status, or turn it off and add another.").format(
				_(doctype)
			)
		)


def _used(kind: Kind, names: list[str]) -> dict:
	"""{status: records with it}, over every record: whether a status is in use doesn't depend on who asks."""
	names = [n for n in names if n]
	if not names:
		return {}
	rows = frappe.get_all(
		kind.used_by,
		filters={"status": ["in", names]},
		fields=["status", {"COUNT": "name", "as": "used"}],
		group_by="status",
	)  # counts only, no record data: the in-use rule must see records the admin can't read
	return {r.status: cint(r.used) for r in rows}
