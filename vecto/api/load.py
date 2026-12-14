# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load tools: REST, Frappe's /api/v2/mcp `call_method`, the in-app chat and Desk. Thin adapters only."""

from typing import Literal

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import service_source, vecto_tool
from vecto.services import load_lifecycle, load_query
from vecto.services.load import resolve_load

StatusCategory = Literal[
	"Draft",
	"Planning",
	"Tendering",
	"Covered",
	"Dispatched",
	"In Transit",
	"Delivered",
	"Billing",
	"Closed",
	"Cancelled",
]


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(
	query: str | None = None,
	status_category: StatusCategory | None = None,
	shipper: str | None = None,
	carrier: str | None = None,
	pickup_from: str | None = None,
	pickup_to: str | None = None,
	limit: int = 20,
	cursor: str | None = None,
) -> dict:
	"""READ: find Load Orders the user can see, newest change first.

	Use to answer "which loads…" questions or to get a load name before calling vecto.api.load.get.
	Filter by status category, not status name: status names are renamed per company. For one known
	load, call vecto.api.load.get instead.

	Args:
		query: Text matched against the load number, PO number and the shipper, origin, destination and
			carrier names.
		status_category: Fixed lifecycle category, e.g. "In Transit".
		shipper: Shipper name.
		carrier: Assigned Carrier name.
		pickup_from: Earliest pickup date, ISO 8601 (YYYY-MM-DD).
		pickup_to: Latest pickup date, ISO 8601 (YYYY-MM-DD).
		limit: Page size, 1 to 50. Defaults to 20.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, load_number, status, status_category, shipper, shipper_title, origin, origin_title,
		destination, destination_title, pickup_date, delivery_date, assigned_carrier, assigned_carrier_title,
		equipment_type, miles, weight, weight_uom, url}], next_cursor, has_more}. Weight is in weight_uom. `name` is the record ID (UUID); show people the load number and titles.
	"""
	return load_query.search_loads(
		query=query,
		status_category=status_category,
		shipper=shipper,
		carrier=carrier,
		pickup_from=pickup_from,
		pickup_to=pickup_to,
		limit=limit,
		cursor=cursor,
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def get(load: str) -> dict:
	"""READ: one Load Order as a summary a person can act on.

	Use after search, or when the user names a load. Includes the allowed next statuses, so you don't need
	a separate allowed_transitions call before suggesting a status change.

	Args:
		load: Load Order ID or load number, e.g. L-00042.

	Returns:
		{name, load_number, status, status_category, shipper (+_title), origin (+_title), destination
		(+_title), pickup_date, delivery_date, assigned_carrier (+_title), equipment_type, miles, weight,
		weight_uom, url, docstatus, load_type, commodity, pieces, po_number, stops [{sequence, stop_type,
		location, scheduled_datetime, window_start, window_end, appointment_status, appointment_category,
		actual_datetime}], total_sell, total_buy, margin, currency, recent_status_log, allowed_transitions}.
		appointment_category is one of Not Needed, Needed, Requested, Confirmed; the status name is configurable.
	"""
	return load_query.get_load(resolve_load(load))


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def allowed_transitions(load: str) -> list[dict]:
	"""READ: statuses this Load Order can move to now, for the current user.

	Use before vecto.api.load.transition to offer valid choices. Statuses that break the fixed category
	order are left out.

	Args:
		load: Load Order ID or load number, e.g. L-00042.

	Returns:
		[{status, category, color, requires_reason}] in Load Status sequence order.
	"""
	return load_lifecycle.allowed_transitions(resolve_load(load))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def transition(
	load: str,
	to_status: str,
	reason: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: move a Load Order to another status, through the lifecycle rules.

	Call with dry_run=true first and show the preview to the user; after they confirm, call again with
	dry_run=false and an idempotency_key. Retrying with the same key returns the first result without a
	second change. Don't use this to edit other load fields.

	Args:
		load: Load Order ID or load number, e.g. L-00042.
		to_status: Load Status name to move to (see allowed_transitions).
		reason: Why. Required when moving to a Cancelled-category status.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, load, from_status, to_status, from_category, to_category, status_log,
		preview: {changes, money, notifications}, errors: [{code, message, hint}]}. Codes:
		STATUS_NOT_FOUND, STATUS_INACTIVE, NO_CHANGE, CATEGORY_GUARD, REASON_REQUIRED, IDEMPOTENCY_CONFLICT,
		IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	return load_lifecycle.transition(
		resolve_load(load),
		to_status,
		reason=reason,
		dry_run=sbool(dry_run),
		idempotency_key=idempotency_key,
		source=service_source(),
	)
