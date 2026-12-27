# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Registry checks of carriers (brief 0027, ADR-0005): look a carrier up by USDOT or MC number, and check one.

A check records what the regulator says in a Compliance Snapshot and copies authority, safety, out of service and
allowed to operate onto the carrier ("FMCSA wins"). Insurance and documents stay manual. Running a check needs
create permission on Compliance Snapshot (Dispatcher, Carrier Manager, TMS Admin), not Carrier write: it records
registry facts, while editing compliance by hand stays with carrier managers (brief 0022).
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, cstr, get_datetime, now_datetime

from vecto.exceptions import VectoError
from vecto.integrations.compliance import registry
from vecto.integrations.compliance.base import RegistryCarrier, normalize
from vecto.services import carrier as carrier_service
from vecto.services.preview import field_change, preview
from vecto.services.status import error

ANSWER_TTL = 600  # seconds a previewed answer is kept, so Confirm applies what the preview showed
ALLOWED = {"Yes": True, "No": False}  # Compliance Snapshot.allowed_to_operate; Unknown stays None
REGISTRY_ERRORS = (
	"REGISTRY_UNAVAILABLE",
	"REGISTRY_REJECTED",
)  # a check ran and failed: kept as an Error snapshot


def can_run_check() -> bool:
	return bool(frappe.has_permission("Compliance Snapshot", "create"))


# --- lookup ---------------------------------------------------------------------------------------------------
def lookup_available() -> bool:
	"""Whether this user can look carriers up: the registry is set up and they may add or edit carriers."""
	if not (frappe.has_permission("Carrier", "create") or frappe.has_permission("Carrier", "write")):
		return False
	return registry.is_configured(registry.region_for("dot"))


def registry_lookup(id_type: str, value: str) -> dict:
	"""Registry carriers with this USDOT (`dot`) or MC (`mc`) number, to fill a new carrier. Read-only.

	Returns {region, source, matches: [{dot_number, mc_number, legal_name, dba_name, phone, address_line_1, city,
	state, zip_code, country, allowed_to_operate, authority_status, safety_rating, out_of_service,
	out_of_service_date, bipd_on_file, cargo_on_file, existing_carrier: {name, carrier_name} | None}]}.
	"""
	if not (frappe.has_permission("Carrier", "create") or frappe.has_permission("Carrier", "write")):
		raise frappe.PermissionError(_("Not permitted to add or edit carriers"))
	number = normalize(id_type, value)
	region = registry.region_for(id_type)
	matches = registry.provider(region).lookup(id_type, number)
	return {
		"region": region.name,
		"source": region.regulator or region.region_name,
		"matches": [{**m.as_dict(), "existing_carrier": _existing(m)} for m in matches],
	}


def _existing(match: RegistryCarrier) -> dict | None:
	or_filters = [["dot_number", "=", match.dot_number]]
	if match.mc_number:
		or_filters.append(["mc_number", "in", _mc_spellings(match.mc_number)])
	rows = frappe.get_list(
		"Carrier", or_filters=or_filters, fields=["name", "carrier_name"], order_by="creation asc", limit=1
	)
	return {"name": rows[0].name, "carrier_name": rows[0].carrier_name} if rows else None


def _mc_spellings(number: str) -> list[str]:
	return [
		number,
		f"MC{number}",
		f"MC-{number}",
		f"MC {number}",
		f"MC#{number}",
		f"mc{number}",
		f"mc-{number}",
	]


