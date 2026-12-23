# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Carrier capacity tools (brief 0036): carriers' free trucks, posted by hand, matched to loads that need a carrier.
REST, Frappe's /api/v2/mcp `call_method`, the in-app chat. Thin adapters only."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import dispatch


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(day: str | None = None, mine: bool | str = False) -> dict:
	"""READ: carriers' free trucks for a day, each with the loads it fits.
	Use for "which trucks are free in Dallas", or to find a carrier for a load that needs one. For a carrier's
	compliance and history, call vecto.api.carrier.get.

	Args:
		day: YYYY-MM-DD. Today: open posts free by the end of today, from yesterday on. Another day: posts free that day.
		mine: Match only loads whose dispatcher is the user. Defaults to false.

	Returns:
		{day, items [{capacity, carrier, carrier_title, compliance (compliant, warning, review, blocked),
		compliance_reasons, equipment_type, trucks, empty_city, empty_state, free_from, posted, notes, modified, fits [{load, load_number,
		offer, currency}] (same city and state as the load's origin, same equipment, free by the pickup), near [...]
		(same state)}], can_post}. A blocked carrier's post has no matches. Errors: INVALID_DATE.
	"""
	return dispatch.search_capacity(day, sbool(mine))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create(values: dict | str, dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: post a carrier's free truck (from a phone call or an email), so the board matches it to loads.
	Call with dry_run=true first and show the preview; then dry_run=false with an idempotency_key.

	Args:
		values: {carrier (Carrier ID, required), empty_state (required, e.g. TX), empty_city, free_from (required,
			YYYY-MM-DD HH:MM:SS, site time), equipment_type (Equipment Type name), trucks (default 1), notes}.
		dry_run: Preview only; nothing is created. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended post.

	Returns:
		{ok, dry_run, replayed, capacity, modified, url, preview: {changes}, errors: [{code, message, hint, field}]}.
		Codes: REQUIRED, LINK_NOT_FOUND, INVALID_NUMBER, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED,
		IDEMPOTENCY_KEY_INVALID.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return dispatch.create_capacity(values, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def close(
	capacity_id: str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: close a truck post (the truck is taken or no longer free), so the board stops showing it.
	Call with dry_run=true first; then dry_run=false with an idempotency_key.

	Args:
		capacity_id: Carrier Capacity record ID (`capacity` from vecto.api.capacity.search).
		modified: The post's `modified` from search; if it changed since, CAPACITY_CHANGED and nothing is written.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, capacity, modified, url, preview, errors}. Codes: CAPACITY_CHANGED, NO_CHANGE (already
		closed), IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	return dispatch.close_capacity(capacity_id, modified=modified, dry_run=sbool(dry_run))
