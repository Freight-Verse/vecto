# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Tendering (brief 0017): carrier options, tender, record the carrier's answer, cancel, expire.

One rule set for Desk, the SPA, MCP and chat. Status moves go through `load_lifecycle` (ADR-0006); only this
module sets a load's carrier (guard G4, `guards.carrier_from_tender`). Commits run once per idempotency key in
the registry (ADR-0003).
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, flt, get_datetime, now_datetime

from vecto.services import carrier as carrier_service
from vecto.services.load import compute_load_totals
from vecto.services.load_lifecycle import move_to_category
from vecto.services.preview import field_change, preview
from vecto.services.status import category_of, error

TENDERABLE_FROM = ("Draft", "Planning", "Tendering")
OPEN = ("Pending",)
MAX_OPTIONS = 50


def _load(load_name: str, ptype: str = "write"):
	if not frappe.db.exists("Load Order", load_name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load_name))
	if not frappe.has_permission("Load Order", ptype, load_name):
		raise frappe.PermissionError(_("Not permitted to tender Load Order {0}").format(load_name))
	return frappe.get_doc("Load Order", load_name)


def margin_at(load, offer: float) -> tuple[float, float, float]:
	"""(total_buy, margin, margin_pct) once `offer` is the buy rate: compute_load_totals on a copy, so the options,
	the preview and the load after acceptance agree."""
	copy = frappe.copy_doc(load)
	copy.buy_rate = flt(offer)
	compute_load_totals(copy)
	return flt(copy.total_buy), flt(copy.margin), flt(copy.margin_pct, 1)


def carrier_options(load_name: str) -> list[dict]:
	"""Carriers for this load, best first: not blocked, has the load's equipment, most loads on this lane."""
	load = _load(load_name, "read")
	carriers = frappe.get_list(
		"Carrier", fields=["name", "carrier_name", "status"], limit_page_length=0, order_by="carrier_name asc"
	)
	if not carriers:
		return []
	ids = [c.name for c in carriers]
	equipped = set()
	if load.equipment_type:
		equipped = set(
			frappe.get_all(
				"Carrier Equipment Type Detail",
				filters={
					"parent": ["in", ids],
					"parenttype": "Carrier",
					"equipment_type": load.equipment_type,
				},
				pluck="parent",
			)
		)
	# Lane history only from loads and tenders this user may read (get_list applies record permissions).
	lane_loads_rows = frappe.get_list(
		"Load Order",
		filters={"origin": load.origin, "destination": load.destination},
		fields=["name", "assigned_carrier"],
		limit_page_length=0,
	)
	lane_loads = {}
	for row in lane_loads_rows:
		if row.assigned_carrier and row.name != load.name:
			lane_loads[row.assigned_carrier] = lane_loads.get(row.assigned_carrier, 0) + 1
	last_offer = {}
	if lane_loads_rows:
		for t in frappe.get_list(
			"Tender",
			filters={
				"load_order": ["in", [row.name for row in lane_loads_rows]],
				"carrier": ["in", ids],
				"offered_rate": [">", 0],
				# An offer in another currency isn't comparable; never converted (brief 0018).
				"currency": load.currency,
			},
			fields=["carrier", "offered_rate"],
			order_by="creation desc",
			limit_page_length=0,
		):
			last_offer.setdefault(t.carrier, flt(t.offered_rate))

	states = carrier_service.compliance_map(ids)  # carriers read through get_list above
	out = []
	for c in carriers:
		state = states[c.name]
		offer = last_offer.get(c.name)
		margin = margin_at(load, offer)[1:] if offer else (None, None)
		out.append(
			{
				"carrier": c.name,
				"carrier_title": c.carrier_name,
				"status": c.status,
				# compliant, expiring, review (tender needs an override) or blocked (brief 0022)
				"compliance": state["state"],
				"compliance_reasons": [r["message"] for r in state["reasons"]],
				"blocked_reason": _blocked_reason(state),
				"has_equipment": c.name in equipped,
				"lane_loads": lane_loads.get(c.name, 0),
				"last_offer": offer,
				"margin": margin[0],
				"margin_pct": margin[1],
			}
		)
	out.sort(
		key=lambda o: (
			carrier_service.STATES.index(o["compliance"]) >= carrier_service.STATES.index("review"),
			o["compliance"] == "blocked",
			not o["has_equipment"],
			-o["lane_loads"],
			o["carrier_title"],
		)
	)
	return out[:MAX_OPTIONS]


def _result(**extra) -> dict:
	return {"ok": False, "replayed": False, "preview": None, "errors": [], **extra}


