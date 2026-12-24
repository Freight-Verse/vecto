# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load tools: REST, Frappe's /api/v2/mcp `call_method`, the in-app chat and Desk. Thin adapters only."""

from typing import Literal

import frappe
from frappe.utils import get_url_to_form, sbool

from vecto.exceptions import VectoError
from vecto.mcp.registry import service_source, vecto_tool
from vecto.services import load_activity, load_edit, load_lifecycle, load_missing, load_overview, load_query
from vecto.services.load import resolve_load, resolve_loads

StatusCategory = Literal[
	"Draft",
	"Planning",
	"Tendering",
	"Covered",
	"Dispatched",
	"In Transit",
	"Delivered",
	"Billing",
	"Closed",
	"Cancelled",
]


SortField = Literal[
	"load_number",
	"status",
	"pickup_date",
	"delivery_date",
	"equipment_type",
	"load_type",
	"po_number",
	"weight",
	"miles",
	"total_sell",
	"total_buy",
	"margin",
	"margin_pct",
	"modified",
]


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(
	query: str | None = None,
	status: list[str] | str | None = None,
	status_category: list[StatusCategory] | str | None = None,
	status_category_not: list[StatusCategory] | str | None = None,
	shipper: str | None = None,
	shipper_not: list[str] | str | None = None,
	carrier: str | None = None,
	carrier_assigned: bool | str | None = None,
	load_type: str | None = None,
	equipment_type: str | None = None,
	pickup_from: str | None = None,
	pickup_to: str | None = None,
	costed: bool | str | None = None,
	sort: list[dict] | str | None = None,
	group_by: Literal["status", "shipper", "assigned_carrier", "equipment_type", "load_type"] | None = None,
	limit: int = 20,
	cursor: str | None = None,
) -> dict:
	"""READ: find Load Orders the user can see, newest change first unless you pass `sort`.

	Use to answer "which loads…" questions or to get a load name before calling vecto.api.load.get.
	Filter by status category, not status name: status names are renamed per company. For one known
	load, call vecto.api.load.get instead.

	Args:
		query: Text matched against the load number, PO number and the shipper, origin, destination and
			carrier names.
		status: Load Status names, e.g. ["Tendered"] (names are configurable; prefer status_category for rules).
		status_category: One or more fixed lifecycle categories, e.g. ["Tendering", "Covered"].
		status_category_not: Categories to leave out, e.g. ["Closed", "Cancelled"].
		shipper: Shipper record ID (`shipper` from an earlier result).
		shipper_not: Shipper record IDs to leave out.
		carrier: Assigned Carrier record ID.
		carrier_assigned: true for loads with a carrier, false for loads without one.
		load_type: One of the Load Type options configured on Load Order (e.g. FTL, LTL).
		equipment_type: Equipment Type name, e.g. "Reefer".
		pickup_from: Earliest pickup date, ISO 8601 (YYYY-MM-DD).
		pickup_to: Latest pickup date, ISO 8601 (YYYY-MM-DD).
		costed: true for loads with a carrier cost (total_buy above 0), false for loads without one.
		sort: List of {field, dir}; field one of load_number, status, pickup_date, delivery_date,
			equipment_type, load_type, po_number, weight, miles, total_sell, total_buy, margin, margin_pct,
			modified; dir asc or desc.
		group_by: Return rows of one group together (status, shipper, assigned_carrier, equipment_type,
			load_type), before `sort`.
		limit: Page size, 1 to 50. Defaults to 20.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, load_number, status, status_category, shipper, shipper_title, origin, origin_title,
		destination, destination_title, pickup_date, delivery_date, assigned_carrier, assigned_carrier_title,
		equipment_type, miles, weight, weight_uom, load_type, dispatcher, dispatcher_title, po_number,
		total_sell, total_buy, margin, margin_pct, modified, url}], total, next_cursor, has_more}. Weight is in
		weight_uom, currency; money in the load's currency. `total` counts every match. `name` is the record ID (UUID); show
		people the load number and titles. Errors: UNKNOWN_CATEGORY, INVALID_SORT, INVALID_GROUP_BY, INVALID_CURSOR.
	"""
	return load_query.search_loads(
		query=query,
		status=_list_arg(status),
		status_category=_list_arg(status_category),
		status_category_not=_list_arg(status_category_not),
		shipper=shipper,
		shipper_not=_list_arg(shipper_not),
		carrier=carrier,
		carrier_assigned=None if carrier_assigned in (None, "") else sbool(carrier_assigned),
		load_type=load_type,
		equipment_type=equipment_type,
		pickup_from=pickup_from,
		pickup_to=pickup_to,
		costed=None if costed in (None, "") else sbool(costed),
		sort=_list_arg(sort),
		group_by=group_by,
		limit=limit,
		cursor=cursor,
	)


