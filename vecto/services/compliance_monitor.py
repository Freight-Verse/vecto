# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Daily registry re-checks and compliance change alerts (brief 0029, ADR-0005).

- **Events.** Every Found check that changes a compared field (authority, safety, out of service, allowed to
  operate, insurance on file) records a Compliance Event, whoever ran it: the daily run, Run Now, Check FMCSA or the
  compliance gate (`compliance_check.check_carrier` calls `record_changes`).
- **Alerts.** When the carrier's state gets worse (to Review or Blocked) or it is Compliant again, the people
  involved get a bell notification: every Carrier Manager, the dispatcher of each open load with the carrier and
  whoever sent it an open tender. The carrier's Activity gets one comment. Nothing changes a carrier's status or a
  load: the gate already refuses on the new answer (decision 5).
- **Runs.** Once a day, and by hand with Run Now (TMS Admin or System Manager), each enabled region re-checks its
  Active carriers with a USDOT or MC whose last check is out of date, oldest first, up to its Daily Check Limit. A
  Compliance Run records the progress and is the lock: one run per region at a time. When the registry can't be
  reached the run stops, and TMS Admins are told once that day.
- **Messages** give dates in the System Settings date format and are built when read, so a later change to the
  setting applies to old events too.
"""

import frappe
from frappe import _
from frappe.desk.doctype.notification_log.notification_log import make_notification_logs
from frappe.utils import (
	add_to_date,
	cint,
	cstr,
	flt,
	formatdate,
	get_datetime,
	getdate,
	now_datetime,
	nowdate,
)

from vecto.exceptions import VectoError
from vecto.integrations.compliance import registry
from vecto.services import compliance_check, compliance_policy
from vecto.services.load_query import _decode_cursor, _encode_cursor
from vecto.services.preview import field_change, preview
from vecto.services.status import error

COMPARED = (*compliance_check.COMPARED, "bipd_on_file", "cargo_on_file")
INSURANCE = ("bipd_on_file", "cargo_on_file")
STATE_LABELS = {
	"compliant": "Compliant",
	"warning": "Warning",
	"review": "Review",
	"blocked": "Blocked",
}
WORSE = ("review", "blocked")
RANK = {"compliant": 0, "warning": 1, "review": 2, "blocked": 3}
OPEN_LOAD_CATEGORIES = compliance_policy.OPEN_LOAD_CATEGORIES  # a carrier is on the load
RUNNER_ROLES = ("TMS Admin", "System Manager")
STALE_RUN_HOURS = 6  # a Running run older than this died with its job
STOP_AFTER = 3  # registry failures in a row that stop a run
STOP_AT_ONCE = ("REGISTRY_REJECTED", "REGION_NOT_CONFIGURED")  # the key or the network: every call would fail
EDITABLE = {
	"enabled": "check",
	"web_key": "key",
	"freshness_hours": (0, 720),
	"timeout_seconds": (1, 60),
	"require_fresh_check": "check",
	"recheck_daily": "check",
	"daily_check_limit": (1, 5000),
}
MAX_LIMIT = 50


def validate_region(doc) -> None:
	"""Compliance Region validate: the rules of the Carrier Compliance screen hold for every save (Desk, REST, MCP's
	generic tools). Numbers stay in range; the key's audit fields change only with a new key; one region per registry,
	so an identifier always reaches the same region."""
	from vecto.integrations.compliance import registry

	for field, bounds in EDITABLE.items():
		if isinstance(bounds, tuple) and not bounds[0] <= cint(doc.get(field)) <= bounds[1]:
			frappe.throw(
				_("{0} must be a whole number from {1} to {2}.").format(
					_(doc.meta.get_label(field)), bounds[0], bounds[1]
				),
				title="INVALID_VALUE",
			)
	new_key = doc.web_key and not doc.is_dummy_password(doc.web_key)
	before = None if doc.is_new() else doc.get_doc_before_save()
	if new_key:
		doc.web_key_set_on = now_datetime()  # when and by whom, never the key (board 171)
		doc.web_key_set_by = frappe.session.user
	else:
		for field in ("web_key_set_on", "web_key_set_by"):
			doc.set(field, before.get(field) if before else None)
	provider = registry.PROVIDERS.get(doc.provider)
	if provider:
		for other in frappe.get_all(
			"Compliance Region",
			filters={"name": ["!=", doc.name or ""], "provider": ["in", list(registry.PROVIDERS)]},
			fields=["region_name", "provider"],
		):
			if set(provider.id_types) & set(registry.PROVIDERS[other.provider].id_types):
				frappe.throw(
					_("{0} already checks these carrier numbers with {1}. Use that region.").format(
						other.region_name, other.provider
					),
					title="REGION_TAKEN",
				)


# --- events ---------------------------------------------------------------------------------------------------
def record_changes(carrier: str, snapshot: str, *, state_before: str, state_after: str) -> str | None:
	"""The Compliance Event for a Found check that changed a compared field against the carrier's Found check before
	it, then the alert. None for the first check, or when nothing compared changed."""
	rows = frappe.get_all(
		"Compliance Snapshot",
		filters={"carrier": carrier, "result": "Found"},
		fields=["name", "region", "checked_at", *COMPARED],
		order_by="checked_at desc, creation desc",
		limit=2,
	)  # snapshots of a carrier the caller may check (check_carrier checked it)
	if len(rows) < 2 or rows[0].name != snapshot:
		return None
	new, old = rows
	changes = [
		{"field": f, "from": old.get(f), "to": new.get(f)}
		for f in COMPARED
		if not _same(old.get(f), new.get(f))
	]
	if not changes:
		return None
	event = frappe.get_doc(
		{
			"doctype": "Compliance Event",
			"carrier": carrier,
			"region": new.region,
			"checked_at": new.checked_at,
			"snapshot": new.name,
			"previous_snapshot": old.name,
			"changes": frappe.as_json(changes),
			"kinds": "\n".join(_kinds(changes, state_before, state_after)),
			"state_before": state_before,
			"state_after": state_after,
		}
	)
	event.flags.via_compliance_monitor = True
	# ignore_permissions: the event is a record of a registry check the user may run; nobody creates one by hand
	# (brief 0029, ADR-0005).
	event.insert(ignore_permissions=True)
	notify(event)
	return event.name


def _same(old, new) -> bool:
	if isinstance(new, int | float) or isinstance(old, int | float):
		return flt(old) == flt(new)
	return cstr(old or "") == cstr(new or "")


def _kinds(changes: list[dict], before: str, after: str) -> list[str]:
	kinds = ["STATE_CHANGED"] if before != after else []
	for c in changes:
		if c["field"] == "out_of_service":
			kinds.append("OUT_OF_SERVICE" if cint(c["to"]) else "BACK_IN_SERVICE")
		elif c["field"] == "authority_status":
			kinds.append("AUTHORITY_CHANGED")
		elif c["field"] == "allowed_to_operate":
			kinds.append("ALLOWED_TO_OPERATE_CHANGED")
		elif c["field"] == "safety_rating":
			kinds.append("SAFETY_RATING_CHANGED")
		elif c["field"] in INSURANCE and "INSURANCE_CHANGED" not in kinds:
			kinds.append("INSURANCE_CHANGED")
	return kinds


def message(event) -> str:
	"""What changed, in one sentence, with the date in the System Settings format: built on read."""
	kinds = cstr(event.kinds).split("\n")
	if "POLICY_CHANGED" in kinds:  # a policy change: what the new state is for, as it read then
		return cstr(event.reason) or _("A compliance policy change.")
	changes = {c["field"]: c for c in _json(event.changes)}
	source = _source(event.region)
	on = formatdate(getdate(event.checked_at))
	if "OUT_OF_SERVICE" in kinds:
		return _("Out of service, according to {0} on {1}.").format(source, on)
	if "BACK_IN_SERVICE" in kinds:
		return _("Back in service, according to {0} on {1}.").format(source, on)
	if "ALLOWED_TO_OPERATE_CHANGED" in kinds:
		if changes["allowed_to_operate"]["to"] == "No":
			return _("Not allowed to operate, according to {0} on {1}.").format(source, on)
		return _("Allowed to operate again, according to {0} on {1}.").format(source, on)
	if "AUTHORITY_CHANGED" in kinds:
		return _("Operating authority is {0}, according to {1} on {2}.").format(
			_(changes["authority_status"]["to"] or "Not Checked"), source, on
		)
	if "SAFETY_RATING_CHANGED" in kinds:
		return _("Safety rating is {0}, according to {1} on {2}.").format(
			_(changes["safety_rating"]["to"] or "Not Rated"), source, on
		)
	return _("Insurance on file changed, according to {0} on {1}.").format(source, on)


def _json(value) -> list:
	return frappe.parse_json(value) if isinstance(value, str) else (value or [])


def _source(region: str) -> str:
	meta = frappe.db.get_value("Compliance Region", region, ["regulator", "region_name"], as_dict=True)
	return (meta and (meta.regulator or meta.region_name)) or region


def event_view(event) -> dict:
	return {
		"name": event.name,
		"carrier": event.carrier,
		"region": event.region,
		"checked_at": event.checked_at,
		"kinds": [k for k in cstr(event.kinds).split("\n") if k],
		"changes": _json(event.changes),
		"state_before": event.state_before,
		"state_after": event.state_after,
		"message": message(event),
		"notified_count": cint(event.notified_count),
		"snapshot": event.snapshot,
		"compliance_policy": event.get("compliance_policy"),
		# A policy change in words ("Policy change: Auto Liability Below Minimum, Off → Warn at $1,000,000"), else None
		"policy_change": compliance_policy.change_words(_json(event.changes))
		if event.get("compliance_policy")
		else None,
	}


def policy_events(carrier: str, limit: int) -> list:
	"""The carrier's policy-change events, newest first, for its Check History. The caller checked read permission
	on the carrier."""
	return frappe.get_all(
		"Compliance Event",
		filters={"carrier": carrier, "compliance_policy": ["is", "set"]},
		fields=["*"],
		order_by="checked_at desc, creation desc",
		limit=limit,
	)  # events of a carrier the caller may read


def events_for_snapshots(snapshots: list[str]) -> dict:
	"""{snapshot: event view} for the carrier's check history. The caller checked read permission on the carrier."""
	if not snapshots:
		return {}
	rows = frappe.get_all(
		"Compliance Event", filters={"snapshot": ["in", snapshots]}, fields=["*"]
	)  # events of a carrier the caller may read
	return {r.snapshot: event_view(r) for r in rows}


