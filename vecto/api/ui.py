# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""UI tools (ADR-0010, brief 0023): the component registry and Spaces. Thin adapters only."""

import frappe

from vecto.mcp.registry import vecto_tool
from vecto.services import ui_registry, ui_spaces


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def registry() -> list[dict]:
	"""READ: the UI components registered with Vecto that the current user can use.

	Use to answer "what can I put on a page?" or before proposing a Space change. Components come from every
	installed app's manifest; the same contract applies to Vecto's own. Capabilities are hints: the server still
	checks every data request.

	Returns:
		[{id, version, title, description, kind (page, list, record, widget, action), contexts, refresh (realtime,
		poll, none), chat, app}], sorted by id. IDs are stable dotted names like vecto.load.list.
	"""
	return [
		{
			"id": c["id"],
			"version": c["version"],
			"title": c["title"],
			"description": c.get("description"),
			"kind": c["kind"],
			"contexts": c.get("contexts") or [],
			"refresh": c.get("refresh", "none"),
			"chat": bool(c.get("chat")),
			"app": c["app"],
		}
		for c in sorted(ui_registry.components().values(), key=lambda c: c["id"])
		if ui_registry.allowed(c)
	]


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def space(space: str = "vecto") -> dict:
	"""READ: a Space of the Vecto app as the current user sees it: navigation and pages of blocks.

	Use to find which pages and components a user has, or the page a URL /vecto/s/<space>/p/<page> shows. Navigation
	leaves out items for other roles and pages the user can't use; blocks are never dropped.

	Args:
		space: Space ID, e.g. vecto (the standard Space).

	Returns:
		{id, title, icon, is_standard, modified, navigation: [{section, items: [{id, label, icon, page}]}], pages:
		[{id, slug, title, legacy_path, blocks: [{instance, component, version, layout: {x, y, w, h}, config, state,
		title, app, component_version}]}]}. Block state: ok, no_access (the user lacks what the component needs),
		needs_update (registered at a version outside the block's range) or unavailable (not registered: its app is
		missing). Errors: SPACE_NOT_FOUND.
	"""
	return ui_spaces.space_for_user(space)
