# Copyright (c) 2027, Freightverse and contributors
# For license information, please see license.txt

"""Scheduled AI jobs (brief 0053): REST, /api/v2/mcp and Vecto's screens. Thin adapters over `services.ai_jobs`.

Vecto AI isn't offered these tools in chat (`chat.OWN_PREFIX`); a job's own run may call only `flag`."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import ai_jobs


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def flag(
	doctype: str,
	record: str,
	note: str,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: inside a scheduled AI job's run only, point the job's people at a record that needs attention.

	A job calls this for each record it finds (a carrier whose insurance expires soon), with a short note saying why.
	It shows in Home > Needs Attention for the job's roles, to those who may read the record. Outside a job's run it
	is refused with NOT_IN_JOB.

	Args:
		doctype: The record's type, for example Carrier or Load Order.
		record: The record's number or ID (L-00042).
		note: Why it needs attention, at most 500 characters.
		dry_run: Preview only; nothing is added. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview, errors}. Codes: NOT_IN_JOB, INVALID_VALUE, NOT_PERMITTED, NO_CHANGE (already
		flagged in this run), TOO_MANY_ITEMS.
	"""
	return ai_jobs.flag(doctype, record, note, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(query: str | None = None, cursor: str | None = None, limit: int = 20) -> dict:
	"""READ: scheduled AI jobs with their last run (Settings > Scheduled AI Jobs).

	TMS Admins see every job; others see the jobs whose results they get.

	Args:
		query: Part of a job's name.
		cursor: next_cursor from the previous page.
		limit: 1 to 50. Defaults to 20.

	Returns:
		{items: [{name, job_number, title, prompt, schedule, at_time, weekday, schedule_text, run_as, run_as_name,
		run_as_role, model, model_title, recipients, active, next_run, running, last_run: {name, status, reason,
		started, finished, by_hand, tokens, flags, drafts} or null, modified}], next_cursor, can_manage}. Codes:
		INVALID_LIMIT.
	"""
	return ai_jobs.search(query=query, cursor=cursor, limit=limit)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def get(job: str, run: str | None = None, cursor: str | None = None, limit: int = 10) -> dict:
	"""READ: one scheduled AI job, its runs (newest first) and one run in full.

	The run's answer and tool steps show only to people who may read everything the job's person may; its items only
	for records the caller may read.

	Args:
		job: The job's ID.
		run: A run to show in full; defaults to the latest.
		cursor: next_cursor from the previous page of runs.
		limit: Runs per page, 1 to 50. Defaults to 10.

	Returns:
		{job (as in search), runs: [{name, status, reason, started, finished, by_hand, tokens, flags, drafts}],
		next_cursor, run: {… as a run, answer, steps: [{tool, ok, code, type}], answer_visible, items} or null,
		can_manage}. Codes: NOT_FOUND, INVALID_LIMIT.
	"""
	return ai_jobs.get(job, run=run, cursor=cursor, limit=limit)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def items(limit: int = 20) -> dict:
	"""READ: open results of scheduled AI jobs for Home > Needs Attention: flagged records and drafted changes.

	Only jobs whose results the caller gets, and only items about records they may read.

	Args:
		limit: 1 to 50. Defaults to 20.

	Returns:
		{items: [{run, item, job, job_number, job_title, kind (Flag or Draft), state, doctype, record, record_title,
		note, tool, label, preview (drafts), found, answer_visible}], total}. Codes: INVALID_LIMIT.
	"""
	return ai_jobs.items(limit=limit)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	values: dict | str,
	job: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: add a scheduled AI job, or change, pause or restart one. TMS Admins only.

	Call with dry_run=true first and show the preview: it names who it runs as, the model, the roles that get its
	results and the next run. After the user confirms, call again with dry_run=false and an idempotency_key.

	Args:
		values: {title, prompt, schedule (Every 15 Minutes, Every 30 Minutes, Hourly, Daily, Weekdays, Weekly), at_time
			(HH:MM, site time, for Daily, Weekdays and Weekly), weekday (Monday…Sunday, for Weekly), run_as (a user),
			model (a company model the person may use), recipients (roles), active}. Only the fields to change.
		job: The job to change; leave out to add one.
		modified: The job's modified time when it was opened.
		dry_run: Preview only; nothing is saved. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview, errors, job}. Codes: NOT_PERMITTED, NOT_FOUND, RECORD_CHANGED, INVALID_VALUE,
		MODEL_NOT_ALLOWED, NO_ROLES, NO_CHANGE, VALIDATION.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return ai_jobs.save(job, values, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True, destructive=True)
def delete(job: str, dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: remove a scheduled AI job with its runs and their open items. TMS Admins only.

	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key. To stop a job for a while, save it with active false instead.

	Args:
		job: The job's ID.
		dry_run: Preview only; nothing is removed. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview, errors}. Codes: NOT_PERMITTED, NOT_FOUND.
	"""
	return ai_jobs.delete(job, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def run_now(job: str, dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: run a scheduled AI job once now, outside its schedule. TMS Admins only.

	Its schedule doesn't change. Call with dry_run=true first; after the user confirms, call again with dry_run=false
	and an idempotency_key.

	Args:
		job: The job's ID.
		dry_run: Preview only; nothing runs. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview, errors, run}. Codes: NOT_PERMITTED, NOT_FOUND, RUNNING, NOT_SET_UP (the
		person may not run it now, with the reason).
	"""
	return ai_jobs.run_now(job, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def confirm(
	run: str,
	item: str,
	expected: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: confirm a change a scheduled AI job drafted, as yourself.

	The dry run previews the draft again now, with today's data and your permissions; show that preview, and whether
	it `changed` from the draft. After the user confirms, call again with dry_run=false, an idempotency_key and
	`expected`, the draft's `digest`: the change is made only if it is still the one shown, and the draft leaves
	Needs Attention. If the record changed, nothing is made: the draft then shows today's preview and its new
	digest, to confirm again.

	Args:
		run: The run's ID (from items).
		item: The draft's ID (from items).
		expected: The draft's digest, from items, get or this tool's dry run. Required when dry_run is false.
		dry_run: Preview only; nothing changes. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview, changed, digest, errors}. Codes: NOT_FOUND, INVALID_VALUE (not a draft),
		ALREADY_SETTLED, RECORD_CHANGED, NOT_PERMITTED, and the drafted tool's own codes.
	"""
	return ai_jobs.confirm(
		run, item, dry_run=sbool(dry_run), idempotency_key=idempotency_key, expected=expected
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def dismiss(run: str, item: str, dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: dismiss a flag or a draft from a scheduled AI job: it leaves Needs Attention, and nothing else changes.

	Call with dry_run=true first; after the user confirms, call again with dry_run=false and an idempotency_key.

	Args:
		run: The run's ID (from items).
		item: The item's ID (from items).
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview, errors}. Codes: NOT_FOUND, ALREADY_SETTLED.
	"""
	return ai_jobs.dismiss(run, item, dry_run=sbool(dry_run))