def events(*, carrier: str | None = None, since=None, limit: int = 20, cursor: str | None = None) -> dict:
	"""Compliance Events the user can read, newest first. Returns {items: [event view + carrier_title], next_cursor}."""
	limit = max(1, min(cint(limit) or 20, MAX_LIMIT))
	offset = _decode_cursor(cursor)
	filters = {}
	if carrier:
		filters["carrier"] = carrier
	if since:
		try:
			filters["checked_at"] = [">=", get_datetime(since)]
		except Exception:
			raise VectoError(
				"INVALID_DATE", _("{0} isn't a date.").format(since), _("Use an ISO 8601 date or time.")
			) from None
	rows = frappe.get_list(
		"Compliance Event",
		filters=filters,
		fields=["*"],
		order_by="checked_at desc, creation desc",
		limit_start=offset,
		limit_page_length=limit + 1,
	)
	titles = dict(
		frappe.get_list(
			"Carrier",
			filters={"name": ["in", list({r.carrier for r in rows}) or [""]]},
			fields=["name", "carrier_name"],
			as_list=True,
		)
	)  # only carriers the user can read
	items = [
		{**event_view(r), "carrier_title": titles[r.carrier]} for r in rows[:limit] if r.carrier in titles
	]
	return {"items": items, "next_cursor": _encode_cursor(offset + limit) if len(rows) > limit else None}


