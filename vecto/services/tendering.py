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
from vecto.services import compliance_gate, transition_rules
from vecto.services import margin as margin_bands
from vecto.services.load import compute_load_totals
from vecto.services.load_lifecycle import move_to_category
from vecto.services.preview import field_change, preview
from vecto.services.status import LifecycleError, category_of, default_status, error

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
	return carrier_options_many([load])[load.name]


def carrier_options_many(loads: list, limit: int | None = MAX_OPTIONS) -> dict:
	"""{load name: carrier options} for Load Order docs the caller has read, in a fixed number of queries (the Dispatch
	Board, brief 0036). Each list is as `carrier_options` gives it; `limit=None` keeps every carrier, so the board's
	best match can't be cut off behind carriers without the equipment."""
	carriers = frappe.get_list(
		"Carrier", fields=["name", "carrier_name", "status"], limit_page_length=0, order_by="carrier_name asc"
	)
	if not carriers or not loads:
		return {load.name: [] for load in loads}
	ids = [c.name for c in carriers]
	equipped: dict = {}  # equipment type -> carriers with it
	kinds = {load.equipment_type for load in loads if load.equipment_type}
	if kinds:
		for row in frappe.get_all(
			"Carrier Equipment Type Detail",
			filters={"parent": ["in", ids], "parenttype": "Carrier", "equipment_type": ["in", list(kinds)]},
			fields=["parent", "equipment_type"],
		):
			equipped.setdefault(row.equipment_type, set()).add(row.parent)
	# Lane history only from loads and tenders this user may read (get_list applies record permissions).
	lane_rows = frappe.get_list(
		"Load Order",
		filters={
			"origin": ["in", list({load.origin for load in loads})],
			"destination": ["in", list({load.destination for load in loads})],
		},
		fields=["name", "origin", "destination", "assigned_carrier"],
		limit_page_length=0,
	)
	lanes: dict = {}  # (origin, destination) -> rows
	for row in lane_rows:
		lanes.setdefault((row.origin, row.destination), []).append(row)
	offers: dict = {}  # (origin, destination, currency) -> {carrier: last offer}
	if lane_rows:
		lane_of = {row.name: (row.origin, row.destination) for row in lane_rows}
		for t in frappe.get_list(
			"Tender",
			filters={
				"load_order": ["in", list(lane_of)],
				"carrier": ["in", ids],
				"offered_rate": [">", 0],
			},
			fields=["carrier", "offered_rate", "currency", "load_order"],
			order_by="creation desc",
			limit_page_length=0,
		):
			offers.setdefault((*lane_of[t.load_order], t.currency), {}).setdefault(
				t.carrier, flt(t.offered_rate)
			)

	states = carrier_service.compliance_map(ids)  # carriers read through get_list above
	bounds = margin_bands.limits()
	out = {}
	for load in loads:
		lane_loads: dict = {}
		for row in lanes.get((load.origin, load.destination), []):
			if row.assigned_carrier and row.name != load.name:
				lane_loads[row.assigned_carrier] = lane_loads.get(row.assigned_carrier, 0) + 1
		# An offer in another currency isn't comparable; never converted (brief 0018).
		last_offer = offers.get((load.origin, load.destination, load.currency), {})
		has = equipped.get(load.equipment_type, set()) if load.equipment_type else set()
		options = []
		for c in carriers:
			state = states[c.name]
			offer = last_offer.get(c.name)
			margin = margin_at(load, offer)[1:] if offer else (None, None)
			options.append(
				{
					"carrier": c.name,
					"carrier_title": c.carrier_name,
					"status": c.status,
					# compliant, warning, review (tender needs an override) or blocked (brief 0022)
					"compliance": state["state"],
					"compliance_reasons": [r["message"] for r in state["reasons"]],
					"blocked_reason": _blocked_reason(state),
					"has_equipment": c.name in has,
					"lane_loads": lane_loads.get(c.name, 0),
					"last_offer": offer,
					"margin": margin[0],
					"margin_pct": margin[1],
					"margin_band": margin_bands.band(margin[0], load.total_sell, bounds) if offer else None,
				}
			)
		options.sort(
			key=lambda o: (
				carrier_service.STATES.index(o["compliance"]) >= carrier_service.STATES.index("review"),
				o["compliance"] == "blocked",
				not o["has_equipment"],
				-o["lane_loads"],
				o["carrier_title"],
			)
		)
		out[load.name] = options[:limit] if limit else options
	return out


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


