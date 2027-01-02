# Copyright (c) 2027, Freightverse and contributors
# For license information, please see license.txt

"""Vecto AI reports (brief 0052): table and chart answers, saved as reports. REST, /api/v2/mcp and the chat. Thin
adapters over `services.ai_reports`."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import ai_reports


def _json(value):
	"""JSON text as an object; text that isn't JSON goes on as it is, for the service to refuse with INVALID_VALUE."""
	if not isinstance(value, str):
		return value
	try:
		return frappe.parse_json(value)
	except ValueError:
		return value


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def run(spec: dict | str) -> dict:
	"""READ: answer with a table or a bar chart: count, total or average records, grouped by one field.

	Use for questions such as "late deliveries by carrier in the last 30 days" or "open claims by status". The report
	runs with the caller's permissions, so it counts only records they may read. Don't use it to list records one by
	one; use the record's own list tool for that.

	Args:
		spec: {doctype, filters, date_field, period, from, to, group_by, date_group, measure, measure_field, show_as}.
			doctype: Load Order, Tender, Carrier, Quote, Freight Bill or Claim.
			filters: up to 10 [field, operator, value]; operators =, !=, <, <=, >, >=, in, not in, like, is set,
				is not set. Fields come from vecto.api.ai_reports.fields. On Load Order, Quote, Freight Bill and
				Claim, use status_category (its categories are in fields), never status.
			date_field and period: a date field and 30d, 90d or year (rolling, counted from the day it runs), or
				custom with from and to (YYYY-MM-DD).
			group_by: at most one field (a linked record groups by its title; status_category as above);
				date_group day, week or month for a date field. Leave out for one figure.
			measure: count (default), sum or avg; sum and avg need measure_field, a number or currency field.
				Money is kept per currency, a weight per its unit.
			show_as: table (default) or bar.

	Returns:
		{spec (as checked), rows: [{key, label, value, count, currency, unit}], left_out (groups past the first 50),
		total (records read), show_as, description: {data, period, grouped_by, measure}, columns, currencies, units, range ({from, to, field}: the days counted and the date field's label, or null without a date_field)}.
		Codes:
		INVALID_VALUE, NOT_ALLOWED (a record type or field reports can't use), NOT_PERMITTED, TOO_MANY_RECORDS.
	"""
	return ai_reports.run(_json(spec))


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def fields(doctype: str) -> dict:
	"""READ: the fields a report on a record type may filter, group and measure by.

	Call before vecto.api.ai_reports.run when you don't know a type's field names.

	Args:
		doctype: Load Order, Tender, Carrier, Quote, Freight Bill or Claim.

	Returns:
		{doctype, fields: [{field, label, type, options (a Select's choices), links_to, group, measure, date}]}. Codes:
		NOT_ALLOWED, NOT_PERMITTED.
	"""
	return ai_reports.fields(doctype)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(cursor: str | None = None, limit: int = 20, search: str | None = None) -> dict:
	"""READ: the saved reports the caller may open (Reports · From Vecto AI), newest first.

	Their own reports and those shared with one of their roles.

	Args:
		cursor: next_cursor from the previous page.
		limit: At most 50. Defaults to 20.
		search: Part of a report's name.

	Returns:
		{items: [{name, number, title, record_type, show_as, owner, owner_name, mine, can_edit, can_delete, only_me,
		roles, modified, conversation}], next_cursor, can_save, shareable_roles}.
	"""
	return ai_reports.list_reports(cursor, limit, search)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def get(report: str, period: str | None = None) -> dict:
	"""READ: run a saved report now, with the caller's permissions.

	Args:
		report: The report's ID from vecto.api.ai_reports.search.
		period: Optional: run it for 30d, 90d or year instead of its own range, for this call only; nothing is saved.
			INVALID_VALUE for another value or a report with no date range.

	Returns:
		{report: {name, number, title, …}, result: the same shape as vecto.api.ai_reports.run}. Codes: NOT_FOUND
		(also for a report the caller can't see), and run's codes.
	"""
	return ai_reports.open_report(report, period=period)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	values: dict | str,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: save a table or chart answer as a report. For anyone who can chat with Vecto AI.

	Saves the question, not the numbers: it runs again each time someone opens it, with their permissions. Call with
	dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		values: title (Report Name), spec (as vecto.api.ai_reports.run takes it), only_me (default true), roles (role
			names the caller holds; a TMS Admin any TMS role; needed when only_me is false), conversation and
			message (the chat answer it came from, optional).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, report, number, preview: {changes, notifications}, errors}. Codes: NOT_PERMITTED,
		FIELD_NOT_EDITABLE, REQUIRED, INVALID_VALUE, NOT_ALLOWED, INVALID_OPTION, ROLE_NOT_ALLOWED, NOT_FOUND,
		VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return ai_reports.save(_json(values), dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def update(
	report: str,
	values: dict | str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: rename a saved report, change who can see it, how it shows, or its date range. Its owner only.

	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		report: The report's ID.
		values: Any of title, only_me, roles (as in save), show_as (table, bar), period (30d, 90d, year, custom) with
			from and to for custom.
		modified: The report's `modified` when it was opened. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, report, modified, preview: {changes, notifications}, errors}. Codes: NOT_FOUND,
		NOT_PERMITTED, RECORD_CHANGED, FIELD_NOT_EDITABLE, REQUIRED, INVALID_VALUE, INVALID_OPTION, ROLE_NOT_ALLOWED,
		NO_CHANGE, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return ai_reports.update(report, _json(values), modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True, destructive=True)
def delete(
	report: str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: delete a saved report. Its owner or a TMS Admin.

	The chat it came from keeps its answer. Call with dry_run=true first; after the user confirms, call again with
	dry_run=false and an idempotency_key.

	Args:
		report: The report's ID.
		modified: The report's `modified` when it was opened. If it changed since, nothing is deleted
			(RECORD_CHANGED).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, report, preview: {changes, notifications}, errors}. Codes: NOT_FOUND, NOT_PERMITTED,
		RECORD_CHANGED, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	return ai_reports.delete(report, modified=modified, dry_run=sbool(dry_run))
