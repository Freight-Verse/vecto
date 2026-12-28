# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Rate zone tools (brief 0041): named sets of states and zip prefixes rate lines can use. Thin."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import rate_sheet


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search() -> dict:
	"""READ: the rate zones: named sets of states and 3-digit zip prefixes that rate lines use as an origin or
	destination (origin_type Zone).

	Use before adding a Zone line with vecto.api.rate_sheet.save_line, or to answer "which states are in Texas
	Triangle?".

	Returns:
		{zones: [{name, zone_name, states, zip_prefixes, description, modified}], can_edit}.
	"""
	return rate_sheet.zone_list()


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	values: dict | str,
	name: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: add a rate zone or change one. Account Managers and TMS Admins.

	A zone in use by rate lines keeps its name. Dry run first and show the preview; after the user confirms, call
	again with dry_run=false and an idempotency_key.

	Args:
		values: {zone_name, states (2-letter codes, comma separated), zip_prefixes (3 digits, comma separated),
			description}.
		name: The zone's ID to change; empty to add.
		modified: The zone's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, zone, modified, preview, errors}. Codes: NOT_PERMITTED, RECORD_CHANGED,
		INVALID_FIELD, NO_CHANGE, VALIDATION.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return rate_sheet.save_zone(name, values or {}, modified=modified, dry_run=sbool(dry_run))
