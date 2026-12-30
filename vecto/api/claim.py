# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Claim tools (brief 0044): cargo claims on loads, filing with the carrier, payments and the decision. Thin adapters
over `services.claims`."""

from typing import Literal

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import claims

# A tool here that takes `name` is about this record (the audit, brief 0048).
RECORD_DOCTYPE = "Claim"


def _json(value):
	if isinstance(value, str):
		return frappe.parse_json(value) if value.strip() else None
	return value


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(
	query: str | None = None,
	status: str | None = None,
	category: Literal["Collecting Evidence", "Under Review", "Filed", "Settled", "Denied"] | None = None,
	carrier: str | None = None,
	shipper: str | None = None,
	load: str | None = None,
	view: Literal["all", "open"] | None = None,
	sort: list[dict] | str | None = None,
	limit: int = 30,
	cursor: str | None = None,
) -> dict:
	"""READ: cargo claims you can see, the next deadline first: type, load, carrier, customer, amount and status.

	Use to answer "which claims are open against Pecos Valley?" or "which claim deadlines come next?", or before
	vecto.api.claim.get. A status is one of the site's Claim Statuses; its status_category (Collecting Evidence, Under
	Review, Filed, Settled, Denied) is the fixed meaning. next_deadline is the date that comes next: filing before the
	claim is filed, then the carrier's acknowledgement and decision.

	Args:
		query: Part of a claim number, load number, carrier or customer name.
		status: Only claims with this Claim Status.
		category: Only claims whose status is in this fixed category, whatever the site calls it.
		carrier: Only claims against this carrier (Carrier ID).
		shipper: Only this customer's claims (Shipper ID).
		load: Only claims on this load (Load Order ID or load number).
		view: all (the default) or open: claims not yet settled or denied.
		sort: [{field, dir: asc|desc}] by claim_number, status, claim_type, net_claim, filed_on, next_deadline or
			creation. Defaults to the next deadline first, then the newest.
		limit: Page size, 1 to 50. Defaults to 30.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, claim_number, status, status_category, status_color, claim_type, load, load_number, carrier,
		carrier_title, shipper, shipper_title, currency, net_claim, paid_amount, filed_on, next_deadline, url}], total,
		next_cursor, has_more, can_create}.
	"""
	return claims.search(
		query=query,
		status=status,
		category=category,
		carrier=carrier,
		shipper=shipper,
		load=load,
		view=view,
		sort=_json(sort),
		limit=limit,
		cursor=cursor,
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, record=("Claim", "name"))
def get(name: str) -> dict:
	"""READ: one claim with what happened, its lines and amounts, who pays, payments, progress and deadlines.

	Use before changing or filing a claim. Amounts are in the load's currency: claimed_amount (product and other
	lines), salvage_amount (comes off), freight_amount, net_claim = claimed + freight - salvage, paid_amount. Only lines
	marked claimed count. over_insurance is true when the net claim is above the carrier's cargo insurance, compared
	only when the claim is in the company's currency (never converted). actions lists what you may do now (save,
	file, record_payment, settle, deny, reopen).

	Args:
		name: The claim's ID or number (CL-0019).

	Returns:
		{name, claim_number, status, status_category, status_color, claim_type, load, load_number, carrier,
		carrier_title, shipper, shipper_title, currency, what_happened, reported_by, reported_on, responsible_party,
		responsible_carrier, responsible_carrier_title, why, insurer, policy_number, customer_remedy, file_to, notes,
		lines: [{name, idx, kind, description, amount, source, claimed}], payments: [{name, idx, paid_on, amount, payer,
		reference}], claimed_amount, salvage_amount, freight_amount, net_claim, paid_amount, insurance_limit,
		insurance_currency, over_insurance, filed_on, acknowledged_on, decided_on, settled_on, denied_reason,
		deadlines: {file_by, acknowledge_by, decide_by}, next_deadline, progress: [{step, label, on, done}],
		attachments: [{name, file_name, file_url, is_image, created, file_size, content_hash}], modified, can_edit,
		actions, url}.
	"""
	return claims.get(name)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	values: dict | str,
	name: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: open a claim on a load, or change one. Claims Managers change claims; Dispatchers and Account Managers
	may open one.

	A claim is opened on a load that is In Transit or later; it takes the load's carrier, customer and currency, and
	Responsible starts as that carrier. Before filing, the details and lines change; after filing only the carrier's
	dates (acknowledged_on, decided_on) and notes. Call with dry_run=true first and show the preview; after the user
	confirms, call again with dry_run=false and an idempotency_key.

	Args:
		values: To open: load (ID or number), claim_type (Damage, Shortage, Loss) and any details. Details:
			what_happened, reported_by, reported_on, responsible_party (Carrier, Shipper, Consignee, Broker, Other),
			responsible_carrier, why, insurer, policy_number, customer_remedy, file_to (the carrier's claims email),
			notes, status (a Claim Status in Collecting Evidence or Under Review), lines (every line, replacing them:
			[{kind: Product|Salvage|Freight|Other, description, amount (0 or more; salvage comes off), source,
			claimed}]). After filing: acknowledged_on, decided_on, notes.
		name: The claim to change (ID or number). Leave out to open one.
		modified: The claim's `modified` from vecto.api.claim.get. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, warnings, claim, errors}. A warning says when the
		net claim is above the carrier's cargo insurance. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
		NOT_EDITABLE, UNKNOWN_FIELD, INVALID, NO_CHANGE, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return claims.save(name, _json(values) or {}, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def file(
	name: str,
	subject: str | None = None,
	message: str | None = None,
	attachments: list[str] | str | None = None,
	confirm: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: file the claim with the carrier: email it to File To with the claim form PDF and the picked photos and
	documents, then move it to Filed. Claims Managers only.

	Call with dry_run=true first and show the email (to, subject, message, attachments) and the confirm value; after
	the user confirms, call again with dry_run=false, the same values, that confirm and an idempotency_key. The claim
	is Filed only once the email is queued; if sending fails it stays unfiled and can be retried.

	Args:
		name: The claim's ID or number.
		subject: The email subject. Leave out for the default (claim, load and amount).
		message: The email text. Leave out for the default.
		attachments: File IDs of the claim's own photos and documents to attach (from vecto.api.claim.get).
		confirm: The confirm value of the dry run. Required to file.
		modified: The claim's `modified`. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is sent. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, confirm, email: {to, subject, message, attachments}, communication, preview, warnings,
		claim, errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, NOT_FILEABLE, NO_AMOUNT, NO_RECIPIENT,
		NO_RESPONSIBLE, NO_WHY, BAD_ATTACHMENT, NO_PRINT_FORMAT, NO_EMAIL_ACCOUNT, PREVIEW_CHANGED, VALIDATION,
		IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return claims.file(
		name,
		subject=subject,
		message=message,
		attachments=_json(attachments),
		confirm=confirm,
		modified=modified,
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def record_payment(
	name: str,
	amount: float | str,
	paid_on: str | None = None,
	payer: Literal["Carrier", "Insurer", "Other"] = "Carrier",
	reference: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: record money received on a filed claim, from the carrier, its insurer or another party. Claims Managers
	only. Nothing is posted to ERPNext.

	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key. A warning says when the payments go above the net claim.

	Args:
		name: The claim's ID or number.
		amount: The amount received, more than 0, in the claim's currency.
		paid_on: The date it was paid (YYYY-MM-DD), today or earlier. Defaults to today.
		payer: Carrier (the default), Insurer or Other.
		reference: A check number or payment reference.
		modified: The claim's `modified`. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, warnings, claim, errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
		NOT_FILED, INVALID, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return claims.record_payment(
		name,
		amount=amount,
		paid_on=paid_on,
		payer=payer,
		reference=reference,
		modified=modified,
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def settle(
	name: str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: close a filed claim as settled. Claims Managers only.

	Use when the carrier paid or agreed to the settlement. A warning says when the payments are below the net claim.
	Call with dry_run=true first; after the user confirms, call again with dry_run=false and an idempotency_key.

	Args:
		name: The claim's ID or number.
		modified: The claim's `modified`. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, warnings, claim, errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
		NOT_FILED, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return claims.settle(name, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def deny(
	name: str,
	reason: str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: close a filed claim as denied by the carrier, with the reason. Claims Managers only.

	vecto.api.claim.reopen moves a denied claim back to Under Review to correct and file it again. Call with
	dry_run=true first; after the user confirms, call again with dry_run=false and an idempotency_key.

	Args:
		name: The claim's ID or number.
		reason: Why the carrier denied it.
		modified: The claim's `modified`. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, warnings, claim, errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
		NOT_FILED, NO_REASON, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return claims.deny(name, reason=reason, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def reopen(
	name: str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: move a denied claim back to Under Review, to correct it and file it again. Claims Managers only.

	The filing date and the carrier's dates are cleared; payments stay. Call with dry_run=true first; after the user
	confirms, call again with dry_run=false and an idempotency_key.

	Args:
		name: The claim's ID or number.
		modified: The claim's `modified`. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, warnings, claim, errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
		NOT_DENIED, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return claims.reopen(name, modified=modified, dry_run=sbool(dry_run))
