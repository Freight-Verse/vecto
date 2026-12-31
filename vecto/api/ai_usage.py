# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""AI usage tools (brief 0050 part 3, boards 128, 133, 134): token counts for TMS Admins (everyone) and for each
person (their own), and Ask for More when the day's company tokens are used up. Thin adapters over
`services.ai_usage`. Vecto AI never sees these (services.chat.OWN_PREFIX)."""

from typing import Literal

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import ai_usage

# A person's own models and chat titles stay theirs: out of the AI Audit Log, which TMS Admins read, without size.
PRIVATE = ("by_model", "largest_conversations")
Period = Literal["today", "last_7_days", "last_30_days", "this_month"]
Keys = Literal["all", "company", "personal"]


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, private=PRIVATE, opaque=PRIVATE)
def summary(period: Period = "this_month", keys: Keys = "all", everyone: bool | str = False) -> dict:
	"""READ: Vecto AI token use since the start of a period, by day, model and person.

	Use it for Settings → AI Usage (everyone=true, TMS Admins only) or My AI Usage (the caller's own). Counts are
	Vecto AI chat answers in the site's time zone; MCP clients run their own model and aren't counted. Admins see
	own-key tokens as one total per person, never the person's provider or models.

	Args:
		period: today, last_7_days, last_30_days or this_month. Defaults to this_month.
		keys: all, company or personal keys. Defaults to all.
		everyone: Everyone's use (TMS Admins only). Defaults to the caller's own.

	Returns:
		{period, start, keys, everyone, tiles: {tokens, answers, people, people_own_key, personal_tokens,
		people_total (everyone)}, per_day: [{date, tokens}], by_model: [{title, key_kind, tokens, answers, share}],
		by_person (everyone): [{user, full_name, role, company_tokens, own_tokens, most_used}], me (own):
		{company_tokens_today, daily_limit, changes_confirmed, previews (the chat's preview cards and how many
		were confirmed), company_answers, own_answers, largest_conversations}}.
	"""
	return ai_usage.summary(period, keys, everyone=sbool(everyone))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def ask_for_more(dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: Asks the TMS Admins for more company AI tokens today (board 128's Ask for More).

	Sends every TMS Admin a notification with the person's name and today's company tokens; once a day. Call with
	dry_run=true first and show the preview; after the person confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		dry_run: Preview only; nothing is sent. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, errors}. Codes: NOT_PERMITTED, NO_CHANGE (asked
		today already).
	"""
	return ai_usage.ask_for_more(dry_run=sbool(dry_run))
