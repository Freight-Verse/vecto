# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""The compliance gate (brief 0028, ADR-0005 §4): one check for every path that commits a carrier to a load.

Tender, accept and the move into the Dispatched category call `gate`. When the load's region requires a fresh
registry check and the carrier's last one is older than the region's freshness window (or never ran), the gate
checks first and decides on the answer (DECISION_LOG 2026-12-19, "Require Fresh Check Before Tender"). A dry run
asks the registry and writes nothing; the commit reuses the previewed answer (`compliance_check.ANSWER_TTL`), so
there is one call. With the setting off the preview only warns. With the region off or no key there is no
freshness gate: the stored state decides, as before.

The rules are brief 0022's, with the registry ban from DECISION_LOG 2026-12-19: Blocked refuses everyone and has no
override; Review needs an override reason from a Carrier Manager or TMS Admin. A registry that can't be asked
(down, a rejected key, no USDOT or MC number, no record) or a user who may not run a check makes the carrier Review
with the reason REGISTRY_UNCHECKED, so the override still lets freight move (brief 0028 decision 2).
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

from vecto.integrations.compliance import registry
from vecto.services import carrier as carrier_service
from vecto.services import compliance_check
from vecto.services.status import error

ACTIONS = ("tender", "accept", "dispatch")


def regions_for_load(load=None) -> list[str]:
	"""The Compliance Regions a load runs in. Locations have no country yet, so every load uses the US region; the
	stop lookup comes with the first non-US region (#44, brief 0028 decision 5)."""
	return ["US"]


def gate(
	carrier: str,
	load=None,
	*,
	action: str,
	override_reason: str | None = None,
	overridden: bool = False,
	dry_run: bool = True,
) -> dict:
	"""Whether `carrier` may be committed to `load` by this user for `action` (tender, accept or dispatch).

	`override_reason` is a Review override given now: only a Carrier Manager or TMS Admin may give one.
	`overridden` says a Review override was already given and audited (a tender sent with one), so an accept
	doesn't ask again.

	Returns {ok, state, reasons, blocked_by, checked, warnings, errors}. `checked` is {at, reused, ran_now,
	result, message} when the gate ran a registry check, else None. `warnings` hold REGISTRY_OUT_OF_DATE when the
	check is old and the region doesn't require a fresh one. The caller checked permission on the load; the
	carrier's compliance decides what it may be given, whoever reads it.
	"""
	if action not in ACTIONS:
		raise ValueError(f"Unknown gate action {action}")
	title = frappe.db.get_value("Carrier", carrier, "carrier_name") or carrier
	state = carrier_service.compliance_map([carrier])[carrier]
	out = {"ok": False, "checked": None, "warnings": [], "errors": []}
	region = _region(load)
	if region and _out_of_date(carrier, region):
		if not cint(region.require_fresh_check):
			out["warnings"].append(
				error(
					"REGISTRY_OUT_OF_DATE",
					_("{0}'s last {1} check is out of date.").format(title, _source(region)),
					_("Check {0} on the carrier to be sure.").format(_source(region)),
				)
			)
		elif not compliance_check.can_run_check():
			state = _unchecked(
				state,
				_("The last {0} check is out of date, and you can't run one.").format(_source(region)),
			)
		else:
			state, out["checked"] = _check(carrier, region, state, dry_run=dry_run)
	out.update(
		state=state["state"],
		reasons=state["reasons"],
		blocked_by=state.get("blocked_by"),
		errors=compliance_errors(title, state, action, override_reason, overridden=overridden),
	)
	out["ok"] = not out["errors"]
	return out


