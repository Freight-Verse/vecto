# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Tracking tools (brief 0042 part 1): a load's events, progress and ETA, and logging a check call. Thin: the rules
are in vecto.services.tracking."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import tracking


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def get(load: str) -> dict:
	"""READ: a load's tracking: its stops in order with planned windows and actual times, the ETA from the latest
	check call, the events (check calls, arrivals, delays, notes) newest first, and when the next check call is due.

	Use it to answer "where is this load?", "when will it arrive?" or "when was the last check call?". Not for
	changing stop times (use vecto_load_record_stop_time).

	Args:
		load: The load's ID or load number (L-00042).

	Returns:
		{load, load_number, status, category, stops: [{name, sequence, stop_type, place, zone, window_start,
		window_end, actual_arrival, actual_departure, zone_abbr, arrival_abbr, departure_abbr, arrival_abbr, departure_abbr, state: done|here|next|later}], eta: {at, zone, zone_abbr, stop,
		window_end, minutes_late} or null, events: [{name, event_type, category, source, at, location, notes, eta,
		eta_zone, eta_zone_abbr, eta_stop, by}], last_contact, next_due (while In Transit), every_hours, can_log, event_types:
		[{name, category}], sources}. Stop times and ETAs are local at the stop's facility (zone given); `at`,
		`last_contact` and `next_due` are ISO 8601 with their offset.
	"""
	return tracking.get(load)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def log_check_call(
	load: str,
	values: dict | str,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: log a check call (or another load event: arrival, departure, delay, note) on a load, from Dispatched to
	Delivered.

	Use it when a driver, the carrier, a shipper or a receiver reports where the truck is or when it will arrive. An
	ETA moves the load's ETA. It doesn't record a stop's actual times (use vecto_load_record_stop_time). Call with
	dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		load: The load's ID or load number (L-00042).
		values: {event_type (default: the Check Call type), source (Driver Call, Carrier Dispatch, Text Reply, Email,
			Shipper, Receiver, ELD Ping, Other; default Driver Call), at (when: ISO 8601, default now), location (where
			the truck is, text), notes, eta (YYYY-MM-DD HH:MM local at the ETA stop's facility), eta_stop (a stop name
			from vecto_tracking_get; default the next stop not reached)}. A location or a note is required; only a
			check call carries an ETA.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, event, tracking, errors}. Codes: NOT_FOUND,
		NOT_PERMITTED, NOT_TRACKING, INVALID_TYPE, INVALID_VALUE, INVALID_TIME, TIME_IN_FUTURE, REQUIRED,
		STOP_NOT_FOUND, STOP_REACHED, AMBIGUOUS_TIME, NONEXISTENT_TIME, VALIDATION.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return tracking.log_check_call(load, values, dry_run=sbool(dry_run))