def _list_arg(value):
	"""Lists arrive as lists over MCP and as JSON strings over REST GET; a bare string is one item."""
	if value in (None, "", []):
		return None
	if isinstance(value, str):
		value = value.strip()
		if value.startswith("["):
			return frappe.parse_json(value)
		return [value]
	return list(value)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def summary(
	group_by: Literal["status", "shipper", "assigned_carrier", "equipment_type", "load_type"] = "shipper",
	query: str | None = None,
	status: list[str] | str | None = None,
	status_category: list[StatusCategory] | str | None = None,
	status_category_not: list[StatusCategory] | str | None = None,
	shipper: str | None = None,
	shipper_not: list[str] | str | None = None,
	carrier: str | None = None,
	carrier_assigned: bool | str | None = None,
	load_type: str | None = None,
	equipment_type: str | None = None,
	pickup_from: str | None = None,
	pickup_to: str | None = None,
	costed: bool | str | None = None,
) -> dict:
	"""READ: totals per group over every Load Order matching the filters: count, sell, buy, margin.

	Use for "margin by customer", "how many loads per status" or "revenue by carrier". Filters work as in
	vecto.api.load.search; totals cover all matches, not one page. For the loads themselves, call search.

	Args:
		group_by: status, shipper, assigned_carrier, equipment_type or load_type. Defaults to shipper.
		query: Text matched like search's query.
		status: Load Status names to include.
		status_category: Fixed lifecycle categories to include.
		status_category_not: Categories to leave out.
		shipper: Shipper record ID.
		shipper_not: Shipper record IDs to leave out.
		carrier: Assigned Carrier record ID.
		carrier_assigned: true for loads with a carrier, false for loads without one.
		load_type: One of the Load Type options configured on Load Order (e.g. FTL, LTL).
		equipment_type: Equipment Type name.
		pickup_from: Earliest pickup date, ISO 8601 (YYYY-MM-DD).
		pickup_to: Latest pickup date, ISO 8601 (YYYY-MM-DD).
		costed: true for loads with a carrier cost only (margin reports), false for loads without one.

	Returns:
		{groups: [{key, title, count, currency, total_sell, total_buy, margin, margin_pct, by_currency}], total:
		{same without key and title}}. Money is never converted: by_currency lists {currency, count, total_sell,
		total_buy, margin, margin_pct} per currency; the flat money fields are set only when one currency covers
		the group (else null, so read by_currency). Groups are largest sell first; key is the group value (an ID
		for shipper and carrier), title its display name. Errors: INVALID_GROUP_BY,
		UNKNOWN_CATEGORY.
	"""
	return load_query.summarize_loads(
		group_by=group_by,
		query=query,
		status=_list_arg(status),
		status_category=_list_arg(status_category),
		status_category_not=_list_arg(status_category_not),
		shipper=shipper,
		shipper_not=_list_arg(shipper_not),
		carrier=carrier,
		carrier_assigned=None if carrier_assigned in (None, "") else sbool(carrier_assigned),
		load_type=load_type,
		equipment_type=equipment_type,
		pickup_from=pickup_from,
		pickup_to=pickup_to,
		costed=None if costed in (None, "") else sbool(costed),
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def stop_events(
	start: str,
	end: str,
	date_field: Literal["both", "pickup", "delivery"] = "both",
	query: str | None = None,
	status: list[str] | str | None = None,
	status_category: list[StatusCategory] | str | None = None,
	status_category_not: list[StatusCategory] | str | None = None,
	shipper: str | None = None,
	shipper_not: list[str] | str | None = None,
	carrier: str | None = None,
	carrier_assigned: bool | str | None = None,
	load_type: str | None = None,
	equipment_type: str | None = None,
	pickup_from: str | None = None,
	pickup_to: str | None = None,
) -> dict:
	"""READ: pickup and delivery appointments in a date range, for the loads matching the filters.

	Use for "what's picking up tomorrow" or a schedule view. Each event is one stop with its appointment
	window. Filters work as in vecto.api.load.search. For loads rather than stops, call search.

	Args:
		start: First day, ISO 8601 (YYYY-MM-DD).
		end: Last day, inclusive, ISO 8601 (YYYY-MM-DD).
		date_field: both (pickups and deliveries), pickup or delivery. Defaults to both.
		query: Text matched like search's query.
		status: Load Status names to include.
		status_category: Fixed lifecycle categories to include.
		status_category_not: Categories to leave out.
		shipper: Shipper record ID.
		shipper_not: Shipper record IDs to leave out.
		carrier: Assigned Carrier record ID.
		carrier_assigned: true for loads with a carrier, false for loads without one.
		load_type: One of the Load Type options configured on Load Order (e.g. FTL, LTL).
		equipment_type: Equipment Type name.
		pickup_from: Only loads picking up on or after this day, ISO 8601 (YYYY-MM-DD); like search's filter.
		pickup_to: Only loads picking up on or before this day, ISO 8601 (YYYY-MM-DD).

	Returns:
		{events: [{stop, load, load_number, status, stop_type, location, location_title, start, end,
		time_zone, local_start, local_end, time_zone_abbr, appointment_status, appointment_category}],
		truncated}. start and end are site-time datetimes: the appointment window, or the scheduled time plus
		one hour when the stop has no window. local_start and local_end are the same moments in the facility's
		time zone (IANA time_zone, abbreviation like CST); show those to people. appointment_category
		is Not Needed, Needed, Requested or Confirmed. truncated is true when over 500 loads matched; narrow the
		filters. Errors: INVALID_DATE_FIELD, INVALID_RANGE, UNKNOWN_CATEGORY.
	"""
	return load_query.stop_events(
		start=start,
		end=end,
		date_field=date_field,
		query=query,
		status=_list_arg(status),
		status_category=_list_arg(status_category),
		status_category_not=_list_arg(status_category_not),
		shipper=shipper,
		shipper_not=_list_arg(shipper_not),
		carrier=carrier,
		carrier_assigned=None if carrier_assigned in (None, "") else sbool(carrier_assigned),
		load_type=load_type,
		equipment_type=equipment_type,
		pickup_from=pickup_from,
		pickup_to=pickup_to,
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def overview() -> dict:
	"""READ: how many loads are in each stage, and today's pickups, deliveries and loads at risk.

	Use for "how are we doing today?" or a status count. For the loads behind a count, call vecto.api.load.search
	with status_category; for what to fix, call vecto.api.load.attention.

	Returns:
		{by_category: [{category, count}], today: {date, pickups, deliveries, at_risk}}. by_category has every
		lifecycle category in order, zeros included. pickups and deliveries count stops that start today in the
		site's time zone, without cancelled loads. at_risk counts loads due for pickup soon or already late without a
		carrier or a dispatch. Only loads the user can read.
	"""
	return load_overview.overview()


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def attention(limit: int = 10) -> dict:
	"""READ: loads and carriers with a problem someone should fix now, most urgent first.

	Use for "what needs attention?" or at the start of a shift. Items come from fixed rules and disappear when the
	cause is fixed. For one load's details, call vecto.api.load.get.

	Args:
		limit: Number of items, 1 to 50. Defaults to 10.

	Returns:
		{items: [{code, severity, message, detail, action, load, load_number, carrier, carrier_title}], total}.
		code: NO_CARRIER (pickup is near or passed and no carrier), NOT_DISPATCHED (covered, pickup passed),
		CARRIER_COMPLIANCE (a carrier in review or blocked on a moving load or with an open tender; one item per
		carrier) or NOT_INVOICED (delivered and not invoiced; only for users who can invoice). severity is danger or
		warning. action says where to fix it: tender or billing (the load), or carrier. load is set for load items,
		carrier for carrier items. total counts every item. Errors: INVALID_LIMIT.
	"""
	return load_overview.attention(limit)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def missing(load_id: str | None = None, load_ids: list[str] | str | None = None) -> dict:
	"""READ: what loads still lack for their next step, danger first.

	Use for "what's blocking L-13728?" or "what's missing on my loads delivering today?" (list the loads with
	vecto.api.load.search first, then pass their IDs). Missing items only inform: they never stop a status change.
	Checks depend on the status category: customer, stops, times, equipment and sell rate before tendering; carrier
	and open tender while tendering; carrier compliance, insurance that ends before delivery, a pickup time passed
	without dispatch, buy rate and unconfirmed appointments while covered; actual times, proof of delivery and the
	invoices after delivery. Invoice and tender checks are left out for users who can't read them.

	Args:
		load_id: One Load Order ID or load number, e.g. L-00042.
		load_ids: Up to 50 Load Order IDs or load numbers.

	Returns:
		{items: [{load, load_number, url, category, next_category, count, items: [{code, severity, message, detail,
		fix: {tab, action, carrier, stop}}]}]}. detail is a short second line: the carrier, or what the item is needed
		for. code: NO_SHIPPER, NO_PICKUP, NO_DELIVERY, STOP_NOT_TIMED, NO_EQUIPMENT, NO_SELL_RATE, NO_CARRIER, NO_OPEN_TENDER, CARRIER_NOT_ELIGIBLE, INSURANCE_ENDS_BEFORE_DELIVERY, NOT_DISPATCHED, NO_BUY_RATE,
		APPOINTMENT_NOT_CONFIRMED, NO_PICKUP_TIME, NO_DELIVERY_TIME, NO_POD, NO_CUSTOMER_INVOICE, NO_CARRIER_BILL.
		severity: danger or warning. fix.tab: details, tender or billing; fix.action: tender, dispatch, carrier,
		invoice, bill, pod, stop_time or null; fix.carrier is set for carrier items, fix.stop (the Load Stop Detail
		ID) for stop_time. Loads you can't read are left out of a list.
		Errors: LOAD_NOT_FOUND (load_id), INVALID_LIMIT (no load or more than 50).
	"""
	if load_id:
		results = [load_missing.missing(resolve_load(load_id))]
	else:
		refs = _list_arg(load_ids) or []
		if not 1 <= len(refs) <= load_missing.MAX_LOADS:
			raise VectoError("INVALID_LIMIT", f"Pass load_id, or 1 to {load_missing.MAX_LOADS} load_ids.")
		found = load_missing.missing_many(resolve_loads(refs))
		results = list(found.values())
	for r in results:
		r["url"] = get_url_to_form("Load Order", r["load"])
	return {"items": results}


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def get(load: str) -> dict:
	"""READ: one Load Order as a summary a person can act on.

	Use after search, or when the user names a load. Includes the allowed next statuses, so you don't need
	a separate allowed_transitions call before suggesting a status change.

	Args:
		load: Load Order ID or load number, e.g. L-00042.

	Returns:
		{name, load_number, status, status_category, shipper (+_title), origin (+_title), destination
		(+_title), pickup_date, delivery_date, assigned_carrier (+_title), equipment_type, miles, weight,
		weight_uom, url, modified, creation, editable (details and stops can change now), can_tender, can_dispatch,
		trailer_number, assigned_driver_phone, customer_credit (as vecto.api.customer.credit, or null), can_record_stop_time, can_invoice, can_bill_carrier, can_open_invoices, invoices [{doctype, name,
		status, docstatus, party, posting_date, grand_total, outstanding_amount, currency, url, summary_only}]
		(party and url are null with summary_only, for users without invoice access), charges {base {sell_rate, buy_rate, fsc_sell, fsc_buy, rate_override}, rows [{name, accessorial, description, quantity, unit, rate (customer),
		carrier_rate, sell, buy, billable_to, planned, approval, approval_note, approved_by, added_by, receipt,
		receipt_name, sales_invoice, purchase_invoice, why_pending}], pending {count, sell, buy}, uninvoiced {sales,
		purchase: {count, amount, invoice, submitted, can_supplement}}, planned_now, can_add, can_approve,
		invoice_submit}, dispatcher (+_title), assigned_driver (+_title), assigned_vehicle
		(+_title), load_type, commodity, pieces, po_number, stops [{name, sequence, stop_type, location
		(+_title), location_place ("City, ST"), time_zone, time_zone_abbr, scheduled_datetime, window_start,
		window_end, appointment_status, appointment_category, actual_datetime (arrival), actual_departure,
		contact_name, contact_phone,
		instructions}]. Stop times are in the facility's time zone (IANA time_zone, e.g. America/Chicago). total_sell,
		total_buy, margin, margin_pct, currency, blocked_transitions [{category, reason}], tenders [{name, tender_number, carrier (+_title), offered_rate,
		status, expiry_datetime}], trips [{name, trip_number, status, trip_date}], recent_status_log,
		allowed_transitions, missing {next_category, items, count} (as vecto.api.load.missing)}. Pass `modified` to update.
		appointment_category is one of Not Needed, Needed, Requested, Confirmed; the status name is configurable.
	"""
	return load_query.get_load(resolve_load(load))


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def activity(load: str, limit: int = 20) -> list[dict]:
	"""READ: what happened to a Load Order, newest first: status changes, field edits and comments.

	Use to answer "what changed on this load" or "who moved it". Totals and the status log itself aren't
	repeated as edits.

	Args:
		load: Load Order ID or load number, e.g. L-00042.
		limit: Most events to return, 1 to 50. Defaults to 20.

	Returns:
		[{at, kind, by, by_title, ...}]. kind "status": {status, source, notes}; "change": {changes: [{field,
		label, from, to, row}]} where row is the stop number for stop edits; "comment": {text}.
	"""
	return load_activity.load_activity(resolve_load(load), limit)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def allowed_transitions(load: str) -> list[dict]:
	"""READ: statuses this Load Order can move to now, for the current user.

	Use before vecto.api.load.transition to offer valid choices. Statuses that break the fixed category
	order, or whose transition rule leaves out the user's roles, are left out.

	Args:
		load: Load Order ID or load number, e.g. L-00042.

	Returns:
		[{status, category, color, requires_reason, billable, rule, blockers}] in Load Status sequence order.
		billable marks a cancellation status that can still be invoiced. rule is the move's transition rule
		({rule, roles, requires_reason, fields, missing}) or null; blockers are FIELDS_REQUIRED and MISSING_BLOCKS
		errors the load has now: the move is refused until they are fixed.
	"""
	return load_lifecycle.allowed_transitions(resolve_load(load))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def transition(
	load: str,
	to_status: str,
	reason: str | None = None,
	modified: str | None = None,
	override_reason: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: move a Load Order to another status, through the lifecycle rules.

	Call with dry_run=true first and show the preview to the user; after they confirm, call again with
	dry_run=false and an idempotency_key. Retrying with the same key returns the first result without a
	second change. Don't use this to edit other load fields.

	Args:
		load: Load Order ID or load number, e.g. L-00042.
		to_status: Load Status name to move to (see allowed_transitions).
		reason: Why. Required when moving to a Cancelled-category status, or when the move's transition rule
			requires one (see allowed_transitions).
		modified: The `modified` value from vecto.api.load.get. If the load changed since, nothing is written
			and LOAD_CHANGED is returned. Leave out to skip the check.
		override_reason: Why a carrier whose compliance needs review is dispatched anyway (moves into the
			Dispatched category only). Only a Carrier Manager or TMS Admin may give one; show the reasons from
			COMPLIANCE_REVIEW to the user first. Saved in the status log.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, load, from_status, to_status, from_category, to_category, status_log,
		preview: {changes, money, notifications}, compliance_check, warnings, errors: [{code, message, hint}]}.
		A move into Dispatched checks the assigned carrier's compliance, asking FMCSA first when the last check is
		out of date; compliance_check is {at, reused, ran_now, result, message} when it did, else null. warnings
		may hold REGISTRY_OUT_OF_DATE. Codes: STATUS_NOT_FOUND, STATUS_INACTIVE, NO_CHANGE, CATEGORY_GUARD,
		REASON_REQUIRED, ROLE_NOT_ALLOWED, FIELDS_REQUIRED (carries `fields`), MISSING_BLOCKS (carries `items`),
		LOAD_CHANGED, STOPS_REQUIRED, CARRIER_BLOCKED (no override), COMPLIANCE_REVIEW (carries
		`reasons`, e.g. REGISTRY_UNCHECKED), OVERRIDE_NOT_PERMITTED, IDEMPOTENCY_CONFLICT,
		IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	return load_lifecycle.transition(
		resolve_load(load),
		to_status,
		reason=reason,
		dry_run=sbool(dry_run),
		idempotency_key=idempotency_key,
		source=service_source(),
		modified=modified,
		override_reason=override_reason,
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def update(
	load: str,
	changes: dict | str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: edit a Load Order's details and stops, until the load is dispatched.

	Call with dry_run=true first and show the field-by-field preview to the user; after they confirm, call
	again with dry_run=false and an idempotency_key. Editable while the status category is Draft, Planning,
	Tendering or Covered. Don't use this for status (use transition), rates or carrier assignment.

	Args:
		load: Load Order ID or load number, e.g. L-00042.
		changes: Fields to set: any of shipper, po_number, load_type, commodity, weight, weight_uom, pieces,
			dispatcher, equipment_type, miles, currency (ISO code); and `stops`, the full new list in order: [{name (keep an
			existing stop; leave out to add one), stop_type, location, window_start, window_end, contact_name,
			contact_phone, appointment_status, instructions}]. Stops left out are removed. window_start and
			window_end are in the stop's facility time zone, as vecto.api.load.get returns them. In the hour that
			repeats when daylight saving ends (or is skipped when it starts), add the UTC offset, e.g.
			2026-11-01 01:30:00-05:00; without it AMBIGUOUS_TIME or NONEXISTENT_TIME is returned. A window sent
			back unchanged keeps its stored moment.
		modified: The `modified` value from vecto.api.load.get. If the load changed since, nothing is
			written and LOAD_CHANGED is returned. Leave out to skip the check.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, load, modified, preview: {changes: [{doctype, name, field, from, to}], money,
		notifications}, warnings: [{code, message, hint, field}] (warn only: FACILITY_CLOSED, OUTSIDE_HOURS or FACILITY_HOLIDAY when a
		stop's window falls when its facility is closed; tell the user, the load still saves), errors: [{code, message, hint, field}]}. Codes: LOAD_NOT_EDITABLE, LOAD_CHANGED,
		USE_LIFECYCLE, NUMBER_FIXED, FIELD_NOT_EDITABLE, REQUIRED, LINK_NOT_FOUND, INVALID_OPTION,
		INVALID_STOPS, STOP_NOT_FOUND, INVALID_WINDOW, NO_CHANGE, VALIDATION, IDEMPOTENCY_CONFLICT,
		IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	if isinstance(changes, str):
		changes = frappe.parse_json(changes)
	return load_edit.update_load(resolve_load(load), changes, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def add_comment(
	load: str,
	text: str,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: add a comment to a Load Order's activity.

	Use for notes people should see on the load (a call with the shipper, a dock instruction). Call with
	dry_run=true first and show the text; then dry_run=false with an idempotency_key. Plain text only.

	Args:
		load: Load Order ID or load number, e.g. L-00042.
		text: The comment, 1 to 5000 characters of plain text.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended comment.

	Returns:
		{ok, dry_run, replayed, load, comment, preview: {changes, money, notifications}, errors}. Codes:
		INVALID_COMMENT, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	return load_activity.add_comment(resolve_load(load), text, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def create(
	shipper: str | None = None,
	origin: str | None = None,
	destination: str | None = None,
	load_type: str | None = None,
	pickup_date: str | None = None,
	delivery_date: str | None = None,
	commodity: str | None = None,
	weight: float | str | None = None,
	po_number: str | None = None,
	sell_rate: float | str | None = None,
	currency: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: create a Draft Load Order with a Pickup stop at the origin and a Delivery stop at the destination.

	Call with dry_run=true first and show the preview; then dry_run=false with an idempotency_key. Vecto assigns
	the load number. Add more stops, rates and documents afterwards with vecto.api.load.update.

	Args:
		shipper: Shipper record ID (the customer). Required.
		origin: TMS Location ID of the pickup. Required.
		destination: TMS Location ID of the delivery. Required.
		load_type: One of the Load Type options configured on Load Order (e.g. FTL, LTL).
		pickup_date: ISO 8601 date (YYYY-MM-DD).
		delivery_date: ISO 8601 date, on or after pickup_date.
		commodity: Commodity name.
		weight: Weight in the default weight unit (TMS Settings).
		po_number: The customer's PO number.
		sell_rate: Linehaul sell rate, in the load's currency.
		currency: ISO currency code (e.g. USD). Defaults to the customer's billing currency, else the site's.
		dry_run: Preview only; nothing is created. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended load.

	Returns:
		{ok, dry_run, replayed, load, load_number, url, preview: {changes}, customer_credit (as
		vecto.api.customer.credit, or null; warn the user when status is near or over), warnings: [{code, message, hint, field}] (warn only: FACILITY_CLOSED, OUTSIDE_HOURS or FACILITY_HOLIDAY when a
		pickup or delivery day falls when its facility is closed; tell the user, the load still saves),
		errors: [{code, message, hint, field}]}.
		Codes: REQUIRED, LINK_NOT_FOUND, INVALID_CURRENCY, INVALID_OPTION, INVALID_NUMBER, DELIVERY_BEFORE_PICKUP, FIELD_NOT_EDITABLE,
		IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	values = {
		"shipper": shipper,
		"origin": origin,
		"destination": destination,
		"load_type": load_type,
		"pickup_date": pickup_date,
		"delivery_date": delivery_date,
		"commodity": commodity,
		"weight": weight,
		"po_number": po_number,
		"sell_rate": sell_rate,
		"currency": currency,
	}
	return load_edit.create_load({k: v for k, v in values.items() if v is not None}, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def assign_dispatch(
	load: str,
	driver: str | None = None,
	vehicle: str | None = None,
	trailer_number: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: set a Load Order's driver, vehicle and trailer number.

	Driver and vehicle must belong to the assigned carrier (set by accepting a tender). Possible until the load is
	Delivered. Call with dry_run=true first; then dry_run=false with an idempotency_key.

	Args:
		load: Load Order ID or load number.
		driver: TMS Driver ID.
		vehicle: TMS Vehicle ID.
		trailer_number: The trailer's number.
		modified: The `modified` value from vecto.api.load.get; a newer load returns LOAD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, load, modified, preview, errors}. Codes: NO_CARRIER, NOT_CARRIER_DRIVER,
		NOT_CARRIER_VEHICLE, DISPATCH_LOCKED, LOAD_CHANGED, NO_CHANGE, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return load_edit.assign_dispatch(
		resolve_load(load),
		driver=driver,
		vehicle=vehicle,
		trailer_number=trailer_number,
		modified=modified,
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def mark_pod_received(
	load: str,
	received: bool | str = True,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: record that a Load Order's proof of delivery (POD) has been received, or clear it.

	Use when the user says the POD is in, or to fix the "No proof of delivery" item from vecto.api.load.missing.
	Only for a load that is Delivered or in Billing. Call with dry_run=true first; then dry_run=false with an
	idempotency_key.

	Args:
		load: Load Order ID or load number.
		received: True to mark the POD received, false to clear it. Defaults to true.
		modified: The `modified` value from vecto.api.load.get; a newer load returns LOAD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, load, modified, preview, errors}. Codes: POD_NOT_DELIVERED, LOAD_CHANGED, NO_CHANGE,
		IDEMPOTENCY_KEY_REQUIRED.
	"""
	return load_edit.mark_pod_received(
		resolve_load(load), received=sbool(received), modified=modified, dry_run=sbool(dry_run)
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def record_stop_time(
	load: str,
	stop: str,
	actual: str | None = None,
	departure: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: record when a truck actually arrived at a stop (pickup or delivery) and, optionally, when it left.

	Use when the user gives an actual pickup or delivery time, or to fix "no actual pickup/delivery time" from
	vecto.api.load.missing (its fix.stop names the stop). Only from In Transit on. Call with dry_run=true first;
	then dry_run=false with an idempotency_key.

	Args:
		load: Load Order ID or load number.
		stop: The stop's ID (`stops[].name` from vecto.api.load.get).
		actual: Arrival, local time at the stop's facility, ISO 8601 (YYYY-MM-DD HH:MM:SS); a UTC offset names the
			moment. Give actual, departure or both.
		departure: Departure, in the same form; not before the arrival. Arrival and departure give the facility's
			wait time.
		modified: The `modified` value from vecto.api.load.get; a newer load returns LOAD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, load, modified, preview, errors}; preview times are local to the facility. Codes:
		STOP_TIME_NOT_YET, STOP_NOT_FOUND, REQUIRED, INVALID_TIME, TIME_IN_FUTURE, DEPARTURE_BEFORE_ARRIVAL, AMBIGUOUS_TIME, NONEXISTENT_TIME, LOAD_CHANGED,
		NO_CHANGE, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return load_edit.record_stop_time(
		resolve_load(load),
		stop=stop,
		actual=actual,
		departure=departure,
		modified=modified,
		dry_run=sbool(dry_run),
	)
