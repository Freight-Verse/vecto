# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Facility tools (brief 0035): REST, Frappe's /api/v2/mcp `call_method`, the in-app chat. Thin adapters only.

"Facility" is the UI word for the TMS Location DocType; record IDs are TMS Location IDs.
"""

import frappe
from frappe.utils import sbool

from vecto.api.load import _list_arg
from vecto.mcp.registry import vecto_tool
from vecto.services import facility


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(
	query: str | None = None,
	customer: str | None = None,
	location_type: list[str] | str | None = None,
	state: str | None = None,
	sort: list[dict] | str | None = None,
	limit: int = 20,
	cursor: str | None = None,
) -> dict:
	"""READ: find facilities (pickup and delivery places) the user can see, with how long trucks wait there.

	Use to answer "which facilities…" questions (a customer's warehouses, places with long waits) or to get a
	facility ID before vecto.api.facility.get. For one known facility, call vecto.api.facility.get.

	Args:
		query: Text matched against the facility name, city and ZIP.
		customer: Shipper record ID the facility belongs to.
		location_type: One or more of the TMS Location types (Terminal, Warehouse, Port, Customer, Residential).
		state: State or province code, exact match.
		sort: List of {field, dir}; field one of location_name, location_type, city, customer_title, time_zone,
			stops_90d, average_wait_minutes, over_free_time_pct, on_time_pct; dir asc or desc. Defaults to name, A to Z.
		limit: Page size, 1 to 50. Defaults to 20.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, location_name, location_type, customer, customer_title, city, state, zip_code, time_zone,
		pickup_appointments, delivery_appointments (Required or First Come, First Served), free_time_minutes,
		latitude, longitude, stops_90d, average_wait_minutes, over_free_time_pct, on_time_pct, url}], total,
		next_cursor, has_more}. The figures count stops of loads the user may read in the last 90 days; wait needs
		an actual arrival and departure, so it is null until stops record both. Errors: INVALID_FILTER,
		INVALID_SORT, INVALID_CURSOR.
	"""
	return facility.search_facilities(
		query=query,
		customer=customer,
		# An explicit empty list ("[]") means no type is allowed; leaving it out means any type.
		location_type=[] if location_type in ([], "[]") else _list_arg(location_type),
		state=state,
		sort=_list_arg(sort),
		limit=limit,
		cursor=cursor,
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, record=("TMS Location", "facility_id"))
def get(facility_id: str) -> dict:
	"""READ: one facility with its hours, appointment rules, dock notes, contacts, holidays and the last 90 days.

	Use after search, when the user names a facility, or before telling a driver or carrier how to get a load in.
	Includes `modified` and `editable` for an update.

	Args:
		facility_id: TMS Location record ID (`name` from vecto.api.facility.search, or a stop's `location`).

	Returns:
		The search fields plus {address_line_1, holiday_list, booking_method, booking_notice_hours,
		late_after_minutes, dock_notes, notes, hours [{name, day, receiving_from, receiving_to, shipping_from,
		shipping_to}] (HH:MM in the facility's time_zone; a to earlier than from runs past midnight; a day with no
		row is closed), contacts [{name, contact_name, role, phone, email}], holidays [{date, description}] (the
		next 90 days), last_90_days {stops, waits, average_wait_minutes, over_free_time_pct, arrivals,
		on_time_pct}, activity, modified, editable}.
	"""
	return facility.get_facility(facility_id)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create(
	values: dict | str,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: create a facility with its address, hours, appointment rules, dock notes and contacts.

	Call with dry_run=true first and show the preview; then dry_run=false with an idempotency_key.

	Args:
		values: {location_name (required), location_type, shipper (Shipper ID), address_line_1, city, state,
			zip_code, time_zone (IANA, e.g. America/Chicago; defaults to the site's), latitude, longitude,
			holiday_list (Holiday List name), pickup_appointments and delivery_appointments (Required or First
			Come, First Served), booking_method, booking_notice_hours, free_time_minutes (default 120),
			late_after_minutes, dock_notes, notes, hours [{day (Monday…Sunday), receiving_from, receiving_to,
			shipping_from, shipping_to}] (HH:MM, local), contacts [{contact_name, role, phone, email}]}.
		dry_run: Preview only; nothing is created. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended facility.

	Returns:
		{ok, dry_run, replayed, facility, modified, url, preview: {changes}, errors: [{code, message, hint,
		field}]}. Codes: REQUIRED, LINK_NOT_FOUND, INVALID_NUMBER, FIELD_NOT_EDITABLE, INVALID_ROWS, VALIDATION
		(a day listed twice, a from without a to, an unknown time zone, coordinates off the globe),
		IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return facility.create_facility(values, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def update(
	facility_id: str,
	changes: dict | str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: edit a facility's details, hours, appointment rules, dock notes and contacts.

	Call with dry_run=true first and show the field-by-field preview; after the user confirms, call again with
	dry_run=false and an idempotency_key. New hours apply to stops scheduled from now on; booked stops keep their
	times.

	Args:
		facility_id: TMS Location record ID.
		changes: Any of the fields vecto.api.facility.create takes. `hours` and `contacts` are the full new lists:
			rows with `name` (from vecto.api.facility.get) are kept and updated, rows without one are added, rows
			left out are removed.
		modified: The `modified` value from vecto.api.facility.get. If the facility changed since, nothing is
			written and FACILITY_CHANGED is returned. Leave out to skip the check.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, facility, modified, url, preview: {changes: [{doctype, name, field, from, to}]},
		errors}. Codes: as vecto.api.facility.create, plus FACILITY_CHANGED, ROW_NOT_FOUND, NO_CHANGE.
	"""
	if isinstance(changes, str):
		changes = frappe.parse_json(changes)
	return facility.update_facility(facility_id, changes, modified=modified, dry_run=sbool(dry_run))
