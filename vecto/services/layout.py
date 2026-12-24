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
from frappe.utils import cint, get_datetime

from vecto.exceptions import VectoError
from vecto.services.preview import realtime_mark, rollback_quietly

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


# --- Settings: Layouts and Locks (brief 0037) ----------------------------------------------------------------------
# The settings an admin sets per App or Role, by page: (dotted path, label). Values are on or off.
ADMIN_SETTINGS = {
	"shell": (
		("nav.collapsed", "Sidebar Collapsed"),
		("chat.open", "Vecto AI Open"),
		("chat.fullScreen", "Vecto AI Full Screen"),
	),
}


def admin_view(page: str, scope: str, role: str | None = None) -> dict:
	"""The App or one Role layout of `page` as the screen edits it: {page, scope, role, priority, modified, settings:
	[{path, label, value, locked}], own_layouts (users of the role with their own layout), can_edit}. A Role shows
	its own values where it sets them and the App's elsewhere."""
	if not frappe.has_permission("Vecto Layout", "read"):
		raise frappe.PermissionError(_("Not permitted to read layouts"))
	page, scope, role = _admin_args(page, scope, role)
	app = _row(layout_key("App", None, page))
	base = merge(DEFAULT_APP_LAYOUTS.get(page, {}), app["layout"] if app else {})
	row = _admin_row(page, scope, role)
	layout = merge(base, row["layout"]) if row and scope == "Role" else (row["layout"] if row else base)
	locks = set(row["locks"]) if row else set()
	return {
		"page": page,
		"scope": scope,
		"role": role,
		"priority": row["priority"] if row else 0,
		"modified": row["modified"] if row else None,
		"settings": [
			{"path": path, "label": _(label), "value": bool(_at(layout, path)), "locked": path in locks}
			for path, label in ADMIN_SETTINGS[page]
		],
		"own_layouts": _own_layouts(page, role) if scope == "Role" else None,
		"can_edit": is_layout_admin(frappe.session.user),
	}


