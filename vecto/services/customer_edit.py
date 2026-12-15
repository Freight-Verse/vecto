# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Create and edit customers (brief 0021): one rule set for the SPA, MCP and chat.

Contacts and shipping addresses are sent as the full new list, like a load's stops. Credit limit and payment
terms belong to finance (`customer.can_edit_credit`); everything else follows Shipper write permission. The
registry runs commits once per idempotency key (ADR-0003); this module previews and applies.
"""

import frappe
from frappe import _
from frappe.utils import cstr, flt, get_datetime, get_url_to_form
from frappe.utils.messages import clear_last_message

from vecto.services.customer import can_edit_credit
from vecto.services.load_edit import _check_value, _error
from vecto.services.preview import field_change, preview

DETAIL_FIELDS = (
	"shipper_name",
	"customer_code",
	"phone",
	"email",
	"billing_address_line_1",
	"billing_city",
	"billing_state",
	"billing_zip",
	"erpnext_customer",
	"portal_user",
	"credit_limit",
	"payment_terms",
)
FINANCE_FIELDS = ("credit_limit", "payment_terms")
TABLES = {
	"contacts": ("Shipper Contact Detail", ("contact_name", "phone", "email", "role")),
	"shipping_addresses": (
		"Shipper Address Detail",
		("label", "address_line_1", "city", "state", "zip", "is_default"),
	),
}


def create_customer(values: dict, *, dry_run: bool = True) -> dict:
	"""Preview (dry run) or create a customer. Returns {ok, dry_run, replayed, customer, url, preview, errors}."""
	if not frappe.has_permission("Shipper", "create"):
		raise frappe.PermissionError(_("Not permitted to create customers"))
	doc = frappe.new_doc("Shipper")
	result = _result(None, dry_run)
	errors = _check(doc, values or {}, None, creating=True)
	if errors:
		result["errors"] = errors
		return result
	result["preview"] = preview(changes=_apply(doc, values))
	return _save(doc, result, dry_run, insert=True)


def update_customer(name: str, changes: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Preview (dry run) or apply changes. Returns {ok, dry_run, replayed, customer, modified, url, preview, errors}."""
	if not frappe.db.exists("Shipper", name):
		raise frappe.DoesNotExistError(_("Customer {0} not found").format(name))
	if not frappe.has_permission("Shipper", "write", name):
		raise frappe.PermissionError(_("Not permitted to edit customer {0}").format(name))
	doc = frappe.get_doc("Shipper", name)
	result = _result(doc, dry_run)
	errors = _check(doc, changes or {}, modified)
	if errors:
		result["errors"] = errors
		return result
	diff = _apply(doc, changes)
	result["preview"] = preview(changes=diff)
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change: the values match the customer."))]
		return result
	return _save(doc, result, dry_run)


def _result(doc, dry_run: bool) -> dict:
	return {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"customer": doc.name if doc else None,
		"modified": cstr(doc.modified) if doc else None,
		"url": get_url_to_form("Shipper", doc.name) if doc else None,
		"preview": None,
		"errors": [],
	}


def _check(doc, changes: dict, modified: str | None, creating: bool = False) -> list[dict]:
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		return [
			_error(
				"CUSTOMER_CHANGED",
				_("{0} was changed by someone else after you opened it.").format(doc.shipper_name),
				_("Reload the customer, then apply your changes again."),
			)
		]
	errors = [
		_error("FIELD_NOT_EDITABLE", _("{0} can't be edited here.").format(field), field=field)
		for field in changes
		if field not in DETAIL_FIELDS and field not in TABLES
	]
	finance = can_edit_credit()
	for field in FINANCE_FIELDS:
		if field in changes and not finance and not _same(doc.meta, field, doc.get(field), changes[field]):
			errors.append(
				_error(
					"NOT_PERMITTED_FIELD",
					_("Only finance can change {0}.").format(_(frappe.get_meta("Shipper").get_label(field))),
					_("Ask someone with TMS Finance to change it."),
					field=field,
				)
			)
	if errors:
		return errors

	meta = frappe.get_meta("Shipper")
	for field in DETAIL_FIELDS:
		if field in changes or (creating and meta.get_field(field).reqd):
			errors += _check_value(meta, field, changes.get(field), field)
	if changes.get("credit_limit") not in (None, ""):
		try:
			if float(changes["credit_limit"]) < 0:
				raise ValueError
		except TypeError, ValueError:
			errors.append(
				_error(
					"INVALID_NUMBER", _("Credit Limit: enter an amount, like 50000."), field="credit_limit"
				)
			)
	for table, (child, _fields) in TABLES.items():
		if table in changes:
			errors += _check_rows(doc, table, child, changes[table])
	return errors


