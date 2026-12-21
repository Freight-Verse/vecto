# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Compliance policies (brief 0030, ADR-0005 §3): each Compliance Region has one policy whose rules say which
findings block a carrier, which need a review and which only warn.

- **Rules** are fixed codes (like error codes, not user vocabulary: ADR-0006); a policy row gives each one an action
  (Block, Review, Warn or Off) and, where it applies, a threshold in days or an amount. A missing row counts as its
  default.
- **Fixed rules** aren't policy rows: Do Not Use and the registry's can't-operate findings are Blocked by law
  (DECISION_LOG 2026-12-19; can't operate follows the region's `cant_operate_state`), and Inactive is Review.
- **The carrier's state** is the worst action among its findings: Block → blocked, Review → review, Warn → warning.
  Block has no override, whatever rule caused it.
- **Carriers with no region** are judged by the default region's policy (TMS Settings).
- A policy change notifies no one: the preview gives its effect on the carriers, and `track_changes` keeps who
  changed what.
"""

from dataclasses import dataclass

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime

from vecto.exceptions import VectoError
from vecto.services.preview import field_change, preview
from vecto.services.status import error

ACTIONS = ("Block", "Review", "Warn", "Off")
ACTION_STATE = {"Block": "blocked", "Review": "review", "Warn": "warning"}
STATE_RANK = {"compliant": 0, "warning": 1, "review": 2, "blocked": 3}
EDITOR_ROLES = ("TMS Admin", "System Manager")
MAX_DAYS = 3650
EFFECT_NAMES = 5  # carriers named per state change in the preview


@dataclass(frozen=True)
class Rule:
	label: str
	threshold: str | None  # "days", "amount" or None
	action: str
	days: int | None = None
	amount: float | None = None
	needs_data: bool = False  # its data doesn't exist yet (#57): only Off is allowed


RULES: dict[str, Rule] = {
	"AUTHORITY_NOT_ACTIVE": Rule("Operating authority isn't Active", None, "Review"),
	"SAFETY_UNSATISFACTORY": Rule("Safety rating is Unsatisfactory", None, "Review"),
	"INSURANCE_MISSING": Rule("Insurance has no expiry date", None, "Review"),
	"INSURANCE_EXPIRED": Rule("Insurance has expired", None, "Review"),
	"INSURANCE_EXPIRING": Rule("Insurance expires soon", "days", "Warn", days=30),
	"AUTO_LIABILITY_BELOW_MINIMUM": Rule(
		"Auto liability below the minimum", "amount", "Review", amount=1_000_000
	),
	"CARGO_INSURANCE_BELOW_MINIMUM": Rule(
		"Cargo insurance below the minimum", "amount", "Review", amount=100_000
	),
	"DOCUMENT_MISSING": Rule("A required document isn't on file", None, "Review"),
	"DOCUMENT_EXPIRED": Rule("A document has expired", None, "Review"),
	"DOCUMENT_EXPIRING": Rule("A document expires soon", "days", "Warn", days=30),
	"AUTHORITY_TOO_NEW": Rule(
		"Authority is newer than the minimum age", "days", "Off", days=90, needs_data=True
	),
	"BOC3_MISSING": Rule("No BOC-3 (process agent) on file", None, "Off", needs_data=True),
}


def fixed_rules(cant_operate_state: str | None) -> list[dict]:
	"""The rules no policy changes, for the screen (shown locked)."""
	cant = "Block" if cant_operate_state == "Blocked" else "Review"
	return [
		{"rule": "DO_NOT_USE", "label": _("Marked Do Not Use"), "action": "Block"},
		{"rule": "OUT_OF_SERVICE", "label": _("Out of service, by the registry"), "action": cant},
		{
			"rule": "NOT_ALLOWED_TO_OPERATE",
			"label": _("Not allowed to operate, by the registry"),
			"action": cant,
		},
		{"rule": "CARRIER_INACTIVE", "label": _("Carrier is Inactive"), "action": "Review"},
	]


def defaults() -> dict:
	return {
		code: {"action": r.action, "days": r.days or 0, "amount": r.amount or 0} for code, r in RULES.items()
	}


# --- reading policies ---------------------------------------------------------------------------------------------
def default_region() -> str | None:
	return frappe.db.get_single_value("TMS Settings", "default_compliance_region") or None


def policies_for(regions) -> dict:
	"""{region: {code: {action, days, amount}}, None: defaults} for the given regions, in two queries. Policies are
	configuration that decides every carrier's state, so they are read for whoever may read the carriers."""
	out = {None: defaults()}
	wanted = [r for r in set(regions) if r]
	if not wanted:
		return out
	policies = {
		p.name: p.region
		for p in frappe.get_all(
			"Compliance Policy", filters={"region": ["in", wanted]}, fields=["name", "region"]
		)
	}
	for region in wanted:
		out[region] = defaults()
	if policies:
		for row in frappe.get_all(
			"Compliance Policy Rule",
			filters={"parent": ["in", list(policies)], "parenttype": "Compliance Policy"},
			fields=["parent", "rule", "action", "days", "amount"],
		):
			if row.rule in RULES:
				out[policies[row.parent]][row.rule] = {
					"action": row.action,
					"days": cint(row.days),
					"amount": flt(row.amount),
				}
	return out