# --- check ----------------------------------------------------------------------------------------------------
def check_carrier(carrier: str, *, dry_run: bool = True, force: bool = False) -> dict:
	"""Check one carrier against its region's registry.

	Dry run: ask the registry (or reuse a Found check younger than the region's freshness window, unless `force`)
	and return the carrier changes and the compliance state they lead to; nothing is written. Commit: insert the
	Compliance Snapshot and apply the changes in one save. A Not Found answer and a failed call store a snapshot
	too, but never change the carrier.

	Returns {ok, dry_run, replayed, carrier, result (Found, Not Found, Error), reused, message, preview,
	compliance: {state, reasons, blocked_by}, snapshot, event (the Compliance Event a commit made, or None),
	last_check, errors}. A commit whose Found answer changes a compared field records a Compliance Event and tells
	the people involved (brief 0029, `compliance_monitor`).
	"""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"carrier": carrier,
		"result": None,
		"reused": False,
		"message": None,
		"preview": None,
		"compliance": None,
		"snapshot": None,
		"event": None,
		"last_check": None,
		"errors": [],
	}
	if not carrier or not frappe.db.exists("Carrier", carrier):
		result["errors"] = [error("CARRIER_NOT_FOUND", _("Carrier {0} not found").format(carrier))]
		return result
	if not (frappe.has_permission("Carrier", "read", carrier) and can_run_check()):
		result["errors"] = [
			error(
				"NOT_PERMITTED",
				_("You can't run a registry check."),
				_("Dispatchers, Carrier Managers and TMS Admins can run one."),
			)
		]
		return result
	doc = frappe.get_doc("Carrier", carrier)
	state_before = carrier_service.compliance_map([carrier])[carrier]["state"]
	try:
		id_type, number = _identifier(doc)
		region = registry.region_for(id_type)
		snapshot = None if cint(force) else _fresh_snapshot(carrier, region, id_type, number)
		if snapshot:
			result["reused"] = True
			answer = _answer_from_snapshot(snapshot)
		else:
			answer = _ask(region, id_type, number, dry_run=dry_run)
	except VectoError as e:
		if not dry_run and e.code in REGISTRY_ERRORS:
			result["snapshot"] = _insert_snapshot(
				doc, region, "Error", None, now_datetime(), error_message=e.message, queried=(id_type, number)
			)
			result["last_check"] = check_summary(carrier)["last_check"]
		result["errors"] = [e.as_dict()]
		return result

	found = answer["carrier"]
	result["result"] = "Found" if found else "Not Found"
	values = _carrier_values(found, region, answer["checked_at"]) if found else {}
	changes = [
		field_change("Carrier", carrier, f, doc.get(f), v)
		for f, v in values.items()
		if not _same(doc.get(f), v)
	]
	result["preview"] = preview(changes=changes)
	state = carrier_service.compliance_map([carrier], changes={carrier: values})[carrier]
	result["compliance"] = {
		"state": state["state"],
		"reasons": state["reasons"],
		"blocked_by": state["blocked_by"],
	}
	result["message"] = _message(found, region, result["reused"])
	if dry_run:
		result["ok"] = True
		return result

	if snapshot:
		result["snapshot"] = snapshot.name
	else:
		result["snapshot"] = _insert_snapshot(
			doc, region, result["result"], found, answer["checked_at"], queried=(id_type, number)
		)
		frappe.cache.delete_value(_cache_key(region, id_type, number))
	if changes:
		doc.update(values)
		doc.flags.registry_update = True
		# ignore_permissions: running a check needs Compliance Snapshot create, not Carrier write, so a Dispatcher
		# can record what the registry says; only the registry fields above change (brief 0027, ADR-0005).
		doc.save(ignore_permissions=True)
	event = None
	if result["result"] == "Found" and not snapshot:
		from vecto.services import compliance_monitor  # compliance_monitor imports this module

		event = compliance_monitor.record_changes(
			carrier, result["snapshot"], state_before=state_before, state_after=state["state"]
		)
	result["event"] = event
	# A daily run comments only on the checks that changed something, so Activity isn't one line a day (board 165)
	if not result["reused"] and (event or not frappe.flags.compliance_run):
		doc.add_comment("Comment", result["message"])
	result["ok"] = True
	result["last_check"] = check_summary(carrier)["last_check"]
	return result


def has_fresh_check(carrier: str, region) -> bool:
	"""Whether the carrier has a Found check younger than the region's freshness window, for the USDOT or MC number
	it has now: a corrected number isn't covered by the old number's check. Used by the compliance gate (0028)."""
	try:
		id_type, number = _identifier(frappe.get_doc("Carrier", carrier))
	except VectoError:
		return False  # no USDOT or MC number: nothing can be fresh
	return bool(_fresh_snapshot(carrier, region, id_type, number))


