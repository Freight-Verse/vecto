# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""SPA layouts per App, Frappe Role and User (brief 0009).

A user's layout is the App layout, then the highest-priority layout among their roles, then their own row,
merged in that order. Objects merge key by key; any other value (lists included) replaces. A role layout can
lock dotted paths: user values at a locked path are dropped on save and ignored on read. Layouts are UI state
only; they never grant or hide data.
"""

import json
import re

import frappe
from frappe import _

from vecto.exceptions import VectoError

LAYOUT_VERSION = 1
MAX_LAYOUT_BYTES = 64 * 1024
PAGE_PATTERN = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
ADMIN_ROLES = {"System Manager", "TMS Admin"}

# Seeded on install and migrate when missing; admins edit the row afterwards (ADR-0006: not a fixture).
DEFAULT_APP_LAYOUTS = {
	"shell": {
		"version": LAYOUT_VERSION,
		"nav": {"collapsed": False},
		"chat": {"open": False, "fullScreen": False, "width": 384},
	},
}


# --- reading and saving -----------------------------------------------------------------------------


def get_layout(page: str, user: str | None = None) -> dict:
	"""Resolved layout for `user` (default: session user) on `page`.

	Returns {page, layout, locked_paths, locked_by, source}; locked_by is the role whose layout set the locks;
	source is the scope of the top row applied (User, Role,
	App) or None when no row exists.
	"""
	page = check_page(page)
	user = user or frappe.session.user
	layout, source = {}, None

	app_row = _row(layout_key("App", None, page))
	if app_row:
		layout, source = merge(layout, app_row["layout"]), "App"

	locked: list[str] = []
	locked_by = None
	role_row = _role_row(page, user)
	if role_row:
		layout, source = merge(layout, role_row["layout"]), "Role"
		locked = role_row["locks"]
		locked_by = role_row["role"] if locked else None

	user_row = _row(layout_key("User", user, page))
	if user_row:
		layout, source = merge(layout, strip_locked(user_row["layout"], locked)), "User"

	layout["version"] = LAYOUT_VERSION
	return {"page": page, "layout": layout, "locked_paths": locked, "locked_by": locked_by, "source": source}


def save_user_layout(page: str, layout: dict | str) -> dict:
	"""Store the session user's layout for `page` (locked paths removed) and return the resolved layout."""
	page = check_page(page)
	user = frappe.session.user
	data = parse_layout(layout)
	role_row = _role_row(page, user)
	data = strip_locked(data, role_row["locks"] if role_row else [])

	name = frappe.db.get_value("Vecto Layout", {"layout_key": layout_key("User", user, page)})
	if name:
		doc = frappe.get_doc("Vecto Layout", name)
		doc.layout_json = json.dumps(data)
		doc.save()
	else:
		frappe.get_doc(
			{
				"doctype": "Vecto Layout",
				"scope": "User",
				"user": user,
				"page": page,
				"layout_json": json.dumps(data),
			}
		).insert()
	return get_layout(page, user)


def reset_user_layout(page: str) -> dict:
	"""Delete the session user's layout for `page`; return the role (or App) layout."""
	page = check_page(page)
	user = frappe.session.user
	name = frappe.db.get_value("Vecto Layout", {"layout_key": layout_key("User", user, page)})
	if name:
		frappe.delete_doc("Vecto Layout", name)
	return get_layout(page, user)


def ensure_default_layouts() -> None:
	"""Insert the App layouts in DEFAULT_APP_LAYOUTS that are missing. Never overwrites an edited row."""
	if not frappe.db.exists("DocType", "Vecto Layout"):
		return
	for page, data in DEFAULT_APP_LAYOUTS.items():
		if frappe.db.exists("Vecto Layout", {"layout_key": layout_key("App", None, page)}):
			continue
		# Runs as Administrator from install/migrate hooks; ignore_permissions only for that context.
		frappe.get_doc(
			{"doctype": "Vecto Layout", "scope": "App", "page": page, "layout_json": json.dumps(data)}
		).insert(ignore_permissions=True)


# --- merge rules ------------------------------------------------------------------------------------


def merge(base: dict, top: dict) -> dict:
	"""Deep-merge `top` onto a copy of `base`. Objects merge; everything else, lists included, replaces."""
	out = dict(base)
	for key, value in top.items():
		if isinstance(value, dict) and isinstance(out.get(key), dict):
			out[key] = merge(out[key], value)
		else:
			out[key] = value
	return out


def strip_locked(data: dict, locked: list[str]) -> dict:
	"""Copy of `data` without values at locked paths, nor non-object values on the way to one."""
	out = json.loads(json.dumps(data))
	for path in locked:
		parts = path.split(".")
		node = out
		for part in parts[:-1]:
			child = node.get(part)
			if not isinstance(child, dict):
				node.pop(part, None)
				break
			node = child
		else:
			node.pop(parts[-1], None)
	return out


