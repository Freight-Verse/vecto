# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Dispatch Board tools (brief 0036): REST, Frappe's /api/v2/mcp `call_method`, the in-app chat. Thin adapters only."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import dispatch


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def board(day: str | None = None, mine: bool | str = False) -> dict:
	"""READ: one day of the dispatch board: what picks up when and in what state, and which loads still need a carrier.
	Use for "what needs a carrier today", "what picks up tomorrow morning", "what's not dispatched yet". For one load,
	call vecto.api.load.get; to tender, call vecto.api.tender.create.

	Args:
		day: Pickup date, YYYY-MM-DD (site time). Defaults to today.
		mine: Only loads whose dispatcher is the user. Defaults to false.

	Returns:
		{day, days (today and the next five), counts {pickups, needs_carrier, not_dispatched (whole day), problems
		(among the loads shown)}, shown, truncated (only the first 200 loads by load number are listed),
		needs_carrier [{load, load_number, status, origin_title, destination_title, origin_place, destination_place
		("Dallas, TX"), shipper_title, equipment_type,
		miles, pickup_local, pickup_abbr (facility-local first pickup), due_minutes (from now), currency, total_sell,
		target_buy (sell at the Good margin limit), match {carrier, carrier_title, compliance (compliant, warning,
		review, blocked), compliance_reasons, lane_loads, on_time_pct, offer (last lane rate or the target)} or null,
		tender {tender, tender_number, carrier, carrier_title, offered_rate, currency, expires} or null}] (soonest
		pickup first), timeline [{hour (HH:00 local, null for loads without a pickup time), cards [{load, load_number,
		status, status_category, state (no_carrier, tender_pending, covered, dispatched, problem), problem (the What's
		Missing message), origin_title, destination_title, origin_place, destination_place, carrier_title,
		tender_carrier_title, tender_expires, pickup_local}]}], can_tender}. Cancelled loads are left out.
		Errors: INVALID_DATE.
	"""
	return dispatch.board(day, sbool(mine))


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def fleet(day: str | None = None) -> dict:
	"""READ: the company's own drivers (no carrier) and vehicles, with each driver's trip on a day.
	Use before vecto.api.dispatch.plan_trip, or for "which of our drivers are free today". Carrier trucks are in
	vecto.api.capacity.search.

	Args:
		day: Trip date, YYYY-MM-DD. Defaults to today.

	Returns:
		{day, drivers [{driver, driver_name, phone, state (available, on_trip), trip {trip, trip_number, status
		(Planned, In Progress, Completed), vehicle, vehicle_title, loads (load numbers)} or null}], vehicles [{vehicle,
		plate_number, vehicle_type, busy_on (trip number when it's on a trip that day or still on the road)}],
		can_plan}. Active drivers and vehicles only. Errors: INVALID_DATE.
	"""
	return dispatch.fleet(day)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def plan_trip(
	load: str,
	driver: str,
	vehicle: str | None = None,
	notes: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: plan a trip for one of the company's own drivers carrying a load, dated on the load's pickup day.
	Call with dry_run=true first and show the preview; then dry_run=false with an idempotency_key. The load's status
	and carrier don't change.

	Args:
		load: Load Order record ID.
		driver: TMS Driver record ID with no carrier (from vecto.api.dispatch.fleet).
		vehicle: TMS Vehicle record ID with no carrier. Required: a trip needs a vehicle (REQUIRED without one).
		notes: Optional notes on the trip.
		dry_run: Preview only; nothing is created. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended trip.

	Returns:
		{ok, dry_run, replayed, trip, url, preview: {changes}, errors: [{code, message, hint, field}]}. Codes:
		NOT_OWN_DRIVER, NOT_OWN_VEHICLE, DRIVER_BUSY, VEHICLE_BUSY (already on a trip that day or still on the road),
		REQUIRED, LINK_NOT_FOUND, VALIDATION, IDEMPOTENCY_CONFLICT,
		IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	return dispatch.plan_trip(load, driver, vehicle, notes=notes, dry_run=sbool(dry_run))
