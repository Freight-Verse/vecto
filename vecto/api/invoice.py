# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Invoice tools (brief 0020): draft ERPNext invoices from a load. REST, MCP `call_method`, chat and the SPA. Thin."""

from typing import Literal

import frappe
from frappe.utils import flt, sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import billing
from vecto.services.load import resolve_load


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def for_load(load: str) -> list[dict]:
	"""READ: the ERPNext Sales Invoices (customer) and Purchase Invoices (carrier) of a Load Order.

	Args:
		load: Load Order ID or load number, e.g. L-00042.

	Returns:
		[{doctype, name, status, docstatus (0 draft, 1 submitted, 2 cancelled), party, posting_date, grand_total,
		outstanding_amount, currency, url}], newest first; only those the user may read.
	"""
	return billing.load_invoices(resolve_load(load))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create_sales(
	load: str,
	submit: bool | str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: create the customer's draft ERPNext Sales Invoice for a delivered Load Order; the load moves to Billing.

	Lines: linehaul, fuel surcharge and each approved charge billed to the customer on its charge code's Item; the
	total equals the load's total sell. Whether it is saved as a draft or submitted follows TMS Settings (New
	Invoices) unless submit is given; submitting needs ERPNext submit permission on Sales Invoice. If the customer has no ERPNext Customer
	yet, one is created and linked. Call with dry_run=true first and show the preview; then dry_run=false with an
	idempotency_key. Don't use for a load that isn't delivered, has no POD received or no customer rate, or already
	has a customer invoice.

	Args:
		load: Load Order ID or load number.
		submit: Submit the invoice when saving (true) or keep a draft (false). Defaults to TMS Settings.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, load, invoice, invoice_url, lines [{item_code, description, qty, rate, amount}],
		net_total, currency, party_created, submitted, preview, errors}. Codes: NOT_BILLABLE, NO_POD (the load is
		delivered but its POD isn't received), NO_CUSTOMER_RATE, ALREADY_INVOICED, BILLING_SETUP, TOTALS_MISMATCH,
		VALIDATION, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return billing.sales_invoice(resolve_load(load), submit=_submit(submit), dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create_purchase(
	load: str,
	bill_no: str | None = None,
	bill_date: str | None = None,
	bill_amount: float | None = None,
	submit: bool | str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: create the carrier's ERPNext Purchase Invoice for a delivered Load Order.

	Lines: linehaul, fuel surcharge and each approved charge owed to the carrier; the total equals the load's total
	buy. With bill_amount, a carrier bill further from that than the tolerance in TMS Settings is refused
	(BILL_MISMATCH) with the difference. Draft or submitted follows TMS Settings unless submit is given. If the
	carrier has no ERPNext Supplier yet, one is created and linked. Call with dry_run=true first; then dry_run=false
	with an idempotency_key.

	Args:
		load: Load Order ID or load number.
		bill_no: The carrier's own invoice number.
		bill_date: The carrier's invoice date, ISO 8601 (YYYY-MM-DD).
		bill_amount: The total on the carrier's bill, to check against the approved cost.
		submit: Submit when saving (true) or keep a draft (false). Defaults to TMS Settings.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		Same shape as create_sales. Codes: NOT_BILLABLE, NO_CARRIER, ALREADY_BILLED, BILLING_SETUP, BILL_MISMATCH,
		TOTALS_MISMATCH, VALIDATION, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return billing.purchase_invoice(
		resolve_load(load),
		bill_no=bill_no or None,
		bill_date=bill_date or None,
		bill_amount=_amount(bill_amount),
		submit=_submit(submit),
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create_supplemental(
	load: str,
	side: Literal["sales", "purchase"],
	bill_no: str | None = None,
	bill_date: str | None = None,
	bill_amount: float | None = None,
	submit: bool | str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: create a supplemental invoice for a load: approved charges that came after its invoice was submitted.

	A second Sales Invoice (side=sales) or Purchase Invoice (side=purchase) for the same load with only those
	charges, marked Supplemental. While the load's invoice is still a draft, approved charges go on that draft
	instead. Call with dry_run=true first; then dry_run=false with an idempotency_key.

	Args:
		load: Load Order ID or load number.
		side: sales (the customer) or purchase (the carrier).
		bill_no: The carrier's invoice number (purchase).
		bill_date: The carrier's invoice date, ISO 8601 (purchase).
		bill_amount: The total on the carrier's bill, to check against the approved charges (purchase).
		submit: Submit when saving (true) or keep a draft (false). Defaults to TMS Settings.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		Same shape as create_sales. Codes: NOT_SUBMITTED, NOTHING_TO_BILL, BILLING_SETUP, BILL_MISMATCH, VALIDATION,
		IDEMPOTENCY_KEY_REQUIRED.
	"""
	return billing.supplemental_invoice(
		resolve_load(load),
		side,
		bill_no=bill_no or None,
		bill_date=bill_date or None,
		bill_amount=_amount(bill_amount),
		submit=_submit(submit),
		dry_run=sbool(dry_run),
	)


def _submit(value) -> bool | None:
	return None if value in (None, "") else sbool(value)


def _amount(value) -> float | None:
	return None if value in (None, "") else flt(value)
