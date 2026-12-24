# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""UI tools (ADR-0010, brief 0023): the component registry and Spaces. Thin adapters only."""

import frappe

from vecto.mcp.registry import vecto_tool
from vecto.services import ui_registry, ui_reports, ui_spaces


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def registry() -> list[dict]:
	"""READ: the UI components registered with Vecto that the current user can use.

	Use to answer "what can I put on a page?" or before proposing a Space change. Components come from every
	installed app's manifest; the same contract applies to Vecto's own. Capabilities are hints: the server still
	checks every data request.

	Returns:
		[{id, version, title, description, kind (page, list, record, widget, action), contexts: [{doctype,
		required}], gives: [doctype], refresh (realtime, poll, none), chat, app}], sorted by id. IDs are stable dotted
		names like vecto.load.list. `contexts` are the record types it takes; `gives` the types it publishes as its
		selected record. A block can bind to another block on its page that gives a type it takes.
	"""
	return [
		{
			"id": c["id"],
			"version": c["version"],
			"title": c["title"],
			"description": c.get("description"),
			"kind": c["kind"],
			"contexts": [
				{"doctype": x["doctype"], "required": bool(x.get("required"))}
				for x in c.get("contexts") or []
			],
			"gives": c.get("gives") or [],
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
		[{id, slug, title, legacy_path, blocks: [{instance, component, version, layout: {x, y, w, h}, config, bindings,
		takes: [doctype], state, message, title, app, component_version}]}]}. Block state: ok, no_access (the user
		lacks what the component needs), needs_update (registered at a version outside the block's range), unavailable
		(not registered: its app is missing) or needs_context (its required record isn't connected; `message` says
		why). bindings.record says where the block's record comes from: {from: block, instance}, {from: route} or
		{from: record, doctype, name}. Errors: SPACE_NOT_FOUND.
	"""
	return ui_spaces.space_for_user(space)


# Block states (brief 0039): for the SPA only, not @vecto_tool. A crash report isn't a business action for MCP or chat.
@frappe.whitelist(methods=["POST"])
def report_problem(details: dict | str | None = None, note: str | None = None) -> dict:
	"""Report a block that couldn't show to the site's TMS Admins and System Managers (an Error Log and a notification).

	Args:
		details: {component, component_version, app_version, build, page, path, time, error, attempts}; other keys
			are dropped. Technical details only, never record data.
		note: What the user was doing, optional.

	Returns:
		{reference}: the Error Log's name.
	"""
	return ui_reports.report_problem(frappe.parse_json(details) if details else None, note)


@frappe.whitelist(methods=["GET"])
def build() -> dict:
	"""The deployed SPA build, so an open page knows a new version is ready. Returns {build}."""
	return {"build": ui_reports.build_id()}