def save_admin_layout(
	page: str,
	scope: str,
	role: str | None,
	values: dict,
	*,
	locks: list[str] | None = None,
	priority: int | None = None,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Set the App or a Role layout's values, and a Role's locks and priority, preview first. Returns {ok, dry_run,
	replayed, layout (admin_view after a commit), preview, errors}."""
	from vecto.services.load_edit import _error
	from vecto.services.preview import field_change, preview

	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"layout": None,
		"preview": None,
		"errors": [],
	}
	if not is_layout_admin(frappe.session.user):
		result["errors"] = [
			_error(
				"NOT_PERMITTED", _("You can't change role layouts."), _("Ask a TMS Admin or System Manager.")
			)
		]
		return result
	try:
		page, scope, role = _admin_args(page, scope, role)
	except VectoError as e:
		result["errors"] = [e.as_dict()]
		return result
	paths = {p for p, _label in ADMIN_SETTINGS[page]}
	values = values or {}
	locks = [] if scope == "App" else list(locks or [])
	unknown = [p for p in [*values, *locks] if p not in paths]
	if unknown:
		result["errors"] = [
			_error(
				"FIELD_NOT_EDITABLE",
				_("{0} isn't a layout setting here.").format(unknown[0]),
				field=unknown[0],
			)
		]
		return result
	view = admin_view(page, scope, role)
	if modified and view["modified"] and get_datetime(modified) != get_datetime(view["modified"]):
		result["errors"] = [
			_error(
				"RECORD_CHANGED",
				_("Someone changed this layout since you opened it."),
				_("Reload it and make your change again."),
			)
		]
		return result
	name = (role or _("App")) if scope == "Role" else _("App")
	diff = []
	for s in view["settings"]:
		if s["path"] in values and bool(values[s["path"]]) != s["value"]:
			diff.append(field_change("Vecto Layout", name, s["path"], s["value"], bool(values[s["path"]])))
		if scope == "Role" and (s["path"] in locks) != s["locked"]:
			diff.append(
				field_change("Vecto Layout", name, f"{s['path']} locked", s["locked"], s["path"] in locks)
			)
	if scope == "Role" and priority is not None and cint(priority) != view["priority"]:
		diff.append(field_change("Vecto Layout", name, "priority", view["priority"], cint(priority)))
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	notes = []
	if (
		scope == "Role"
		and view["own_layouts"]
		and set(locks) - {s["path"] for s in view["settings"] if s["locked"]}
	):
		notes.append(
			_("{0} users with their own layout use the locked values from their next load.").format(
				view["own_layouts"]
			)
		)
	result["preview"] = preview(changes=diff, notifications=notes)

	row = _admin_row(page, scope, role)
	data = row["layout"] if row else {"version": LAYOUT_VERSION}
	data = json.loads(json.dumps(data))
	data["version"] = LAYOUT_VERSION
	for path, value in values.items():
		_put(data, path, bool(value))
	for path in locks:  # a locked path needs a value in this row
		if not has_path(data, path):
			_put(data, path, next(s["value"] for s in view["settings"] if s["path"] == path))
	doc = (
		frappe.get_doc("Vecto Layout", row["name"])
		if row
		else frappe.get_doc({"doctype": "Vecto Layout", "scope": scope, "role": role, "page": page})
	)
	doc.layout_json = json.dumps(data)
	if scope == "Role":
		# Locks on paths this screen doesn't show (set in Desk) stay as they are.
		kept = [p for p in (row["locks"] if row else []) if p not in paths]
		doc.set("locks", [{"path": p} for p in [*kept, *locks]])
		if priority is not None:
			doc.priority = cint(priority)
	mark = realtime_mark()
	frappe.db.savepoint("admin_layout")
	try:
		doc.save() if row else doc.insert()
	except frappe.ValidationError as e:
		rollback_quietly("admin_layout", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", str(e))]
		return result
	if dry_run:
		rollback_quietly("admin_layout", mark)
		result["ok"] = True
		return result
	result.update(ok=True, layout=admin_view(page, scope, role))
	return result


def _admin_args(page: str, scope: str, role: str | None) -> tuple:
	page = check_page(page)
	if page not in ADMIN_SETTINGS:
		raise VectoError(
			"INVALID_PAGE", f"No layout settings for {page!r}", f"Use one of {', '.join(ADMIN_SETTINGS)}."
		)
	if scope not in ("App", "Role"):
		raise VectoError("INVALID_SCOPE", f"Scope must be App or Role, not {scope!r}")
	if scope == "Role" and not (role and frappe.db.exists("Role", role)):
		raise VectoError("ROLE_NOT_FOUND", f"Role {role!r} not found", "Pick a role, like Dispatcher.")
	return page, scope, role if scope == "Role" else None


def _admin_row(page: str, scope: str, role: str | None) -> dict | None:
	rows = frappe.get_all(
		"Vecto Layout",
		filters={"layout_key": layout_key(scope, role, page)},
		fields=["name", "layout_json", "priority", "modified"],
		limit=1,
	)
	if not rows:
		return None
	locks = frappe.get_all(
		"Vecto Layout Lock", filters={"parent": rows[0].name, "parenttype": "Vecto Layout"}, pluck="path"
	)
	return {
		"name": rows[0].name,
		"layout": _loads(rows[0].layout_json),
		"locks": locks,
		"priority": cint(rows[0].priority),
		"modified": str(rows[0].modified),
	}


def _own_layouts(page: str, role: str) -> int:
	"""Users who have `role` and their own layout of `page`."""
	users = frappe.get_all("Has Role", filters={"role": role, "parenttype": "User"}, pluck="parent")
	if not users:
		return 0
	return frappe.db.count("Vecto Layout", {"scope": "User", "page": page, "user": ["in", users]})


def _at(data: dict, path: str):
	node = data
	for part in path.split("."):
		if not isinstance(node, dict):
			return None
		node = node.get(part)
	return node


def _put(data: dict, path: str, value) -> None:
	parts = path.split(".")
	node = data
	for part in parts[:-1]:
		if not isinstance(node.get(part), dict):
			node[part] = {}
		node = node[part]
	node[parts[-1]] = value
