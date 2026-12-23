# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Status Transition rule tools (brief 0034): REST, /api/v2/mcp and the chat. Thin adapters over
`services.transition_rules`."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import transition_rules


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(to_status: str | None = None, limit: int = 20, cursor: str | None = None) -> dict:
	"""READ: the rules for moving loads between statuses: who may make a move and what the load needs first.

	Use to explain why a status change is refused or what it will ask for, or before changing a rule. A move with no
	rule follows the fixed category order alone. One rule applies to a move: a customer's, then a load type's, then
	one for all loads; an exact From Status before an empty one (any status).

	Args:
		to_status: Only rules into this Load Status.
		limit: 1-50, default 20.
		cursor: next_cursor from the previous page.

	Returns:
		{rules: [{name, from_status (null: any), to_status, customer, load_type, is_active, requires_reason, roles
		(empty: anyone who can edit the load), fields: [{fieldname, label}] (must be filled), missing: [What's
		Missing codes that refuse the move], description, modified}], next_cursor}. Errors: INVALID_LIMIT,
		INVALID_CURSOR.
	"""
	return transition_rules.list_rules(to_status=to_status, limit=limit, cursor=cursor)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def get(rule: str) -> dict:
	"""READ: one transition rule, as in vecto.api.transition_rule.search.

	Args:
		rule: The rule's ID.

	Returns:
		The rule. Errors: RULE_NOT_FOUND.
	"""
	return transition_rules.get_rule(rule)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	rule: dict | str,
	name: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: create a transition rule, or change one when `name` is given. TMS Admin or System Manager only.

	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key. A rule only adds limits: it can't allow a move the fixed category order forbids. Vecto's own
	moves (a tender accepted, rejected or expired; an invoice) skip roles and reasons but still need the fields and
	are still refused by the missing items.

	Args:
		rule: {from_status?, to_status, customer?, load_type? (FTL, LTL or Partial), is_active?, requires_reason?,
			roles? [Role names], fields? [Load Order fieldnames: shipper, po_number, commodity, equipment_type, weight,
			pieces, sell_rate, buy_rate, assigned_carrier, assigned_driver, assigned_vehicle, trailer_number,
			dispatcher, pod_received], missing? [What's Missing codes, e.g. NO_POD, NO_BUY_RATE], description?}.
			Omitted keys keep their value; an empty from_status means any status.
		name: The rule's ID, to change it; omit to create one.
		modified: The rule's `modified` from search or get. If it changed since, nothing is written (RULE_CHANGED).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, rule (after a commit), preview: {changes: [{doctype, name, field, from, to}]},
		errors}. Codes: RULE_NOT_FOUND, NOT_PERMITTED, RULE_CHANGED, SAME_STATUS, STATUS_NOT_FOUND, MOVE_NOT_ALLOWED,
		DUPLICATE_RULE, INVALID_FIELD, INVALID_MISSING, INVALID_VALUE, NO_CHANGE, IDEMPOTENCY_CONFLICT,
		IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	if isinstance(rule, str):
		rule = frappe.parse_json(rule)
	return transition_rules.save_rule(rule or {}, name=name, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, destructive=True, idempotent=True)
def delete(rule: str, dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: delete a transition rule. TMS Admin or System Manager only. Loads then follow the next most specific
	rule for that move, or the category order alone. Preview with dry_run=true; commit with an idempotency_key.

	Args:
		rule: The rule's ID.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview: {changes}, errors}. Codes: RULE_NOT_FOUND, NOT_PERMITTED,
		IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	return transition_rules.delete_rule(rule, dry_run=sbool(dry_run))
