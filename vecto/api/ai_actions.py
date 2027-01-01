# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Vecto AI suggested action tools (brief 0051): the chat's ready questions, Settings → Suggested Actions, REST,
/api/v2/mcp and the chat. Thin adapters over `services.ai_actions`."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import ai_actions


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def for_page(page: str | None = None, record: str | None = None) -> dict:
	"""READ: the suggested actions the chat offers on a page, for the caller's roles.

	Use to show ready questions on a page. An action whose {record} or {customer} the page can't fill, or whose
	Only When doesn't match the open load's status category, is left out. Ask actions read; Change actions ask for
	a change, which the chat only previews until the person confirms. For the full list to edit, use
	vecto.api.ai_actions.overview.

	Args:
		page: The page id: home, loads, load, quotes, carriers, carrier, customers, customer, facilities, facility,
			freight-bills, exceptions, claims or shipments. Defaults to home.
		record: The open record on a record page (a load's number or ID, a carrier's ID…).

	Returns:
		{actions: [{name, label, prompt, kind (Ask, Change), send (Send, Fill In)}], can_manage, load}. The prompt
		still holds {record}, {view} and {customer}, which the caller fills in. `load` is the open load's ID when an
		action depends on its status category (Only When), so a caller can ask again when that load changes; else null.
	"""
	return ai_actions.for_page(page, record)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def overview() -> dict:
	"""READ: every suggested action, for Settings → Suggested Actions. TMS Admin or System Manager only.

	Use to review or edit what the chat offers on each page. For what one person sees on a page, use
	vecto.api.ai_actions.for_page.

	Returns:
		{actions: [{name, label, prompt, page, only_when, kind, send, roles, sort_order, active, vecto_default,
		modified}], pages: [{id, label}], categories, kinds, sends, placeholders, roles, can_edit}. vecto_default
		marks Vecto's own actions: they are turned off, not deleted.
	"""
	return ai_actions.overview()


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	values: dict | str,
	action: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: add a suggested action or change one. TMS Admin or System Manager only.

	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and
	an idempotency_key. People see the change the next time they open the chat.

	Args:
		values: Any of label, prompt (may use {record}, {view}, {customer}), page (a page id or any), only_when (a
			load status category; Load Form only), kind (Ask, Change), send (Send, Fill In), roles (role names;
			empty: everyone who can chat), sort_order, active. Adding needs label, prompt and page.
		action: The action to change. Leave out to add one.
		modified: The action's `modified` from vecto.api.ai_actions.overview. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, action, modified, sort_order (a new action's place: send it back in values on the
		confirm), preview: {changes, notifications}, errors}. Codes: NOT_PERMITTED,
		NOT_FOUND, RECORD_CHANGED, FIELD_NOT_EDITABLE, REQUIRED, INVALID_OPTION, UNKNOWN_PLACEHOLDER,
		PLACEHOLDER_NOT_ON_PAGE, ONLY_WHEN_NOT_ON_PAGE, NO_CHANGE, VALIDATION, IDEMPOTENCY_CONFLICT,
		IDEMPOTENCY_KEY_REQUIRED.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return ai_actions.save(action, values, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def reorder(
	page: str,
	order: list | str,
	version: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: put one page's suggested actions in a new order. TMS Admin or System Manager only.

	Call with dry_run=true first and show which actions move; after the user confirms, call again with
	dry_run=false, the preview's version and an idempotency_key.

	Args:
		page: The page id whose actions move (any for those on every page).
		order: Every action name of that page once, in the new order.
		version: On the dry run, the page's version from vecto.api.ai_actions.overview (`versions`); required when
			dry_run is false: the `version` the dry run returned. If another admin changed this page's actions since,
			nothing moves (RECORD_CHANGED) and the caller reloads.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, changed: [action], version, preview: {changes, notifications}, errors}. Codes:
		NOT_PERMITTED, INVALID_OPTION, RECORD_CHANGED, INVALID_ORDER, NO_CHANGE, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	if isinstance(order, str):
		order = frappe.parse_json(order)
	return ai_actions.reorder(page, order, version=version, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True, destructive=True)
def delete(
	action: str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: delete a suggested action a TMS Admin added. TMS Admin or System Manager only.

	Vecto's own actions can't be deleted (VECTO_DEFAULT): turn them off with vecto.api.ai_actions.save
	(active false). Call with dry_run=true first; after the user confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		action: The action to delete.
		modified: The action's `modified` from the preview (or when it was opened). If it changed since, nothing
			is deleted (RECORD_CHANGED).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, action, modified, preview: {changes, notifications}, errors}. Codes: NOT_PERMITTED,
		NOT_FOUND, RECORD_CHANGED, VECTO_DEFAULT, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return ai_actions.delete(action, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def reset_defaults(
	version: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: put Vecto's own suggested actions back as shipped. TMS Admin or System Manager only.

	Restores each Vecto action's label, question, page, Only When, kind, When Clicked, roles (none), order and
	Active, and adds any missing. Actions a TMS Admin added stay. Call with dry_run=true first and show the
	changes; after the user confirms, call again with dry_run=false, the preview's version and an idempotency_key.

	Args:
		version: Required when dry_run is false: the `version` the dry run returned. If another admin changed one of
			Vecto's actions since, nothing is reset (RECORD_CHANGED) and the caller previews again.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, changed: [action], version, preview: {changes, notifications}, errors}. Codes:
		NOT_PERMITTED, RECORD_CHANGED, NO_CHANGE, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return ai_actions.reset_defaults(version=version, dry_run=sbool(dry_run))
