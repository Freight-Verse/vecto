# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Status Transition rules (brief 0034): who may move a load from one status to another and what it needs first.

Rules only add limits: a move with no rule follows the fixed category guards alone (decision 2), and a rule can never
open a move the guards forbid. One rule applies to a move, the most specific (decisions 3 and 4): a customer's rule,
then a load type's, then one for all loads; within those, an exact From Status before an empty one. Vecto's own moves
(source System: tender answers and expiry, invoices) skip roles and reasons but not fields or missing items
(decision 5). Rules link Load Status records, so renaming a status keeps them working (ADR-0006).
"""

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime

from vecto.exceptions import VectoError
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.status import check_category_move, error, get_status

DOCTYPE = "Load Status Transition"
# Load Order fields a rule can require; the DocType's Select lists the same (a test keeps them equal).
FIELDS = (
	"shipper",
	"po_number",
	"commodity",
	"equipment_type",
	"weight",
	"pieces",
	"sell_rate",
	"buy_rate",
	"assigned_carrier",
	"assigned_driver",
	"assigned_vehicle",
	"trailer_number",
	"dispatcher",
	"pod_received",
)
PERSON = ("User", "API", "MCP", "Assistant")  # sources a person stands behind; System is Vecto's own
EDITORS = ("TMS Admin", "System Manager")


# --- reading the rules ------------------------------------------------------------------------------------
def rules_for(load) -> list[dict]:
	"""The active rules that can apply to this load (its customer and load type, or any), with their child rows, in
	four queries (rules are few, so the scope is matched here). Read without a per-user check: every load user needs them to know what a move requires (rules are
	configuration, like Load Status; decision 8 lets everyone who reads loads read them)."""
	rows = frappe.get_all(
		DOCTYPE,
		filters={"is_active": 1},
		fields=["name", "from_status", "to_status", "shipper", "load_type", "requires_reason", "description"],
	)
	rows = [
		r
		for r in rows
		if (not r.shipper or r.shipper == load.get("shipper"))
		and (not r.load_type or r.load_type == load.get("load_type"))
	]
	return _with_children(rows)


def _with_children(rows: list) -> list[dict]:
	if not rows:
		return []
	names = [r.name for r in rows]
	by = {r.name: r for r in rows}
	for r in rows:
		r.update(roles=[], fields=[], missing=[])
	for child, field, key in (
		("Load Status Transition Role Detail", "role", "roles"),
		("Load Status Transition Field Detail", "fieldname", "fields"),
		("Load Status Transition Missing Detail", "code", "missing"),
	):
		for c in frappe.get_all(
			child,
			filters={"parenttype": DOCTYPE, "parent": ["in", names]},
			fields=["parent", field],
			order_by="idx asc",
		):
			by[c.parent][key].append(c[field])
	return rows


def pick(rules: list[dict], from_status: str | None, to_status: str) -> dict | None:
	"""The one rule for this move, or None (decisions 3 and 4)."""
	matches = [r for r in rules if r.to_status == to_status and r.from_status in (None, "", from_status)]
	if not matches:
		return None
	return max(matches, key=lambda r: (bool(r.shipper), bool(r.load_type), bool(r.from_status)))


# --- checking a move ----------------------------------------------------------------------------------------
def role_allowed(rule: dict | None, source: str) -> bool:
	if not rule or not rule.roles or source not in PERSON:
		return True
	return bool(set(rule.roles) & set(frappe.get_roles()))


def blockers(
	load, rule: dict | None, *, missing_items: list | None = None, changes: dict | None = None
) -> list[dict]:
	"""What the load lacks for this rule now: FIELDS_REQUIRED and MISSING_BLOCKS errors, each naming what's needed.
	`missing_items` are the load's items from `missing_items_of` when the caller already has them; `changes` are
	what the action will set on the load (they count for both fields and missing items)."""
	if not rule:
		return []
	out = []
	values = {**(load if isinstance(load, dict) else load.as_dict()), **(changes or {})}
	empty = [f for f in rule.fields if _empty(values.get(f))]
	if empty:
		labels = [_label(f) for f in empty]
		out.append(
			{
				**error(
					"FIELDS_REQUIRED",
					_("Fill in {0} before moving to {1}.").format(", ".join(labels), _(rule.to_status)),
					_("Set the fields on the load, then change the status again."),
				),
				"fields": [{"fieldname": f, "label": label} for f, label in zip(empty, labels, strict=True)],
			}
		)
	if rule.missing:
		if missing_items is None:
			missing_items = missing_items_of(load, changes)
		found = [i for i in missing_items if i["code"] in rule.missing]
		if found:
			out.append(
				{
					**error(
						"MISSING_BLOCKS",
						_("{0} before moving to {1}.").format(
							"; ".join(i["message"] for i in found), _(rule.to_status)
						),
						_("Fix what's missing, then change the status again."),
					),
					"items": found,
				}
			)
	return out


def check(load, rule: dict | None, *, source: str, reason: str | None) -> list[dict]:
	"""Every way this move breaks its rule; [] when it has none or the load meets it."""
	if not rule:
		return []
	errors = []
	if not role_allowed(rule, source):
		errors.append(
			error(
				"ROLE_NOT_ALLOWED",
				_("Only {0} can move a load to {1}.").format(
					", ".join(_(r) for r in rule.roles), _(rule.to_status)
				),
				_("Ask someone with one of these roles."),
			)
		)
	if rule.requires_reason and source in PERSON and not (reason or "").strip():
		errors.append(
			error(
				"REASON_REQUIRED",
				_("A reason is required to move a load to {0}").format(_(rule.to_status)),
				_("Pass `reason`."),
			)
		)
	return errors + blockers(load, rule)


def describe(rule: dict | None) -> dict | None:
	"""A rule in words for Change Status and the tools: {rule, roles, requires_reason, fields, missing}."""
	if not rule:
		return None
	return {
		"rule": rule.name,
		"roles": list(rule.roles),
		"requires_reason": bool(rule.requires_reason),
		"fields": [{"fieldname": f, "label": _label(f)} for f in rule.fields],
		"missing": list(rule.missing),
	}


def missing_items_of(load, changes: dict | None = None) -> list[dict]:
	"""The load's What's Missing items (brief 0032) as a rule sees them: every check, whatever the user may read, with
	`changes` applied. Imported here: load_missing reads tendering, which moves loads through load_lifecycle, which
	reads these rules."""
	from vecto.services import load_missing

	return load_missing.items_to_enforce(load.name, changes)


def _missing_codes() -> tuple:
	from vecto.services import load_missing

	return load_missing.CODES


def _empty(value) -> bool:
	return value in (None, "") or (isinstance(value, int | float) and not flt(value))


def _label(fieldname: str) -> str:
	field = frappe.get_meta("Load Order").get_field(fieldname)
	return _(field.label) if field else fieldname


# --- validating a rule (the DocType controller) --------------------------------------------------------------
def validate_rule(doc) -> None:
	"""From and To differ; the move passes the category guards; no other active rule has the same move and scope."""
	if doc.from_status and doc.from_status == doc.to_status:
		raise VectoError("SAME_STATUS", _("From Status and To Status must differ."))
	to = get_status(doc.to_status)
	if not to:
		raise VectoError("STATUS_NOT_FOUND", _("Load Status {0} not found").format(doc.to_status))
	if doc.from_status:
		frm = get_status(doc.from_status)
		if not frm:
			raise VectoError("STATUS_NOT_FOUND", _("Load Status {0} not found").format(doc.from_status))
		guard = check_category_move(
			frm.category, to.category, from_billable_cancellation=bool(frm.billable_cancellation)
		)
		if guard:
			raise VectoError(
				"MOVE_NOT_ALLOWED",
				_("A rule can't allow this move: {0}").format(guard["message"]),
				guard["hint"],
			)
	for row in doc.get("required_fields") or []:
		if row.fieldname not in FIELDS:
			raise VectoError("INVALID_FIELD", _("{0} can't be a required field.").format(row.fieldname))
	for row in doc.get("blocking_missing") or []:
		if row.code not in _missing_codes():
			raise VectoError("INVALID_MISSING", _("{0} is not a What's Missing item.").format(row.code))
	if cint(doc.is_active):
		twin = frappe.db.exists(
			DOCTYPE,
			{
				"name": ["!=", doc.name or ""],
				"is_active": 1,
				"from_status": doc.from_status or ("is", "not set"),
				"to_status": doc.to_status,
				"shipper": doc.shipper or ("is", "not set"),
				"load_type": doc.load_type or ("is", "not set"),
			},
		)
		if twin:
			raise VectoError(
				"DUPLICATE_RULE",
				_("Another active rule already covers this move for the same loads."),
				_("Change that rule instead."),
			)


# --- the tools: list, get, save, delete -----------------------------------------------------------------------
def list_rules(*, to_status: str | None = None, limit: int = 20, cursor: str | None = None) -> dict:
	"""Rules the user can read, by To Status then From Status: {rules: [as get_rule], next_cursor}."""
	limit = cint(limit) or 20
	if not 1 <= limit <= 50:
		raise VectoError("INVALID_LIMIT", _("limit must be between 1 and 50."))
	start = cint(cursor) if cursor else 0
	if cursor and (not cstr(cursor).isdigit()):
		raise VectoError("INVALID_CURSOR", _("Invalid cursor."))
	filters = {"to_status": to_status} if to_status else {}
	rows = frappe.get_list(
		DOCTYPE,
		filters=filters,
		fields=[
			"name",
			"from_status",
			"to_status",
			"shipper",
			"load_type",
			"requires_reason",
			"is_active",
			"description",
			"modified",
		],
		order_by="to_status asc, from_status asc, creation asc",
		limit_start=start,
		limit_page_length=limit + 1,
	)
	more = len(rows) > limit
	rows = _with_children(rows[:limit])
	return {"rules": [_view(r) for r in rows], "next_cursor": str(start + limit) if more else None}


def get_rule(name: str) -> dict:
	if not name or not frappe.db.exists(DOCTYPE, name) or not frappe.has_permission(DOCTYPE, "read", name):
		raise VectoError("RULE_NOT_FOUND", _("Transition rule {0} not found").format(name))
	row = frappe.get_list(
		DOCTYPE,
		filters={"name": name},
		fields=[
			"name",
			"from_status",
			"to_status",
			"shipper",
			"load_type",
			"requires_reason",
			"is_active",
			"description",
			"modified",
		],
	)
	return _view(_with_children(row)[0])


def _view(r) -> dict:
	return {
		"name": r.name,
		"from_status": r.from_status or None,
		"to_status": r.to_status,
		"customer": r.shipper or None,
		"load_type": r.load_type or None,
		"is_active": bool(r.get("is_active", 1)),
		"requires_reason": bool(r.requires_reason),
		"roles": list(r.roles),
		"fields": [{"fieldname": f, "label": _label(f)} for f in r.fields],
		"missing": list(r.missing),
		"description": r.description or None,
		"modified": cstr(r.get("modified")) or None,
	}


_COMPARED = (
	"from_status",
	"to_status",
	"customer",
	"load_type",
	"is_active",
	"requires_reason",
	"roles",
	"fields",
	"missing",
	"description",
)
_EDITABLE = (
	"from_status",
	"to_status",
	"customer",
	"load_type",
	"is_active",
	"requires_reason",
	"description",
)


def save_rule(
	rule: dict, *, name: str | None = None, modified: str | None = None, dry_run: bool = True
) -> dict:
	"""Create a rule, or change one when `name` is given (TMS Admin or System Manager), preview first.

	`rule` holds any of from_status, to_status, customer, load_type, is_active, requires_reason, description, roles
	(list of Role names), fields (Load Order fieldnames), missing (What's Missing codes); omitted keys keep their value.
	Returns {ok, dry_run, replayed, rule (as get_rule, after a commit), preview: {changes}, errors}."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"rule": None,
		"preview": None,
		"errors": [],
	}
	if name and not frappe.db.exists(DOCTYPE, name):
		result["errors"] = [error("RULE_NOT_FOUND", _("Transition rule {0} not found").format(name))]
		return result
	if not frappe.has_permission(DOCTYPE, "write" if name else "create", name):
		result["errors"] = [
			error(
				"NOT_PERMITTED",
				_("Only a TMS Admin or System Manager can change transition rules."),
			)
		]
		return result
	doc = frappe.get_doc(DOCTYPE, name) if name else frappe.new_doc(DOCTYPE)
	if name and modified and get_datetime(modified) != get_datetime(doc.modified):
		result["errors"] = [
			error(
				"RULE_CHANGED",
				_("Someone changed this rule since you opened it."),
				_("Reload the rule and make your change again."),
			)
		]
		return result
	unknown = set(rule) - set(_EDITABLE) - {"roles", "fields", "missing"}
	if unknown:
		result["errors"] = [error("INVALID_VALUE", _("Unknown keys: {0}").format(", ".join(sorted(unknown))))]
		return result
	before = _view(_with_children([_as_row(doc)])[0]) if name else None
	for key in _EDITABLE:
		if key in rule:
			field = "shipper" if key == "customer" else key
			doc.set(field, rule[key] or (0 if key in ("is_active", "requires_reason") else None))
	if "roles" in rule:
		doc.set("allowed_roles", [{"role": r} for r in rule["roles"] or []])
	if "fields" in rule:
		doc.set("required_fields", [{"fieldname": f} for f in rule["fields"] or []])
	if "missing" in rule:
		doc.set("blocking_missing", [{"code": c} for c in rule["missing"] or []])
	if not name and "is_active" not in rule:
		doc.is_active = 1

	mark = realtime_mark()
	frappe.db.savepoint("vecto_transition_rule")
	try:
		doc.save()
	except frappe.ValidationError as e:
		rollback_quietly("vecto_transition_rule", mark)
		result["errors"] = [
			e.as_dict()
			if isinstance(e, VectoError)
			else error("INVALID_VALUE", cstr(e) or _("Invalid rule."))
		]
		frappe.clear_last_message()
		return result
	after = get_rule(doc.name)
	changes = [
		field_change(DOCTYPE, name, key, (before or {}).get(key), after[key])
		for key in _COMPARED
		if (before or {}).get(key) != after[key] and not (before is None and after[key] in (None, [], False))
	]
	if dry_run or (name and not changes):
		rollback_quietly("vecto_transition_rule", mark)
	if name and not changes:
		result["errors"] = [error("NO_CHANGE", _("Nothing to change."))]
		return result
	result.update(ok=True, preview=preview(changes=changes), rule=None if dry_run else after)
	return result


