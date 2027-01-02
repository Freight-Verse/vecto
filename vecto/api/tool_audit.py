# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""AI Audit Log tools (brief 0048): every Vecto tool call and how its preview led to its confirm. Thin adapters over
`services.tool_audit`. Read only: nobody can change or delete an entry."""

from typing import Literal

import frappe

from vecto.mcp.registry import vecto_tool
from vecto.services import tool_audit

# The log's own arguments, results and changes are already in it: the audit of reading it keeps only their size.
PRIVATE = ("args", "result", "changes")


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, private=PRIVATE)
def search(
	view: Literal["all", "changes", "denied", "errors", "log_reads"] = "all",
	query: str | None = None,
	tool: str | None = None,
	user: str | None = None,
	source: Literal["chat", "job", "mcp", "api", "app", "ai"] | None = None,
	mode: Literal["Read", "Preview", "Confirmed", "Denied", "Error", "Cancelled"] | None = None,
	date_from: str | None = None,
	date_to: str | None = None,
	chat_message: str | None = None,
	sort: list[dict] | str | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""READ: Search the AI Audit Log: every call people and AI clients made to Vecto tools, newest first.

	Use it to answer "who changed this load", "what did the assistant do today" or "which calls were refused". TMS
	Admins and System Managers see every call; everyone else sees only their own. Not for a record's own history
	(use that record's tool).

	Args:
		view: all; changes (Confirmed writes); denied (refused for permission); errors (any other failure);
			log_reads (searches and entries of this log itself, which the other views leave out unless `tool`
			names one).
		query: Text in the audit number, tool name, record number or user.
		tool: Only this tool's calls (chat name, e.g. vecto_load_transition).
		user: Only this user's calls (user ID).
		source: chat (in-app chat), mcp, api (other REST callers), app (Vecto's own screens), ai (a model call
			Vecto made).
		mode: Read, Preview (a dry run), Confirmed (a write that succeeded), Denied, Error. Within the view.
		date_from: First day, YYYY-MM-DD, in the site's time zone.
		date_to: Last day, YYYY-MM-DD.
		chat_message: Only the calls one Vecto AI answer made (the answer's ID, from vecto_chat_conversation).
		sort: List of {field, dir}; fields time, audit_number, tool, mode, user, source, record, duration.
		cursor: next_cursor from the previous page. Every page reads the log as it was at the first page.
		limit: Rows per page, at most 50.

	Returns:
		{items: [{name, audit_number, time, mode, replayed, dry_run, tool, method, source, user, user_name,
		status, error_code, result, read_only (the tool only reads, whatever the outcome), record: {doctype, name, title} | null, result_count, duration_ms, has_key,
		url}], total, next_cursor, has_more}. Raises a permission error for users without Desk access.
	"""
	if isinstance(sort, str):
		sort = frappe.parse_json(sort)
	return tool_audit.search(
		view=view,
		query=query,
		tool=tool,
		user=user,
		source=source,
		mode=mode,
		date_from=date_from,
		date_to=date_to,
		chat_message=chat_message,
		sort=sort,
		cursor=cursor,
		limit=limit,
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, private=PRIVATE, record=("Vecto Tool Call", "ref"))
def get(ref: str) -> dict:
	"""READ: One AI Audit Log entry: the call's arguments and result, What Changed, its record and its chain.

	The chain is the calls the same user made to the same tool with the same idempotency key, in time order: the
	preview, then the confirm (and any replays). It holds the first 20, plus this entry if it comes later;
	chain_total says how many there are. Secrets are masked and private fields (EDI's raw X12) withheld, as
	stored. TMS Admins and System Managers read any entry; others only their own.

	Args:
		ref: The entry's audit number (A-02318) or ID.

	Returns:
		The search row's fields plus {outcome (the row's short result: OK or the error), args, result (the call's
		own result, as kept), changes: [{doctype, name, field, from, to}], changes_omitted
		(how many changes didn't fit the audit's 10 KB), chain: [rows], chain_total}.
		Raises not found for an unknown ref and a permission error for someone else's entry.
	"""
	return tool_audit.get(ref)
