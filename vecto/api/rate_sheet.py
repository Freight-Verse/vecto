# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Rate sheet tools (brief 0041): lane rates for customers and carriers, and the lane test. Thin."""

from typing import Literal

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import rate_sheet, rating

# A tool here that takes `name` is about this record (the audit, brief 0048).
RECORD_DOCTYPE = "Rate Sheet"


def _json(value):
	if isinstance(value, str):
		return frappe.parse_json(value) if value.strip() else None
	return value


def _end(location: str | None, zip_code: str | None, state: str | None) -> dict:
	return rating.lane_end(location=location, zip_code=zip_code, state=state)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(
	query: str | None = None,
	party_type: Literal["Customer", "Carrier"] | None = None,
	party: str | None = None,
	status: Literal["Draft", "Active", "Expiring", "Expired"] | None = None,
	view: Literal["all", "active"] | None = None,
	sort: list[dict] | str | None = None,
	limit: int = 30,
	cursor: str | None = None,
) -> dict:
	"""READ: rate sheets you can see: lane rates for a customer (Customer Sell) or a carrier (Carrier Buy).

	Use to answer "which rate sheets does Acme have?" or "which sheets expire soon?", or before
	vecto.api.rate_sheet.get. status is worked out from the dates: Draft (not activated, prices nothing), Active,
	Expiring (within 30 days of its expiry) or Expired. A Customer sheet with no party is the general tariff.

	Args:
		query: Part of a sheet number, sheet name, customer or carrier name.
		party_type: Only Customer or Carrier sheets.
		party: Only the sheets of this Shipper ID (Customer) or Carrier ID (Carrier); needs party_type.
		status: Only sheets in this status.
		view: all (the default) or active: only the sheets pricing today (Active and Expiring).
		sort: [{field, dir: asc|desc}] by rate_sheet_number, rate_sheet_name, status, party_type, rate_type,
			effective_date or expiry_date. Defaults to the sheet number.
		limit: Page size, 1 to 50. Defaults to 30.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, rate_sheet_number, rate_sheet_name, party_type, party, party_title, rate_type, currency,
		effective_date, expiry_date, is_active, status, lines, modified, url}], total, next_cursor, has_more,
		can_create}.
	"""
	return rate_sheet.search(
		query=query,
		party_type=party_type,
		party=party,
		status=status,
		view=view,
		sort=_json(sort),
		limit=limit,
		cursor=cursor,
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, record=("Rate Sheet", "name"))
def get(name: str) -> dict:
	"""READ: one rate sheet with its lines, how many loads each line priced in the last 90 days, the party's other
	sheets and the history.

	Args:
		name: Rate Sheet ID or number, e.g. RS-0007.

	Returns:
		{name, rate_sheet_number, rate_sheet_name, party_type, party, party_title, rate_type, currency,
		effective_date, expiry_date, is_active, status, lines: [{name, idx, origin_type, origin_value,
		destination_type, destination_value, equipment_type, mode, base_rate, rate_unit, min_charge, used}],
		line_count, others: [sheet], history: [{when, text, by}], can_edit, can_activate, modified, url}.
	"""
	return rate_sheet.get(name)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def test_lane(
	name: str,
	origin: str | None = None,
	destination: str | None = None,
	origin_zip: str | None = None,
	origin_state: str | None = None,
	destination_zip: str | None = None,
	destination_state: str | None = None,
	equipment_type: str | None = None,
	mode: str = "FTL",
	miles: float | None = None,
	weight: float | None = None,
	weight_uom: str | None = None,
	carrier: str | None = None,
	on_date: str | None = None,
) -> dict:
	"""READ: Test a Lane: what this sheet charges for a lane, with the same lookup quotes and new loads use.

	Lines are checked zip, then state, then zone: a line matches when each end matches by its own type and its
	equipment and mode match, and the most specific matching line wins. No match means no price (matched false):
	such a lane is priced by hand. Per Mile lines need miles; Per CWT lines need the weight. Fuel is the active fuel
	surcharge table's percent for the latest diesel price.

	Args:
		name: Rate Sheet ID or number.
		origin: Origin facility (TMS Location ID). Or give origin_zip and/or origin_state.
		destination: Destination facility (TMS Location ID). Or give destination_zip and/or destination_state.
		origin_zip: Origin 5-digit zip.
		origin_state: Origin 2-letter state code.
		destination_zip: Destination 5-digit zip.
		destination_state: Destination 2-letter state code.
		equipment_type: Equipment Type name, e.g. Dry Van.
		mode: A load mode (the Load Order's Mode options: FTL, LTL, Partial). Defaults to FTL.
		miles: Lane miles, for Per Mile lines.
		weight: Weight, for Per CWT lines.
		weight_uom: The weight's unit (pounds or kilograms). Defaults to pounds.
		carrier: Carrier ID: also price the carrier side from the carrier's active sheet.
		on_date: The pickup date (YYYY-MM-DD) for the fuel price. Defaults to today.

	Returns:
		{sheet, currency, in_force, steps: [{level: Zip|State|Zone, state: matched|no_line|not_checked, lane}],
		matched, line: {name, idx, lane, rate_unit} | null, linehaul, needs (miles|weight|null), min_applied, fuel,
		fuel_percent, total, reason, fuel_table: {table_name, price, price_date, percent, reason}, carrier_side:
		{matched, sheet, line, linehaul, fuel, total, currency, reason} | null}.
	"""
	return rate_sheet.test_lane(
		name,
		_end(origin, origin_zip, origin_state),
		_end(destination, destination_zip, destination_state),
		equipment_type=equipment_type,
		mode=mode,
		miles=miles,
		weight=weight,
		weight_uom=weight_uom,
		carrier=carrier,
		on_date=on_date,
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
	"""WRITE: create a rate sheet (a Draft) or rename one. Account Managers and TMS Admins.

	A new sheet prices nothing until vecto.api.rate_sheet.activate. Its rate type follows the party type (Customer →
	Customer Sell, Carrier → Carrier Buy). A Customer sheet with no shipper is the general tariff, used for customers
	with no sheet of their own. Change dates with vecto.api.rate_sheet.set_dates and lines with save_line. Call with
	dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		values: New sheet: {rate_sheet_name, party_type: Customer|Carrier, shipper (Shipper ID) or carrier (Carrier
			ID), currency, effective_date, expiry_date}. Existing sheet: {rate_sheet_name}.
		name: Rate Sheet ID or number to rename; empty to create.
		modified: The sheet's modified time as read, to refuse a stale edit.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, rate_sheet, rate_sheet_number, modified, url, preview: {changes, notifications},
		notes, errors}. Codes: NOT_PERMITTED, RECORD_CHANGED, REQUIRED, INVALID_VALUE, INVALID_DATE, INVALID_FIELD,
		INVALID_DATES, NO_CHANGE, VALIDATION.
	"""
	return rate_sheet.save(name, _json(values) or {}, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save_line(
	name: str,
	values: dict | str,
	line: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: add a rate line to a sheet, or change one. Account Managers and TMS Admins.

	One line per lane, equipment and mode: a duplicate is refused and names the line that has it. Values are checked
	as typed: Zip is 5 digits, State a 2-letter code, Zone an existing rate zone; the rate is above 0; Min Charge only
	for Per Mile and Per CWT. The preview says when the line takes over from a broader line. Quotes already sent and
	loads already priced keep their rates. Dry run first, then commit with an idempotency_key.

	Args:
		name: Rate Sheet ID or number.
		values: {origin_type: Zip|State|Zone, origin_value, destination_type, destination_value, equipment_type,
			mode: FTL|LTL|Partial, base_rate, rate_unit: Flat|Per Mile|Per CWT, min_charge}.
		line: The line's ID (from vecto.api.rate_sheet.get) to change; empty to add.
		modified: The sheet's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, rate_sheet, line, line_idx, modified, preview, notes, errors}. Codes:
		NOT_PERMITTED, RECORD_CHANGED, INVALID_VALUE, DUPLICATE_LINE, NOT_FOUND, NO_CHANGE, VALIDATION.
	"""
	return rate_sheet.save_line(name, line, _json(values) or {}, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True, destructive=True)
def remove_line(
	name: str,
	line: str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: remove a rate line from a sheet. Account Managers and TMS Admins. An active sheet keeps at least one
	line. Dry run first, then commit with an idempotency_key.

	Args:
		name: Rate Sheet ID or number.
		line: The line's ID.
		modified: The sheet's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, rate_sheet, modified, preview, notes, errors}. Codes: NOT_PERMITTED, RECORD_CHANGED,
		NOT_FOUND, NO_LINES, VALIDATION.
	"""
	return rate_sheet.remove_line(name, line, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def set_dates(
	name: str,
	effective_date: str,
	expiry_date: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: change a rate sheet's effective and expiry dates. Account Managers and TMS Admins.

	Two active sheets of the same party and rate type can't be in force on the same day: that is refused, naming the
	sheet. An overlap with a Draft is allowed; the preview says the Draft can't be activated until the dates no
	longer overlap, and lists the party's sheets the new dates overlap (others). Dry run first, then commit.

	Args:
		name: Rate Sheet ID or number.
		effective_date: YYYY-MM-DD.
		expiry_date: YYYY-MM-DD, or empty for no end.
		modified: The sheet's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, rate_sheet, modified, preview, notes, others: [{name, rate_sheet_number,
		effective_date, expiry_date, status}], errors}. Codes: NOT_PERMITTED, RECORD_CHANGED, REQUIRED, INVALID_DATE,
		INVALID_DATES, OVERLAPS_ACTIVE, NO_CHANGE.
	"""
	return rate_sheet.set_dates(name, effective_date, expiry_date, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def activate(
	name: str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: activate a Draft rate sheet so quotes and new loads price from it. Account Managers and TMS Admins.

	Needs at least one line; refused while an active sheet of the same party and rate type overlaps its dates. Dry
	run first, then commit with an idempotency_key.

	Args:
		name: Rate Sheet ID or number.
		modified: The sheet's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, rate_sheet, modified, preview, notes, errors}. Codes: NOT_PERMITTED, RECORD_CHANGED,
		NO_LINES, OVERLAPS_ACTIVE, NO_CHANGE.
	"""
	return rate_sheet.activate(name, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def copy(
	name: str,
	values: dict | str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Copy to New Sheet: a new Draft with the same party, currency and lines. Account Managers and TMS
	Admins. Dry run first, then commit with an idempotency_key.

	Args:
		name: Rate Sheet ID or number to copy.
		values: Optional {rate_sheet_name, effective_date, expiry_date}. The copy starts the day after the original
			expires unless effective_date is given.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, rate_sheet, rate_sheet_number, modified, url, preview, notes, errors}. Codes:
		NOT_PERMITTED, NO_LINES, VALIDATION.
	"""
	return rate_sheet.copy(name, _json(values) or {}, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def import_lines(
	name: str,
	file_url: str,
	mode: Literal["add", "replace"] = "add",
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: import rate lines from an uploaded CSV or XLSX file. Account Managers and TMS Admins.

	The columns are matched by header: Origin Type, Origin, Destination Type, Destination, Equipment, Mode, Base
	Rate, Unit, Min Charge (Mode and Min Charge may be left out). The dry run lists every row's result: new, update
	(the line with the same lane, equipment and mode, with its old rate), same, or error; rows with an error are
	skipped. mode add keeps lines missing from the file; replace removes them and lists them in removed. Upload the
	file first (Frappe's upload_file) and pass its file_url. Dry run first, then commit with an idempotency_key.

	Args:
		name: Rate Sheet ID or number.
		file_url: The uploaded file's URL.
		mode: add (Add and Update Lines, the default) or replace (Replace All Lines).
		modified: The sheet's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, rate_sheet, modified, rows: [{row, kind: new|update|same|error, line_idx, old_rate,
		old_unit, old_min_charge, error, origin_type, origin_value, destination_type, destination_value,
		equipment_type, mode, base_rate, rate_unit, min_charge}] (errors first), counts: {new, update, same, error},
		removed: [{idx, lane, base_rate, rate_unit}], columns, preview, notes, errors}. Codes: NOT_PERMITTED,
		RECORD_CHANGED, NOT_FOUND, INVALID_FILE, MISSING_COLUMNS, TOO_MANY_ROWS, NO_CHANGE, VALIDATION.
	"""
	return rate_sheet.import_lines(name, file_url, mode=mode, modified=modified, dry_run=sbool(dry_run))