def _as_row(doc) -> frappe._dict:
	return frappe._dict(
		name=doc.name,
		from_status=doc.from_status,
		to_status=doc.to_status,
		shipper=doc.shipper,
		load_type=doc.load_type,
		requires_reason=doc.requires_reason,
		is_active=doc.is_active,
		description=doc.description,
		modified=doc.modified,
	)


def delete_rule(name: str, *, dry_run: bool = True) -> dict:
	"""Delete a rule (TMS Admin or System Manager). Loads then follow the next most specific rule, or none."""
	result = {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": []}
	if not name or not frappe.db.exists(DOCTYPE, name):
		result["errors"] = [error("RULE_NOT_FOUND", _("Transition rule {0} not found").format(name))]
		return result
	if not frappe.has_permission(DOCTYPE, "delete", name):
		result["errors"] = [
			error("NOT_PERMITTED", _("Only a TMS Admin or System Manager can change transition rules."))
		]
		return result
	view = get_rule(name)
	move = f"{view['from_status'] or _('Any status')} → {view['to_status']}"
	result["preview"] = preview(changes=[field_change(DOCTYPE, name, "rule", move, None)])
	if dry_run:
		result["ok"] = True
		return result
	frappe.delete_doc(DOCTYPE, name)
	result["ok"] = True
	return result


# --- defaults (decisions 6 and 7) ------------------------------------------------------------------------------
def create_default_rules() -> int:
	"""A reason for each move back to Planning from Tendering or Covered by a person. Only on a site with no rules
	yet (new sites and the v0.2 patch): a deleted default stays deleted."""
	if not frappe.db.exists("DocType", DOCTYPE) or frappe.db.count(DOCTYPE):
		return 0
	statuses = frappe.get_all("Load Status", filters={"is_active": 1}, fields=["name", "category"])
	to = [s.name for s in statuses if s.category == "Planning"]
	made = 0
	for frm in (s.name for s in statuses if s.category in ("Tendering", "Covered")):
		for target in to:
			frappe.get_doc(
				{
					"doctype": DOCTYPE,
					"from_status": frm,
					"to_status": target,
					"is_active": 1,
					"requires_reason": 1,
					"description": _("Say why the load goes back to planning."),
				}
			).insert(ignore_permissions=True)  # install hook and patch, run as Administrator
			made += 1
	return made
