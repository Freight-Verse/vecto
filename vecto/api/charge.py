# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Charge tools (brief 0038): charge codes, and the charges on a load beyond linehaul and fuel. Thin."""

from typing import Literal

import frappe
from frappe.utils import cint, flt, sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import charges
from vecto.services.load import resolve_load


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(include_inactive: bool | str = False) -> dict:
	"""READ: the charge codes a load can carry beyond linehaul and fuel: detention, layover, lumper and the like.

	Use to pick the `accessorial` for vecto.api.charge.add, or to answer "what do we charge for detention?". Each
	code says how it is counted (Flat, Per Unit, Percent of Linehaul), its default amount, its free time, who it is
	billed to, whether it needs a receipt and up to what amount an unplanned charge is approved at once.

	Args:
		include_inactive: Also list codes switched off. Defaults to false.

	Returns:
		{codes: [{name, accessorial_name, item, charge_type, unit, quantity_from, free_quantity, default_amount
		(customer), default_carrier_amount (carrier; 0 means the default amount), billable_to, needs_receipt,
		auto_approve_limit, is_active, description, modified}], can_edit, options: {charge_type, quantity_from,
		billable_to}: the values each field accepts}.
	"""
	return charges.codes(include_inactive=sbool(include_inactive))


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def suggest_quantity(load: str, accessorial: str, stop: int) -> dict:
	"""READ: the hours to charge at a stop for a charge code counted in hours at a stop (detention).

	From the later of the actual arrival and the appointment start to the actual departure, less the code's free
	time, rounded up to the quarter hour. Use before vecto.api.charge.add to show how the quantity comes about.

	Args:
		load: Load Order ID or load number, e.g. L-00042.
		accessorial: The charge code's name, from vecto.api.charge.search.
		stop: The stop's sequence on the load (1 is the first stop).

	Returns:
		{quantity, hours, free, start, end, arrival, departure, window_start, window_end (the stop's times in the
		facility's time zone, ISO 8601), errors}. Codes: NOT_HOURLY, NO_TIMES.
	"""
	return charges.suggest_quantity(resolve_load(load), accessorial, cint(stop))


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def pending(
	query: str | None = None,
	reason: Literal["receipt", "limit", "always", "review"] | None = None,
	carrier: str | None = None,
	sort: list[dict] | str | None = None,
	limit: int = 30,
	cursor: str | None = None,
) -> dict:
	"""READ: the charges waiting for approval on the loads you can see, oldest first (Charges to Approve).

	Use to answer "what charges need approving?" or before vecto.api.charge.approve or reject. A charge waits because
	its code needs a receipt that isn't there (receipt), it is over the code's automatic limit (limit), the code
	always asks (always), or someone has to review it (review).

	Args:
		query: Part of a load number, a charge code or a description.
		reason: Only charges waiting for this reason.
		carrier: Only loads of this Carrier ID.
		sort: List of {field, dir}; field one of added, load_number, accessorial, amount; dir asc or desc. Defaults
			to oldest first.
		limit: Page size, 1 to 50. Defaults to 30.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name (the charge's row id), load, load_number, customer, customer_title, carrier, carrier_title,
		accessorial, description, quantity, unit, rate, carrier_rate, sell, buy, amount, billable_to, why_pending,
		added_by, added (ISO 8601 with its offset), currency}], total, next_cursor, has_more, can_approve}.
	"""
	if isinstance(sort, str):
		sort = frappe.parse_json(sort) if sort else None
	return charges.pending_list(
		search=query or None,
		reason=reason or None,
		carrier=carrier or None,
		sort=sort or None,
		cursor=cursor or None,
		limit=cint(limit),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save_code(
	values: dict | str,
	charge_code: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: add a charge code or change one (Settings, Charge Codes). TMS Admin or System Manager.

	Changing a code changes charges added from now on; charges already on loads keep their amounts. Call with
	dry_run=true first and show the preview; then dry_run=false with an idempotency_key.

	Args:
		values: accessorial_name (when adding; the name can't change later), item, charge_type (Flat, Per Unit,
			Percent of Linehaul), unit, quantity_from (Entered, Hours at Stop), free_quantity, default_amount,
			default_carrier_amount, billable_to (Customer, Carrier, Both), needs_receipt, auto_approve_limit,
			is_active, description.
		charge_code: The charge code to change. Leave out to add one.
		modified: Its `modified` from vecto.api.charge.search. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, charge_code, modified, url, preview, errors}. Codes: NOT_PERMITTED,
		FIELD_NOT_EDITABLE, REQUIRED, RECORD_CHANGED, NO_CHANGE, VALIDATION, IDEMPOTENCY_CONFLICT,
		IDEMPOTENCY_KEY_REQUIRED.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return charges.save_code(charge_code or None, values or {}, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def add(
	load: str,
	accessorial: str,
	quantity: float | None = None,
	rate: float | None = None,
	carrier_rate: float | None = None,
	billable_to: str | None = None,
	description: str | None = None,
	receipt: str | None = None,
	stop: int | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: add a charge to a load, such as detention, a lumper or a truck ordered not used.

	Before delivery a charge is planned and approved. From delivery on it is unplanned: approved at once when the
	code's automatic approval covers the amount and its receipt is there, otherwise it waits for TMS Finance or a
	TMS Admin (vecto.api.charge.approve). Once the load is in Billing only they add charges; an approved charge goes
	on the draft invoice, or on a supplemental invoice after a submitted one. Call with dry_run=true first and show
	the preview; then dry_run=false with an idempotency_key.

	Args:
		load: Load Order ID or load number.
		accessorial: The charge code's name, from vecto.api.charge.search.
		quantity: Units charged (hours, stops). Defaults to 1, or the hours at `stop` for an hourly code.
		rate: What the customer is billed per unit; for a Percent of Linehaul code, the percent. Defaults to the
			code's amount. For a Carrier charge given without carrier_rate, what the carrier is paid.
		carrier_rate: What the carrier is paid per unit, for a Carrier or Both charge. Defaults to the code's
			carrier amount.
		billable_to: Customer, Carrier or Both. Defaults to the code's.
		description: A note shown on the invoice line.
		receipt: The URL of an uploaded file, such as a lumper receipt.
		stop: The stop's sequence, to suggest the hours for an hourly code.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, load, charge (row id), approval (Approved or Pending), preview, errors}. Codes:
		NOT_PERMITTED, UNKNOWN_CHARGE, INVALID_VALUE, NOT_HOURLY, NO_TIMES, NO_BILLABLE_TIME, VALIDATION,
		IDEMPOTENCY_KEY_REQUIRED.
	"""
	return charges.add(
		resolve_load(load),
		accessorial,
		quantity=None if quantity in (None, "") else flt(quantity),
		rate=None if rate in (None, "") else flt(rate),
		carrier_rate=None if carrier_rate in (None, "") else flt(carrier_rate),
		billable_to=billable_to or None,
		description=description or None,
		receipt=receipt or None,
		stop=None if stop in (None, "") else cint(stop),
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def approve(
	load: str,
	charge: str,
	note: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: approve a pending charge on a load. TMS Finance or TMS Admin only.

	The charge then counts in the load's totals and margin, and goes on the draft invoice or a supplemental invoice.
	Call with dry_run=true first; then dry_run=false with an idempotency_key.

	Args:
		load: Load Order ID or load number.
		charge: The charge's row id, from the load's charges.
		note: Optional note kept with the approval.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, load, charge, approval, preview, errors}. Codes: NOT_PERMITTED, CHARGE_NOT_FOUND,
		NOT_PENDING, VALIDATION, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return charges.approve(resolve_load(load), charge, note=note, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def reject(
	load: str,
	charge: str,
	reason: str,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: reject a pending charge on a load, with the reason. TMS Finance or TMS Admin only.

	The charge stays on the load as Rejected (a disputed line) and counts nowhere. Call with dry_run=true first; then
	dry_run=false with an idempotency_key.

	Args:
		load: Load Order ID or load number.
		charge: The charge's row id, from the load's charges.
		reason: Why it is rejected, such as "no detention without a timestamp".
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, load, charge, approval, preview, errors}. Codes: NOT_PERMITTED, CHARGE_NOT_FOUND,
		NOT_PENDING, REASON_REQUIRED, VALIDATION, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return charges.reject(resolve_load(load), charge, reason=reason or "", dry_run=sbool(dry_run))
