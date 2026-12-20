# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Compliance Region tools (brief 0029): the Carrier Compliance screen, REST, /api/v2/mcp and the chat. Thin
adapters over `services.compliance_monitor`."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import compliance_monitor


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def get(region: str | None = None) -> dict:
	"""READ: the carrier compliance regions (FMCSA for the US) and one region's settings, last re-check run and the
	carriers it affects now.

	Use to answer "is the FMCSA check set up?", "when did the daily re-check last run?" or "how many carriers are
	out of date?". The web key is never returned: only whether one is set, when and by whom.

	Args:
		region: Compliance Region ID, e.g. US. Defaults to the first enabled region.

	Returns:
		{regions: [{name, region_name, regulator, provider, enabled, web_key_set, recheck_daily}], region: {name,
		region_name, regulator, provider, modified, settings: {enabled, freshness_hours, timeout_seconds,
		cant_operate_state, require_fresh_check, recheck_daily, daily_check_limit}, web_key: {set, set_on, set_by,
		set_by_title}, last_run: {name, trigger (Daily, Run Now), status (Running, Finished, Stopped), started_at,
		finished_at, started_by, started_by_title, due, checked, changed, failed, stop_code, stop_message} or null,
		running, affected: {active_with_id, out_of_date, blocked_by_registry, due_next_run}, can_edit, can_run}}.
		Errors: REGION_NOT_FOUND.
	"""
	return compliance_monitor.regions_overview(region)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def update(
	region: str,
	changes: dict | str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: change a compliance region's settings. TMS Admin or System Manager only.

	Call with dry_run=true first and show the preview: each change and what it does to the carriers now (for
	example how many more carriers become out of date). After the user confirms, call again with dry_run=false and
	an idempotency_key. "When the registry says it can't operate" is required by law and can't be changed.

	Args:
		region: Compliance Region ID, e.g. US.
		changes: Any of enabled (bool), web_key (string, write-only), freshness_hours (0-720), timeout_seconds
			(1-60), require_fresh_check (bool), recheck_daily (bool), daily_check_limit (1-5000).
		modified: The region's `modified` from vecto.api.compliance_region.get. If it changed since, nothing is
			written and REGION_CHANGED is returned.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, region (as in get, after a commit), modified, preview: {changes: [{doctype, name,
		field, from, to}], notifications: [what the change does]}, errors}. The web key shows only as Set or
		Replaced. Codes: REGION_NOT_FOUND, NOT_PERMITTED, REGION_CHANGED, FIELD_NOT_EDITABLE, INVALID_VALUE,
		KEY_REQUIRED, NO_CHANGE, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	if isinstance(changes, str):
		changes = frappe.parse_json(changes)
	return compliance_monitor.update_region(region, changes, modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def run_now(region: str, dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: start the daily registry re-check for one region now. TMS Admin or System Manager only.

	Checks the region's Active carriers whose last check is out of date or never ran, oldest first, up to the
	region's Daily Check Limit, in the background; changes notify people as they are found. Call with dry_run=true
	first to see how many carriers are due; after the user confirms, call with dry_run=false and an
	idempotency_key. Follow the run with vecto.api.compliance_region.get.

	Args:
		region: Compliance Region ID, e.g. US.
		dry_run: Preview only; nothing starts. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended run.

	Returns:
		{ok, dry_run, replayed, region, due, limit, run (as last_run in get, after a commit), preview: {changes,
		notifications}, errors}. Codes: REGION_NOT_FOUND, NOT_PERMITTED, REGION_NOT_CONFIGURED (off or no key),
		RUN_IN_PROGRESS, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_INVALID.
	"""
	return compliance_monitor.run_now(region, dry_run=sbool(dry_run))
