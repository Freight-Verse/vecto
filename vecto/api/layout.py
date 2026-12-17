# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""SPA layout methods (brief 0009). UI state, not a business action: plain whitelisted methods, no @vecto_tool.

Errors are raised as "CODE: message (hint)", the shape the SPA parses (frontend/src/api.ts).
"""

from contextlib import contextmanager

import frappe

from vecto.exceptions import VectoError
from vecto.services import layout as layout_service


@frappe.whitelist(methods=["GET"])
def get(page: str) -> dict:
	"""The session user's resolved layout for `page`: {page, layout, locked_paths, source}."""
	with _errors():
		return layout_service.get_layout(page)


@frappe.whitelist(methods=["POST"])
def save(page: str, layout: dict | str) -> dict:
	"""Save the session user's layout for `page`; locked paths are dropped. Returns the resolved layout."""
	with _errors():
		return layout_service.save_user_layout(page, layout)


@frappe.whitelist(methods=["POST"])
def reset(page: str) -> dict:
	"""Delete the session user's layout for `page`. Returns the role (or App) layout."""
	with _errors():
		return layout_service.reset_user_layout(page)


@contextmanager
def _errors():
	_require_desk_user()
	try:
		yield
	except VectoError as e:
		text = f"{e.code}: {e.message}"
		raise frappe.ValidationError(f"{text} ({e.hint})" if e.hint else text) from None


def _require_desk_user():
	if frappe.get_cached_value("User", frappe.session.user, "user_type") != "System User":
		raise frappe.PermissionError("FORBIDDEN: Layouts are for desk users")
