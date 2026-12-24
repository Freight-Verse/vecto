# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""The single entry point for Load Order status changes (ARCHITECTURE §4, ADR-0006).

The fixed category guards in `services/status.py` decide which moves exist; Load Status Transition rules
(`services/transition_rules.py`, brief 0034) add who may make one and what the load needs first. The returned dicts are
the MCP tool output: keep their keys stable.
"""

import frappe
from frappe import _
from frappe.utils import get_datetime

from vecto.services import transition_rules
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.status import (
	STATUS_CATEGORIES,
	LifecycleError,
	check_category_move,
	default_status,
	error,
	get_status,
)

SOURCES = ("User", "API", "MCP", "Assistant", "System")


def _check_write(load_name: str) -> None:
	if not frappe.db.exists("Load Order", load_name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load_name))
	if not frappe.has_permission("Load Order", "write", load_name):
		raise frappe.PermissionError(
			_("Not permitted to change the status of Load Order {0}").format(load_name)
		)


def allowed_transitions(load_name: str) -> list[dict]:
	"""Statuses the current user can move this load to: the category guards allow the move and its rule's roles
	include the user's (brief 0034).

	Returns [{status, category, color, requires_reason, billable, rule, blockers}], in Load Status sequence order.
	`rule` is the move's rule in words (transition_rules.describe) or None; `blockers` are FIELDS_REQUIRED and
	MISSING_BLOCKS errors the load has now, so the move is offered but refused until they are fixed.
	"""
	_check_write(load_name)
	load = frappe.get_doc("Load Order", load_name)
	current = get_status(load.status)
	if not current:
		return []
	rules = transition_rules.rules_for(load)
	missing_items = None
	out = []
	for row in frappe.get_all(
		"Load Status",
		filters={"is_active": 1, "name": ["!=", current.name]},
		fields=["name", "category", "color", "billable_cancellation"],
		order_by="sequence asc",
	):
		if check_category_move(
			current.category, row.category, from_billable_cancellation=bool(current.billable_cancellation)
		):
			continue
		rule = transition_rules.pick(rules, current.name, row.name)
		if not transition_rules.role_allowed(rule, "User"):
			continue
		if rule and rule.missing and missing_items is None:
			missing_items = transition_rules.missing_items_of(load)
		out.append(
			{
				"status": row.name,
				"category": row.category,
				"color": row.color,
				"requires_reason": row.category == "Cancelled" or bool(rule and rule.requires_reason),
				"billable": bool(row.billable_cancellation),
				"rule": transition_rules.describe(rule),
				"blockers": transition_rules.blockers(load, rule, missing_items=missing_items or []),
			}
		)
	return out


def blocked_transitions(load_name: str) -> list[dict]:
	"""Categories this load can't move to now, each with the guard's reason (Change Status, board 35), then statuses
	whose transition rule leaves out the user's roles (brief 0034).

	Returns [{category, reason}] in category order, then [{category, status, reason}].
	"""
	_check_write(load_name)
	load = frappe.get_doc("Load Order", load_name)
	current = get_status(load.status)
	if not current:
		return []
	out = []
	for category in STATUS_CATEGORIES:
		if category == current.category:
			continue
		guard = check_category_move(
			current.category, category, from_billable_cancellation=bool(current.billable_cancellation)
		)
		if guard:
			out.append({"category": category, "reason": guard["message"]})
	rules = transition_rules.rules_for(load)
	for row in frappe.get_all(
		"Load Status",
		filters={"is_active": 1, "name": ["!=", current.name]},
		fields=["name", "category", "billable_cancellation"],
		order_by="sequence asc",
	):
		if check_category_move(
			current.category, row.category, from_billable_cancellation=bool(current.billable_cancellation)
		):
			continue
		rule = transition_rules.pick(rules, current.name, row.name)
		if not transition_rules.role_allowed(rule, "User"):
			refusal = transition_rules.check(load, rule, source="User", reason="-")[0]
			out.append({"category": row.category, "status": row.name, "reason": refusal["message"]})
	return out


def transition(
	load_name: str,
	to_status: str,
	*,
	reason: str | None = None,
	dry_run: bool = False,
	idempotency_key: str | None = None,
	source: str = "User",
	modified: str | None = None,
	undo_billing: bool = False,
	override_reason: str | None = None,
) -> dict:
	"""Validate and apply a status change.

	A move into the Dispatched category runs the compliance gate for the assigned carrier (brief 0028), with the
	registry check when the last one is out of date; `override_reason` lets a Carrier Manager or TMS Admin dispatch
	a carrier that needs a compliance review, and goes in the Load Status Log.

	Returns {ok, dry_run, replayed, load, from_status, to_status, from_category, to_category, status_log,
	compliance_check, warnings, errors: [{code, message, hint}]}. Nothing is written when `ok` is false or
	`dry_run` is true. A repeated call with the same `idempotency_key` and status returns the first result without
	writing (and without a registry call).
	"""
	_check_write(load_name)
	if source not in SOURCES:
		source = "API"

	load = frappe.get_doc("Load Order", load_name)
	current = get_status(load.status)
	target = get_status(to_status)
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"load": load.name,
		"from_status": load.status,
		"to_status": to_status,
		"from_category": current.category if current else None,
		"to_category": target.category if target else None,
		"status_log": None,
		"preview": None,
		"compliance_check": None,
		"warnings": [],
		"errors": [],
	}

	if idempotency_key:
		prior = _find_log(load.name, idempotency_key)
		if prior and prior.status == to_status:
			result.update(ok=True, replayed=True, status_log=prior.name, from_status=prior.from_status)
			result["from_category"] = (get_status(prior.from_status) or {}).get("category")
			result["preview"] = _preview(load.name, prior.from_status, to_status)
			return result
		if prior:
			result["errors"].append(
				error(
					"IDEMPOTENCY_CONFLICT",
					_("Idempotency key already used to move this load to {0}").format(prior.status),
					_("Use a new idempotency key for a different status."),
				)
			)
			return result

	if modified and get_datetime(modified) != get_datetime(load.modified):
		result["errors"].append(
			error(
				"LOAD_CHANGED",
				_("{0} was changed by someone else after you opened it. It is now {1}.").format(
					load.load_number, load.status
				),
				_("Pick the new status again."),
			)
		)
		return result

	errors = _validate(load, current, target, to_status, reason, undo_billing=undo_billing, source=source)
	if errors:
		result["errors"] = errors
		return result
	override_reason = (override_reason or "").strip() or None
	notes = reason
	if _dispatches(current, target) and load.assigned_carrier:
		# Imported here: tendering imports this module, and the gate sits beside tendering.
		from vecto.services import compliance_gate

		checked = compliance_gate.gate(
			load.assigned_carrier, load, action="dispatch", override_reason=override_reason, dry_run=dry_run
		)
		result.update(compliance_check=checked["checked"], warnings=checked["warnings"])
		if checked["errors"]:
			result["errors"] = checked["errors"]
			return result
		if checked["state"] == "review":
			codes = ", ".join(r["code"] for r in checked["reasons"])
			override = _("Dispatched despite a compliance review ({0}). Reason: {1}").format(
				codes, override_reason
			)
			notes = "\n".join(filter(None, [reason, override]))
	result["preview"] = _preview(load.name, load.status, to_status)
	if dry_run:
		result["ok"] = True
		return result

	mark = realtime_mark()
	frappe.db.savepoint("load_transition")
	try:
		load.flags.via_lifecycle = True
		load.flags.status_change = {"notes": notes, "source": source, "idempotency_key": idempotency_key}
		load.status = to_status
		load.save()
	except Exception:
		rollback_quietly("load_transition", mark)
		raise
	finally:
		load.flags.via_lifecycle = False

	result["ok"] = True
	result["status_log"] = _latest_log(load.name, to_status)
	return result


def _dispatches(current, target) -> bool:
	"""A move into the Dispatched category; moves within it or past it don't re-check (brief 0028 decision 4)."""
	return (
		bool(target)
		and target.category == "Dispatched"
		and not (current and current.category == "Dispatched")
	)