# --- alerts ---------------------------------------------------------------------------------------------------
def notify(event) -> int:
	"""Tell the people involved when the state gets worse or is Compliant again; returns how many were told."""
	before, after = event.state_before, event.state_after
	worse = after in WORSE and RANK.get(after, 0) > RANK.get(before, 0)
	recovered = before in WORSE and after not in WORSE
	if not (worse or recovered):
		return 0
	carrier_title = frappe.db.get_value("Carrier", event.carrier, "carrier_name") or event.carrier
	why = _recipients(event.carrier)
	text = message(event)
	states = _("{0} → {1}").format(_(STATE_LABELS.get(before, before)), _(STATE_LABELS.get(after, after)))
	if after == "blocked":
		subject = _("{0} is Blocked").format(carrier_title)
	elif after == "review":
		subject = _("{0} needs a compliance review").format(carrier_title)
	else:
		subject = _("{0} is Compliant again").format(carrier_title)
	daily = (frappe.flags.compliance_run or {}).get("trigger") == "Daily"
	for user, reason in why.items():
		make_notification_logs(
			frappe._dict(  # Frappe reads doc.type when the sender is also a recipient
				{
					"type": "Alert",  # no email, and the person who ran the check is told too
					"subject": _html(subject),
					"email_content": _html(f"{text} · {states}. {reason}"),
					"document_type": "Carrier",
					"document_name": event.carrier,
					# The event: the bell reads its new state for the dot's colour (board 166)
					"source_doctype": "Compliance Event",
					"source_name": event.name,
					# Who checked: nobody for the daily run, which the bell shows as "Daily Check" (board 166)
					"from_user": None if daily else frappe.session.user,
				}
			),
			[user],
		)
	if why:
		frappe.get_doc("Carrier", event.carrier).add_comment(
			"Comment",
			_("Compliance changed: {0} · {1} people notified").format(states, len(why))
			if len(why) != 1
			else _("Compliance changed: {0} · 1 person notified").format(states),
		)
	event.notified = 1
	event.notified_count = len(why)
	event.flags.via_compliance_monitor = True
	event.save(ignore_permissions=True)  # the service's own record (see record_changes)
	return len(why)


