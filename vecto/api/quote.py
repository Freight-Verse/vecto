# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Quote tools (brief 0041 part 2): price one load on a lane, from a rate sheet, recent loads or by hand. Thin."""

from typing import Literal

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import quote

# A tool here that takes `name` is about this record (the audit, brief 0048).
RECORD_DOCTYPE = "Quote"


def _json(value):
	if isinstance(value, str):
		return frappe.parse_json(value) if value.strip() else None
	return value


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(
	query: str | None = None,
	status: str | None = None,
	shipper: str | None = None,
	view: Literal["all", "open"] | None = None,
	sort: list[dict] | str | None = None,
	limit: int = 30,
	cursor: str | None = None,
) -> dict:
	"""READ: quotes you can see, newest first: customer, lane, equipment, pickup, totals, margin and status.

	Use to answer "which quotes are open for Acme?" or before vecto.api.quote.get. A status is one of the site's Quote
	Statuses; its status_category (Draft, Sent, Won, Lost, Expired) is the fixed meaning. band is the margin band (low,
	fair, good) against the margin limits in Settings.

	Args:
		query: Part of a quote number or customer name.
		status: Only quotes with this Quote Status.
		shipper: Only this customer's quotes (Shipper ID).
		view: all (the default) or open: Draft and Sent quotes only.
		sort: [{field, dir: asc|desc}] by quote_number, status, shipper, equipment_type, pickup_date, total_sell, total_buy, margin, margin_pct,
			valid_until or creation. Defaults to newest first.
		limit: Page size, 1 to 50. Defaults to 30.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, quote_number, status, status_category, status_color, shipper, shipper_title, origin,
		destination, lane, equipment_type, equipment_title, load_type, pickup_date, valid_until, currency, total_sell,
		total_buy, margin, margin_pct, band, load_order, url}], total, next_cursor, has_more, can_create}.
	"""
	return quote.search(
		query=query, status=status, shipper=shipper, view=view, sort=_json(sort), limit=limit, cursor=cursor
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, record=("Quote", "name"))
def get(name: str) -> dict:
	"""READ: one quote with its lane, freight, rates, fuel, charges, totals, margin against the minimum and target, and
	the lane's last 90 days.

	Use before vecto.api.quote.save, or to answer "what did we quote Acme for Dallas to Atlanta?". below_minimum is
	true when the margin is under the minimum (Settings' Low Margin Below); such a quote needs a TMS Admin's approval
	before it is sent. can_edit is true only for a Draft the user may change.

	Args:
		name: Quote ID or number, e.g. Q-1191.

	Returns:
		{name, quote_number, status, status_category, status_color, shipper, shipper_title, contact, carrier, carrier_title, origin,
		origin_title, destination, destination_title, equipment_type, equipment_title, load_type, pickup_date, weight,
		weight_uom, pieces, miles, commodity, currency, price_source, rate_sheet_sell, rate_sheet_buy, quoted_sell_rate,
		quoted_buy_rate, fuel_percent, fsc_sell, fsc_buy, accessorials: [{name, idx, accessorial, accessorial_title,
		description, quantity, rate, carrier_rate, billable_to, total, carrier_total}], total_sell, total_buy, margin,
		margin_pct, band, minimum_pct, target_pct, below_minimum, valid_until, approval, approved_by, approval_note,
		approved_sell, approved_buy, sent_on, won_on, lost_reason, load_order, load_number, notes, modified, can_edit,
		url, lane_history: {days, quotes, won, won_pct, currency, avg_sell, avg_buy, avg_margin_pct}}.
	"""
	return quote.get(name)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def price_sources(
	origin: str | None = None,
	destination: str | None = None,
	shipper: str | None = None,
	carrier: str | None = None,
	equipment_type: str | None = None,
	load_type: str | None = None,
	pickup_date: str | None = None,
	miles: float | None = None,
	weight: float | None = None,
	weight_uom: str | None = None,
	currency: str | None = None,
) -> dict:
	"""READ: the prices Vecto can offer for a lane, before or after the quote is saved (board 63's Price Sources).

	Contract is the linehaul sell from the customer's rate sheet (else the general tariff), the same lookup as the
	rate sheet's Test a Lane; a Per Mile line needs miles and a Per CWT line the weight. Recent Loads is the average
	linehaul sell and buy of your loads on this lane in the last 90 days (same facilities, else the same states), with
	the same equipment. Carrier Quote and Market Rate aren't available yet. Picking a source means saving its rates
	with vecto.api.quote.save and price_source; fuel and charges are added by the quote.

	Args:
		origin: TMS Location ID of the pickup.
		destination: TMS Location ID of the delivery.
		shipper: Shipper ID: whose rate sheet prices the Contract source's sell.
		carrier: Carrier ID: whose rate sheet prices the Contract source's buy. Without one, Contract has no buy.
		equipment_type: Equipment Type ID, e.g. Dry Van.
		load_type: Mode: FTL, LTL or Partial. Defaults to FTL.
		pickup_date: ISO date the sheet and fuel are read for. Defaults to today.
		miles: Miles, for Per Mile lines.
		weight: Weight, for Per CWT lines.
		weight_uom: UOM of the weight, e.g. lb or kg.
		currency: Only sheets and loads in this currency. Defaults to the company's.

	Returns:
		{fuel: {percent, table_name, price, price_date, reason}, sources: [{source: Contract|Recent Loads|Carrier
		Quote|Market Rate, available, title, sell, buy, detail, reason, sheet?, buy_sheet?, buy_reason?, needs?, loads?,
		match?}]}.
	"""
	return quote.price_sources(
		{
			"origin": origin,
			"destination": destination,
			"shipper": shipper,
			"carrier": carrier,
			"equipment_type": equipment_type,
			"load_type": load_type,
			"pickup_date": pickup_date,
			"miles": miles,
			"weight": weight,
			"weight_uom": weight_uom,
			"currency": currency,
		}
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	values: dict | str,
	name: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: create a quote, or change a Draft quote. Account Managers, Dispatchers and TMS Admins.

	The totals are worked out: sell = linehaul sell + fuel + customer charges, buy = linehaul buy + fuel + carrier
	charges; fuel is the active FSC table's percent for the pickup date's diesel price. The preview shows what changes
	and the money change. Sent, Won, Lost and Expired quotes aren't edited. Dry run first, then commit with an
	idempotency_key.

	Args:
		values: {shipper, contact, origin, destination, equipment_type, load_type: FTL|LTL|Partial, pickup_date,
			weight, weight_uom, pieces, miles, commodity, carrier, currency, quoted_sell_rate, quoted_buy_rate, valid_until, notes,
			price_source: Contract|Recent Loads|Entered, accessorials: [{accessorial, description, quantity, rate,
			carrier_rate, billable_to: Customer|Carrier|Both}]}. Only the fields sent change; accessorials, when sent,
			is every charge row. A charge without a rate takes its charge code's.
		name: Quote ID or number to change; empty to create.
		modified: The quote's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview: {changes, money}, quote (as vecto.api.quote.get), errors}. Codes:
		NOT_PERMITTED, NOT_FOUND, RECORD_CHANGED, NOT_EDITABLE, INVALID_FIELD, INVALID_VALUE, INVALID_DATE, REQUIRED,
		NO_CHANGE, VALIDATION.
	"""
	return quote.save(name, _json(values) or {}, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def send(
	name: str,
	subject: str | None = None,
	message: str | None = None,
	confirm: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: email a Draft or Sent quote with its PDF to the quote's contact, and mark it Sent.

	Use when the user says to send the quote. The dry run returns the email (to, subject, message, attachment) to
	show before sending; nothing is sent until the commit. Below the minimum margin the quote needs an approval for
	its exact totals first (vecto.api.quote.request_approval). Needs an outgoing email account on the site.

	Args:
		name: Quote ID or number.
		subject: The email subject; empty for the default ("Quote Q-0001: Dallas, TX → Atlanta, GA").
		message: The email body as plain text; empty for the default (lane, all-in price, pickup, valid until).
		confirm: Required on the commit: the `confirm` value the dry run returned. The send is refused
			(PREVIEW_CHANGED) when the recipient, subject, message or price changed since, so the customer gets what
			the user confirmed.
		modified: The quote's modified time as read.
		dry_run: Preview only; nothing is sent. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview: {changes}, email: {to, subject, message, attachment}, confirm, communication?,
		quote,
		errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, NOT_SENDABLE, NO_RECIPIENT, EXPIRED, NO_PRICE,
		NEEDS_APPROVAL, NO_PRINT_FORMAT, NO_EMAIL_ACCOUNT, PREVIEW_CHANGED, VALIDATION.
	"""
	return quote.send(
		name, subject=subject, message=message, confirm=confirm, modified=modified, dry_run=sbool(dry_run)
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def request_approval(
	name: str,
	note: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: ask a TMS Admin to approve a Draft quote whose margin is below the minimum, at its current totals.

	Use when Send says NEEDS_APPROVAL and the user wants to keep the price. TMS Admins get a notification. Any later
	change to the price cancels the request.

	Args:
		name: Quote ID or number.
		note: Why this price, for the approver.
		modified: The quote's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, quote, errors}. Codes: NOT_FOUND, NOT_PERMITTED,
		RECORD_CHANGED, NOT_DRAFT, NOT_BELOW_MINIMUM, ALREADY_PENDING, VALIDATION.
	"""
	return quote.request_approval(name, note=note, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def decide_approval(
	name: str,
	decision: Literal["Approved", "Rejected"],
	note: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: a TMS Admin approves or rejects a quote's pending approval.

	Use only for a quote whose approval is Pending. Approving lets it be sent at those exact totals; rejecting needs
	a reason.

	Args:
		name: Quote ID or number.
		decision: Approved or Rejected.
		note: The reason; required to reject.
		modified: The quote's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview: {changes}, quote, errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
		NOT_PENDING, PRICE_CHANGED, INVALID_VALUE, REASON_REQUIRED, VALIDATION.
	"""
	return quote.decide_approval(name, decision, note=note, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def mark_won(
	name: str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: the customer accepted a Sent quote; it moves to Won.

	Use when the user says the customer booked or accepted. Then vecto.api.quote.create_load makes the load.

	Args:
		name: Quote ID or number.
		modified: The quote's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview: {changes}, quote, errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
		NOT_SENT, VALIDATION.
	"""
	return quote.mark_won(name, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def mark_lost(
	name: str,
	reason: str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: the customer turned down a Draft or Sent quote; it moves to Lost with the reason.

	Args:
		name: Quote ID or number.
		reason: Why it was lost (price, service, no load); required.
		modified: The quote's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview: {changes}, quote, errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
		NOT_OPEN, REASON_REQUIRED, VALIDATION.
	"""
	return quote.mark_lost(name, reason, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create_load(
	name: str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: turn a Won quote into a Draft Load Order, once.

	The load gets the shipper, a pickup and a delivery stop, equipment, freight, linehaul and fuel both sides and
	the quote's charges as planned charges. The quote's carrier is returned as suggested_carrier for the tender; the
	load isn't assigned. A second call for the same quote is refused.

	Args:
		name: Quote ID or number.
		modified: The quote's modified time as read.
		dry_run: Preview only; no load or load number is made. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview: {changes}, proposed_load: {shipper, origin, destination, pickup_date,
		equipment_type, sell_rate, buy_rate, fsc_sell, fsc_buy, currency, stops, charges}, load, load_number,
		load_url, suggested_carrier, quote, errors}.
		Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, NOT_WON, ALREADY_CREATED, VALIDATION.
	"""
	return quote.create_load(name, modified=modified, dry_run=sbool(dry_run))
