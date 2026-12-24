# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Charge tools (brief 0038): charge codes, and the charges on a load beyond linehaul and fuel. Thin."""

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
		{codes: [{name, accessorial_name, item, charge_type, unit, quantity_from, free_quantity, default_amount,
		billable_to, needs_receipt, auto_approve_limit, is_active, description}], can_edit}.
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
		{quantity, hours, free, start, end, errors}. Codes: NOT_HOURLY, NO_TIMES.
	"""
	return charges.suggest_quantity(resolve_load(load), accessorial, cint(stop))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def add(
	load: str,
	accessorial: str,
	quantity: float | None = None,
	rate: float | None = None,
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
		rate: Amount per unit; for a Percent of Linehaul code, the percent. Defaults to the code's amount.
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
