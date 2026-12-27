# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Create and edit a master record with child tables, one rule set for every form (briefs 0021, 0022).

A `RecordSpec` names the DocType, the fields and child tables the tools may set, and the fields only some roles may
change. Child tables are sent as the full new list, like a load's stops: rows with a `name` are kept and updated, rows
without one are added, rows left out are removed. A dry run saves inside a savepoint so every validation runs, then
rolls back. The registry runs commits once per idempotency key (ADR-0003).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cstr, flt, get_datetime, get_url_to_form
from frappe.utils.messages import clear_last_message

from vecto.services.load_edit import _check_value, _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly

NUMERIC = ("Currency", "Float", "Int", "Check", "Percent")


@dataclass(frozen=True)
class Table:
	child: str
	fields: tuple[str, ...]
	label_field: str  # shown in the preview for an added or removed row
	single_default: str | None = None  # a Check field at most one row may set
	default_code: str = "DEFAULT_ROW"  # the error code when more than one row sets it


@dataclass(frozen=True)
class RecordSpec:
	doctype: str
	key: str  # the result's ID key: "customer", "carrier"
	noun: str  # for messages: "customer", "carrier"
	title_field: str
	fields: tuple[str, ...]
	tables: dict[str, Table] = field(default_factory=dict)
	restricted: tuple[str, ...] = ()  # fields only `may_restricted()` users may change
	may_restricted: Callable[[], bool] = lambda: True
	restricted_message: str = ""  # untranslated; "{0}" is the field label
	restricted_hint: str = ""
	conflict_code: str = "RECORD_CHANGED"
	signed: tuple[str, ...] = ()  # number fields that may be negative (coordinates)


def create(spec: RecordSpec, values: dict, *, dry_run: bool = True) -> dict:
	if not frappe.has_permission(spec.doctype, "create"):
		raise frappe.PermissionError(_("Not permitted to create a {0}").format(_(spec.noun)))
	doc = frappe.new_doc(spec.doctype)
	result = _result(spec, None, dry_run)
	errors = _check(spec, doc, values or {}, None, creating=True)
	if errors:
		result["errors"] = errors
		return result
	result["preview"] = preview(changes=_apply(spec, doc, values))
	return _save(spec, doc, result, dry_run, insert=True)


def update(
	spec: RecordSpec, name: str, changes: dict, *, modified: str | None = None, dry_run: bool = True
) -> dict:
	if not frappe.db.exists(spec.doctype, name):
		raise frappe.DoesNotExistError(_("{0} {1} not found").format(_(spec.noun).capitalize(), name))
	if not frappe.has_permission(spec.doctype, "write", name):
		raise frappe.PermissionError(_("Not permitted to edit {0} {1}").format(_(spec.noun), name))
	doc = frappe.get_doc(spec.doctype, name)
	result = _result(spec, doc, dry_run)
	errors = _check(spec, doc, changes or {}, modified)
	if errors:
		result["errors"] = errors
		return result
	diff = _apply(spec, doc, changes)
	result["preview"] = preview(changes=diff)
	if not diff:
		result["errors"] = [
			_error("NO_CHANGE", _("Nothing to change: the values match the {0}.").format(_(spec.noun)))
		]
		return result
	return _save(spec, doc, result, dry_run)


def check_restricted(spec: RecordSpec, doc) -> None:
	"""DocType validate: the restricted fields stay restricted when a record is saved without the tools (Desk, REST,
	MCP's generic tools)."""
	if spec.may_restricted():
		return
	before = doc.get_doc_before_save() or frappe.new_doc(spec.doctype)
	for name in spec.restricted:
		if not _same(doc.meta, name, before.get(name), doc.get(name)):
			frappe.throw(
				_(spec.restricted_message).format(_(doc.meta.get_label(name))),
				frappe.PermissionError,
				title="NOT_PERMITTED_FIELD",
			)