def check_compliance(tender) -> None:
	"""Tender validate: the carrier rules of `create_tender` for every other way to save one (Desk, REST, MCP's
	generic tools). Checked when the offer is made or changed, so an answer to an existing offer still saves.
	Applied to the stored compliance state only: a save never calls the registry (brief 0028)."""
	if not tender.is_new() and not any(
		tender.has_value_changed(f) for f in ("load_order", "carrier", "compliance_override_reason")
	):
		return
	state = carrier_service.compliance_map([tender.carrier]).get(tender.carrier)
	if not state:
		return  # no such carrier: Frappe's link validation reports it
	title = frappe.db.get_value("Carrier", tender.carrier, "carrier_name")
	errors = compliance_gate.compliance_errors(
		title, state, "tender", (tender.compliance_override_reason or "").strip() or None
	)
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
	compliance needs review needs `override_reason` from Carrier Manager or TMS Admin (brief 0022). The compliance
	gate checks the registry first when the last check is out of date (brief 0028); the commit stores that check
	even when another rule then refuses the tender, because it is a registry fact."""
	if not frappe.has_permission("Tender", "create"):
		# Editing a load doesn't include tendering it (Account Manager, brief 0018).
		raise frappe.PermissionError(_("Not permitted to tender loads"))
	load = _load(load_name)
	result = _result(
		dry_run=bool(dry_run),
		load=load.name,
		tender=None,
		tender_number=None,
		compliance_check=None,
		warnings=[],
	)
	category = category_of(load.status)
	if not frappe.db.exists("Carrier", carrier):
		result["errors"] = [error("CARRIER_NOT_FOUND", _("Carrier {0} not found").format(carrier))]
		return result
	carrier_doc = frappe.get_cached_doc("Carrier", carrier)
	# The tender is checked on the carrier's compliance, whoever reads it: it decides what the load is offered to.
	override_reason = (override_reason or "").strip() or None
	checked = compliance_gate.gate(
		carrier, load, action="tender", override_reason=override_reason, dry_run=dry_run
	)
	state = {"state": checked["state"], "reasons": checked["reasons"]}
	refused = checked["errors"]
	result.update(compliance_check=checked["checked"], warnings=checked["warnings"])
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
	moves the load back to Planning when no other tender is open. Accept runs the compliance gate (brief 0028): a
	Review carrier passes only when the tender was sent with an override reason."""
	tender = _tender(tender_name)
	load = _load(tender.load_order)
	result = _result(
		dry_run=bool(dry_run), tender=tender.name, load=load.name, compliance_check=None, warnings=[]
	)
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
		checked = compliance_gate.gate(
			tender.carrier,
			load,
			action="accept",
			overridden=bool((tender.compliance_override_reason or "").strip()),
			dry_run=dry_run,
		)
		errors = checked["errors"]
		result.update(compliance_check=checked["checked"], warnings=checked["warnings"])
	if not errors and answer == "accept":
		errors = _cover_rule_errors(load, tender)
	if not errors and answer == "reject" and not (reason or "").strip():
		errors = [error("REASON_REQUIRED", _("Add why the carrier rejected."))]
	if not errors and answer == "reject":
		errors = _planning_refusal(load.name, tender.name)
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
		_back_to_planning(load.name, strict=True)
	result["ok"] = True
	return result