def _html(text: str) -> str:
	"""Notification text is HTML. Only what HTML needs is escaped: the bell (`notifications.ts`) decodes these."""
	return cstr(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _recipients(carrier: str) -> dict:
	"""{user: why they are told}: the dispatcher of an open load first, then the sender of an open tender, then
	Carrier Managers. Read on the system's behalf: who to tell isn't limited by who ran the check."""
	why = {}
	statuses = frappe.get_all("Load Status", filters={"category": ["in", OPEN_LOAD_CATEGORIES]}, pluck="name")
	for load in frappe.get_all(
		"Load Order",
		filters={
			"assigned_carrier": carrier,
			"status": ["in", statuses or [""]],
			"dispatcher": ["is", "set"],
		},
		fields=["load_number", "dispatcher"],
		order_by="creation asc",
	):
		why.setdefault(load.dispatcher, _("Your load {0} is assigned to it.").format(load.load_number))
	for tender in frappe.get_all(
		"Tender",
		filters={"carrier": carrier, "status": "Pending"},
		fields=["tender_number", "owner"],
		order_by="creation asc",
	):
		why.setdefault(tender.owner, _("You have tender {0} open with it.").format(tender.tender_number))
	for user in _users_with(["Carrier Manager"]):
		why.setdefault(user, _("You manage carriers."))
	return {u: r for u, r in why.items() if u not in ("Guest",)}


def _users_with(roles: list[str]) -> list[str]:
	users = frappe.get_all(
		"Has Role", filters={"role": ["in", roles], "parenttype": "User"}, pluck="parent", distinct=True
	)
	return frappe.get_all(
		"User",
		filters={"name": ["in", users or [""]], "enabled": 1, "user_type": "System User"},
		pluck="name",
	)


# --- runs -----------------------------------------------------------------------------------------------------
def run_daily() -> list[str]:
	"""The daily job: one run for every enabled region with Re-check Daily on and a key. Returns the runs."""
	runs = []
	for region in frappe.get_all(
		"Compliance Region",
		filters={"enabled": 1, "recheck_daily": 1, "provider": ["!=", "Manual"]},
		pluck="name",
	):
		if not registry.is_configured(frappe._dict(name=region, enabled=1)):
			continue
		run = _claim(region, "Daily")
		if not run:
			continue  # a Run Now is going
		frappe.db.commit()  # nosemgrep: release the region's lock before the run's calls
		execute_run(run)
		runs.append(run)
	return runs


def run_now(region: str, *, dry_run: bool = True) -> dict:
	"""Start the daily re-check for one region now (TMS Admin or System Manager). Dry run: who is due; commit: a
	Compliance Run, enqueued. Returns {ok, dry_run, replayed, region, due, limit, run, preview, errors}."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"region": region,
		"due": None,
		"limit": None,
		"run": None,
		"preview": None,
		"errors": [],
	}
	refusal = _run_refusal(region)
	if refusal:
		result["errors"] = [refusal]
		return result
	doc = frappe.get_doc("Compliance Region", region)
	due = _out_of_date(doc)
	result.update(due=min(due, cint(doc.daily_check_limit)), limit=cint(doc.daily_check_limit))
	result["preview"] = preview(
		changes=[],
		notifications=[
			_("Checks {0} carriers with {1}, oldest first; the rest wait for the next run.").format(
				result["due"], doc.regulator or doc.region_name
			)
			if due > result["due"]
			else _("Checks all {0} carriers that are due with {1}, oldest first.").format(
				result["due"], doc.regulator or doc.region_name
			),
			_("Changes notify people as they are found."),
		],
	)
	if dry_run:
		result["ok"] = True
		return result
	run = _claim(region, "Run Now")
	if not run:  # another run started since the check above
		result["errors"] = [_run_refusal(region) or error("RUN_IN_PROGRESS", _("A run is already going."))]
		return result
	frappe.enqueue(
		"vecto.services.compliance_monitor.execute_run",
		queue="long",
		timeout=6 * 3600,
		run=run,
		enqueue_after_commit=True,
	)  # runs as this user, so their name is on the checks (decision 7)
	result.update(ok=True, run=_run_view(frappe.get_doc("Compliance Run", run)))
	return result


def _run_refusal(region: str) -> dict | None:
	if not frappe.db.exists("Compliance Region", region):
		return error("REGION_NOT_FOUND", _("Compliance Region {0} not found").format(region))
	if not can_manage():
		return error(
			"NOT_PERMITTED",
			_("You can't run the registry re-check."),
			_("Ask a TMS Admin or System Manager."),
		)
	doc = frappe.get_doc("Compliance Region", region)
	if not registry.is_configured(doc):
		return error(
			"REGION_NOT_CONFIGURED",
			_("{0} is off or has no web key.").format(doc.region_name or region),
			_("Turn the region on and enter its web key, then run it."),
		)
	going = _running(region)
	if going:
		run = frappe.get_doc("Compliance Run", going)
		return error(
			"RUN_IN_PROGRESS",
			_("A run is already going: {0} of {1} checked.").format(cint(run.checked), cint(run.due)),
			_("Wait for it to finish; it goes on in the background."),
		)
	return None


def can_manage(user: str | None = None) -> bool:
	return bool(set(RUNNER_ROLES) & set(frappe.get_roles(user)))


def _claim(region: str, trigger: str) -> str | None:
	"""Start a run unless one is going, under a lock on the region's row: two Run Nows, or Run Now and the daily job,
	can't both pass the check. The lock is held until the caller's transaction ends. Returns the run or None."""
	frappe.db.get_value("Compliance Region", region, "name", for_update=True)
	if _running(region, clean=True):
		return None
	# The snapshot read above may miss a run another request started while this one waited; the unique running key
	# refuses it.
	frappe.db.savepoint("compliance_claim")
	try:
		return _start(region, trigger)
	except frappe.UniqueValidationError:
		frappe.db.rollback(save_point="compliance_claim")
		frappe.clear_last_message()
		return None


def _start(region: str, trigger: str) -> str:
	run = frappe.get_doc(
		{
			"doctype": "Compliance Run",
			"region": region,
			"trigger": trigger,
			"status": "Running",
			"started_by": None if trigger == "Daily" else frappe.session.user,
			"started_at": now_datetime(),
		}
	)
	run.flags.via_compliance_monitor = True
	run.insert(ignore_permissions=True)  # the service's own record; Run Now's permission is checked above
	return run.name


def _running(region: str, *, clean: bool = False) -> str | None:
	"""The region's Running run, if any. One left by a job that died doesn't count; with `clean` (the locked claim) it
	is marked Stopped, so it can't block the next. A preview writes nothing."""
	for row in frappe.get_all(
		"Compliance Run",
		filters={"region": region, "status": "Running"},
		fields=["name", "started_at"],
		order_by="started_at desc",
	):
		if get_datetime(row.started_at) > add_to_date(now_datetime(), hours=-STALE_RUN_HOURS):
			return row.name
		if not clean:
			continue
		_finish(
			row.name,
			"Stopped",
			"RUN_ABANDONED",
			_("The run stopped without finishing; the carriers it didn't reach are checked next time."),
		)
	return None


def _due_carriers(region) -> list[str]:
	"""Due carriers, the least recently tried first: by the newest check of any result, so a carrier whose checks keep
	ending Not Found or Error goes behind the others instead of taking the first places every day."""
	from frappe.query_builder.functions import Max

	carrier = frappe.qb.DocType("Carrier")
	snapshot = frappe.qb.DocType("Compliance Snapshot")
	tried = (
		frappe.qb.from_(snapshot)
		.select(snapshot.carrier, Max(snapshot.checked_at).as_("tried_at"))
		.groupby(snapshot.carrier)
	).as_("tried")
	query = (
		_due_query(region)
		.left_join(tried)
		.on(tried.carrier == carrier.name)
		.select(carrier.name)
		.orderby(tried.tried_at)
		.orderby(carrier.name)
	)
	return query.limit(cint(region.daily_check_limit) or 1).run(pluck=True)


def _out_of_date(region, hours: int | None = None) -> int:
	from frappe.query_builder.functions import Count

	return cint(_due_query(region, hours).select(Count("*")).run()[0][0])


def _due_query(region, hours: int | None = None):
	"""Active carriers of the region with a USDOT or MC whose last check is out of date or never ran (all of them
	with `hours` 0).
	Carriers without a region are the USDOT region's until locations have a country (#44)."""
	carrier = frappe.qb.DocType("Carrier")
	hours = cint(region.freshness_hours if hours is None else hours)
	condition = (carrier.status == "Active") & (
		((carrier.dot_number.isnotnull()) & (carrier.dot_number != ""))
		| ((carrier.mc_number.isnotnull()) & (carrier.mc_number != ""))
	)
	default = registry.region_for("dot")
	if default and default.name == region.name:
		condition &= (carrier.compliance_region == region.name) | carrier.compliance_region.isnull()
	else:
		condition &= carrier.compliance_region == region.name
	if hours > 0:
		cutoff = add_to_date(now_datetime(), hours=-hours)
		condition &= carrier.last_compliance_check.isnull() | (carrier.last_compliance_check < cutoff)
	return frappe.qb.from_(carrier).where(condition)


def execute_run(run: str) -> None:
	"""Check the region's due carriers one at a time, committing after each, so the screen shows progress and a run
	that dies keeps what it did."""
	doc = frappe.get_doc("Compliance Run", run)
	region = frappe.get_doc("Compliance Region", doc.region)
	due = _due_carriers(region)
	counts = {"due": len(due), "checked": 0, "changed": 0, "failed": 0}
	_progress(doc, counts)
	frappe.db.commit()  # nosemgrep: progress is read by the screen while the run goes on
	frappe.flags.compliance_run = {"name": run, "trigger": doc.trigger}
	failures, stop = 0, None
	try:
		for carrier in due:
			result = compliance_check.check_carrier(carrier, dry_run=False)
			if result["ok"]:
				counts["checked"] += 1
				counts["changed"] += 1 if result.get("event") else 0
				failures = 0
			else:
				counts["failed"] += 1
				code = result["errors"][0]["code"]
				failures = failures + 1 if code in (*compliance_check.REGISTRY_ERRORS, *STOP_AT_ONCE) else 0
				if code in STOP_AT_ONCE or failures >= STOP_AFTER:
					stop = result["errors"][0]
			_progress(doc, counts)
			frappe.db.commit()  # nosemgrep: one carrier at a time (see above)
			if stop:
				break
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"Compliance run {run} failed")
		stop = error("RUN_FAILED", _("The run failed: Vecto logged the error for a System Manager."))
	finally:
		frappe.flags.compliance_run = None
	if stop:
		_finish(run, "Stopped", stop["code"], stop["message"])
		_tell_admins(run)
	else:
		_finish(run, "Finished")
	frappe.db.commit()  # nosemgrep: the run's end, from a background job