def check_saved(spec: RecordSpec, doc) -> None:
	"""DocType validate: the rules the tools apply also hold for a save through Desk, REST or MCP's generic tools.
	Restricted fields stay restricted; a changed amount isn't negative; a table keeps at most one default row."""
	check_restricted(spec, doc)
	before = doc.get_doc_before_save()
	for name in spec.fields:
		df = doc.meta.get_field(name)
		if not df or df.fieldtype not in ("Currency", "Float", "Int") or name in spec.signed:
			continue
		if flt(doc.get(name)) < 0 and (
			not before or not _same(doc.meta, name, before.get(name), doc.get(name))
		):
			frappe.throw(
				_("{0} can't be negative.").format(_(df.label)),
				frappe.ValidationError,
				title="INVALID_NUMBER",
			)
	for table, t in spec.tables.items():
		if t.single_default and sum(1 for row in doc.get(table) if row.get(t.single_default)) > 1:
			frappe.throw(
				_("Only one row of {0} can be the default.").format(_(doc.meta.get_label(table))),
				frappe.ValidationError,
				title=t.default_code,
			)


def _result(spec: RecordSpec, doc, dry_run: bool) -> dict:
	return {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		spec.key: doc.name if doc else None,
		"modified": cstr(doc.modified) if doc else None,
		"url": get_url_to_form(spec.doctype, doc.name) if doc else None,
		"preview": None,
		"errors": [],
	}


def _check(spec: RecordSpec, doc, changes: dict, modified: str | None, creating: bool = False) -> list[dict]:
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		return [
			_error(
				spec.conflict_code,
				_("{0} was changed by someone else after you opened it.").format(doc.get(spec.title_field)),
				_("Reload the {0}, then apply your changes again.").format(_(spec.noun)),
			)
		]
	errors = [
		_error("FIELD_NOT_EDITABLE", _("{0} can't be edited here.").format(name), field=name)
		for name in changes
		if name not in spec.fields and name not in spec.tables
	]
	meta = frappe.get_meta(spec.doctype)
	if spec.restricted and not spec.may_restricted():
		for name in spec.restricted:
			if name in changes and not _same(meta, name, doc.get(name), changes[name]):
				errors.append(
					_error(
						"NOT_PERMITTED_FIELD",
						_(spec.restricted_message).format(_(meta.get_label(name))),
						_(spec.restricted_hint) if spec.restricted_hint else None,
						field=name,
					)
				)
	if errors:
		return errors

	for name in spec.fields:
		if name in changes or (creating and meta.get_field(name).reqd):
			errors += _check_value(meta, name, changes.get(name), name)
		df = meta.get_field(name)
		if (
			name in changes
			and df.fieldtype in ("Currency", "Float", "Int")
			and changes[name] not in (None, "")
			and name not in spec.signed
		):
			try:
				if float(changes[name]) < 0:
					raise ValueError
			except TypeError, ValueError:
				errors.append(
					_error(
						"INVALID_NUMBER",
						_("{0}: enter an amount, like 50000.").format(_(df.label)),
						field=name,
					)
				)
	for table, spec_table in spec.tables.items():
		if table in changes:
			errors += _check_rows(spec, doc, table, spec_table, changes[table])
	return errors


def _check_rows(spec: RecordSpec, doc, table: str, t: Table, rows) -> list[dict]:
	if not isinstance(rows, list):
		return [_error("INVALID_ROWS", _("{0} must be a list.").format(table), field=table)]
	existing = {row.name: row for row in doc.get(table)}
	meta = frappe.get_meta(t.child)
	errors, defaults = [], 0
	for i, row in enumerate(rows, start=1):
		path = f"{table}.{i}"
		if not isinstance(row, dict):
			errors.append(
				_error("INVALID_ROWS", _("Row {0} must be an object of fields.").format(i), field=path)
			)
			continue
		if row.get("name") and row["name"] not in existing:
			errors.append(
				_error("ROW_NOT_FOUND", _("Row {0} isn't on this {1}.").format(i, _(spec.noun)), field=path)
			)
			continue
		stored = existing.get(row.get("name")) or {}
		if t.single_default:
			# A kept row keeps its stored flag unless the request sends one.
			flag = row[t.single_default] if t.single_default in row else stored.get(t.single_default)
			defaults += 1 if flag else 0
		for name in t.fields:
			df = meta.get_field(name)
			value = row[name] if name in row else stored.get(name)
			# A kept row may send only what changed; the stored value counts for the rest.
			if df.reqd and not value:
				errors.append(
					_error("REQUIRED", _("Row {0}: {1} is required.").format(i, _(df.label)), field=path)
				)
			elif df.fieldtype == "Link" and value and not frappe.db.exists(df.options, value):
				errors.append(
					_error(
						"LINK_NOT_FOUND",
						_("Row {0}: {1} {2} not found.").format(i, _(df.options), value),
						field=path,
					)
				)
	if defaults > 1:
		errors.append(
			_error(
				t.default_code,
				_("Only one row of {0} can be the default.").format(_(doc.meta.get_label(table))),
				field=table,
			)
		)
	return errors


