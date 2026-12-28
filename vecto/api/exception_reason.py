# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Exception Reason tools (brief 0042 part 2): the reasons exceptions are resolved with, each with its fixed category. Thin: the rules are in vecto.services.exceptions."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import exceptions


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search() -> dict:
	"""READ: every Exception Reason: the reasons exceptions are resolved with, each with its fixed category (ADR-0006: rename freely; Vecto uses the fixed value).

	Use it to list or pick one. Not for exceptions themselves (use vecto_exception_search).

	Returns:
		{items: [{name, category, is_active, sequence, modified}], can_edit, options: {category}} (the values a save
		accepts; Cleared is the job's own and can't be picked to resolve).
	"""
	if not frappe.has_permission("Exception Reason", "read"):
		raise frappe.PermissionError
	return {
		"items": exceptions.reasons(),
		"can_edit": bool(frappe.has_permission("Exception Reason", "write")),
		"options": exceptions.vocab_options("Exception Reason"),
	}


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	values: dict | str,
	name: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: create a Exception Reason, or change one (a new name renames it). TMS Admins only.

	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		values: {reason_name, category (Carrier, Shipper, Receiver, Weather, Internal, Other, Cleared), sequence, is_active}. On a change, only the fields sent change.
		name: The one to change; leave out to create.
		modified: Its `modified` as read, to refuse a change made since.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, name, errors}. Codes: NOT_PERMITTED, NOT_FOUND, RECORD_CHANGED, REQUIRED,
		INVALID_VALUE, DUPLICATE, NO_CHANGE, VALIDATION, LAST_CLEARED (the only Cleared reason keeps
		its category).
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return exceptions.save_vocab(
		"Exception Reason", name, values or {}, modified=modified, dry_run=sbool(dry_run)
	)