def _progress(doc, counts: dict) -> None:
	"""Write the run's counts and tell open screens after the commit (brief 0031): notify sends the run's
	list_update and doc_update, which a plain set_value doesn't."""
	doc.db_set(counts, update_modified=False, notify=True)


def _finish(run: str, status: str, code: str | None = None, text: str | None = None) -> None:
	doc = frappe.get_doc("Compliance Run", run)
	doc.update({"status": status, "finished_at": now_datetime(), "stop_code": code, "stop_message": text})
	doc.flags.via_compliance_monitor = True
	doc.save(ignore_permissions=True)  # the service's own record (see _start)


def _tell_admins(run: str) -> None:
	"""TMS Admins learn once a day per region that its run couldn't finish (decision 6)."""
	doc = frappe.get_doc("Compliance Run", run)
	region = frappe.get_doc("Compliance Region", doc.region)
	source = region.regulator or region.region_name
	start = get_datetime(nowdate())
	subject = _("The daily {0} check couldn't run").format(source)
	body = _(
		"{0} {1}: {2} of {3} carriers checked. It runs again tomorrow; carriers keep their last check."
	).format(doc.stop_message, region.region_name or region.name, cint(doc.checked), cint(doc.due))
	for user in _users_with(["TMS Admin"]):
		told = frappe.db.exists(
			"Notification Log",
			{
				"for_user": user,
				"document_type": "Compliance Region",
				"document_name": region.name,
				"creation": [">=", start],
			},
		)
		if not told:
			make_notification_logs(
				{
					"type": "Alert",
					"subject": _html(subject),
					"email_content": _html(body),
					"document_type": "Compliance Region",
					"document_name": region.name,
				},
				[user],
			)


