# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Role layout tools (brief 0037): Settings: Layouts and Locks. A user's own layout stays in `vecto.api.layout`
(UI state); the App and Role layouts an admin sets are configuration, previewed like any write."""

import frappe
from frappe.utils import sbool

from vecto.exceptions import VectoError
from vecto.mcp.registry import vecto_tool
from vecto.services import layout


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def get(page: str = "shell", scope: str = "Role", role: str | None = None) -> dict:
	"""READ: the layout a role (or every user, scope App) starts from on a page: each setting's value, whether the
	role locks it, the role's priority, and how many users of the role have their own layout.

	Use to answer "does the sidebar start collapsed for Dispatchers?" or "can users change the Vecto AI panel?".
	A layout never grants or hides data.

	Args:
		page: Layout page; shell is the sidebar and Vecto AI panel.
		scope: App or Role.
		role: The Frappe role, when scope is Role.

	Returns:
		{page, scope, role, priority, modified, settings: [{path, label, value, locked}], own_layouts, can_edit}.
		Errors: INVALID_PAGE, INVALID_SCOPE, ROLE_NOT_FOUND.
	"""
	try:
		return layout.admin_view(page, scope, role)
	except VectoError as e:
		frappe.throw(f"{e.code}: {e.message}", frappe.ValidationError)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	values: dict | str,
	page: str = "shell",
	scope: str = "Role",
	role: str | None = None,
	locks: list | str | None = None,
	priority: int | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: set the values a role (or everyone, scope App) starts from, and the settings the role locks. TMS Admin
	or System Manager only.

	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key. A locked setting always uses the role's value: users' own values there are ignored.

	Args:
		values: {path: true or false} for the paths vecto.api.role_layout.get lists.
		page: Layout page; shell is the sidebar and Vecto AI panel.
		scope: App or Role.
		role: The Frappe role, when scope is Role.
		locks: The paths the role locks (the full list). Role scope only.
		priority: When a user has several roles, the role layout with the highest priority applies.
		modified: `modified` from get. If the layout changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, layout (as get, after a commit), preview: {changes, notifications}, errors}. Codes:
		NOT_PERMITTED, INVALID_PAGE, INVALID_SCOPE, ROLE_NOT_FOUND, FIELD_NOT_EDITABLE, RECORD_CHANGED, NO_CHANGE,
		VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	values = frappe.parse_json(values) if isinstance(values, str) else values
	locks = frappe.parse_json(locks) if isinstance(locks, str) else locks
	return layout.save_admin_layout(
		page,
		scope,
		role,
		values,
		locks=locks,
		priority=priority,
		modified=modified,
		dry_run=sbool(dry_run),
	)
