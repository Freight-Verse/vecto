# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Shipment Order tools (brief 0045): customer orders with one pickup and several deliveries, split into loads. Thin
adapters over `services.shipment_order`."""

from typing import Literal

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import shipment_order

# A tool here that takes `name` is about this record (the audit, brief 0048).
RECORD_DOCTYPE = "Shipment Order"


def _json(value):
	if isinstance(value, str):
		return frappe.parse_json(value) if value.strip() else None
	return value


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(
	query: str | None = None,
	status: str | None = None,
	category: Literal["Received", "Planned", "In Progress", "Delivered", "Cancelled"] | None = None,
	shipper: str | None = None,
	view: Literal["all", "open"] | None = None,
	sort: list[dict] | str | None = None,
	limit: int = 30,
	cursor: str | None = None,
) -> dict:
	"""READ: shipment orders you can see, newest first: customer, pickup, deliveries, weight and how many loads.

	Use to answer "which orders from Northgate Foods aren't split yet?" or before vecto.api.shipment_order.get. A
	status is one of the site's Shipment Order Statuses; its status_category (Received, Planned, In Progress,
	Delivered, Cancelled) is the fixed meaning. For single loads use vecto.api.load.search.

	Args:
		query: Part of an order number, customer PO or customer name.
		status: Only orders with this Shipment Order Status.
		category: Only orders whose status is in this fixed category, whatever the site calls it.
		shipper: Only this customer's orders (Shipper ID).
		view: all (the default) or open: orders not yet delivered or cancelled.
		sort: [{field, dir: asc|desc}] by shipment_number, status, pickup_date, total_weight, deliveries or creation.
			Defaults to the newest.
		limit: Page size, 1 to 50. Defaults to 30.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, shipment_number, status, status_category, status_color, shipper, shipper_title, customer_po,
		source, pickup_location, pickup_place, pickup_date, deliveries, total_weight, weight_uom, loads_count,
		loads_covered, loads_delivered, url}], total, next_cursor, has_more, can_create}.
	"""
	return shipment_order.search(
		query=query,
		status=status,
		category=category,
		shipper=shipper,
		view=view,
		sort=_json(sort),
		limit=limit,
		cursor=cursor,
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, record=("Shipment Order", "name"))
def get(name: str) -> dict:
	"""READ: one shipment order with its stops, its loads, totals, progress and activity.

	Use before changing or splitting an order. Stops are in order: one Pickup, then the Deliveries, each with its
	window in the facility's own time zone (time_zone, time_zone_abbr), weight, pallets (pieces), reference and, once
	split, its load. max_payload is the equipment's Max Payload in the order's weight unit (Fill Trucks needs it and its
	unit). total_sell adds the loads in the order's currency. actions lists what you may do now: save, split, cancel.

	Args:
		name: The Shipment Order ID or its number (SO-0231).

	Returns:
		{name, shipment_number, status, status_category, status_color, shipper, shipper_title, customer_po, source,
		commodity, equipment_type, temperature, currency, weight_uom, owner_user, notes, stops: [{name, sequence,
		stop_type, location, location_title, location_place, window_start, window_end, time_zone, time_zone_abbr,
		weight, pieces, reference, load, load_number}], loads: [{name, load_number, status, status_category, carrier_title, destination_place,
		delivery_date, weight, total_sell, currency, url}], total_weight, total_pieces, deliveries, pickup_date,
		loads_count, loads_covered, loads_delivered, total_sell, max_payload, payload_uom, progress, activity, modified,
		can_edit, actions, url}.
	"""
	return shipment_order.get(name)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	values: dict | str,
	name: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: create a shipment order, or change one. Dispatchers, Account Managers and TMS Admins.

	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key. Before splitting (Received) the details and stops change; after it only owner_user and notes.
	Sending `stops` replaces the stop list: send every stop, in order (one Pickup first, then the Deliveries), and
	keep each stop's `name` from vecto.api.shipment_order.get. Came From (source) is Manual for orders made here. The pickup's weight and pallets are the deliveries'
	sum.

	Args:
		values: Any of shipper (required to create; Shipper ID), customer_po, commodity, equipment_type, temperature, currency, weight_uom, owner_user, notes, and stops:
			[{name, stop_type (Pickup, Delivery), location (TMS Location ID), window_start, window_end, weight,
			pieces, reference}]. Windows are in the facility's own time zone, as get returns them; a value with a UTC
			offset is that exact moment.
		name: The order to change (ID or number). Leave out to create one.
		modified: The order's `modified` from vecto.api.shipment_order.get. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, order, warnings, preview: {changes, notifications}, errors}. Codes: NOT_PERMITTED,
		NOT_FOUND, RECORD_CHANGED, REQUIRED, INVALID, NOT_EDITABLE, UNKNOWN_FIELD, NO_CHANGE, VALIDATION (for
		example no pickup first, or a window that ends before it starts), IDEMPOTENCY_CONFLICT,
		IDEMPOTENCY_KEY_REQUIRED.
	"""
	return shipment_order.save(name, _json(values) or {}, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def split(
	name: str,
	mode: Literal["per_delivery", "fill_payload"],
	confirm: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: split a Received shipment order into Draft loads. Needs the right to create loads.

	per_delivery: one truck per delivery. fill_payload: deliveries are added to a truck in stop order until the next
	would go over the equipment's Max Payload; a delivery is never split, and one heavier than the payload gets its own
	truck with a warning. Each load is the pickup then its deliveries, priced from the customer's rate sheet for its
	lane (pickup to last delivery); a load with no matching rate is created without a price (price_reason says why).
	Call with dry_run=true first and show the plan; after the user confirms, call again with dry_run=false, the
	`confirm` value from the dry run and an idempotency_key. The loads created are exactly the plan previewed.

	Args:
		name: The Shipment Order ID or number.
		mode: per_delivery or fill_payload.
		confirm: The `confirm` value from the dry run. Required to commit; a changed plan is refused.
		modified: The order's `modified`. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, plan: {mode, trucks: [{truck, stops, weight, pieces, percent, over, sell_rate,
		fsc_sell, total, sheet, price_reason}], payload, payload_uom, equipment_type, currency, total_sell}, confirm,
		loads (after a commit: [{name, load_number, url}]), order, warnings, preview, errors}. Codes: NOT_FOUND,
		NOT_PERMITTED, RECORD_CHANGED, NOT_RECEIVED, INVALID_MODE, NO_STOPS, NO_EQUIPMENT, NO_PAYLOAD, NO_WEIGHT, PLAN_CHANGED,
		VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return shipment_order.split(name, mode=mode, confirm=confirm, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def cancel(
	name: str,
	reason: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: cancel a shipment order that has no open loads (cancel its loads first, on each load).

	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		name: The Shipment Order ID or number.
		reason: A note recorded in the order's activity.
		modified: The order's `modified`. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, order, preview, errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, NOT_OPEN,
		HAS_LOADS, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return shipment_order.cancel(name, reason=reason, modified=modified, dry_run=sbool(dry_run))
