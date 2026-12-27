# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Tender tools (brief 0017): REST, Frappe's /api/v2/mcp `call_method`, the in-app chat and the SPA. Thin."""

from typing import Literal

import frappe
from frappe.utils import flt, sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import tendering
from vecto.services.load import resolve_load
from vecto.services.tendering import resolve_tender


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def carrier_options(load: str) -> list[dict]:
	"""READ: carriers to tender a Load Order to, best first.

	Use before vecto.api.tender.create to suggest carriers. Blocked carriers (Do Not Use, or FMCSA says they can't
	operate) are listed last with the reason and can't be tendered. Compliance is the stored state; create checks
	FMCSA again when the last check is out of date.

	Args:
		load: Load Order ID or load number, e.g. L-00042.

	Returns:
		[{carrier, carrier_title, status, compliance (compliant, warning, review, blocked), compliance_reasons
		(messages), blocked_reason, has_equipment,
		lane_loads, last_offer, margin, margin_pct, margin_band}]. last_offer is the carrier's latest offer on this lane;
		margin is what the load would make at that offer (full carrier cost), in the load's currency. margin_band is
		low, fair or good by the percent limits in TMS Settings, or null without an offer or a sell rate.
	"""
	return tendering.carrier_options(resolve_load(load))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create(
	load: str,
	carrier: str,
	offered_rate: float | str | None = None,
	expiry_hours: float | str = 2,
	override_reason: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: offer a Load Order to a carrier (a tender); the load moves to the Tendering category.

	Call with dry_run=true first and show the preview; then dry_run=false with an idempotency_key.

	Args:
		load: Load Order ID or load number.
		carrier: Carrier record ID (from carrier_options).
		offered_rate: The linehaul offered to the carrier, in the load's currency.
		expiry_hours: Hours until the offer expires. Defaults to 2.
		override_reason: Why a carrier whose compliance needs review is tendered anyway. Only a Carrier Manager or
			TMS Admin may give one; show the reasons from COMPLIANCE_REVIEW to the user first.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, load, tender, tender_number, preview, compliance_check, warnings, errors}. When
		the carrier's last FMCSA check is out of date and the region requires a fresh one, the tender asks FMCSA
		first and decides on that answer: compliance_check is {at, reused, ran_now, result, message}, else null.
		warnings may hold REGISTRY_OUT_OF_DATE (region doesn't require a fresh check). Codes: CARRIER_NOT_FOUND,
		CARRIER_BLOCKED (no override), COMPLIANCE_REVIEW (carries `reasons`; REGISTRY_UNCHECKED when FMCSA
		couldn't be checked), OVERRIDE_NOT_PERMITTED, TENDER_NOT_ALLOWED, TENDER_EXISTS, INVALID_NUMBER,
		IDEMPOTENCY_KEY_REQUIRED.
	"""
	return tendering.create_tender(
		resolve_load(load),
		carrier,
		None if offered_rate in (None, "") else float(offered_rate),
		float(expiry_hours or 2),
		override_reason=override_reason,
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def respond(
	tender: str,
	answer: Literal["accept", "reject"],
	reason: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
	expected_rate: float | str | None = None,
) -> dict:
	"""WRITE: record a carrier's answer to a tender.

	accept assigns the carrier and the offered rate to the load and moves it to Covered (other open offers are
	cancelled). reject needs a reason; the load goes back to Planning if no other offer is open.

	Args:
		tender: Tender ID.
		answer: accept or reject.
		reason: Why the carrier rejected (required for reject).
		expected_rate: For accept: the offered rate the preview showed. If the offer changed since (a counter was
			recorded), accept is refused with RATE_CHANGED. Send it when committing.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, tender, load, offered_rate (accept: the offer to send back as expected_rate),
		preview, compliance_check, warnings, errors}. accept runs the same
		compliance check as create (FMCSA first when out of date). Codes: INVALID_ANSWER, TENDER_CLOSED,
		TENDER_EXPIRED, RATE_CHANGED, ALREADY_COVERED, CARRIER_BLOCKED (accept only, no override), COMPLIANCE_REVIEW (accept
		only: the carrier now needs a review and the tender was sent without an override reason), REASON_REQUIRED,
		IDEMPOTENCY_KEY_REQUIRED.
	"""
	return tendering.respond(
		tender,
		answer,
		reason,
		expected_rate=None if expected_rate in (None, "") else flt(expected_rate),
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def counter(
	tender: str,
	rate: float | str,
	side: Literal["Carrier", "Us"],
	notes: str | None = None,
	expiry: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: record a counter offer on a Pending tender, from the carrier or from us.

	Use for "Counter Great Plains at $1,350 on L-13728" (side Us) or "they came back at $1,450" (side Carrier); find
	the tender in vecto.api.load.get's tenders. The tender stays Pending and its offered rate becomes the counter, so
	accepting it (vecto.api.tender.respond) accepts the latest rate. Nothing is sent to the carrier. Show the
	preview's margin before and after first; a Low margin is a warning only.

	Args:
		tender: Tender ID or tender number.
		rate: The counter rate, in the tender's currency.
		side: Carrier (the carrier countered) or Us (we countered).
		notes: Optional note kept with the counter.
		expiry: Optional new expiry, ISO 8601 in system time; otherwise the tender's expiry stays.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, tender, load, preview, margin: {now, after}, warnings, errors}. now and after are
		{rate, margin, margin_pct, band} (band low, fair, good or null). warnings may hold LOW_MARGIN. Codes:
		TENDER_CLOSED, TENDER_EXPIRED, ALREADY_COVERED, INVALID_RATE, INVALID_SIDE, INVALID_EXPIRY, NO_CHANGE,
		IDEMPOTENCY_KEY_REQUIRED.
	"""
	return tendering.counter(
		resolve_tender(tender), rate, side, notes, expiry or None, dry_run=sbool(dry_run)
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def cancel(
	tender: str,
	reason: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: withdraw an open tender. The load goes back to Planning if no other offer is open.

	Args:
		tender: Tender ID.
		reason: Optional note.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, tender, load, preview, errors}. Codes: TENDER_CLOSED, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return tendering.cancel_tender(tender, reason, dry_run=sbool(dry_run))