def _cover_rule_errors(load, tender) -> list[dict]:
	"""The transition rule into Covered (brief 0034 decision 5), checked before anything is written, on the load as
	the accept leaves it: its carrier and buy rate set. Vecto makes the move, so roles and reasons don't apply."""
	try:
		target = default_status("Covered")
	except LifecycleError:
		return []  # the move itself reports the missing status
	rule = transition_rules.pick(transition_rules.rules_for(load), load.status, target)
	if not rule:
		return []
	changes = {"assigned_carrier": tender.carrier}
	if tender.offered_rate and not load.rate_override:
		changes["buy_rate"] = tender.offered_rate
	return transition_rules.blockers(load, rule, changes=changes)


COUNTER_SIDES = ("Carrier", "Us")


def counter(
	tender_name: str,
	rate,
	side: str,
	notes: str | None = None,
	expiry=None,
	*,
	dry_run: bool = True,
) -> dict:
	"""Record a counter offer on a Pending tender (brief 0033): the carrier's or ours. The tender stays Pending and its
	offered rate becomes the counter, so accepting it accepts the latest rate. The preview shows the load's margin and
	band now and after; a Low band is a warning, never a refusal. Nothing is sent to the carrier."""
	tender = _tender(tender_name)
	load = _load(tender.load_order, "read")  # the counter changes the tender, not the load
	result = _result(dry_run=bool(dry_run), tender=tender.name, load=load.name, margin=None, warnings=[])
	errors = _check_open(tender)
	if not errors and category_of(load.status) not in TENDERABLE_FROM:
		errors = [
			error(
				"ALREADY_COVERED",
				_("{0} is already {1}; its tenders can't change.").format(load.load_number, load.status),
			)
		]
	rate = flt(rate)
	if not errors and rate <= 0:
		errors = [error("INVALID_RATE", _("Give the counter rate, above zero."))]
	if not errors and side not in COUNTER_SIDES:
		errors = [error("INVALID_SIDE", _("Side is Carrier or Us."))]
	expiry_at = get_datetime(expiry) if expiry else None
	if not errors and expiry_at and expiry_at <= now_datetime():
		errors = [error("INVALID_EXPIRY", _("The new expiry must be in the future."))]
	if not errors and rate == flt(tender.offered_rate):
		errors = [error("NO_CHANGE", _("The tender is already at {0}.").format(rate))]
	if errors:
		result["errors"] = errors
		return result

	bounds = margin_bands.limits()

	def at(offer):
		if not offer:
			return None
		_total_buy, amount, pct = margin_at(load, offer)
		return {
			"rate": flt(offer),
			"margin": amount,
			"margin_pct": pct,
			"band": margin_bands.band(amount, load.total_sell, bounds),
		}

	result["margin"] = {"now": at(tender.offered_rate), "after": at(rate)}
	if result["margin"]["after"]["band"] == "low":
		result["warnings"].append(
			error(
				"LOW_MARGIN",
				_("Margin is Low (below {0}%). Recording the counter is allowed.").format(bounds[0]),
			)
		)
	changes = [field_change("Tender", tender.name, "offered_rate", flt(tender.offered_rate) or None, rate)]
	if expiry_at:
		changes.append(
			field_change("Tender", tender.name, "expiry_datetime", tender.expiry_datetime, expiry_at)
		)
	result["preview"] = preview(changes=changes)
	if dry_run:
		result["ok"] = True
		return result

	if not tender.counters and tender.offered_rate:
		# The history starts with the original offer, so it reads as the whole negotiation.
		tender.append(
			"counters",
			{
				"rate": tender.offered_rate,
				"side": "Us",
				"countered_at": tender.creation,
				"countered_by": tender.owner,
			},
		)
	tender.append(
		"counters",
		{
			"rate": rate,
			"side": side,
			"countered_at": now_datetime(),
			"countered_by": frappe.session.user,
			"notes": (notes or "").strip() or None,
		},
	)
	tender.offered_rate = rate
	if expiry_at:
		tender.expiry_datetime = expiry_at
	tender.save()
	result["ok"] = True
	return result