def policy_name(region: str) -> str | None:
	return frappe.db.get_value("Compliance Policy", {"region": region})


def get_policy(region: str) -> dict:
	"""One region's policy for the screen and the tools: the fixed rules (locked), the editable rules with their
	action and threshold, the currency, whether the region is the default, and whether the user may edit."""
	doc = _region(region)
	if not frappe.has_permission("Compliance Region", "read", region):
		raise frappe.PermissionError(_("Not permitted to read this Compliance Region"))
	name = policy_name(region)
	policy = frappe.get_doc("Compliance Policy", name) if name else None
	rules = policies_for([region])[region]
	return {
		"name": name,
		"region": region,
		"currency": carrier_currency(),
		"modified": cstr(policy.modified) if policy else None,
		"is_default": default_region() == region,
		"fixed": fixed_rules(doc.cant_operate_state),
		"rules": [_rule_view(code, rules[code]) for code in RULES],
		"can_edit": can_edit(),
	}


def _rule_view(code: str, row: dict) -> dict:
	rule = RULES[code]
	return {
		"rule": code,
		"label": _(rule.label),
		"action": row["action"],
		"threshold": rule.threshold,
		"days": row["days"] if rule.threshold == "days" else None,
		"amount": row["amount"] if rule.threshold == "amount" else None,
		"needs_data": rule.needs_data,
		"note": _("Needs FMCSA open data (#57).") if rule.needs_data else None,
	}


def can_edit(user: str | None = None) -> bool:
	return bool(set(EDITOR_ROLES) & set(frappe.get_roles(user)))


# --- validation (the DocType's validate, so Desk edits follow the same rules) -----------------------------------
def validate_policy(doc) -> None:
	doc.currency = (
		carrier_currency()
	)  # not chosen: the minimums compare with carrier amounts in this currency
	seen = set()
	for row in doc.rules:
		if row.rule in seen:
			frappe.throw(_("{0} is in the policy twice.").format(row.rule), title="INVALID_VALUE")
		seen.add(row.rule)
		_check_row(row.rule, row.action, row.days, row.amount)
	for code, value in defaults().items():  # keep the set complete: a missing row is its default
		if code not in seen:
			doc.append("rules", {"rule": code, **value})


def _check_row(code: str, action, days, amount) -> None:
	rule = RULES.get(code)
	if not rule:
		raise VectoError(
			"INVALID_VALUE", _("Unknown rule {0}.").format(code), _("Rules: {0}.").format(", ".join(RULES))
		)
	if action not in ACTIONS:
		raise VectoError("INVALID_VALUE", _("Action must be one of {0}.").format(", ".join(ACTIONS)))
	if rule.needs_data and action != "Off":
		raise VectoError(
			"RULE_NEEDS_DATA",
			_("{0} can't be turned on yet: Vecto doesn't have its data.").format(_(rule.label)),
			_("It comes with the FMCSA open data (#57)."),
		)
	if days is not None and rule.threshold == "days" and not 0 <= cint(days) <= MAX_DAYS:
		raise VectoError("INVALID_VALUE", _("Days must be a whole number from 0 to {0}.").format(MAX_DAYS))
	if amount is not None and rule.threshold == "amount" and flt(amount) < 0:
		raise VectoError("INVALID_VALUE", _("The minimum amount can't be negative."))


