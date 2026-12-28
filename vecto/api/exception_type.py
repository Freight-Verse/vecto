# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Exception Type tools (brief 0042 part 2): the kinds of exceptions, each with its fixed rule. Thin: the rules are in vecto.services.exceptions."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import exceptions


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search() -> dict:
	"""READ: every Exception Type: the kinds of exceptions, each with its fixed rule (ADR-0006: rename freely; Vecto uses the fixed value).

	Use it to list or pick one. Not for exceptions themselves (use vecto_exception_search).

	Returns:
		{items: [{name, rule, severity, color, act_within_minutes, is_active, sequence, modified}], can_edit,
		options: {rule, severity, color}} (the values a save accepts; an empty color takes the severity's).
	"""
	if not frappe.has_permission("Exception Type", "read"):
		raise frappe.PermissionError
	return {
		"items": exceptions.types(),
		"can_edit": bool(frappe.has_permission("Exception Type", "write")),
		"options": exceptions.vocab_options("Exception Type"),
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
	"""WRITE: create a Exception Type, or change one (a new name renames it). TMS Admins only.

	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		values: {exception_type_name, rule (late_pickup, late_delivery, missed_appointment, check_call_overdue, carrier_fell_off, detention, pod_missing, manual), severity (Critical, Warning, Info), color (Blue, Cyan, Green, Yellow, Orange, Red, Pink, Purple, Gray), act_within_minutes (0 to 10080), sequence, is_active}. On a change, only the fields sent change.
		name: The one to change; leave out to create.
		modified: Its `modified` as read, to refuse a change made since.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, name, errors}. Codes: NOT_PERMITTED, NOT_FOUND, RECORD_CHANGED, REQUIRED,
		INVALID_VALUE, DUPLICATE, NO_CHANGE, VALIDATION.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return exceptions.save_vocab(
		"Exception Type", name, values or {}, modified=modified, dry_run=sbool(dry_run)
	)
