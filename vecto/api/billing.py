# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Billing Queue tools (brief 0040 part 1): delivered loads still to invoice, and their customer invoices. Thin."""

from typing import Literal

import frappe
from frappe import _
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import billing_queue
from vecto.services.load import resolve_loads


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def queue(
	query: str | None = None,
	invoice_status: Literal[
		"to_invoice", "all", "waiting_for_pod", "no_customer_rate", "ready", "draft", "submitted"
	]
	| None = None,
	customer: str | None = None,
	carrier: str | None = None,
	sort: list[dict] | str | None = None,
	limit: int = 30,
	cursor: str | None = None,
) -> dict:
	"""READ: the Billing Queue: delivered loads you can see, still to invoice or invoiced in Billing.

	Use to answer "what is ready to invoice?" or "which loads wait for a POD?", and before
	vecto.api.billing.create_invoices. invoice_status is read from the load and its ERPNext Sales Invoice:
	waiting_for_pod (delivered, POD not received), no_customer_rate, ready (can be invoiced now), draft (a draft
	Sales Invoice) or submitted. carrier_bill is waiting, draft or submitted from the carrier's Purchase Invoice.

	Args:
		query: Part of a load number, PO number or customer name.
		invoice_status: Only loads in this invoice state. Defaults to to_invoice (waiting_for_pod, no_customer_rate
			and ready: no open customer invoice); all lists every state.
		customer: Only loads of this Shipper ID.
		carrier: Only loads of this Carrier ID.
		sort: List of {field, dir}; field one of load_number, customer, delivered, customer_rate, carrier_cost,
			margin, margin_percent, invoice_status; dir asc or desc. Defaults to customer, then load number.
		limit: Page size, 1 to 50. Defaults to 30.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, load_number, customer, customer_title, carrier, carrier_title, delivered (ISO 8601 with the
		facility's offset), pod_received, customer_rate, carrier_cost, margin, margin_percent, currency,
		invoice_status, invoice, invoice_cancelled, carrier_bill, purchase_invoice}], total, next_cursor, has_more,
		can_invoice}. invoice_cancelled: the load is still in Billing but its customer invoice was cancelled; invoice
		it again.
	"""
	if isinstance(sort, str):
		sort = frappe.parse_json(sort) if sort else None
	return billing_queue.queue(
		query=query,
		invoice_status=invoice_status,
		customer=customer,
		carrier=carrier,
		sort=sort,
		cursor=cursor,
		limit=limit,
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create_invoices(
	loads: list[str] | str,
	expected: dict | str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: make the customer's ERPNext Sales Invoice for several delivered loads at once (Billing Queue).

	Each load is invoiced as vecto.api.invoice.create_sales would: draft or submitted by TMS Settings, and the load
	moves to Billing. A load that can't be invoiced (no POD, no customer rate, already invoiced, not delivered) is
	skipped with its reason; one failing doesn't stop the others. Call with dry_run=true first and show what will
	be created and skipped; after the user confirms, call with dry_run=false and an idempotency_key. For one load,
	vecto.api.invoice.create_sales is simpler.

	Args:
		loads: Load Order IDs or load numbers, at most 50.
		expected: On the confirming call, what the preview showed: {load ID: {amount, currency, customer,
			customer_title, party, submit}} from preview.create; party null means the preview creates the ERPNext
			Customer. A load that would now invoice a different amount, currency, customer or ERPNext Customer, be
			submitted differently, or that isn't in it, is not invoiced (CHANGED_SINCE_PREVIEW). Leave it out to
			invoice whatever each load bills now.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended run.

	Returns:
		{ok, dry_run, replayed, preview: {create: [{load, load_number, customer, customer_title, party, amount,
		currency, submit}],
		skip: [{load, load_number, code, reason, invoice (the existing one when ALREADY_INVOICED)}]}, results: [{load, load_number, ok, invoice, errors}], errors}.
		Codes: NO_LOADS, TOO_MANY_LOADS, NOTHING_TO_INVOICE, IDEMPOTENCY_KEY_REQUIRED; per skipped load NOT_FOUND,
		NO_POD, NO_CUSTOMER_RATE, ALREADY_INVOICED, NOT_BILLABLE, BILLING_SETUP; per result CHANGED_SINCE_PREVIEW.
	"""
	if isinstance(loads, str):
		loads = frappe.parse_json(loads) if loads.strip().startswith("[") else [loads]
	if isinstance(expected, str):
		expected = frappe.parse_json(expected) if expected.strip() else None
		if expected is None:
			expected = "invalid"  # "null" or "": a value was sent, and it isn't a preview
	if expected is not None and not isinstance(expected, dict):
		raise frappe.ValidationError(_("expected is the preview's {load: {...}} map, or left out."))
	return billing_queue.create_invoices(
		resolve_loads(loads or []), expected=expected, dry_run=sbool(dry_run)
	)  # {} checks too: only leaving it out invoices whatever each load bills now