def _identifier(doc) -> tuple[str, str]:
	"""The USDOT number, else the MC number."""
	for id_type, field in (("dot", "dot_number"), ("mc", "mc_number")):
		if cstr(doc.get(field)).strip():
			return id_type, normalize(id_type, doc.get(field))
	raise VectoError(
		"IDENTIFIER_MISSING",
		_("{0} has no USDOT or MC number.").format(doc.carrier_name),
		_("Enter the USDOT number on the carrier, then check again."),
	)


def _fresh_snapshot(carrier: str, region, id_type: str, number: str):
	"""The newest Found check of this carrier, in the window, for the number it has now: a corrected USDOT or MC
	number is asked again."""
	hours = cint(region.freshness_hours) if region else 0
	if hours <= 0:
		return None
	# Snapshots of a carrier the caller may read (checked above).
	rows = frappe.get_all(
		"Compliance Snapshot",
		filters={
			"carrier": carrier,
			"region": region.name,
			"result": "Found",
			"dot_number" if id_type == "dot" else "mc_number": number,
			"checked_at": [">", add_to_date(now_datetime(), hours=-hours)],
		},
		fields=["*"],
		order_by="checked_at desc",
		limit=1,
	)
	return rows[0] if rows else None


def _answer_from_snapshot(snapshot) -> dict:
	return {
		"checked_at": snapshot.checked_at,
		"carrier": RegistryCarrier(
			dot_number=snapshot.dot_number,
			mc_number=snapshot.mc_number,
			legal_name=snapshot.legal_name,
			dba_name=snapshot.dba_name,
			allowed_to_operate=ALLOWED.get(snapshot.allowed_to_operate),
			authority_status=snapshot.authority_status,
			safety_rating=snapshot.safety_rating,
			out_of_service=bool(snapshot.out_of_service),
			out_of_service_date=cstr(snapshot.out_of_service_date) or None,
		),
	}


def _ask(region, id_type: str, number: str, *, dry_run: bool) -> dict:
	"""The registry's answer. A preview's answer is kept for ANSWER_TTL, so Confirm doesn't call again."""
	key = _cache_key(region, id_type, number)
	cached = frappe.cache.get_value(key)
	if cached and not dry_run:
		return {"checked_at": get_datetime(cached["checked_at"]), "carrier": _from_cache(cached["carrier"])}
	adapter = registry.provider(region)
	matches = adapter.lookup(id_type, number)
	if id_type == "mc" and len(matches) > 1:
		raise VectoError(
			"IDENTIFIER_MISSING",
			_("Several carriers have MC {0}.").format(number),
			_("Enter the USDOT number on the carrier, then check again."),
		)
	answer = {"checked_at": now_datetime(), "carrier": matches[0] if matches else None}
	if dry_run:
		frappe.cache.set_value(
			key,
			{"checked_at": cstr(answer["checked_at"]), "carrier": _to_cache(answer["carrier"])},
			expires_in_sec=ANSWER_TTL,
		)
	return answer


def _cache_key(region, id_type: str, number: str) -> str:
	return f"vecto:registry_answer:{region.name if region else ''}:{id_type}:{number}"


def _to_cache(found: RegistryCarrier | None) -> dict | None:
	return {**found.as_dict(), "raw": found.raw} if found else None


def _from_cache(values: dict | None) -> RegistryCarrier | None:
	return RegistryCarrier(**values) if values else None


def _carrier_values(found: RegistryCarrier, region, checked_at) -> dict:
	"""The registry fields a Found answer sets on the carrier ("FMCSA wins": authority and safety too)."""
	return {
		"authority_status": found.authority_status,
		"safety_rating": found.safety_rating,
		"out_of_service": 1 if found.out_of_service else 0,
		"allowed_to_operate": {True: "Yes", False: "No"}.get(found.allowed_to_operate, "Not Checked"),
		"last_compliance_check": get_datetime(checked_at),
		"compliance_region": region.name,
	}


def _same(old, new) -> bool:
	if isinstance(new, int | float) and not isinstance(new, bool):
		return cint(old) == new
	if hasattr(new, "year"):
		return bool(old) and get_datetime(old) == get_datetime(new)
	return cstr(old or "") == cstr(new or "")