# --- the region screen ----------------------------------------------------------------------------------------
def regions_overview(region: str | None = None) -> dict:
	"""The Carrier Compliance screen (boards 168-175): every region as a card and the selected one in full.
	Returns {regions: [{name, region_name, regulator, provider, enabled, web_key_set, recheck_daily, is_default}], region:
	region_summary of `region` (default: the first enabled one, else the first)}."""
	if not frappe.has_permission("Compliance Region", "read"):
		raise frappe.PermissionError(_("Not permitted to read Compliance Regions"))
	rows = frappe.get_list(
		"Compliance Region",
		fields=["name", "region_name", "regulator", "provider", "enabled", "recheck_daily"],
		order_by="creation asc",
	)
	default = compliance_policy.default_region()
	cards = [{**r, "web_key_set": bool(registry._key(r.name)), "is_default": r.name == default} for r in rows]
	chosen = region or next((r.name for r in rows if r.enabled), rows[0].name if rows else None)
	return {"regions": cards, "region": region_summary(chosen) if chosen else None}


def region_summary(region: str) -> dict:
	"""One region for the screen and the tools: settings (never the key), the last run and the carriers affected."""
	if not frappe.db.exists("Compliance Region", region):
		raise VectoError("REGION_NOT_FOUND", _("Compliance Region {0} not found").format(region))
	if not frappe.has_permission("Compliance Region", "read", region):
		raise frappe.PermissionError(_("Not permitted to read this Compliance Region"))
	doc = frappe.get_doc("Compliance Region", region)
	going = _running(region)
	last = frappe.get_all(
		"Compliance Run", filters={"region": region}, fields=["*"], order_by="started_at desc", limit=1
	)  # runs of a region the user may read
	out_of_date = _out_of_date(doc)
	limit = cint(doc.daily_check_limit)
	# Counts only, for every carrier of the region: who may read the region sees how many carriers it affects.
	active = _count_carriers(doc)
	blocked = _count_carriers(doc, registry_ban=True) if doc.cant_operate_state == "Blocked" else 0
	editable = can_manage() and frappe.has_permission("Compliance Region", "write", region)
	return {
		"name": doc.name,
		"region_name": doc.region_name,
		"regulator": doc.regulator,
		"provider": doc.provider,
		"modified": cstr(doc.modified),
		"settings": {
			"enabled": cint(doc.enabled),
			"freshness_hours": cint(doc.freshness_hours),
			"timeout_seconds": cint(doc.timeout_seconds),
			"cant_operate_state": doc.cant_operate_state,
			"require_fresh_check": cint(doc.require_fresh_check),
			"recheck_daily": cint(doc.recheck_daily),
			"daily_check_limit": limit,
		},
		"web_key": {
			"set": bool(registry._key(doc.name)),
			"set_on": doc.web_key_set_on,
			"set_by": doc.web_key_set_by,
			"set_by_title": frappe.db.get_value("User", doc.web_key_set_by, "full_name")
			if doc.web_key_set_by
			else None,
		},
		"last_run": _run_view(frappe.get_doc("Compliance Run", last[0].name)) if last else None,
		"running": bool(going),
		"affected": {
			"active_with_id": active,
			"out_of_date": out_of_date,
			"blocked_by_registry": blocked,
			"due_next_run": min(out_of_date, limit) if doc.recheck_daily and doc.enabled else 0,
		},
		"can_edit": editable,
		"can_run": editable and registry.is_configured(doc),
		"policy": compliance_policy.get_policy(region),
	}