def has_path(data: dict, path: str) -> bool:
	node = data
	for part in path.split("."):
		if not isinstance(node, dict) or part not in node:
			return False
		node = node[part]
	return True


# --- validation -------------------------------------------------------------------------------------


def check_page(page: str | None) -> str:
	page = (page or "").strip()
	if not PAGE_PATTERN.match(page):
		raise VectoError(
			"INVALID_PAGE",
			f"Unknown layout page {page!r}",
			"Use a page key like shell: lowercase, digits, -.",
		)
	return page


def parse_layout(value: dict | str | None) -> dict:
	"""A layout as a dict, after checking JSON, version and size."""
	if isinstance(value, str):
		try:
			value = json.loads(value)
		except ValueError:
			raise VectoError("INVALID_LAYOUT", "Layout is not valid JSON") from None
	if not isinstance(value, dict):
		raise VectoError("INVALID_LAYOUT", "Layout must be a JSON object")
	if value.get("version") != LAYOUT_VERSION:
		raise VectoError(
			"LAYOUT_VERSION",
			f"Layout version must be {LAYOUT_VERSION}",
			f'Send {{"version": {LAYOUT_VERSION}, ...}}.',
		)
	if len(json.dumps(value)) > MAX_LAYOUT_BYTES:
		raise VectoError("LAYOUT_TOO_LARGE", f"Layout is larger than {MAX_LAYOUT_BYTES // 1024} KB")
	return value


def validate_row(doc) -> None:
	"""Shape checks for a Vecto Layout row, from any path (Desk, REST, MCP, service)."""
	user = frappe.session.user
	if not is_layout_admin(user) and (doc.scope != "User" or doc.user != user):
		frappe.throw(_("You can only change your own layout."), frappe.PermissionError)

	doc.page = (doc.page or "").strip()
	if not PAGE_PATTERN.match(doc.page):
		frappe.throw(_("Page must be a key like shell: lowercase letters, digits and dashes."))
	if doc.scope != "Role":
		doc.role, doc.priority = None, 0
		if doc.locks:
			frappe.throw(_("Only Role layouts can lock paths."))
	if doc.scope != "User":
		doc.user = None
	if doc.scope == "Role" and not doc.role:
		frappe.throw(_("Role is required for a Role layout."))
	if doc.scope == "User" and not doc.user:
		frappe.throw(_("User is required for a User layout."))

	try:
		data = parse_layout(doc.layout_json)
	except VectoError as e:
		frappe.throw(e.message)
	for lock in doc.locks or []:
		lock.path = (lock.path or "").strip()
		if not has_path(data, lock.path):
			frappe.throw(_("Locked path {0} is not in this layout.").format(lock.path))

	doc.layout_key = layout_key(doc.scope, doc.role or doc.user, doc.page)


def layout_key(scope: str, owner: str | None, page: str) -> str:
	"""Unique key per (scope, role or user, page); the DB enforces one row each."""
	return f"{scope}:{owner or ''}:{page}"


# --- permissions ------------------------------------------------------------------------------------


def is_layout_admin(user: str) -> bool:
	return user == "Administrator" or bool(ADMIN_ROLES & set(frappe.get_roles(user)))


def can_access(doc, ptype: str, user: str) -> bool:
	"""Non-admins read App and Role layouts and do anything with their own User layouts, nothing else."""
	if is_layout_admin(user):
		return True
	if doc.scope == "User":
		return doc.user == user
	return ptype == "read"


# --- rows -------------------------------------------------------------------------------------------


def _row(key: str) -> dict | None:
	# Service-level read for the session user's own resolution; App/Role rows are readable by every desk
	# user and the User row is looked up by the caller's own key, so no other user's data is reachable.
	rows = frappe.get_all(
		"Vecto Layout", filters={"layout_key": key}, fields=["name", "layout_json"], limit=1
	)
	return {"name": rows[0].name, "layout": _loads(rows[0].layout_json)} if rows else None


def _role_row(page: str, user: str) -> dict | None:
	"""The highest-priority Role layout among the user's roles, with its locked paths."""
	rows = frappe.get_all(
		"Vecto Layout",
		filters={"scope": "Role", "page": page, "role": ["in", frappe.get_roles(user)]},
		fields=["name", "role", "layout_json"],
		order_by="priority desc, modified desc",
		limit=1,
	)
	if not rows:
		return None
	locks = frappe.get_all(
		"Vecto Layout Lock", filters={"parent": rows[0].name, "parenttype": "Vecto Layout"}, pluck="path"
	)
	return {"name": rows[0].name, "role": rows[0].role, "layout": _loads(rows[0].layout_json), "locks": locks}


def _loads(value) -> dict:
	if isinstance(value, dict):
		return value
	try:
		data = json.loads(value or "{}")
	except ValueError:
		return {}
	return data if isinstance(data, dict) else {}