def _insert_snapshot(
	doc,
	region,
	result: str,
	found: RegistryCarrier | None,
	checked_at,
	*,
	error_message: str | None = None,
	queried: tuple[str, str] | None = None,
) -> str:
	"""`queried`: the (id_type, number) asked. A number the registry didn't return is recorded only when it was the one
	asked: the carrier's other number is unverified, and a later check by it must not reuse this answer."""
	run = frappe.flags.compliance_run
	if queried:
		own = {"dot": None, "mc": None, queried[0]: queried[1]}
	else:
		own = {"dot": doc.dot_number, "mc": doc.mc_number}
	snapshot = frappe.get_doc(
		{
			"doctype": "Compliance Snapshot",
			"carrier": doc.name,
			"region": region.name,
			"result": result,
			"error_message": error_message,
			"checked_at": checked_at,  # when the registry answered: the carrier's last check is the same time
			# A daily run is nobody's check: shown as "Daily Check" (brief 0029 decision 7); Run Now is its starter's
			"checked_by": None if (run or {}).get("trigger") == "Daily" else frappe.session.user,
			"compliance_run": (run or {}).get("name"),
			"dot_number": (found and found.dot_number) or own["dot"],
			"mc_number": (found and found.mc_number) or own["mc"],
		}
	)
	if found:
		snapshot.update(
			{
				"legal_name": found.legal_name,
				"dba_name": found.dba_name,
				"allowed_to_operate": {True: "Yes", False: "No"}.get(found.allowed_to_operate, "Unknown"),
				"authority_status": found.authority_status,
				"safety_rating": found.safety_rating,
				"out_of_service": 1 if found.out_of_service else 0,
				"out_of_service_date": found.out_of_service_date,
				"bipd_on_file": found.bipd_on_file,
				"cargo_on_file": found.cargo_on_file,
				"raw_payload": frappe.as_json(found.raw) if found.raw else None,
			}
		)
	snapshot.flags.via_compliance_check = True
	snapshot.insert()  # Compliance Snapshot create permission was checked in check_carrier
	return snapshot.name


def _message(found: RegistryCarrier | None, region, reused: bool) -> str:
	source = region.regulator or region.region_name
	if not found:
		return _("{0} check: no carrier with this number. Nothing on the carrier changed.").format(source)
	parts = [
		_("authority {0}").format(_(found.authority_status)),
		_("safety {0}").format(_(found.safety_rating)),
		_("allowed to operate") if found.allowed_to_operate else _("not allowed to operate"),
	]
	if found.out_of_service:
		parts.append(_("out of service"))
	text = _("{0} check: {1}.").format(source, ", ".join(parts))
	return (
		_("{0} (Reused a check from the last {1} hours.)").format(text, region.freshness_hours)
		if reused
		else text
	)


# --- last check -------------------------------------------------------------------------------------------------
HISTORY = 10
COMPARED = ("authority_status", "safety_rating", "out_of_service", "allowed_to_operate")