def compliance_errors(
	carrier_title: str,
	state: dict,
	action: str,
	override_reason: str | None,
	*,
	overridden: bool = False,
) -> list[dict]:
	"""Why this user can't commit a carrier in this compliance state (brief 0022); empty when they can. Uses the
	state given, so Desk and REST saves apply it to the stored state without a registry call."""
	if state["state"] == "blocked":
		blocked_by = state["blocked_by"]
		if blocked_by["code"] == "DO_NOT_USE":
			message = {
				"tender": _("{0} is marked Do Not Use and can't be tendered."),
				"accept": _("{0} is marked Do Not Use, so this offer can't be accepted."),
				"dispatch": _("{0} is marked Do Not Use and can't be dispatched."),
			}[action].format(carrier_title)
		else:
			message = {
				"tender": _("{0} can't be tendered: {1}"),
				"accept": _("{0} can't be accepted: {1}"),
				"dispatch": _("{0} can't be dispatched: {1}"),
			}[action].format(carrier_title, blocked_by["message"])
		hint = {
			"tender": None,
			"accept": _("Cancel this tender and tender another carrier."),
			"dispatch": _("Assign another carrier."),
		}[action]
		return [{**error("CARRIER_BLOCKED", message, hint), "reasons": state["reasons"]}]
	if state["state"] != "review" or overridden:
		return []
	if not override_reason:
		hint = {
			"tender": _("A Carrier Manager or TMS Admin can tender anyway with an override reason."),
			"accept": _(
				"The tender was sent without an override reason: cancel it and tender again with one."
			),
			"dispatch": _("A Carrier Manager or TMS Admin can dispatch anyway with an override reason."),
		}[action]
		return [
			{
				**error(
					"COMPLIANCE_REVIEW",
					_("{0} needs a compliance review: {1}").format(
						carrier_title, " ".join(r["message"] for r in state["reasons"])
					),
					hint,
				),
				"reasons": state["reasons"],
			}
		]
	if not carrier_service.can_edit_compliance():
		return [
			error(
				"OVERRIDE_NOT_PERMITTED",
				{
					"tender": _(
						"Only a Carrier Manager or TMS Admin can tender a carrier that needs a compliance review."
					),
					"accept": _(
						"Only a Carrier Manager or TMS Admin can accept for a carrier that needs a compliance review."
					),
					"dispatch": _(
						"Only a Carrier Manager or TMS Admin can dispatch a carrier that needs a compliance review."
					),
				}[action],
			)
		]
	return []


def _region(load):
	"""The registry region that judges this load, when it is set up; None means no freshness gate."""
	region = registry.region_for("dot")
	if not region or region.name not in regions_for_load(load) or not registry.is_configured(region):
		return None
	return region


def _source(region) -> str:
	return region.regulator or region.region_name


def _out_of_date(carrier: str, region) -> bool:
	"""No check yet, or the last one is older than the region's freshness window (0 hours: always out of date)."""
	last = frappe.db.get_value("Carrier", carrier, "last_compliance_check")
	hours = cint(region.freshness_hours)
	return not last or hours <= 0 or get_datetime(last) < add_to_date(now_datetime(), hours=-hours)


def _check(carrier: str, region, state: dict, *, dry_run: bool) -> tuple[dict, dict]:
	"""Check the registry and return the state its answer leads to. A dry run writes nothing; the commit stores the
	snapshot and the carrier changes, or an Error snapshot when the call fails (brief 0027)."""
	check = compliance_check.check_carrier(carrier, dry_run=dry_run)
	checked = {
		"at": now_datetime(),
		"reused": bool(check["reused"]),
		"ran_now": not check["reused"],
		"result": check["result"] or "Error",
		"message": check["message"] or (check["errors"][0]["message"] if check["errors"] else None),
	}
	if check["errors"]:
		message = _("{0} couldn't be checked: {1}").format(_source(region), check["errors"][0]["message"])
		return _unchecked(state, message), checked
	if check["result"] != "Found":
		return _unchecked(state, check["message"]), checked
	return {**state, **check["compliance"]}, checked


def _unchecked(state: dict, message: str) -> dict:
	"""The registry couldn't decide: Review (overridable) unless the carrier is already Blocked."""
	reasons = [
		*state["reasons"],
		{"code": "REGISTRY_UNCHECKED", "message": message, "field": "last_compliance_check"},
	]
	return {**state, "state": "blocked" if state["state"] == "blocked" else "review", "reasons": reasons}
