# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Carrier tools (brief 0022): REST, Frappe's /api/v2/mcp `call_method`, the in-app chat. Thin adapters only."""

from typing import Literal

import frappe
from frappe.utils import sbool

from vecto.api.load import _list_arg
from vecto.mcp.registry import vecto_tool
from vecto.services import carrier
from vecto.services import compliance_check as registry_check

ComplianceState = Literal["compliant", "warning", "review", "blocked"]


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(
	query: str | None = None,
	compliance: list[ComplianceState] | str | None = None,
	equipment_type: str | None = None,
	home_base: str | None = None,
	insurance: Literal["expired", "within_30", "next_90"] | None = None,
	last_check: Literal["never", "stale"] | None = None,
	sort: list[dict] | str | None = None,
	limit: int = 20,
	cursor: str | None = None,
) -> dict:
	"""READ: find carriers the user can see, with compliance, insurance expiry, equipment and recent loads.

	Use to answer "which carriers…" questions (in review, insurance expiring, with reefers in Dallas) or to get a
	carrier ID before vecto.api.carrier.get. For tendering one load, use vecto.api.tender.carrier_options.

	Args:
		query: Text matched against the carrier name, MC number and USDOT number.
		compliance: One or more of compliant, warning (only findings the policy sets to Warn, e.g. insurance or a document that expires soon), review (needs
			attention before tendering) and blocked (Do Not Use). An empty list "[]" matches nothing.
		equipment_type: Equipment Type name, e.g. "Reefer".
		home_base: City, exact match.
		insurance: expired (or no expiry date), within_30 or next_90 days, by the earlier of auto and cargo.
		last_check: never (no registry check) or stale (never, or older than the region's freshness window).
		sort: List of {field, dir}; field one of carrier_name, mc_number, dot_number, compliance, insurance_expiry,
			home_base, loads_90d, on_time_pct, contact_name, last_compliance_check; dir asc or desc. Defaults to
			name, A to Z.
		limit: Page size, 1 to 50. Defaults to 20.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, carrier_name, status, mc_number, dot_number, compliance, compliance_reasons,
		insurance_expiry, equipment, home_base, city, state, top_lane, loads_90d, on_time_pct, contact_name, phone,
		last_compliance_check, url}], total, next_cursor, has_more}. loads_90d, on_time_pct (null until deliveries
		record actual times) and top_lane count loads the user may read. Errors: INVALID_FILTER, INVALID_SORT, INVALID_CURSOR.
	"""
	return carrier.search_carriers(
		query=query,
		compliance_state=[] if compliance in ([], "[]") else _list_arg(compliance),
		equipment_type=equipment_type,
		home_base=home_base,
		insurance=insurance,
		last_check=last_check,
		sort=_list_arg(sort),
		limit=limit,
		cursor=cursor,
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, record=("Carrier", "carrier_id"))
def get(carrier_id: str) -> dict:
	"""READ: one carrier with compliance, equipment, documents, the last 90 days and recent loads.

	Use after search, or when the user names a carrier. Includes `modified` and `editable` for an update.

	Args:
		carrier_id: Carrier record ID (`name` from vecto.api.carrier.search).

	Returns:
		The search fields plus {email, address_line_1, address_line_2, zip_code, notes, authority_status,
		safety_rating, auto_liability_amount, auto_liability_expiry, cargo_insurance_amount, cargo_insurance_expiry,
		compliance_detail (as vecto.api.carrier.compliance), equipment_types [{name, equipment_type, units, notes}],
		documents [{name, document_type, file, expiry_date, notes}], erpnext_supplier, portal_user, summary
		{loads_90d, on_time_pct, top_lane, top_lanes}, recent_loads (as vecto.api.load.search items), activity,
		modified, editable, can_edit_compliance}.
	"""
	return carrier.get_carrier(carrier_id)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def compliance(carrier_id: str) -> dict:
	"""READ: whether a carrier can be tendered and why not, and its last registry (FMCSA) check.

	Use before tendering, or when asked whether a carrier is compliant. To refresh it from FMCSA, use
	vecto.api.carrier.compliance_check.

	Args:
		carrier_id: Carrier record ID.

	Returns:
		{state, reasons: [{code, message, field, action (Block, Review, Warn)}], insurance: {auto, cargo: {amount,
		expiry, days_left, state}},
		documents: [{type, required, has_expiry, on_file, expiry, state}], blocked_by (the reason that blocks, or
		null), last_check: {snapshot, checked_at, checked_by, checked_by_title, result (Found, Not Found, Error),
		source, reused_until} or null, history (the last 10 checks, newest first, each with error_message and
		changes [{field, from, to}] against the Found check before it), registry_configured, can_run_check,
		registry_url (the regulator's public page for the carrier)}. The state is the worst
		action among the reasons, from the region's Compliance Policy: compliant, warning, review (tendering needs an
		override reason from a Carrier Manager or TMS Admin) or blocked (Do Not Use, the registry says it can't
		operate and its region is set to Blocked, or a rule set to Block; refused, no override). Reason codes:
		DO_NOT_USE, CARRIER_INACTIVE, AUTHORITY_NOT_ACTIVE, SAFETY_UNSATISFACTORY, OUT_OF_SERVICE,
		NOT_ALLOWED_TO_OPERATE, INSURANCE_MISSING, INSURANCE_EXPIRED, INSURANCE_EXPIRING,
		AUTO_LIABILITY_BELOW_MINIMUM, CARGO_INSURANCE_BELOW_MINIMUM, DOCUMENT_MISSING, DOCUMENT_EXPIRED,
		DOCUMENT_EXPIRING.
	"""
	return carrier.compliance(carrier_id)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create(values: dict | str, dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: create a carrier with its details, equipment, compliance and documents.

	Call with dry_run=true first and show the preview; then dry_run=false with an idempotency_key. Only a Carrier
	Manager or TMS Admin may set status and compliance fields.

	Args:
		values: {carrier_name (required), status (Active, Inactive, Do Not Use), mc_number, dot_number,
			contact_name, phone (with country code), email, address_line_1, address_line_2, city, state, zip_code,
			erpnext_supplier, portal_user, notes, authority_status (Not Checked, Active, Inactive, Revoked),
			safety_rating (Not Rated, Satisfactory, Conditional, Unsatisfactory), auto_liability_amount,
			auto_liability_expiry, cargo_insurance_amount, cargo_insurance_expiry (ISO dates), equipment_types
			[{equipment_type, units, notes}], documents [{document_type (Carrier Document Type), file, expiry_date,
			notes}]}.
		dry_run: Preview only; nothing is created. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended carrier.

	Returns:
		{ok, dry_run, replayed, carrier, modified, url, preview: {changes}, errors: [{code, message, hint, field}]}.
		Codes: REQUIRED, LINK_NOT_FOUND, INVALID_OPTION, INVALID_NUMBER, NOT_PERMITTED_FIELD, FIELD_NOT_EDITABLE,
		INVALID_ROWS, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return carrier.create_carrier(values, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def update(
	carrier_id: str,
	changes: dict | str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: edit a carrier's details, equipment, compliance and documents.

	Call with dry_run=true first and show the field-by-field preview; after the user confirms, call again with
	dry_run=false and an idempotency_key.

	Args:
		carrier_id: Carrier record ID.
		changes: Any of the fields vecto.api.carrier.create takes. `equipment_types` and `documents` are the full
			new lists: rows with `name` (from vecto.api.carrier.get) are kept and updated, rows without one are
			added, rows left out are removed.
		modified: The `modified` value from vecto.api.carrier.get. If the carrier changed since, nothing is
			written and CARRIER_CHANGED is returned.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, carrier, modified, url, preview: {changes: [{doctype, name, field, from, to}]},
		errors}. Codes: as vecto.api.carrier.create, plus CARRIER_CHANGED, ROW_NOT_FOUND, NO_CHANGE.
	"""
	if isinstance(changes, str):
		changes = frappe.parse_json(changes)
	return carrier.update_carrier(carrier_id, changes, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def registry_lookup(id_type: Literal["dot", "mc"], value: str) -> dict:
	"""READ: find a carrier in the regulator's registry (FMCSA in the US) by USDOT or MC number.

	Use to fill in a new carrier before vecto.api.carrier.create, and to see whether Vecto already has it. Not for
	checking an existing carrier: use vecto.api.carrier.compliance_check. Needs permission to add or edit carriers.

	Args:
		id_type: dot (USDOT number) or mc (MC number).
		value: The number; "MC-123456" and "123456" are the same MC.

	Returns:
		{region, source, matches: [{dot_number, mc_number, legal_name, dba_name, phone, address_line_1, city, state,
		zip_code, country, allowed_to_operate, authority_status, safety_rating, out_of_service, out_of_service_date,
		bipd_on_file, cargo_on_file, existing_carrier: {name, carrier_name} or null}]}. An empty list means the
		registry has no such carrier. Errors: INVALID_IDENTIFIER, REGION_NOT_CONFIGURED (no key or the region is
		off), REGISTRY_UNAVAILABLE, REGISTRY_REJECTED.
	"""
	return registry_check.registry_lookup(id_type, value)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def compliance_check(
	carrier_id: str,
	force: bool | str = False,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: check a carrier against the regulator's registry (FMCSA in the US) and update it.

	Call with dry_run=true first and show the preview (carrier changes and the compliance state they lead to); after
	the user confirms, call again with dry_run=false and an idempotency_key. The registry's authority, safety rating,
	out of service and allowed to operate replace what was entered by hand; insurance and documents don't change.
	Dispatchers, Carrier Managers and TMS Admins may run it.

	Args:
		carrier_id: Carrier record ID. The carrier needs a USDOT number, or an MC number.
		force: Ask the registry even if a check within the region's freshness window (24 hours by default) exists.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended check.

	Returns:
		{ok, dry_run, replayed, carrier, result (Found, Not Found or Error), reused (an earlier check was used),
		message, preview: {changes: [{doctype, name, field, from, to}]}, compliance: {state, reasons}, snapshot,
		last_check, errors}. Not Found records the check and changes nothing on the carrier. Codes:
		CARRIER_NOT_FOUND, NOT_PERMITTED, IDENTIFIER_MISSING, INVALID_IDENTIFIER, REGION_NOT_CONFIGURED,
		REGISTRY_UNAVAILABLE, REGISTRY_REJECTED (a failed call is recorded as an Error check on commit),
		IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	return registry_check.check_carrier(carrier_id, dry_run=sbool(dry_run), force=sbool(force))


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def compliance_events(
	carrier_id: str | None = None,
	since: str | None = None,
	limit: int = 20,
	cursor: str | None = None,
) -> dict:
	"""READ: what changed in carriers' registry answers (FMCSA in the US), newest first.

	Use for "what changed with my carriers this week?" or one carrier's changes. Each event is a check that found a
	change against the carrier's check before it: out of service, back in service, authority, allowed to operate,
	safety rating or insurance on file; or (kind POLICY_CHANGED) a compliance policy change that moved the carrier's
	state. Not for the carrier's current state: use vecto.api.carrier.compliance.

	Args:
		carrier_id: Only this carrier's events.
		since: ISO 8601 date or time; only events checked at or after it.
		limit: Events per page, 1 to 50. Defaults to 20.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, carrier, carrier_title, region, checked_at, kinds (STATE_CHANGED, OUT_OF_SERVICE,
		BACK_IN_SERVICE, AUTHORITY_CHANGED, ALLOWED_TO_OPERATE_CHANGED, SAFETY_RATING_CHANGED, INSURANCE_CHANGED,
		POLICY_CHANGED), changes: [{field, from, to}] (for a policy change, field is RULE.action, RULE.days or
		RULE.amount), state_before, state_after (compliant, warning, review, blocked), message, notified_count,
		snapshot (null for a policy change), compliance_policy, policy_change (the policy change in words, else
		null)}], next_cursor}. Only carriers you can read. Errors: INVALID_DATE, INVALID_CURSOR.
	"""
	from vecto.services import compliance_monitor

	return compliance_monitor.events(carrier=carrier_id, since=since, limit=limit, cursor=cursor)