def _check_rows(doc, table: str, child: str, rows) -> list[dict]:
	if not isinstance(rows, list):
		return [_error("INVALID_ROWS", _("{0} must be a list.").format(table), field=table)]
	existing = {row.name: row for row in doc.get(table)}
	meta = frappe.get_meta(child)
	errors, defaults = [], 0
	for i, row in enumerate(rows, start=1):
		path = f"{table}.{i}"
		if row.get("name") and row["name"] not in existing:
			errors.append(_error("ROW_NOT_FOUND", _("Row {0} isn't on this customer.").format(i), field=path))
			continue
		stored = existing.get(row.get("name")) or {}
		# A kept row keeps its stored default flag unless the request sends one.
		defaults += 1 if (row["is_default"] if "is_default" in row else stored.get("is_default")) else 0
		for field in TABLES[table][1]:
			df = meta.get_field(field)
			# A kept row may send only what changed; the stored value counts for the rest.
			if df.reqd and not (row[field] if field in row else stored.get(field)):
				errors.append(
					_error("REQUIRED", _("Row {0}: {1} is required.").format(i, _(df.label)), field=path)
				)
	if table == "shipping_addresses" and defaults > 1:
		errors.append(
			_error("DEFAULT_ADDRESS", _("Only one shipping address can be the default."), field=table)
		)
	return errors


def _apply(doc, changes: dict) -> list[dict]:
	"""Set the changes on `doc` and return what differs, as preview changes."""
	diff = []
	for field in DETAIL_FIELDS:
		if field in changes and not _same(doc.meta, field, doc.get(field), changes[field]):
			diff.append(field_change("Shipper", doc.name, field, doc.get(field), changes[field]))
			doc.set(field, changes[field])
	for table, (child, fields) in TABLES.items():
		if table in changes:
			diff += _apply_rows(doc, table, child, fields, changes[table])
	return diff


def _apply_rows(doc, table: str, child: str, fields: tuple, rows: list[dict]) -> list[dict]:
	"""Rows with a `name` are kept and updated, rows without one are added, rows left out are removed."""
	before = {row.name: row for row in doc.get(table)}
	diff, kept = [], []
	for row_values in rows:
		row = before.get(row_values.get("name")) if row_values.get("name") else None
		if row is None:
			row = frappe.new_doc(child, parent_doc=doc, parentfield=table)
			diff.append(field_change(child, None, "added", None, _row_label(table, row_values)))
		for field in fields:
			if field in row_values and not _same(row.meta, field, row.get(field), row_values[field]):
				if not row.is_new():
					diff.append(field_change(child, row.name, field, row.get(field), row_values[field]))
				row.set(field, row_values[field])
		kept.append(row)
	names = {row.name for row in kept if not row.is_new()}
	for name, row in before.items():
		if name not in names:
			diff.append(field_change(child, name, "removed", _row_label(table, row), None))
	doc.set(table, kept)
	return diff


NUMERIC = ("Currency", "Float", "Int", "Check", "Percent")


def _same(meta, field: str, old, new) -> bool:
	"""Numbers compare by value (an unset limit is 0); text compares as text, so 001 and 1 differ."""
	df = meta.get_field(field)
	if df and df.fieldtype in NUMERIC:
		try:
			return flt(old) == flt(new)
		except TypeError, ValueError:
			return False
	return cstr(old) == cstr(new)


def _row_label(table: str, row) -> str | None:
	return row.get("contact_name") if table == "contacts" else row.get("address_line_1")


def _save(doc, result: dict, dry_run: bool, insert: bool = False) -> dict:
	"""Save inside a savepoint so every validation runs; a dry run then rolls back."""
	frappe.db.savepoint("customer_edit")
	try:
		doc.insert() if insert else doc.save()
	except frappe.ValidationError as e:
		frappe.db.rollback(save_point="customer_edit")
		clear_last_message()  # the error goes back in `errors`, not as a server message
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The customer couldn't be saved."))]
		return result
	if dry_run:
		frappe.db.rollback(save_point="customer_edit")
		result["ok"] = True
		return result
	result.update(
		ok=True, customer=doc.name, modified=cstr(doc.modified), url=get_url_to_form("Shipper", doc.name)
	)
	return result
