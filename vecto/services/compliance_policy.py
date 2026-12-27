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
- A policy change tells only the dispatchers of open loads whose carrier it blocks (DECISION_LOG 2026-12-22): the
  carrier stays on those loads and new tenders are refused. The preview gives its effect on the carriers, and
  `track_changes` keeps who changed what.
"""

from dataclasses import dataclass

import frappe
from frappe import _
from frappe.desk.doctype.notification_log.notification_log import make_notification_logs
from frappe.utils import cint, cstr, flt, fmt_money, get_datetime, get_fullname, now_datetime

from vecto.exceptions import VectoError
from vecto.services.preview import field_change, preview
from vecto.services.status import error

ACTIONS = ("Block", "Review", "Warn", "Off")
ACTION_STATE = {"Block": "blocked", "Review": "review", "Warn": "warning"}
STATE_RANK = {"compliant": 0, "warning": 1, "review": 2, "blocked": 3}
EDITOR_ROLES = ("TMS Admin", "System Manager")
MAX_DAYS = 3650
EFFECT_NAMES = 5  # carriers named per state change in the preview
OPEN_LOAD_CATEGORIES = (
	"Covered",
	"Dispatched",
	"In Transit",
)  # a carrier is on the load (as compliance_monitor)
BLOCKED_LOADS_SHOWN = 10  # open loads named in the preview


@dataclass(frozen=True)
class Rule:
	label: str
	threshold: str | None  # "days", "amount" or None
	action: str
	days: int | None = None
	amount: float | None = None
	needs_data: bool = False  # its data doesn't exist yet (#57): only Off is allowed
	actions: tuple = ACTIONS  # the actions the rule may take
	help: str = ""  # one line for the screen


# Labels and help in Title Case as the screen shows them (boards 186-191)
RULES: dict[str, Rule] = {
	"AUTHORITY_NOT_ACTIVE": Rule(
		"Operating Authority Not Active", None, "Review", help="From the FMCSA check."
	),
	"SAFETY_UNSATISFACTORY": Rule(
		"Safety Rating Unsatisfactory", None, "Review", help="From the FMCSA check."
	),
	# No insurance can't be a warning (DECISION_LOG 2026-12-22): Block or Review only
	"INSURANCE_MISSING": Rule(
		"Insurance Missing",
		None,
		"Review",
		actions=("Block", "Review"),
		help="No auto liability or cargo policy on file. Block or Review only.",
	),
	"INSURANCE_EXPIRED": Rule(
		"Insurance Expired",
		None,
		"Review",
		actions=("Block", "Review"),
		help="Any policy past its end date. Block or Review only.",
	),
	"INSURANCE_EXPIRING": Rule(
		"Insurance Expiring", "days", "Warn", days=30, help="A policy ends within the limit."
	),
	"AUTO_LIABILITY_BELOW_MINIMUM": Rule(
		"Auto Liability Below Minimum",
		"amount",
		"Review",
		amount=1_000_000,
		help="Checks the carrier's own policy in Insurance and Documents.",
	),
	"CARGO_INSURANCE_BELOW_MINIMUM": Rule(
		"Cargo Insurance Below Minimum",
		"amount",
		"Review",
		amount=100_000,
		help="Checks the carrier's own policy in Insurance and Documents.",
	),
	"DOCUMENT_MISSING": Rule(
		"Required Document Missing",
		None,
		"Review",
		help="Required documents are set in Carrier Document Types.",
	),
	"DOCUMENT_EXPIRED": Rule(
		"Document Expired", None, "Review", help="A required document past its end date."
	),
	"DOCUMENT_EXPIRING": Rule(
		"Document Expiring", "days", "Warn", days=30, help="A required document ends within the limit."
	),
	"AUTHORITY_TOO_NEW": Rule(
		"Authority Newer Than Limit",
		"days",
		"Off",
		days=90,
		needs_data=True,
		help="Off until FMCSA open data is connected.",
	),
	"BOC3_MISSING": Rule(
		"No BOC-3 on File", None, "Off", needs_data=True, help="Off until FMCSA open data is connected."
	),
}


def fixed_rules(cant_operate_state: str | None) -> list[dict]:
	"""The rules no policy changes, for the screen (shown locked)."""
	cant = "Block" if cant_operate_state == "Blocked" else "Review"
	return [
		{"rule": "DO_NOT_USE", "label": _("Do Not Use"), "action": "Block"},
		{"rule": "OUT_OF_SERVICE", "label": _("Out of Service"), "action": cant},
		{
			"rule": "NOT_ALLOWED_TO_OPERATE",
			"label": _("Not Allowed to Operate"),
			"action": cant,
		},
		{"rule": "CARRIER_INACTIVE", "label": _("Carrier Inactive"), "action": "Review"},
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
	now = _carriers_now(region)
	return {
		"name": name,
		"region": region,
		"currency": carrier_currency(),
		"modified": cstr(policy.modified) if policy else None,
		"modified_by": policy.modified_by if policy else None,
		"modified_by_title": get_fullname(policy.modified_by) if policy else None,
		"is_default": default_region() == region,
		"fixed": fixed_rules(doc.cant_operate_state),
		"fixed_carriers": now["fixed"],
		"rules": [_rule_view(code, rules[code], now["by_rule"].get(code, 0)) for code in RULES],
		"states": now["states"],
		"carriers": now["total"],
		"can_edit": can_edit(),
	}


def _rule_view(code: str, row: dict, carriers: int = 0) -> dict:
	rule = RULES[code]
	return {
		"rule": code,
		"label": _(rule.label),
		"help": _(rule.help),
		"action": row["action"],
		"actions": list(rule.actions),
		"threshold": rule.threshold,
		"days": row["days"] if rule.threshold == "days" else None,
		"amount": row["amount"] if rule.threshold == "amount" else None,
		"needs_data": rule.needs_data,
		"note": _("Needs FMCSA open data (#57).") if rule.needs_data else None,
		"carriers": carriers,
	}


FIXED_CODES = ("DO_NOT_USE", "OUT_OF_SERVICE", "NOT_ALLOWED_TO_OPERATE")


def _carriers_now(region: str) -> dict:
	"""What the policy does today, for the screen (board 186): how many carriers each rule reports, how many the
	always-blocked rules report, and how many carriers are in each state, over the carriers the policy judges."""
	from vecto.services import carrier as carrier_service

	names = [r.name for r in _judged(region)]
	states = dict.fromkeys(STATE_RANK, 0)
	by_rule: dict[str, int] = {}
	fixed = 0
	for c in carrier_service.compliance_map(names).values():
		states[c["state"]] = states.get(c["state"], 0) + 1
		codes = {r["code"] for r in c["reasons"]}
		for code in codes & set(RULES):
			by_rule[code] = by_rule.get(code, 0) + 1
		fixed += bool(codes & set(FIXED_CODES))
	return {"states": states, "by_rule": by_rule, "fixed": fixed, "total": len(names)}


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
	before = None if doc.is_new() else doc.get_doc_before_save()
	if before and not doc.flags.via_policy_service and _rules_of(before) != _rules_of(doc):
		# A rule change notifies dispatchers and goes in carriers' history: only update_policy does both.
		frappe.throw(
			_(
				"Change a policy's rules in Carrier Compliance, where the preview shows which carriers they affect."
			),
			frappe.PermissionError,
			title="USE_POLICY_SCREEN",
		)


def _rules_of(doc) -> dict:
	return {
		row.rule: (row.action, cint(row.days) if row.days is not None else None, flt(row.amount))
		for row in doc.rules
	}


def _check_row(code: str, action, days, amount) -> None:
	rule = RULES.get(code)
	if not rule:
		raise VectoError(
			"INVALID_VALUE", _("Unknown rule {0}.").format(code), _("Rules: {0}.").format(", ".join(RULES))
		)
	if action not in ACTIONS:
		raise VectoError("INVALID_VALUE", _("Action must be one of {0}.").format(", ".join(ACTIONS)))
	if action not in rule.actions:
		raise VectoError(
			"INVALID_VALUE",
			_("{0} can only be {1}.").format(_(rule.label), _(" or ").join(_(a) for a in rule.actions)),
		)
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
	(the effect, in words)}, effect: [{from, to, count, carriers: [{name, title}]}], blocked_loads: {count, loads:
	[{name, load_number, carrier_title}]} (open loads whose carrier becomes Blocked; their dispatchers are told on
	commit), errors}."""
	result = _result(dry_run, policy=None, modified=None, effect=[], blocked_loads=_loads_view([]))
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
	moves = _moves(region, {region: proposed})
	effect = _effect(moves)
	loads = _blocked_loads(moves)
	notes = _effect_words(effect)
	if any(proposed[c]["action"] == "Block" != current[c]["action"] for c in RULES):
		notes.append(_("Block has no override: no one can tender or dispatch a carrier this rule blocks."))
	notes.append(_loads_words(loads))
	result.update(
		preview=preview(changes=changes, notifications=notes), effect=effect, blocked_loads=_loads_view(loads)
	)
	if dry_run:
		result["ok"] = True
		return result
	by_code = {row.rule: row for row in doc.rules}
	for code, value in proposed.items():
		row = by_code.get(code) or doc.append("rules", {"rule": code})
		row.update(value)
	# write permission checked in _refusal; the Version is kept even in tests: "Set by" reads it (board 191)
	doc.flags.via_policy_service = True
	doc.save(ignore_version=False)
	_notify_dispatchers(loads)
	_record_events(region, doc.name, changes, moves, loads)
	result.update(ok=True, policy=get_policy(region), modified=cstr(doc.modified))
	return result


