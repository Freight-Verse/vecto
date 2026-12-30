# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Exception tools (brief 0042 part 2): loads at risk, and assigning, snoozing and resolving them. Thin: the rules are
in vecto.services.exceptions."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import exceptions


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(
	view: str = "open",
	exception_type: str | None = None,
	owner: str | None = None,
	load: str | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""READ: exceptions (loads at risk: late pickup, late delivery, missed appointment, check call overdue, carrier
	fell off, detention, POD missing, and ones opened by hand), most urgent first by the time left to act.

	Use it for "what needs attention?", "which loads are at risk?" or "what's assigned to me?". Not for one exception's
	timeline (use vecto_exception_get).

	Args:
		view: open (Open and Snoozed; the default), resolved or all.
		exception_type: Only this Exception Type (its name).
		owner: me, unassigned, or a user's ID.
		load: Only this load (ID or load number).
		cursor: The next_cursor of the previous page.
		limit: Page size, at most 50.

	Returns:
		{items: [{name, exception_number, status, exception_type, color, rule, severity, title, detail, cause_at,
		opened_at, act_by, snoozed_until, resolved_at, reason, assigned_to, assigned_to_name, load, load_number,
		load_status, carrier_name, shipper_name, lane}], total, counts: [{exception_type, count}], types, next_cursor,
		has_more, can_open}. Times are ISO 8601 in the system time zone.
	"""
	return exceptions.search(
		view=view,
		exception_type=exception_type,
		owner=owner,
		load=load,
		cursor=cursor,
		limit=int(limit or 30),
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, record=("Load Exception", "exception"))
def get(exception: str) -> dict:
	"""READ: one exception with its load's recent events (its timeline), the customer contacts a resolve email can go
	to, the reasons to resolve with and the actions this user has.

	Use it before assigning, snoozing or resolving. Not for lists (use vecto_exception_search).

	Args:
		exception: The exception's ID or number (X-0001).

	Returns:
		The search item fields plus {note, modified, resolved_by, timeline: [{at, text}], recipients: [{key, name,
		email, shipper}], can_email, actions: [assign_to_me, assign, snooze, resolve], reasons: [{name, category,
		is_active}]}.
	"""
	return exceptions.get(exception)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def open(
	load: str,
	exception_type: str,
	title: str,
	detail: str | None = None,
	note: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: open an exception by hand on a load, of a manual type (Reefer Temperature, Document Problem, Other…).

	Use it when someone reports a problem Vecto can't see on its own. Not for late pickups, late deliveries, missed
	appointments, overdue check calls, carriers that fell off, detention or missing PODs: Vecto's rules open those.
	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		load: The load's ID or load number (L-00042).
		exception_type: An active Exception Type whose rule is manual.
		title: What is wrong, in a line.
		detail: More detail.
		note: A note for whoever works it.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, exception, item, errors}. Codes: NOT_FOUND,
		NOT_PERMITTED, INVALID_TYPE, REQUIRED, LOAD_CLOSED, VALIDATION.
	"""
	return exceptions.open_exception(
		{"load": load, "exception_type": exception_type, "title": title, "detail": detail, "note": note},
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def assign(
	exception: str,
	user: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: assign an open exception to a user (default: me).

	Use it for "I'll take it" or "give it to Rhea". The user must be able to work exceptions and read the load. Call
	with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		exception: The exception's ID or number (X-0001).
		user: The user's ID; leave out for the current user.
		modified: The exception's `modified` as read, to refuse a change made since.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, exception, item, errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
		RESOLVED, INVALID_USER, NO_CHANGE, VALIDATION.
	"""
	return exceptions.assign(exception, user, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def snooze(
	exception: str,
	minutes: int = 60,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: snooze an open exception for some minutes. It stays open and counted, and comes back when the time
	passes.

	Use it when the next step has to wait (the carrier calls back in an hour). Call with dry_run=true first and show
	the preview; after the user confirms, call again with dry_run=false and an idempotency_key.

	Args:
		exception: The exception's ID or number (X-0001).
		minutes: How long, 5 to 10080 (7 days). Defaults to 60.
		modified: The exception's `modified` as read, to refuse a change made since.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, exception, item, errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
		RESOLVED, INVALID_VALUE, VALIDATION.
	"""
	return exceptions.snooze(exception, int(minutes or 0), modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def resolve(
	exception: str,
	reason: str,
	note: str | None = None,
	email_customer: bool | str = False,
	recipient: str | None = None,
	message: str | None = None,
	confirm: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: resolve an exception with a reason. The note goes on the load's timeline. Emailing the customer's
	contact is optional and separate: it doesn't change why it was resolved.

	Use it when the problem is handled. Call with dry_run=true first and show the preview (and the email, if any);
	after the user confirms, call again with dry_run=false, the same values, the dry run's `confirm` (when emailing)
	and an idempotency_key.

	Args:
		exception: The exception's ID or number (X-0001).
		reason: An active Exception Reason (from vecto_exception_get), not the Cleared one Vecto sets itself.
		note: What was done; shown on the load's timeline.
		email_customer: Also email the customer's contact. Defaults to false.
		recipient: The recipient's key from vecto_exception_get; default the first one.
		message: The email's text; default a short update with the note.
		confirm: The dry run's confirm value, required to send the email.
		modified: The exception's `modified` as read, to refuse a change made since.
		dry_run: Preview only; nothing is written or sent. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, exception, item, email: {to, name, subject, message}, confirm,
		communication, emails_not_sent_to (addresses Frappe left out), errors}. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, RESOLVED, REQUIRED, INVALID_REASON,
		NO_RECIPIENT, NO_EMAIL_ACCOUNT, PREVIEW_CHANGED, VALIDATION.
	"""
	return exceptions.resolve_exception(
		exception,
		reason,
		note=note,
		email_customer=sbool(email_customer),
		recipient=recipient,
		message=message,
		confirm=confirm,
		modified=modified,
		dry_run=sbool(dry_run),
	)