def _preview(load_name: str, from_status: str | None, to_status: str) -> dict:
	return preview(changes=[field_change("Load Order", load_name, "status", from_status, to_status)])


def move_to_category(load_name: str, category: str, **kwargs) -> dict:
	"""Move a load to the default status of `category`. Used by tendering and tender accept.

	Does nothing (ok, no write) when the load is already in that category.
	"""
	_check_write(load_name)
	current = get_status(frappe.db.get_value("Load Order", load_name, "status"))
	if current and current.category == category:
		return {
			"ok": True,
			"dry_run": bool(kwargs.get("dry_run")),
			"replayed": False,
			"load": load_name,
			"from_status": current.name,
			"to_status": current.name,
			"from_category": category,
			"to_category": category,
			"status_log": None,
			"preview": None,
			"errors": [],
		}
	try:
		to_status = default_status(category)
	except LifecycleError as e:
		return {"ok": False, "load": load_name, "errors": [e.as_dict()]}
	return transition(load_name, to_status, **kwargs)


def _validate(
	load,
	current,
	target,
	to_status: str,
	reason: str | None,
	*,
	undo_billing: bool = False,
	source: str = "User",
) -> list[dict]:
	if not target:
		return [error("STATUS_NOT_FOUND", _("Load Status {0} not found").format(to_status))]
	if not target.is_active:
		return [error("STATUS_INACTIVE", _("Load Status {0} is inactive").format(to_status))]
	if current and current.name == target.name:
		return [error("NO_CHANGE", _("Load {0} is already {1}").format(load.name, to_status))]
	if current:
		guard = check_category_move(
			current.category,
			target.category,
			from_billable_cancellation=bool(current.billable_cancellation),
			undo_billing=undo_billing,
		)
		if guard:
			return [guard]
	if (
		current
		and current.category == "Draft"
		and target.category not in ("Draft", "Cancelled")
		and not load.get("stops")
	):
		return [
			error(
				"STOPS_REQUIRED",
				_("Add at least one stop before moving {0} out of Draft.").format(load.load_number),
			)
		]
	if target.category == "Cancelled" and not undo_billing and not (reason or "").strip():
		return [
			error(
				"REASON_REQUIRED",
				_("A reason is required to move a load to {0}").format(to_status),
				_("Pass `reason`."),
			)
		]
	if undo_billing:
		return []  # undoing an invoice puts the load back where it was; rules don't stop a correction
	rule = transition_rules.pick(
		transition_rules.rules_for(load), current.name if current else None, target.name
	)
	return transition_rules.check(load, rule, source=source, reason=reason)


def _log_rows(load_name: str) -> list:
	return frappe.get_all(
		"Load Status Log",
		filters={"parent": load_name, "parenttype": "Load Order"},
		fields=["name", "status", "idempotency_key"],
		order_by="creation asc, idx asc",
	)


def _find_log(load_name: str, idempotency_key: str):
	"""The log row written with this key, plus the status the load had before it."""
	previous = None
	for row in _log_rows(load_name):
		if row.idempotency_key == idempotency_key:
			row.from_status = previous
			return row
		previous = row.status
	return None


def _latest_log(load_name: str, status: str) -> str | None:
	rows = [r for r in _log_rows(load_name) if r.status == status]
	return rows[-1].name if rows else None