def _count_carriers(region, *, registry_ban: bool = False) -> int:
	from frappe.query_builder.functions import Count

	query = _due_query(region, hours=0)
	if registry_ban:
		carrier = frappe.qb.DocType("Carrier")
		query = query.where((carrier.out_of_service == 1) | (carrier.allowed_to_operate == "No"))
	return cint(query.select(Count("*")).run()[0][0])


def _run_view(run) -> dict:
	return {
		"name": run.name,
		"trigger": run.trigger,
		"status": run.status,
		"started_at": run.started_at,
		"finished_at": run.finished_at,
		"started_by": run.started_by,
		"started_by_title": (frappe.db.get_value("User", run.started_by, "full_name") or run.started_by)
		if run.started_by
		else _("Daily Check"),
		"due": cint(run.due),
		"checked": cint(run.checked),
		"changed": cint(run.changed),
		"failed": cint(run.failed),
		"stop_code": run.stop_code,
		"stop_message": run.stop_message,
	}


def update_region(region: str, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Change a region's settings (TMS Admin or System Manager), preview first. The web key is write-only: the
	preview and the result say whether one is set, never the key. "When FMCSA says it can't operate" is fixed
	(DECISION_LOG 2026-12-19) and can't be changed here.

	Returns {ok, dry_run, replayed, region (region_summary after a commit), modified, preview: {changes,
	notifications (what the change does)}, errors}."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"region": None,
		"modified": None,
		"preview": None,
		"errors": [],
	}
	if not frappe.db.exists("Compliance Region", region):
		result["errors"] = [error("REGION_NOT_FOUND", _("Compliance Region {0} not found").format(region))]
		return result
	if not (can_manage() and frappe.has_permission("Compliance Region", "write", region)):
		result["errors"] = [
			error(
				"NOT_PERMITTED",
				_("You can't change Compliance Regions."),
				_("Ask a TMS Admin or System Manager."),
			)
		]
		return result
	doc = frappe.get_doc("Compliance Region", region)
	result["modified"] = cstr(doc.modified)
	if modified and cstr(get_datetime(modified)) != cstr(get_datetime(doc.modified)):
		result["errors"] = [
			error(
				"REGION_CHANGED",
				_("Someone changed {0} since you opened it.").format(doc.region_name or region),
				_("Reload the region and make your change again."),
			)
		]
		return result
	try:
		clean = _clean(values or {})
	except VectoError as e:
		result["errors"] = [e.as_dict()]
		return result
	had_key = bool(registry._key(region))
	changes, effects = [], []
	for field, value in clean.items():
		if field == "web_key":
			changes.append(
				field_change(
					"Compliance Region",
					region,
					field,
					_("Set") if had_key else _("Not Set"),
					_("Replaced (new key)") if had_key else _("Set (new key)"),
				)
			)
			effects.append(_("The new key is used from the next check. Vecto never shows or logs it."))
		elif cint(doc.get(field)) != value:
			changes.append(field_change("Compliance Region", region, field, cint(doc.get(field)), value))
	if not changes:
		result["errors"] = [error("NO_CHANGE", _("Nothing to change."))]
		return result
	if clean.get("enabled") and not (had_key or clean.get("web_key")):
		result["errors"] = [
			error(
				"KEY_REQUIRED",
				_("Enter the web key before turning on {0}.").format(doc.region_name or region),
			)
		]
		return result
	effects += _effects(doc, clean)
	result["preview"] = preview(changes=changes, notifications=effects)
	if dry_run:
		result["ok"] = True
		return result
	doc.update(clean)
	doc.save()  # write permission on the region was checked above
	result.update(ok=True, region=region_summary(region), modified=cstr(doc.modified))
	return result