def cancel_tender(tender_name: str, reason: str | None = None, *, dry_run: bool = True) -> dict:
	tender = _tender(tender_name)
	_load(tender.load_order)
	result = _result(dry_run=bool(dry_run), tender=tender.name, load=tender.load_order)
	if tender.status not in OPEN:
		result["errors"] = [error("TENDER_CLOSED", _("This tender is already {0}.").format(_(tender.status)))]
		return result
	result["errors"] = _planning_refusal(tender.load_order, tender.name)
	if result["errors"]:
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
	_back_to_planning(tender.load_order, strict=True)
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
		moved = _back_to_planning(load)
		if moved and not moved["ok"]:
			# The tender has expired either way; the load waits in Tendering and says why (brief 0034).
			frappe.get_doc("Load Order", load).add_comment(
				"Comment",
				_("Tenders expired, but the load stays in Tendering: {0}").format(
					moved["errors"][0]["message"]
				),
			)
	return len(names)


def resolve_tender(ref: str | None) -> str | None:
	"""A Tender ID from its ID or its tender number (people and agents quote the number)."""
	if not ref or frappe.db.exists("Tender", ref):
		return ref
	return frappe.db.get_value("Tender", {"tender_number": ref}, "name") or ref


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
	"""Tender validate, for every way an answer is saved: an offer can't be accepted once its carrier is blocked (Do
	Not Use, or a registry check with the region set to Blocked), even if that happened after it was sent. The
	stored state only, no registry call. Rejecting or cancelling it still works."""
	state = carrier_service.compliance_map([tender.carrier]).get(tender.carrier)
	if not state or state["state"] != "blocked":
		return []
	title = frappe.db.get_value("Carrier", tender.carrier, "carrier_name")
	return compliance_gate.compliance_errors(title, state, "accept", None)


def _check_open(tender, status: str | None = None) -> list[dict]:
	"""`status` is the one before this save, when `tender` already carries the answer."""
	status = status or tender.status
	if status not in OPEN:
		return [error("TENDER_CLOSED", _("This tender is already {0}.").format(_(status)))]
	if tender.expiry_datetime and get_datetime(tender.expiry_datetime) < now_datetime():
		return [error("TENDER_EXPIRED", _("This tender expired; send a new one."))]
	return []


def _back_to_planning(load_name: str, *, strict: bool = False) -> dict | None:
	"""A load in Tendering with no open offer goes back to Planning (source System). An Accepted tender doesn't
	count: in Tendering it can only be from an earlier round (an accept moves the load to Covered). Returns the move's
	result, or None when there is no move. `strict` raises when a transition rule refuses it, so the action that
	closed the last tender is rolled back with it (its preview checks first, `_planning_refusal`)."""
	if category_of(frappe.db.get_value("Load Order", load_name, "status")) != "Tendering":
		return None
	if frappe.db.exists("Tender", {"load_order": load_name, "status": ["in", OPEN]}):
		return None
	moved = move_to_category(load_name, "Planning", source="System")
	if strict and not moved["ok"]:
		frappe.throw(moved["errors"][0]["message"], frappe.ValidationError)
	return moved


def _planning_refusal(load_name: str, closing: str) -> list[dict]:
	"""Errors when closing tender `closing` would leave the load with no open offer and a transition rule refuses the
	move back to Planning (brief 0034); checked before anything is written."""
	if category_of(frappe.db.get_value("Load Order", load_name, "status")) != "Tendering":
		return []
	if frappe.db.exists("Tender", {"load_order": load_name, "status": ["in", OPEN], "name": ["!=", closing]}):
		return []
	return move_to_category(load_name, "Planning", source="System", dry_run=True)["errors"]
