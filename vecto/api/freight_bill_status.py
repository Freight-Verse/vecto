# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Freight Bill Status tools (brief 0040): Settings: Freight Bill Statuses, REST, /api/v2/mcp and the chat. Thin adapters over
`services.freight_bill_status`."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import freight_bill_status


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search() -> dict:
	"""READ: every freight bill status with its fixed category, color, order and how many bills have it now.

	Use to answer "which freight bill statuses do we have?" or "is On Hold in use?". Rules read the category
	(Received, Disputed, Approved, Posted, Cancelled), never the name. For load statuses use
	vecto.api.load_status.search.

	Returns:
		{statuses: [{name, status_name, category, color, sequence, is_default_for_category, is_active, modified,
		bills, in_use}], categories, can_edit}.
	"""
	return freight_bill_status.statuses()


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	values: dict | str,
	status: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: add a freight bill status, or rename or change one. TMS Admin or System Manager only.

	Call with dry_run=true first and show the preview (a rename says how many bills follow it); after the user
	confirms, call again with dry_run=false and an idempotency_key. A status that bills use keeps its category:
	rename it, turn it off or add a new one. Statuses are turned off (is_active false), never deleted.

	Args:
		values: Any of status_name (a new name renames), category (required when adding: Received, Disputed,
			Approved, Posted, Cancelled), color (Blue, Cyan, Green, Yellow, Orange, Red, Pink, Purple, Gray), sequence,
			is_default_for_category, is_active.
		status: The Freight Bill Status to change. Leave out to add one.
		modified: The status's `modified` from vecto.api.freight_bill_status.search. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, status, modified, preview: {changes, notifications}, errors}. Codes: NOT_PERMITTED,
		NOT_FOUND, RECORD_CHANGED, FIELD_NOT_EDITABLE, REQUIRED, DUPLICATE, INVALID_OPTION, CATEGORY_IN_USE,
		NO_CHANGE, VALIDATION (for example a second default in a category, or turning off a category's last active
		status), IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return freight_bill_status.save(status, values, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def reorder(
	order: list | str,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: put the freight bill statuses in a new order. TMS Admin or System Manager only.

	A status moves only within its category: each category's sequence numbers go to its statuses in the new order,
	so categories keep their place. Call with dry_run=true first and show which statuses change sequence; after the
	user confirms, call again with dry_run=false and an idempotency_key. Bills keep their status.

	Args:
		order: Every Freight Bill Status name once, in the new order (as vecto.api.freight_bill_status.search lists
			them, moved).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, changed: [status], preview: {changes, notifications}, errors}. Codes: NOT_PERMITTED,
		INVALID_ORDER (a status missing, unknown or twice), NO_CHANGE, VALIDATION, IDEMPOTENCY_CONFLICT,
		IDEMPOTENCY_KEY_REQUIRED.
	"""
	if isinstance(order, str):
		order = frappe.parse_json(order)
	return freight_bill_status.reorder(order, dry_run=sbool(dry_run))
