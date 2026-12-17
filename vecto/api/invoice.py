# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Invoice tools (brief 0020): draft ERPNext invoices from a load. REST, MCP `call_method`, chat and the SPA. Thin."""

import frappe
from frappe.utils import sbool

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
	load: str, submit: bool | str = False, dry_run: bool | str = True, idempotency_key: str | None = None
) -> dict:
	"""WRITE: create the customer's draft ERPNext Sales Invoice for a delivered Load Order; the load moves to Billing.

	Lines: linehaul, fuel surcharge and accessorials billed to the customer; the total equals the load's total sell.
	By default the invoice is saved as a draft for finance to review and submit in ERPNext; with submit=true it is
	submitted at once (needs ERPNext submit permission on Sales Invoice). If the customer has no ERPNext Customer
	yet, one is created and linked. Call with dry_run=true first and show the preview; then dry_run=false with an
	idempotency_key. Don't use for a load that isn't delivered or already has a customer invoice.

	Args:
		load: Load Order ID or load number.
		submit: Submit the invoice in ERPNext when saving. Defaults to false (draft).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, load, invoice, invoice_url, lines [{item_code, description, qty, rate, amount}],
		net_total, currency, party_created, submitted, preview, errors}. Codes: NOT_BILLABLE, ALREADY_INVOICED, BILLING_SETUP,
		TOTALS_MISMATCH, VALIDATION, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return billing.sales_invoice(resolve_load(load), submit=sbool(submit), dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create_purchase(
	load: str,
	bill_no: str | None = None,
	bill_date: str | None = None,
	submit: bool | str = False,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: create the carrier's draft ERPNext Purchase Invoice for a delivered Load Order.

	Lines: linehaul, fuel surcharge and accessorials owed to the carrier; the total equals the load's total buy. A
	draft unless submit=true. If the carrier has no ERPNext Supplier yet, one is created and linked. Call with dry_run=true first;
	then dry_run=false with an idempotency_key.

	Args:
		load: Load Order ID or load number.
		bill_no: The carrier's own invoice number.
		bill_date: The carrier's invoice date, ISO 8601 (YYYY-MM-DD).
		submit: Submit the Purchase Invoice in ERPNext when saving. Defaults to false (draft).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		Same shape as create_sales. Codes: NOT_BILLABLE, NO_CARRIER, ALREADY_BILLED, BILLING_SETUP, TOTALS_MISMATCH,
		VALIDATION, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return billing.purchase_invoice(
		resolve_load(load),
		bill_no=bill_no or None,
		bill_date=bill_date or None,
		submit=sbool(submit),
		dry_run=sbool(dry_run),
	)