# --- creating ---------------------------------------------------------------------------------------------------
def ensure_policy(region: str) -> str:
	"""The region's policy, created with the defaults when missing (install, new regions, the v0.2 patch)."""
	name = policy_name(region)
	if name:
		return name
	doc = frappe.get_doc({"doctype": "Compliance Policy", "region": region, "currency": carrier_currency()})
	doc.insert(
		ignore_permissions=True
	)  # configuration made by install, a region insert or a patch (ADR-0005)
	return doc.name


def carrier_currency() -> str:
	"""The currency of carrier insurance amounts: the site's default, as the Vecto app shows them. A policy's
	minimums are in the same currency, so they compare like with like."""
	return frappe.db.get_default("currency") or "USD"


# --- editing ----------------------------------------------------------------------------------------------------
def update_policy(region: str, rules, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Change a region's rules (TMS Admin or System Manager), preview first. `rules` is a list of {rule, action?,
	days?, amount?}. The preview lists each change and how many carriers change state, with a few names.

	Returns {ok, dry_run, replayed, policy (get_policy after a commit), modified, preview: {changes, notifications
	(the effect, in words)}, effect: [{from, to, count, carriers: [{name, title}]}], errors}."""
	result = _result(dry_run, policy=None, modified=None, effect=[])
	refusal = _refusal(region)
	if refusal:
		result["errors"] = [refusal]
		return result
	name = ensure_policy(region) if not dry_run else policy_name(region)
	doc = frappe.get_doc("Compliance Policy", name) if name else None
	result["modified"] = cstr(doc.modified) if doc else None
	if doc and modified and cstr(get_datetime(modified)) != cstr(get_datetime(doc.modified)):
		result["errors"] = [
			error(
				"POLICY_CHANGED",
				_("Someone changed this policy since you opened it."),
				_("Reload the policy and make your change again."),
			)
		]
		return result
	current = policies_for([region])[region]
	try:
		proposed = _apply(current, rules)
	except VectoError as e:
		result["errors"] = [e.as_dict()]
		return result
	changes = [
		field_change(
			"Compliance Policy",
			name or region,
			f"{code}.{field}",
			current[code][field],
			proposed[code][field],
		)
		for code in RULES
		for field in ("action", "days", "amount")
		if _differs(field, current[code][field], proposed[code][field])
	]
	if not changes:
		result["errors"] = [error("NO_CHANGE", _("Nothing to change."))]
		return result
	effect = _effect(region, {region: proposed})
	notes = _effect_words(effect)
	if any(proposed[c]["action"] == "Block" != current[c]["action"] for c in RULES):
		notes.append(_("Block has no override: no one can tender or dispatch a carrier this rule blocks."))
	notes.append(_("No one is notified; tenders and dispatches follow the new rules at once."))
	result.update(preview=preview(changes=changes, notifications=notes), effect=effect)
	if dry_run:
		result["ok"] = True
		return result
	by_code = {row.rule: row for row in doc.rules}
	for code, value in proposed.items():
		row = by_code.get(code) or doc.append("rules", {"rule": code})
		row.update(value)
	doc.save()  # write permission checked in _refusal
	result.update(ok=True, policy=get_policy(region), modified=cstr(doc.modified))
	return result


def set_default_region(region: str, *, dry_run: bool = True) -> dict:
	"""Make `region` the one whose policy judges carriers with no USDOT or MC (TMS Admin or System Manager)."""
	result = _result(dry_run, effect=[])
	refusal = _refusal(region)
	if refusal:
		result["errors"] = [refusal]
		return result
	current = default_region()
	if current == region:
		result["errors"] = [error("NO_CHANGE", _("{0} is already the default region.").format(region))]
		return result
	effect = _effect(region, {}, default=region)
	notes = [
		_("Carriers with no USDOT or MC are judged by {0}'s policy.").format(
			frappe.db.get_value("Compliance Region", region, "region_name") or region
		),
		*_effect_words(effect),
	]
	result.update(
		preview=preview(
			changes=[
				field_change("TMS Settings", "TMS Settings", "default_compliance_region", current, region)
			],
			notifications=notes,
		),
		effect=effect,
	)
	if dry_run:
		result["ok"] = True
		return result
	ensure_policy(region)
	frappe.db.set_single_value("TMS Settings", "default_compliance_region", region)
	result["ok"] = True
	return result


def _result(dry_run: bool, **extra) -> dict:
	return {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": [], **extra}


def _region(region: str):
	if not region or not frappe.db.exists("Compliance Region", region):
		raise VectoError("REGION_NOT_FOUND", _("Compliance Region {0} not found").format(region))
	return frappe.get_cached_doc("Compliance Region", region)


def _refusal(region: str) -> dict | None:
	if not region or not frappe.db.exists("Compliance Region", region):
		return error("REGION_NOT_FOUND", _("Compliance Region {0} not found").format(region))
	if not (can_edit() and frappe.has_permission("Compliance Policy", "write")):
		return error(
			"NOT_PERMITTED",
			_("You can't change compliance policies."),
			_("Ask a TMS Admin or System Manager."),
		)
	return None


def _apply(current: dict, rules) -> dict:
	if isinstance(rules, dict):
		rules = [{"rule": code, **(value or {})} for code, value in rules.items()]
	proposed = {code: dict(value) for code, value in current.items()}
	for item in rules or []:
		code = (item or {}).get("rule")
		if code not in RULES:
			raise VectoError(
				"INVALID_VALUE",
				_("Unknown rule {0}.").format(code),
				_("Rules: {0}. The fixed rules can't be changed.").format(", ".join(RULES)),
			)
		row = proposed[code]
		threshold = RULES[code].threshold
		if "action" in item:
			row["action"] = item["action"]
		if "days" in item and threshold == "days":
			row["days"] = _number(item["days"], int)
		if "amount" in item and threshold == "amount":
			row["amount"] = _number(item["amount"], float)
		_check_row(code, row["action"], row["days"], row["amount"])
	return proposed


def _number(value, kind):
	if value in (None, ""):
		return None
	try:
		return kind(value)
	except TypeError, ValueError:
		raise VectoError("INVALID_VALUE", _("{0} isn't a number.").format(value)) from None


def _differs(field: str, a, b) -> bool:
	return a != b if field == "action" else flt(a) != flt(b)


# --- the effect of a change -------------------------------------------------------------------------------------
def _effect(region: str, policies: dict, default: str | None = None) -> list[dict]:
	"""How the carriers judged by `region` (or, when `default` is given, the carriers with no region) move between
	states under the proposed policies: [{from, to, count, carriers: [{name, title}]}], worst outcome first."""
	from vecto.services import carrier as carrier_service

	is_default = default_region() == region
	carrier = frappe.qb.DocType("Carrier")
	query = frappe.qb.from_(carrier).select(carrier.name, carrier.carrier_name)
	if default:
		query = query.where(carrier.compliance_region.isnull() | (carrier.compliance_region == ""))
	elif is_default:
		query = query.where(
			(carrier.compliance_region == region)
			| carrier.compliance_region.isnull()
			| (carrier.compliance_region == "")
		)
	else:
		query = query.where(carrier.compliance_region == region)
	# Counts and a few names for every carrier the policy judges: a policy editor sees what their change does.
	rows = query.orderby(carrier.carrier_name).run(as_dict=True)
	if not rows:
		return []
	names = [r.name for r in rows]
	before = carrier_service.compliance_map(names)
	after = carrier_service.compliance_map(names, policies=policies, default_region=default)
	moves = {}
	for r in rows:
		old, new = before[r.name]["state"], after[r.name]["state"]
		if old != new:
			moves.setdefault((old, new), []).append({"name": r.name, "title": r.carrier_name})
	return [
		{"from": old, "to": new, "count": len(items), "carriers": items[:EFFECT_NAMES]}
		for (old, new), items in sorted(moves.items(), key=lambda m: -STATE_RANK.get(m[0][1], 0))
	]


STATE_LABELS = {"compliant": "Compliant", "warning": "Warning", "review": "Review", "blocked": "Blocked"}


def _effect_words(effect: list[dict]) -> list[str]:
	if not effect:
		return [_("No carrier changes state.")]
	words = []
	for e in effect:
		names = ", ".join(c["title"] or c["name"] for c in e["carriers"])
		more = e["count"] - len(e["carriers"])
		if more > 0:
			names = _("{0} and {1} more").format(names, more)
		move = (
			_("1 carrier goes from {0} to {1}: {2}.")
			if e["count"] == 1
			else _("{3} carriers go from {0} to {1}: {2}.")
		)
		words.append(move.format(_(STATE_LABELS[e["from"]]), _(STATE_LABELS[e["to"]]), names, e["count"]))
	return words