def _apply(spec: RecordSpec, doc, changes: dict) -> list[dict]:
	"""Set the changes on `doc` and return what differs, as preview changes."""
	diff = []
	for name in spec.fields:
		if name in changes and not _same(doc.meta, name, doc.get(name), changes[name]):
			diff.append(field_change(spec.doctype, doc.name, name, doc.get(name), changes[name]))
			doc.set(name, changes[name])
	for table, t in spec.tables.items():
		if table in changes:
			diff += _apply_rows(doc, table, t, changes[table])
	return diff


def _apply_rows(doc, table: str, t: Table, rows: list[dict]) -> list[dict]:
	before = {row.name: row for row in doc.get(table)}
	diff, kept = [], []
	for values in rows:
		row = before.get(values.get("name")) if values.get("name") else None
		if row is None:
			row = frappe.new_doc(t.child, parent_doc=doc, parentfield=table)
			diff.append(field_change(t.child, None, "added", None, values.get(t.label_field)))
		for name in t.fields:
			if name in values and not _same(row.meta, name, row.get(name), values[name]):
				if not row.is_new():
					diff.append(
						field_change(
							t.child, row.name, name, _shown(row.meta, name, row.get(name)), values[name]
						)
					)
				row.set(name, values[name])
		kept.append(row)
	names = {row.name for row in kept if not row.is_new()}
	for name, row in before.items():
		if name not in names:
			diff.append(field_change(t.child, name, "removed", row.get(t.label_field), None))
	doc.set(table, kept)
	return diff


def _same(meta, name: str, old, new) -> bool:
	"""Numbers compare by value (an unset amount is 0); times by the clock (06:00 is 06:00:00, and the database's
	timedelta); text compares as text, so 001 and 1 differ."""
	df = meta.get_field(name)
	if df and df.fieldtype == "Time":
		return _clock(old) == _clock(new)
	if df and df.fieldtype in NUMERIC:
		try:
			return flt(old) == flt(new)
		except TypeError, ValueError:
			return False
	return cstr(old) == cstr(new)


def _shown(meta, name: str, value):
	"""A stored value as the preview shows it: a time as HH:MM, not the database's timedelta."""
	df = meta.get_field(name)
	return _clock(value) if df and df.fieldtype == "Time" else value


def _clock(value) -> str | None:
	if value in (None, ""):
		return None
	if isinstance(value, timedelta):
		seconds = int(value.total_seconds()) % 86400
		return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}"
	text = cstr(value).strip()
	h, _sep, rest = text.partition(":")
	return f"{h.zfill(2)}:{rest[:2]}" if h.isdigit() else text


def _save(spec: RecordSpec, doc, result: dict, dry_run: bool, insert: bool = False) -> dict:
	mark = realtime_mark()
	frappe.db.savepoint("record_edit")
	try:
		doc.insert() if insert else doc.save()
	except frappe.ValidationError as e:
		rollback_quietly("record_edit", mark)
		clear_last_message()  # the error goes back in `errors`, not as a server message
		result["errors"] = [
			_error("VALIDATION", cstr(e) or _("The {0} couldn't be saved.").format(_(spec.noun)))
		]
		return result
	if dry_run:
		rollback_quietly("record_edit", mark)
		result["ok"] = True
		return result
	result.update(
		ok=True,
		**{spec.key: doc.name},
		modified=cstr(doc.modified),
		url=get_url_to_form(spec.doctype, doc.name),
	)
	return result
