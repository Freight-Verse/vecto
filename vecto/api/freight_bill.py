# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Freight bill tools (brief 0040 part 2): carriers' invoices, audited against the load and approved into the
ERPNext Purchase Invoice. Thin: the rules live in services/freight_bill.py."""

from typing import Literal

import frappe
from frappe.utils import flt, sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import freight_bill

# A tool here that takes `name` is about this record (the audit, brief 0048).
RECORD_DOCTYPE = "Freight Bill"


def _list(value) -> list:
	if isinstance(value, str):
		value = value.strip()
		return frappe.parse_json(value) if value.startswith("[") else [value] if value else []
	return list(value or [])


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(
	query: str | None = None,
	view: Literal["to_review", "all"] = "to_review",
	status: str | None = None,
	carrier: str | None = None,
	load: str | None = None,
	sort: list[dict] | str | None = None,
	limit: int = 30,
	cursor: str | None = None,
) -> dict:
	"""READ: freight bills (carriers' invoices) you can see, with their audit and payment.

	Use to answer "which carrier bills wait for review?", "is FB-0412 paid?" or before vecto.api.freight_bill.get.
	audit is the line check that needs the most attention: Not Agreed (a charge the load doesn't have), Over Agreed,
	Under Agreed, Missing From Bill, Within Tolerance or Matches. status_category is Received, Disputed, Approved,
	Posted or Cancelled (the status name is configurable). payment comes from the ERPNext Purchase Invoice.

	Args:
		query: Part of a bill number, carrier invoice number, load number or carrier name.
		view: to_review (Received and Disputed, the default) or all.
		status: Only bills with this Freight Bill Status.
		carrier: Only bills from this Carrier ID.
		load: Only bills for this load (ID or load number).
		sort: List of {field, dir}; field one of bill_number, carrier, load, billed, agreed, difference, due_date,
			bill_date, audit, status; dir asc or desc. Defaults to newest first.
		limit: Page size, 1 to 50. Defaults to 30.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, bill_number, carrier, carrier_title, load, load_number, carrier_invoice, bill_date, due_date,
		currency, status, status_category, status_color, audit, billed, agreed, approved, difference,
		purchase_invoice, payment: {status, submitted, outstanding, total} | null, url}], total, next_cursor,
		has_more, can_create}.
	"""
	if isinstance(sort, str):
		sort = frappe.parse_json(sort) if sort.strip() else None
	return freight_bill.search(
		query=query,
		view=view,
		status=status,
		carrier=carrier,
		load=load,
		sort=sort,
		cursor=cursor,
		limit=limit,
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, record=("Freight Bill", "name"))
def get(name: str) -> dict:
	"""READ: one freight bill with each line checked against the load's agreed carrier amounts.

	Use before approving, disputing or resolving a bill. Each line has billed, agreed (null when the load has no such
	charge), approved (what Approve pays), check and check_text. checks are POD Received, Duplicate Invoice Number and
	Within Tolerance. can_approve is false while a Not Agreed line is neither accepted nor cut (see undecided).

	Args:
		name: Freight Bill ID or bill number (FB-0412).

	Returns:
		{name, bill_number, carrier, carrier_title, load, load_number, lane, carrier_invoice, bill_date, due_date,
		currency, status, status_category, status_color, audit, billed, agreed, approved, lines: [{name, line_type,
		accessorial, charge, description, billed, agreed, approved, check, check_text, decision, reason,
		load_charge}], checks: [{key, ok, label, text}], dispute_reason, pay_amount, dispute_message,
		purchase_invoice, purchase_invoice_url, payment, attachment, entered_by, entered_on, modified, other_bills,
		can_approve, can_dispute, can_resolve, undecided, url}.
	"""
	return freight_bill.get(name)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create(
	carrier: str,
	load: str,
	carrier_invoice: str,
	lines: list[dict] | str,
	bill_date: str | None = None,
	due_date: str | None = None,
	attachment: str | None = None,
	tax: float | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: enter a carrier's invoice for a load as a freight bill. TMS Finance or a TMS Admin.

	Enter the invoice as the carrier wrote it; Vecto checks each line against the load. Call with dry_run=true first
	and show the preview (with the line checks and other_bills, another bill from this carrier for the load); after
	the user confirms, call with dry_run=false and an idempotency_key. Vecto sends nothing to the carrier.

	Args:
		carrier: Carrier ID; the load's assigned carrier.
		load: Load Order ID or load number.
		carrier_invoice: The carrier's invoice number. The same number from the same carrier is refused.
		bill_date: The invoice date, ISO 8601 (YYYY-MM-DD). Defaults to today on the site.
		lines: [{charge, billed, description}]; charge is Linehaul, Fuel Surcharge or a charge code name.
		due_date: ISO 8601 date. Defaults to the carrier's ERPNext payment terms.
		attachment: URL of the carrier's PDF uploaded to Vecto.
		tax: The tax on the carrier's invoice, 0 or more; defaults to 0. Approve puts it on the Purchase Invoice through
			the carrier's ERPNext purchase tax template (TAX_SETUP when none applies).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, bill (as vecto.api.freight_bill.get), other_bills,
		errors}. Codes: NOT_PERMITTED, LOAD_NOT_FOUND, WRONG_CARRIER, DUPLICATE_INVOICE, NO_LINES, UNKNOWN_CHARGE,
		INVALID_VALUE, VALIDATION, IDEMPOTENCY_KEY_REQUIRED.
	"""
	values = {
		"carrier": carrier,
		"load": load,
		"carrier_invoice": carrier_invoice,
		"bill_date": bill_date,
		"due_date": due_date,
		"attachment": attachment,
		"tax": tax,
		"lines": _list(lines),
	}
	return freight_bill.create(values, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def approve(
	name: str,
	lines: list[dict] | str | None = None,
	modified: str | None = None,
	expected: float | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: approve a freight bill and create the carrier's ERPNext Purchase Invoice. TMS Finance or a TMS Admin.

	Approve pays each line's approved amount (from vecto.api.freight_bill.get; it starts at the smaller of billed
	and agreed). Every Not Agreed line needs decision Accepted (adds an approved carrier charge to the load and pays
	what was billed) or Cut (pays nothing). Approving more than agreed needs a reason. The invoice is a draft or
	submitted by TMS Settings; approving is not paying. Call with dry_run=true first and show the preview; after the
	user confirms, call with dry_run=false and an idempotency_key.

	Args:
		name: Freight Bill ID or bill number.
		lines: Optional edits [{line (the line's name), approved, reason, decision (Accepted or Cut)}].
		modified: The bill's `modified` from vecto.api.freight_bill.get when the preview was shown; a bill changed
			since is refused with RECORD_CHANGED, so the invoice matches the preview.
		expected: The amount the preview would pay, tax included (its bill.payable); a different amount now (the load changed) is
			refused with RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, bill, errors}. Codes: NOT_PERMITTED, RECORD_CHANGED,
		NOT_OPEN,
		NOT_DECIDED, CANT_ACCEPT, REASON_REQUIRED, INVALID_VALUE, NOTHING_TO_PAY, FIRST_INVOICE_DRAFT (a later
		bill waits for the load's first carrier invoice to be submitted, then goes on a supplemental invoice),
		NOT_BILLABLE, BILLING_SETUP, TAX_SETUP, VALIDATION, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return freight_bill.approve(
		name,
		_list(lines) if lines else None,
		modified=modified,
		expected=flt(expected) if expected not in (None, "") else None,
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def dispute(
	name: str,
	reason: str,
	pay_amount: float | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: dispute a Received freight bill: record why and what we'll pay. TMS Finance or a TMS Admin.

	Vecto sends nothing to the carrier: the result has a message to copy and send by phone or email. Resolve it later
	with vecto.api.freight_bill.resolve. Call with dry_run=true first; after the user confirms, call with
	dry_run=false and an idempotency_key.

	Args:
		name: Freight Bill ID or bill number.
		reason: Why the bill is disputed, in a sentence the carrier can read.
		pay_amount: What we'll pay. Defaults to the approved amounts; send the preview's bill.pay_amount when
			confirming, so the amount recorded is the one shown.
		modified: The bill's `modified` from vecto.api.freight_bill.get. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, bill, message, errors}. Codes: NOT_PERMITTED,
		RECORD_CHANGED, NOT_OPEN, REASON_REQUIRED, INVALID_VALUE, VALIDATION, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return freight_bill.dispute(name, reason, pay_amount, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def resolve(
	name: str,
	action: Literal["corrected", "accept_as_billed"],
	lines: list[dict] | str | None = None,
	carrier_invoice: str | None = None,
	bill_date: str | None = None,
	tax: float | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: resolve a disputed freight bill. TMS Finance or a TMS Admin.

	corrected records the carrier's corrected bill: its lines replace the billed ones and are checked again, and the
	bill is Received again to approve. accept_as_billed approves every line at the billed amount and creates the
	Purchase Invoice, as vecto.api.freight_bill.approve does. Call with dry_run=true first; after the user confirms,
	call with dry_run=false and an idempotency_key.

	Args:
		name: Freight Bill ID or bill number.
		action: corrected or accept_as_billed.
		lines: For corrected: [{charge, billed, description}] as on the corrected invoice.
		carrier_invoice: For corrected: the corrected invoice's number, when it has a new one.
		bill_date: For corrected: its date, ISO 8601.
		tax: For corrected: its tax, when it changed.
		modified: The bill's `modified` when the preview was shown; a bill changed since is refused (RECORD_CHANGED).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, bill, errors}. Codes: NOT_PERMITTED,
		RECORD_CHANGED, NOT_OPEN, NO_LINES, UNKNOWN_CHARGE, INVALID_VALUE, DUPLICATE_INVOICE, VALIDATION, approve's codes for
		accept_as_billed, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return freight_bill.resolve(
		name,
		action,
		lines=_list(lines) if lines else None,
		carrier_invoice=carrier_invoice,
		bill_date=bill_date,
		tax=tax,
		modified=modified,
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def approve_matched(
	bills: list[str] | str,
	versions: dict | str | None = None,
	amounts: dict | str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: approve several freight bills whose every line Matches or is Within Tolerance. TMS Finance or a TMS Admin.

	Each bill is approved as vecto.api.freight_bill.approve would, at its default amounts; a bill with a line Not
	Agreed, Over Agreed, Under Agreed or Missing From Bill, or already approved, is skipped with the reason, and one failing doesn't stop
	the others. Call with dry_run=true first and show what will be approved and skipped; after the user confirms, call
	with dry_run=false and an idempotency_key.

	Args:
		bills: Freight Bill IDs or bill numbers, at most 50.
		versions: {bill: modified} from the preview's approve rows; a bill changed since is not approved (its result
			says RECORD_CHANGED).
		amounts: {bill: amount} from the preview's approve rows; a bill that would now pay another amount is not
			approved (RECORD_CHANGED).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended run.

	Returns:
		{ok, dry_run, replayed, preview: {approve: [{bill, bill_number, carrier_title, amount, currency, modified}], skip: [{bill,
		bill_number, code, reason}]}, results: [{bill, bill_number, ok, purchase_invoice, errors}], errors}. Codes:
		NO_BILLS, TOO_MANY_BILLS, NOTHING_TO_APPROVE, NOT_PERMITTED, IDEMPOTENCY_KEY_REQUIRED; per skipped bill
		NOT_FOUND, NOT_OPEN, NOT_MATCHED, and approve's codes.
	"""
	if isinstance(versions, str):
		versions = frappe.parse_json(versions)
	if isinstance(amounts, str):
		amounts = frappe.parse_json(amounts)
	return freight_bill.approve_matched(
		_list(bills), versions=versions, amounts=amounts, dry_run=sbool(dry_run)
	)