def set_default_region(region: str, *, dry_run: bool = True) -> dict:
	"""Make `region` the one whose policy judges carriers with no USDOT or MC (TMS Admin or System Manager)."""
	result = _result(dry_run, effect=[], blocked_loads=_loads_view([]))
	refusal = _refusal(region)
	if refusal:
		result["errors"] = [refusal]
		return result
	current = default_region()
	if current == region:
		result["errors"] = [error("NO_CHANGE", _("{0} is already the default region.").format(region))]
		return result
	moves = _moves(region, {}, default=region)
	effect = _effect(moves)
	loads = _blocked_loads(moves)
	notes = [
		_("Carriers with no USDOT or MC are judged by {0}'s policy.").format(
			frappe.db.get_value("Compliance Region", region, "region_name") or region
		),
		*_effect_words(effect),
		_loads_words(loads, notify=False),
	]
	result.update(
		preview=preview(
			changes=[
				field_change("TMS Settings", "TMS Settings", "default_compliance_region", current, region)
			],
			notifications=notes,
		),
		effect=effect,
		blocked_loads=_loads_view(loads),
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
def _judged(region: str, default: str | None = None) -> list:
	"""The carriers `region`'s policy judges: its own and, for the default region, those with no region. With
	`default`, only the carriers with no region (what changing the default region moves)."""
	is_default = default_region() == region
	carrier = frappe.qb.DocType("Carrier")
	query = frappe.qb.from_(carrier).select(carrier.name, carrier.carrier_name)
	no_region = carrier.compliance_region.isnull() | (carrier.compliance_region == "")
	if default:
		query = query.where(no_region)
	elif is_default:
		query = query.where((carrier.compliance_region == region) | no_region)
	else:
		query = query.where(carrier.compliance_region == region)
	return query.orderby(carrier.carrier_name).run(as_dict=True)


def _moves(region: str, policies: dict, default: str | None = None) -> dict:
	"""{(from, to): [{name, title}]}: every carrier `region`'s policy judges that changes state under the proposed
	policies (or, with `default`, the carriers with no region under that region's policy)."""
	from vecto.services import carrier as carrier_service

	# Counts and names for every carrier the policy judges: a policy editor sees what their change does.
	rows = _judged(region, default)
	if not rows:
		return {}
	names = [r.name for r in rows]
	before = carrier_service.compliance_map(names)
	after = carrier_service.compliance_map(names, policies=policies, default_region=default)
	moves = {}
	for r in rows:
		old, new = before[r.name]["state"], after[r.name]["state"]
		if old != new:
			moves.setdefault((old, new), []).append(
				{
					"name": r.name,
					"title": r.carrier_name,
					"reason": _state_reason(after[r.name]),
					"codes": {x["code"] for x in before[r.name]["reasons"] + after[r.name]["reasons"]},
				}
			)
	return moves


def _state_reason(compliance: dict) -> str:
	"""The reason behind a carrier's state, as the carrier's history shows it: the first reason that sets it."""
	action = {v: k for k, v in ACTION_STATE.items()}.get(compliance["state"])
	found = next((x for x in compliance["reasons"] if x["action"] == action), None)
	return found["message"] if found else _("No rule reports the carrier any more.")


def _readable(doctype: str, names) -> set:
	"""The records of `names` the user may read: the only ones a preview counts or names."""
	names = list(set(names))
	if not names:
		return set()
	return set(frappe.get_list(doctype, filters={"name": ["in", names]}, pluck="name", limit_page_length=0))


def _effect(moves: dict) -> list[dict]:
	"""The state moves, worst outcome first, counting and naming (up to EFFECT_NAMES) only carriers the user may read:
	a policy editor may be limited by User Permissions."""
	readable = _readable("Carrier", [c["name"] for items in moves.values() for c in items])
	out = []
	for (old, new), items in sorted(moves.items(), key=lambda m: -STATE_RANK.get(m[0][1], 0)):
		mine = [c for c in items if c["name"] in readable]
		if mine:
			out.append(
				{
					"from": old,
					"to": new,
					"count": len(mine),
					"carriers": [{"name": c["name"], "title": c["title"]} for c in mine[:EFFECT_NAMES]],
				}
			)
	return out


def _blocked_loads(moves: dict) -> list:
	"""Open loads (a carrier on them: Covered, Dispatched or In Transit) whose carrier becomes Blocked. The carrier
	stays on them; new tenders are refused. Read for the editor: who is told isn't limited by what they may read."""
	carriers = {
		c["name"]: c["title"] for (old, new), items in moves.items() if new == "blocked" for c in items
	}
	if not carriers:
		return []
	statuses = frappe.get_all("Load Status", filters={"category": ["in", OPEN_LOAD_CATEGORIES]}, pluck="name")
	loads = frappe.get_all(
		"Load Order",
		filters={"assigned_carrier": ["in", list(carriers)], "status": ["in", statuses or [""]]},
		fields=["name", "load_number", "assigned_carrier", "dispatcher"],
		order_by="load_number asc",
	)
	for load in loads:
		load["carrier_title"] = carriers[load.assigned_carrier] or load.assigned_carrier
	return loads


def _visible(loads: list) -> list:
	"""The loads the preview counts and names: those the user may read. Dispatchers are told of every load."""
	readable = _readable("Load Order", [d.name for d in loads])
	return [d for d in loads if d.name in readable]


def _loads_view(loads: list) -> dict:
	loads = _visible(loads)
	return {
		"count": len(loads),
		"loads": [
			{"name": d.name, "load_number": d.load_number, "carrier_title": d.carrier_title}
			for d in loads[:BLOCKED_LOADS_SHOWN]
		],
	}


def _loads_words(loads: list, notify: bool = True) -> str:
	"""The open loads in words. Changing the default region tells no one (Anupam, 2026-12-22), so it says less."""
	hidden = bool(loads)
	loads = _visible(loads)
	if not loads:
		if hidden:
			return _("No carrier that becomes Blocked has an open load you can open.")
		if not notify:
			return _("No carrier that becomes Blocked has an open load.")
		return _("No carrier that becomes Blocked has an open load, so no one is notified.")
	numbers = ", ".join(d.load_number for d in loads[:BLOCKED_LOADS_SHOWN])
	if len(loads) > BLOCKED_LOADS_SHOWN:
		numbers = _("{0} and {1} more").format(numbers, len(loads) - BLOCKED_LOADS_SHOWN)
	if not notify:
		return _(
			"Carriers that become Blocked have {0} open loads ({1}): they stay on them and new tenders to them "
			"are refused. No one is notified."
		).format(len(loads), numbers)
	return _(
		"Carriers that become Blocked have {0} open loads ({1}): they stay on them, new tenders to them are "
		"refused, and the dispatchers of those loads get one notification."
	).format(len(loads), numbers)


def _notify_dispatchers(loads: list) -> None:
	"""One notification per dispatcher, naming their loads whose carrier a policy change blocked."""
	from vecto.services.compliance_monitor import _html  # the bell's escaping (compliance_monitor imports us)

	by_dispatcher: dict[str, list] = {}
	for load in loads:
		if load.dispatcher and load.dispatcher != "Guest":
			by_dispatcher.setdefault(load.dispatcher, []).append(load)
	for user, mine in by_dispatcher.items():
		numbers = ", ".join(d.load_number for d in mine)
		carriers = ", ".join(dict.fromkeys(d.carrier_title for d in mine))
		make_notification_logs(
			frappe._dict(  # Frappe reads doc.type when the sender is also a recipient
				{
					"type": "Alert",
					"subject": _html(_("Carrier Blocked on your loads: {0}").format(numbers)),
					"email_content": _html(
						_(
							"A compliance policy change blocked {0}. It stays on {1}; new tenders to it are refused."
						).format(carriers, numbers)
					),
					"document_type": "Load Order",
					"document_name": mine[0].name,
					"from_user": frappe.session.user,
				}
			),
			[user],
		)


def _record_events(region: str, policy: str, changes: list, moves: dict, loads: list) -> None:
	"""A Compliance Event for each carrier whose state the policy change moved (Anupam, 2026-12-22): the carrier's
	Check History shows the rule changes that concern it, who saved them and the state change."""
	told: dict[str, set] = {}
	for load in loads:
		if load.dispatcher and load.dispatcher != "Guest":
			told.setdefault(load.assigned_carrier, set()).add(load.dispatcher)
	at = now_datetime()
	for (old, new), items in moves.items():
		for c in items:
			mine = [x for x in changes if x["field"].split(".")[0] in c["codes"]] or changes
			event = frappe.get_doc(
				{
					"doctype": "Compliance Event",
					"carrier": c["name"],
					"region": region,
					"checked_at": at,
					"compliance_policy": policy,
					"changes": frappe.as_json([{k: x[k] for k in ("field", "from", "to")} for x in mine]),
					"kinds": "STATE_CHANGED\nPOLICY_CHANGED",
					"state_before": old,
					"state_after": new,
					"reason": c["reason"],
					"notified": int(bool(told.get(c["name"]))),
					"notified_count": len(told.get(c["name"], ())),
				}
			)
			event.flags.via_compliance_monitor = True
			# ignore_permissions: the event records a policy change the user was allowed to save (_refusal); nobody
			# creates one by hand (brief 0029, ADR-0005).
			event.insert(ignore_permissions=True)


def change_words(changes: list) -> str:
	"""A policy change in words, built on read: "Policy change: Auto Liability Below Minimum, Off → Warn at
	$1,000,000" (board 191)."""
	by_code: dict[str, dict] = {}
	for c in changes:
		code, _sep, field = cstr(c.get("field")).partition(".")
		by_code.setdefault(code, {})[field] = (c.get("from"), c.get("to"))
	parts = []
	for code, fields in by_code.items():
		label = _(RULES[code].label) if code in RULES else code
		limit = next((f for f in ("days", "amount") if f in fields), None)
		words = []
		if "action" in fields:
			old, new = fields["action"]
			words.append(f"{_(old)} → {_(new)}")
			if limit:
				words.append(_("at {0}").format(_limit_words(limit, fields[limit][1])))
		elif limit:
			old, new = fields[limit]
			words.append(f"{_limit_words(limit, old)} → {_limit_words(limit, new)}")
		parts.append(f"{label}, {' '.join(words)}")
	return _("Policy change: {0}").format(" · ".join(parts))


def _limit_words(field: str, value) -> str:
	if value in (None, "", 0):
		return _("no minimum") if field == "amount" else _("no limit")
	if field == "days":
		return _("{0} days").format(cint(value))
	return fmt_money(value, currency=carrier_currency())


def rule_set_by(region: str) -> dict:
	"""{rule: {by, by_title, on}}: who last changed each rule of the region's policy and when, from the policy's
	Version log (board 191 "Set by … on …"). A rule never changed since the policy was made has no entry."""
	name = policy_name(region)
	if not name:
		return {}
	rows = {
		r.name: r.rule
		for r in frappe.get_all("Compliance Policy Rule", filters={"parent": name}, fields=["name", "rule"])
	}
	found: dict[str, dict] = {}
	# The policy's own change log, read for whoever may read a carrier the rule judges: who set a rule is part of
	# why the carrier is in its state (board 191).
	for v in frappe.get_all(
		"Version",
		filters={"ref_doctype": "Compliance Policy", "docname": name},
		fields=["owner", "creation", "data"],
		order_by="creation desc",
		limit=200,
	):
		data = frappe.parse_json(v.data) or {}
		for change in data.get("row_changed") or []:
			code = rows.get(change[2]) if len(change) > 2 else None
			if code and code not in found:
				found[code] = {"by": v.owner, "by_title": get_fullname(v.owner), "on": v.creation}
	return found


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