def _blocked_reason(state: dict) -> str | None:
	"""Why a blocked carrier can't be used: Do Not Use, or the registry's answer (brief 0027)."""
	reason = state.get("blocked_by")
	if not reason:
		return None
	if reason["code"] == "DO_NOT_USE":
		return _("This carrier is marked Do Not Use.")
	return reason["message"]


def _compliance_errors(carrier_title: str, state: dict, override_reason: str | None) -> list[dict]:
	"""Why this user can't tender a carrier in this compliance state (brief 0022); empty when they can."""
	if state["state"] == "blocked":
		if state["blocked_by"]["code"] == "DO_NOT_USE":
			message = _("{0} is marked Do Not Use and can't be tendered.").format(carrier_title)
		else:
			message = _("{0} can't be tendered: {1}").format(carrier_title, state["blocked_by"]["message"])
		return [error("CARRIER_BLOCKED", message)]
	if state["state"] != "review":
		return []
	if not override_reason:
		return [
			{
				**error(
					"COMPLIANCE_REVIEW",
					_("{0} needs a compliance review: {1}").format(
						carrier_title, " ".join(r["message"] for r in state["reasons"])
					),
					_("A Carrier Manager or TMS Admin can tender anyway with an override reason."),
				),
				"reasons": state["reasons"],
			}
		]
	if not carrier_service.can_edit_compliance():
		return [
			error(
				"OVERRIDE_NOT_PERMITTED",
				_("Only a Carrier Manager or TMS Admin can tender a carrier that needs a compliance review."),
			)
		]
	return []


def check_compliance(tender) -> None:
	"""Tender validate: the carrier rules of `create_tender` for every other way to save one (Desk, REST, MCP's
	generic tools). Checked when the offer is made or changed, so an answer to an existing offer still saves."""
	if not tender.is_new() and not any(
		tender.has_value_changed(f) for f in ("load_order", "carrier", "compliance_override_reason")
	):
		return
	state = carrier_service.compliance_map([tender.carrier]).get(tender.carrier)
	if not state:
		return  # no such carrier: Frappe's link validation reports it
	title = frappe.db.get_value("Carrier", tender.carrier, "carrier_name")
	errors = _compliance_errors(title, state, (tender.compliance_override_reason or "").strip() or None)
	if errors:
		frappe.throw(errors[0]["message"], title=errors[0]["code"])