def _clean(values: dict) -> dict:
	clean = {}
	for field, value in values.items():
		kind = EDITABLE.get(field)
		if kind is None:
			hint = (
				_("It is required by law and can't be changed.")
				if field == "cant_operate_state"
				else _("Editable: {0}.").format(", ".join(EDITABLE))
			)
			raise VectoError("FIELD_NOT_EDITABLE", _("{0} can't be changed here.").format(field), hint)
		if kind == "key":
			if not cstr(value).strip():
				raise VectoError("INVALID_VALUE", _("The web key can't be empty."))
			clean[field] = cstr(value).strip()
		elif kind == "check":
			clean[field] = 1 if frappe.utils.sbool(value) else 0
		else:
			low, high = kind
			try:
				number = int(value)
			except TypeError, ValueError:
				number = None
			if number is None or not low <= number <= high:
				raise VectoError(
					"INVALID_VALUE", _("{0} must be a whole number from {1} to {2}.").format(field, low, high)
				)
			clean[field] = number
	return clean


def _effects(doc, clean: dict) -> list[str]:
	"""What a settings change does to the carriers now, in words (board 170)."""
	effects = []
	if "freshness_hours" in clean and clean["freshness_hours"] != cint(doc.freshness_hours):
		more = _out_of_date(doc, clean["freshness_hours"]) - _out_of_date(doc)
		if more > 0:
			effects.append(
				_(
					"With {0} hours, {1} more carriers are out of date now. A tender to one of them runs a check first."
				).format(clean["freshness_hours"], more)
			)
		elif more < 0:
			effects.append(
				_("With {0} hours, {1} fewer carriers are out of date now.").format(
					clean["freshness_hours"], -more
				)
			)
	if "daily_check_limit" in clean and clean["daily_check_limit"] != cint(doc.daily_check_limit):
		due = _out_of_date(doc, clean.get("freshness_hours"))
		limit = clean["daily_check_limit"]
		effects.append(
			_("The next daily run checks up to {0} carriers: all {1} that are due fit.").format(limit, due)
			if due <= limit
			else _("The next daily run checks {0} of the {1} carriers that are due; the rest wait.").format(
				limit, due
			)
		)
	if clean.get("recheck_daily") == 0 and cint(doc.recheck_daily):
		effects.append(_("No daily re-check; checks run only on tender, dispatch, Check FMCSA and Run Now."))
	if clean.get("enabled") == 0 and cint(doc.enabled):
		effects.append(_("Registry checks stop for this region; tender and dispatch use the last check."))
	return effects