def check_summary(carrier: str) -> dict:
	"""What the screens and tools show about registry checks. The caller checked read permission on the carrier.

	Returns {last_check: {snapshot, checked_at, checked_by, checked_by_title, result, source, reused_until} | None,
	history: [the last 10 checks, newest first: last_check's fields plus error_message, changes ([{field, from,
	to}] against the Found check before it; null for the first Found check) and event ({name, kinds, state_before,
	state_after, message, notified_count} when the check changed something, else null); policy changes that moved
	the carrier are rows too, with result "Policy", snapshot null and event.policy_change], registry_configured,
	can_run_check,
	registry_url (the regulator's public page for the carrier's USDOT number, or null)}.
	"""
	rows = frappe.get_all(
		"Compliance Snapshot",
		filters={"carrier": carrier},
		fields=[
			"name",
			"checked_at",
			"checked_by",
			"compliance_run",
			"result",
			"region",
			"error_message",
			*COMPARED,
		],
		order_by="checked_at desc, creation desc",
		limit=HISTORY + 20,  # older Found checks to compare the 10th with
	)  # snapshots of a carrier the caller may read
	regions = {
		r.name: r
		for r in frappe.get_all(
			"Compliance Region",
			filters={"name": ["in", list({r.region for r in rows}) or [""]]},
			fields=["name", "regulator", "region_name", "freshness_hours"],
		)
	}  # configuration: the source's name and freshness window
	names = dict(
		frappe.get_all(
			"User",
			filters={"name": ["in", list({r.checked_by for r in rows if r.checked_by}) or [""]]},
			fields=["name", "full_name"],
			as_list=True,
		)
	)
	from vecto.services import compliance_monitor  # compliance_monitor imports this module

	events = compliance_monitor.events_for_snapshots([r.name for r in rows[:HISTORY]])
	history = []
	for i, row in enumerate(rows[:HISTORY]):
		meta = regions.get(row.region)
		hours = cint(meta.freshness_hours) if meta else 0
		before = next((r for r in rows[i + 1 :] if r.result == "Found"), None)
		changes = None
		if row.result != "Found":
			changes = []
		elif before:
			changes = [
				{"field": f, "from": before.get(f), "to": row.get(f)}
				for f in COMPARED
				if cstr(before.get(f)) != cstr(row.get(f))
			]
		history.append(
			{
				"snapshot": row.name,
				"checked_at": row.checked_at,
				"checked_by": row.checked_by,
				"checked_by_title": names.get(row.checked_by)
				or row.checked_by
				or (_("Daily Check") if row.compliance_run else None),
				"result": row.result,
				"source": (meta.regulator or meta.region_name) if meta else row.region,
				"reused_until": add_to_date(row.checked_at, hours=hours)
				if row.result == "Found" and hours > 0
				else None,
				"error_message": row.error_message,
				"changes": changes,
				"event": events.get(row.name),
			}
		)
	# Policy changes that moved the carrier (board 191): rows with result "Policy", by whoever saved the policy.
	policy = compliance_monitor.policy_events(carrier, HISTORY)
	savers = dict(
		frappe.get_all(
			"User",
			filters={"name": ["in", list({e.owner for e in policy}) or [""]]},
			fields=["name", "full_name"],
			as_list=True,
		)
	)
	checks = history
	history = sorted(
		checks
		+ [
			{
				"snapshot": None,
				"checked_at": e.checked_at,
				"checked_by": e.owner,
				"checked_by_title": savers.get(e.owner) or e.owner,
				"result": "Policy",
				"source": _("Compliance Policy"),
				"reused_until": None,
				"error_message": None,
				"changes": [],
				"event": compliance_monitor.event_view(e),
			}
			for e in policy
		],
		key=lambda h: get_datetime(h["checked_at"]),
		reverse=True,
	)[:HISTORY]
	region = registry.region_for("dot")
	dot = frappe.db.get_value("Carrier", carrier, "dot_number")
	return {
		"last_check": {k: v for k, v in checks[0].items() if k not in ("error_message", "changes", "event")}
		if checks
		else None,
		"history": history,
		"registry_configured": registry.is_configured(region),
		"can_run_check": can_run_check(),
		"registry_url": registry.public_url(region, dot),
	}


def record_check(
	carrier: str,
	region_name: str,
	*,
	checked_at,
	legal_name: str | None = None,
	authority_status: str = "Active",
	safety_rating: str = "Not Rated",
	allowed: bool | None = True,
	oos: bool = False,
) -> str:
	"""A Found check recorded without asking the registry, for the demo set (`services/demo.py`): the snapshot and the
	carrier's registry fields, as `check_carrier` writes them. Returns the snapshot name."""
	doc = frappe.get_doc("Carrier", carrier)
	region = frappe._dict(name=region_name)
	found = RegistryCarrier(
		dot_number=cstr(doc.dot_number),
		mc_number=normalize("mc", doc.mc_number) if doc.mc_number else None,
		legal_name=legal_name,
		allowed_to_operate=allowed,
		authority_status=authority_status,
		safety_rating=safety_rating,
		out_of_service=oos,
		out_of_service_date=cstr(get_datetime(checked_at).date()) if oos else None,
	)
	name = _insert_snapshot(doc, region, "Found", found, get_datetime(checked_at))
	doc.update(_carrier_values(found, region, checked_at))
	doc.flags.registry_update = True
	doc.save()  # the demo loader runs as a TMS Admin or Administrator, who may write carriers
	return name