def create_tender(
	load_name: str,
	carrier: str,
	offered_rate=None,
	expiry_hours: float = 2,
	*,
	override_reason: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Offer the load to a carrier; the load moves to the Tendering category if it isn't there yet. A carrier whose
	compliance needs review needs `override_reason` from Carrier Manager or TMS Admin (brief 0022)."""
	if not frappe.has_permission("Tender", "create"):
		# Editing a load doesn't include tendering it (Account Manager, brief 0018).
		raise frappe.PermissionError(_("Not permitted to tender loads"))
	load = _load(load_name)
	result = _result(dry_run=bool(dry_run), load=load.name, tender=None, tender_number=None)
	category = category_of(load.status)
	if not frappe.db.exists("Carrier", carrier):
		result["errors"] = [error("CARRIER_NOT_FOUND", _("Carrier {0} not found").format(carrier))]
		return result
	carrier_doc = frappe.get_cached_doc("Carrier", carrier)
	# The tender is checked on the carrier's compliance, whoever reads it: it decides what the load is offered to.
	state = carrier_service.compliance_map([carrier])[carrier]
	override_reason = (override_reason or "").strip() or None
	refused = _compliance_errors(carrier_doc.carrier_name, state, override_reason)
	if state["state"] == "blocked":
		result["errors"] = refused
	elif category not in TENDERABLE_FROM:
		result["errors"] = [
			error(
				"TENDER_NOT_ALLOWED",
				_("{0} is {1}: a load is tendered before it is covered.").format(
					load.load_number, load.status
				),
			)
		]
	elif frappe.db.exists("Tender", {"load_order": load.name, "carrier": carrier, "status": ["in", OPEN]}):
		result["errors"] = [
			error(
				"TENDER_EXISTS",
				_("{0} already has an open tender for {1}.").format(
					carrier_doc.carrier_name, load.load_number
				),
			)
		]
	elif offered_rate is not None and flt(offered_rate) < 0:
		result["errors"] = [error("INVALID_NUMBER", _("The offer can't be negative."))]
	else:
		result["errors"] = refused
	if result["errors"]:
		return result

	if category != "Tendering":
		# The commit moves the load to Tendering: check that move now, so a preview never promises a failing commit.
		move = move_to_category(load.name, "Tendering", source="User", dry_run=True)
		if not move["ok"]:
			result["errors"] = move["errors"]
			return result

	changes = [field_change("Tender", None, "carrier", None, carrier_doc.carrier_name)]
	if state["state"] == "review":
		changes.append(field_change("Tender", None, "compliance_override_reason", None, override_reason))
	if offered_rate:
		_total_buy, margin, _pct = margin_at(load, offered_rate)
		changes.append(field_change("Tender", None, "offered_rate", None, flt(offered_rate)))
		changes.append(field_change("Load Order", load.name, "margin_at_offer", flt(load.margin), margin))
	if category != "Tendering":
		changes.append(field_change("Load Order", load.name, "status_category", category, "Tendering"))
	result["preview"] = preview(changes=changes)
	if dry_run:
		result["ok"] = True
		return result

	tender = frappe.get_doc(
		{
			"doctype": "Tender",
			"load_order": load.name,
			"carrier": carrier,
			"offered_rate": offered_rate,
			"status": "Pending",
			"expiry_datetime": add_to_date(now_datetime(), hours=flt(expiry_hours) or 2),
			"compliance_override_reason": override_reason if state["state"] == "review" else None,
		}
	).insert()
	if state["state"] == "review":
		# The override shows in the load's activity (brief 0022).
		frappe.get_doc("Load Order", load.name).add_comment(
			"Comment",
			_("Tendered {0} despite a compliance review ({1}). Reason: {2}").format(
				carrier_doc.carrier_name, ", ".join(r["code"] for r in state["reasons"]), override_reason
			),
		)
	if category != "Tendering":
		moved = move_to_category(load.name, "Tendering", source="User")
		if not moved["ok"]:
			raise frappe.ValidationError(moved["errors"][0]["message"])
	result.update(ok=True, tender=tender.name, tender_number=tender.tender_number)
	return result


def respond(tender_name: str, answer: str, reason: str | None = None, *, dry_run: bool = True) -> dict:
	"""Record the carrier's answer. Accept assigns the carrier and buy rate and moves the load to Covered; reject
	moves the load back to Planning when no other tender is open."""
	tender = _tender(tender_name)
	load = _load(tender.load_order)
	result = _result(dry_run=bool(dry_run), tender=tender.name, load=load.name)
	if answer not in ("accept", "reject"):
		result["errors"] = [error("INVALID_ANSWER", _("Answer accept or reject."))]
		return result
	errors = _check_open(tender)
	if not errors and answer == "accept" and category_of(load.status) not in TENDERABLE_FROM:
		errors = [
			error(
				"ALREADY_COVERED",
				_("{0} is already {1}; a second accept would replace its carrier.").format(
					load.load_number, load.status
				),
				_("Cancel this tender, or change the load's status first."),
			)
		]
	if not errors and answer == "accept":
		errors = _blocked_since_sent(tender)
	if not errors and answer == "reject" and not (reason or "").strip():
		errors = [error("REASON_REQUIRED", _("Add why the carrier rejected."))]
	if errors:
		result["errors"] = errors
		return result

	carrier_title = frappe.db.get_value("Carrier", tender.carrier, "carrier_name")
	if answer == "accept":
		total_buy, margin, _pct = margin_at(
			load, tender.offered_rate if tender.offered_rate else load.buy_rate
		)
		changes = [
			field_change("Load Order", load.name, "assigned_carrier", None, carrier_title),
			field_change("Load Order", load.name, "total_buy", flt(load.total_buy), total_buy),
			field_change("Load Order", load.name, "margin", flt(load.margin), margin),
			field_change("Load Order", load.name, "status_category", category_of(load.status), "Covered"),
		]
	else:
		changes = [field_change("Tender", tender.name, "status", tender.status, "Rejected")]
	result["preview"] = preview(changes=changes)
	if dry_run:
		result["ok"] = True
		return result

	tender.status = "Accepted" if answer == "accept" else "Rejected"
	if reason:
		tender.notes = "\n".join(filter(None, [tender.notes, reason]))
	tender.save()  # the Accepted hook applies the carrier (on_accepted)
	if answer == "reject":
		_back_to_planning(load.name)
	result["ok"] = True
	return result


def cancel_tender(tender_name: str, reason: str | None = None, *, dry_run: bool = True) -> dict:
	tender = _tender(tender_name)
	_load(tender.load_order)
	result = _result(dry_run=bool(dry_run), tender=tender.name, load=tender.load_order)
	if tender.status not in OPEN:
		result["errors"] = [error("TENDER_CLOSED", _("This tender is already {0}.").format(_(tender.status)))]
		return result
	result["preview"] = preview(
		changes=[field_change("Tender", tender.name, "status", tender.status, "Cancelled")]
	)
	if dry_run:
		result["ok"] = True
		return result
	tender.status = "Cancelled"
	if reason:
		tender.notes = "\n".join(filter(None, [tender.notes, reason]))
	tender.save()
	_back_to_planning(tender.load_order)
	result["ok"] = True
	return result


def on_accepted(tender) -> None:
	"""Tender hook: an Accepted tender assigns its carrier and offer to the load and covers it. Runs with the
	user's own permissions (no ignore_permissions, G2); a load that is already covered is refused."""
	load = frappe.get_doc("Load Order", tender.load_order)
	if category_of(load.status) not in TENDERABLE_FROM:
		frappe.throw(
			_("{0} is already {1}; a second accept would replace its carrier.").format(
				load.load_number, load.status
			),
			title="ALREADY_COVERED",
		)
	load.flags.via_tender = True
	load.assigned_carrier = tender.carrier
	if tender.offered_rate and not load.rate_override:
		load.buy_rate = tender.offered_rate
	load.save()
	moved = move_to_category(load.name, "Covered", source="System")
	if not moved["ok"]:
		frappe.throw(moved["errors"][0]["message"], frappe.ValidationError)
	# The other open offers for this load end here.
	for other in frappe.get_all(
		"Tender",
		filters={"load_order": load.name, "status": ["in", OPEN], "name": ["!=", tender.name]},
		pluck="name",
	):
		doc = frappe.get_doc("Tender", other)
		doc.status = "Cancelled"
		doc.notes = "\n".join(
			filter(None, [doc.notes, _("Load covered by {0}.").format(tender.tender_number)])
		)
		doc.save()


def expire_pending() -> int:
	"""Scheduler: Pending tenders past their expiry become Expired; a load left with no open tender goes back to
	Planning through the lifecycle (G2)."""
	names = frappe.get_all(
		"Tender", filters={"status": "Pending", "expiry_datetime": ["<", now_datetime()]}, pluck="name"
	)
	loads = set()
	for name in names:
		doc = frappe.get_doc("Tender", name)
		doc.status = "Expired"
		doc.save()  # the scheduler runs as Administrator
		loads.add(doc.load_order)
	for load in loads:
		_back_to_planning(load)
	return len(names)


def _tender(name: str):
	if not frappe.db.exists("Tender", name):
		raise frappe.DoesNotExistError(_("Tender {0} not found").format(name))
	if not frappe.has_permission("Tender", "write", name):
		raise frappe.PermissionError(_("Not permitted to change Tender {0}").format(name))
	return frappe.get_doc("Tender", name)


def check_answer(tender) -> None:
	"""Tender validate: a closed tender stays closed, and an expired offer can't be answered, however it is saved."""
	before = tender.get_doc_before_save()
	if before and before.status == tender.status:
		return
	errors = []
	if before and before.status not in OPEN:
		errors = _check_open(tender, before.status)
	elif tender.status in ("Accepted", "Rejected"):
		errors = _check_open(tender, "Pending")
	if not errors and tender.status == "Accepted":
		errors = _blocked_since_sent(tender)
	if errors:
		frappe.throw(errors[0]["message"], title=errors[0]["code"])


def _blocked_since_sent(tender) -> list[dict]:
	"""An offer can't be accepted once its carrier is blocked (Do Not Use, or a registry check with the region set to
	Blocked), even if that happened after it was sent. Rejecting or cancelling it still works."""
	state = carrier_service.compliance_map([tender.carrier]).get(tender.carrier)
	if not state or state["state"] != "blocked":
		return []
	title = frappe.db.get_value("Carrier", tender.carrier, "carrier_name")
	return [
		error(
			"CARRIER_BLOCKED",
			_("{0} is marked Do Not Use, so this offer can't be accepted.").format(title)
			if state["blocked_by"]["code"] == "DO_NOT_USE"
			else _("{0} can't be accepted: {1}").format(title, state["blocked_by"]["message"]),
			_("Cancel this tender and tender another carrier."),
		)
	]


def _check_open(tender, status: str | None = None) -> list[dict]:
	"""`status` is the one before this save, when `tender` already carries the answer."""
	status = status or tender.status
	if status not in OPEN:
		return [error("TENDER_CLOSED", _("This tender is already {0}.").format(_(status)))]
	if tender.expiry_datetime and get_datetime(tender.expiry_datetime) < now_datetime():
		return [error("TENDER_EXPIRED", _("This tender expired; send a new one."))]
	return []


def _back_to_planning(load_name: str) -> None:
	"""A load in Tendering with no open offer goes back to Planning (source System). An Accepted tender doesn't
	count: in Tendering it can only be from an earlier round (an accept moves the load to Covered)."""
	if category_of(frappe.db.get_value("Load Order", load_name, "status")) != "Tendering":
		return
	if frappe.db.exists("Tender", {"load_order": load_name, "status": ["in", OPEN]}):
		return
	move_to_category(load_name, "Planning", source="System")
