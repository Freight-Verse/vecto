# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Default Agent Instructions for Frappe's /api/v2/mcp (ADR-0007 §7; text in docs/MCP_AND_CHAT.md)."""

import frappe

DEFAULT_AGENT_INSTRUCTIONS = (
	"Vecto (transport management) is installed. For loads, carriers, quotes, tenders, tracking and billing, "
	'use Vecto methods: `search_methods` with "vecto.api", then `get_method_schema`, then `call_method`. '
	"Vecto write methods return a preview by default (`dry_run=true`). Show the preview to the user and "
	"commit only after they confirm, by calling again with `dry_run=false` and a new `idempotency_key`. "
	"Never change Load status, Load charges or Tracking Events with `create_document`, `update_document` "
	"or `delete_document`."
)


def set_default_agent_instructions() -> bool:
	"""Set the default text if System Settings has none. Never overwrites an admin's text."""
	if (frappe.db.get_single_value("System Settings", "agent_instructions") or "").strip():
		return False
	frappe.db.set_single_value("System Settings", "agent_instructions", DEFAULT_AGENT_INSTRUCTIONS)
	return True
