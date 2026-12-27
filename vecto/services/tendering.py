# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Tendering (brief 0017): carrier options, tender, record the carrier's answer, cancel, expire.

One rule set for Desk, the SPA, MCP and chat. Status moves go through `load_lifecycle` (ADR-0006); only this
module sets a load's carrier (guard G4, `guards.carrier_from_tender`). Commits run once per idempotency key in
the registry (ADR-0003).
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, cstr, flt, get_datetime, get_system_timezone, now_datetime

from vecto.services import carrier as carrier_service
from vecto.services import compliance_gate, transition_rules
from vecto.services import margin as margin_bands
from vecto.services.load import compute_load_totals
from vecto.services.load_lifecycle import move_to_category
from vecto.services.preview import field_change, preview
from vecto.services.status import LifecycleError, category_of, default_status, error
from vecto.services.time_zones import LocalTimeError, to_system

TENDERABLE_FROM = ("Draft", "Planning", "Tendering")
OPEN = ("Pending",)
MAX_OPTIONS = 50


def _load(load_name: str, ptype: str = "write"):
	"""The load, read under its row lock: every tender action locks the load first, then its tenders, so two actions
	on one load run one after the other and each sees what the other committed (a locking read is a current read)."""
	if not frappe.db.exists("Load Order", load_name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load_name))
	if not frappe.has_permission("Load Order", ptype, load_name):
		raise frappe.PermissionError(_("Not permitted to tender Load Order {0}").format(load_name))
	return frappe.get_doc("Load Order", load_name, for_update=True)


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


PLAIN_EDITABLE = ("notes",)  # a saved tender changed outside Vecto's actions: only its notes


def check_plain_edit(tender) -> None:
	"""Tender validate for a save outside Vecto's tender actions (Desk, REST, MCP's generic tools). A new tender is a
	Pending offer, with no answer or counters, and an override reason only from someone who may override. A saved
	tender keeps everything but its notes: answers, counters, the rate, carrier, expiry and override go through
	`respond`, `counter` and `cancel_tender`, which run the compliance gate and move the load."""
	if tender.is_new():
		refused = [f for f in ("counters", "response_datetime", "responded_by") if tender.get(f)]
		if tender.status not in OPEN:
			refused.append("status")
		if (tender.compliance_override_reason or "").strip() and not carrier_service.can_edit_compliance():
			refused.append("compliance_override_reason")
		if tender.expiry_datetime:
			try:
				# An ISO time with an offset ("Z", "+05:30") is that moment, stored in system time.
				tender.expiry_datetime = to_system(tender.expiry_datetime, get_system_timezone())
			except ValueError, TypeError, LocalTimeError:
				refused.append("expiry_datetime")
			else:
				if tender.expiry_datetime <= now_datetime():
					refused.append("expiry_datetime")
		if refused:
			_refuse(tender, refused, _("A new tender is a Pending offer: send it from the load in Vecto."))
		return
	before = tender.get_doc_before_save()
	if not before:
		return
	refused = [
		f.fieldname
		for f in tender.meta.fields
		if f.fieldname not in PLAIN_EDITABLE
		and f.fieldtype not in ("Section Break", "Column Break", "Tab Break", "Table")
		and not _same_value(f, tender.get(f.fieldname), before.get(f.fieldname))
	]
	if _counter_rows(tender) != _counter_rows(before):
		refused.append("counters")
	if refused:
		_refuse(
			tender,
			refused,
			_("Answer, counter or cancel a tender with its actions in Vecto."),
		)


def _counter_rows(doc) -> list:
	"""Every stored field of each counter, in order: the negotiation history, attribution and notes included."""
	meta = frappe.get_meta("Tender Counter Detail")
	return [
		(
			row.idx,
			row.name,
			*(
				flt(row.get(f.fieldname))
				if f.fieldtype in ("Currency", "Float")
				else cstr(row.get(f.fieldname))
				for f in meta.fields
			),
		)
		for row in doc.counters
	]


def keep_currency(tender) -> None:
	"""Tender validate: an offer is in the load's currency when it is made, and stays in it, however it is saved."""
	if tender.is_new():
		# A current read under the load's row lock (the tender actions hold it already): the currency as committed.
		tender.currency = frappe.db.get_value("Load Order", tender.load_order, "currency", for_update=True)
		return
	before = tender.get_doc_before_save()
	if before:
		tender.currency = before.currency


def set_open_key(tender) -> None:
	"""Tender validate: one open offer per carrier per load, kept by the database (`open_key` is unique), so two
	requests at once can't both open one. A second open offer saved before the key keeps none while its load and
	carrier don't change (the `tender_open_key` patch keys the oldest)."""
	key = f"{tender.load_order}:{tender.carrier}" if tender.status in OPEN else None
	before = None if tender.is_new() else tender.get_doc_before_save()
	if (
		key
		and before
		and not before.open_key
		and before.status in OPEN
		and (before.load_order, before.carrier) == (tender.load_order, tender.carrier)
	):
		key = None
	tender.open_key = key


def hand_over_open_key(tender, deleted: bool = False) -> None:
	"""Tender on_update and on_trash: a tender that closes or is deleted gives its open key to another open offer to
	the same carrier for the load left without one from before the key, so the database keeps refusing a third."""
	before = tender if deleted else tender.get_doc_before_save()
	if not (before and before.open_key) or (not deleted and tender.open_key):
		return
	if deleted:
		frappe.db.set_value("Tender", tender.name, "open_key", None, update_modified=False)
	t = frappe.qb.DocType("Tender")
	for name in frappe.get_all(
		"Tender",
		filters={
			"load_order": before.load_order,
			"carrier": before.carrier,
			"status": ["in", OPEN],
			"open_key": ["is", "not set"],
			"name": ["!=", tender.name],
		},
		order_by="creation asc",
		pluck="name",
	):
		(
			frappe.qb.update(t)
			.set(t.open_key, before.open_key)
			.where((t.name == name) & t.open_key.isnull() & t.status.isin(OPEN))
			.run()
		)
		if frappe.db.sql("select row_count()")[0][0]:
			return


def _same_value(df, new, old) -> bool:
	if df.fieldtype in ("Currency", "Float"):
		return flt(new) == flt(old)  # as stored: a sub-cent change is still a change
	if df.fieldtype == "Datetime":
		return (get_datetime(new) if new else None) == (get_datetime(old) if old else None)
	return cstr(new) == cstr(old)


def _refuse(tender, fields: list, hint: str) -> None:
	labels = ", ".join(dict.fromkeys(_(tender.meta.get_label(f)) for f in fields))
	frappe.throw(
		_("{0} can't be changed here. {1}").format(labels, hint),
		frappe.ValidationError,
		title="TENDER_NOT_EDITABLE",
	)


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
	elif expiry_hours not in (None, "") and not 0 < flt(expiry_hours) <= MAX_EXPIRY_HOURS:
		result["errors"] = [
			error(
				"INVALID_EXPIRY",
				_("The offer must last more than 0 and at most {0} hours.").format(MAX_EXPIRY_HOURS),
			)
		]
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
			"currency": load.currency,
			"expiry_datetime": add_to_date(now_datetime(), hours=flt(expiry_hours) or 2),
			"compliance_override_reason": override_reason if state["state"] == "review" else None,
		}
	)
	tender.flags.via_tendering = True
	frappe.db.savepoint("tender_create")
	try:
		tender.insert()
	except frappe.UniqueValidationError as e:
		if "open_key" not in cstr(e):
			raise
		# Another request offered the load to this carrier while this one waited (the open key is unique).
		frappe.db.rollback(save_point="tender_create")
		frappe.clear_last_message()
		result["errors"] = [
			error(
				"TENDER_EXISTS",
				_("{0} already has an open tender for {1}.").format(
					carrier_doc.carrier_name, load.load_number
				),
			)
		]
		return result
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


def respond(
	tender_name: str,
	answer: str,
	reason: str | None = None,
	*,
	expected_rate: float | None = None,
	dry_run: bool = True,
) -> dict:
	"""Record the carrier's answer. Accept assigns the carrier and buy rate and moves the load to Covered; reject
	moves the load back to Planning when no other tender is open. Accept runs the compliance gate (brief 0028): a
	Review carrier passes only when the tender was sent with an override reason."""
	tender, load = _tender(tender_name)
	result = _result(
		dry_run=bool(dry_run), tender=tender.name, load=load.name, compliance_check=None, warnings=[]
	)
	if answer not in ("accept", "reject"):
		result["errors"] = [error("INVALID_ANSWER", _("Answer accept or reject."))]
		return result
	errors = _check_open(tender)
	if not errors and answer == "accept":
		errors = _currency_errors(tender, load)  # a rejection applies no rate: it can always be recorded
	if (
		not errors
		and answer == "accept"
		and expected_rate is not None
		and flt(tender.offered_rate, tender.precision("offered_rate"))
		!= flt(expected_rate, tender.precision("offered_rate"))
	):
		# The offer the person confirmed, read under the tender's lock: a counter recorded since isn't accepted unseen.
		errors = [
			error(
				"RATE_CHANGED",
				_("The offer is now {0}, not the {1} you previewed.").format(
					flt(tender.offered_rate, 2), flt(expected_rate, 2)
				),
				_("Preview again to accept the current offer."),
			)
		]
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
		result["offered_rate"] = flt(
			tender.offered_rate
		)  # send back as expected_rate when committing (0: none yet)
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
	tender.flags.via_tendering = True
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
MAX_EXPIRY_HOURS = 24 * 30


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
	tender, load = _tender(tender_name, "read")  # the counter changes the tender, not the load
	result = _result(dry_run=bool(dry_run), tender=tender.name, load=load.name, margin=None, warnings=[])
	errors = _check_open(tender) or _currency_errors(tender, load)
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
	try:
		# An ISO time with an offset is that moment; without one it is system time.
		expiry_at = to_system(expiry, get_system_timezone()) if expiry else None
	except ValueError, TypeError, LocalTimeError:
		expiry_at = None
		errors = errors or [
			error("INVALID_EXPIRY", _("Give the new expiry as a date and time, like 2027-01-05 14:00."))
		]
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
	tender.flags.via_tendering = True
	tender.save()
	result["ok"] = True
	return result


def cancel_tender(tender_name: str, reason: str | None = None, *, dry_run: bool = True) -> dict:
	tender, _load_doc = _tender(tender_name)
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
	tender.flags.via_tendering = True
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
	# The other open offers for this load end here: a current read, so an offer committed while this request waited
	# for the load's lock is closed too.
	for other in sorted(set(_open_tenders(load.name)) - {tender.name}):
		doc = frappe.get_doc("Tender", other, for_update=True)
		doc.status = "Cancelled"
		doc.notes = "\n".join(
			filter(None, [doc.notes, _("Load covered by {0}.").format(tender.tender_number)])
		)
		doc.flags.via_tendering = True
		doc.save()


def expire_pending() -> int:
	"""Scheduler: Pending tenders past their expiry become Expired; a load left with no open tender goes back to
	Planning through the lifecycle (G2). Each load is locked before its tenders, as the tender actions do."""
	rows = frappe.get_all(
		"Tender",
		filters={"status": "Pending", "expiry_datetime": ["<", now_datetime()]},
		fields=["name", "load_order"],
	)
	by_load: dict[str, list[str]] = {}
	for row in rows:
		by_load.setdefault(row.load_order, []).append(row.name)
	expired = 0
	for load in sorted(by_load):
		frappe.db.get_value("Load Order", load, "name", for_update=True)
		for name in sorted(by_load[load]):
			doc = frappe.get_doc("Tender", name, for_update=True)
			if doc.status != "Pending" or get_datetime(doc.expiry_datetime) >= now_datetime():
				continue  # answered or countered to a later expiry while the scheduler waited for the lock
			doc.status = "Expired"
			doc.flags.via_tendering = True
			doc.save()  # the scheduler runs as Administrator
			expired += 1
		moved = _back_to_planning(load)
		if moved and not moved["ok"]:
			# The tender has expired either way; the load waits in Tendering and says why (brief 0034).
			frappe.get_doc("Load Order", load).add_comment(
				"Comment",
				_("Tenders expired, but the load stays in Tendering: {0}").format(
					moved["errors"][0]["message"]
				),
			)
	return expired


def resolve_tender(ref: str | None) -> str | None:
	"""A Tender ID from its ID or its tender number (people and agents quote the number)."""
	if not ref or frappe.db.exists("Tender", ref):
		return ref
	return frappe.db.get_value("Tender", {"tender_number": ref}, "name") or ref


def _tender(name: str, ptype: str = "write"):
	"""The tender and its load, locked in that order (load, then tender). Returns (tender, load)."""
	if not frappe.db.exists("Tender", name):
		raise frappe.DoesNotExistError(_("Tender {0} not found").format(name))
	if not frappe.has_permission("Tender", "write", name):
		raise frappe.PermissionError(_("Not permitted to change Tender {0}").format(name))
	load = _load(frappe.db.get_value("Tender", name, "load_order"), ptype)
	return frappe.get_doc("Tender", name, for_update=True), load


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


def _currency_errors(tender, load) -> list[dict]:
	"""An offer is in the currency the load had when it was sent; a load changed to another currency since can't take
	it as is (Vecto doesn't convert)."""
	if tender.currency and load.currency and tender.currency != load.currency:
		return [
			error(
				"CURRENCY_CHANGED",
				_("This offer is in {0}, but {1} is now in {2}.").format(
					tender.currency, load.load_number, load.currency
				),
				_("Cancel this tender and send a new one in {0}.").format(load.currency),
			)
		]
	return []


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
	# Current reads under the load's lock: two requests closing the load's last two offers each see the other's.
	if category_of(frappe.db.get_value("Load Order", load_name, "status", for_update=True)) != "Tendering":
		return None
	if _open_tenders(load_name):
		return None
	moved = move_to_category(load_name, "Planning", source="System")
	if strict and not moved["ok"]:
		frappe.throw(moved["errors"][0]["message"], frappe.ValidationError)
	return moved


def _open_tenders(load_name: str) -> list[str]:
	"""The load's open tenders, as committed now. A locking read on the load's own tenders, taken after the load's
	row lock that every tender action takes first. It may briefly hold up a tender insert for a load whose id sorts
	next (a gap lock), but can't deadlock with it: nothing here then waits on that other load."""
	tender = frappe.qb.DocType("Tender")
	return (
		frappe.qb.from_(tender)
		.select(tender.name)
		.where((tender.load_order == load_name) & tender.status.isin(OPEN))
		.for_update()
		.run(pluck=True)
	)


def _planning_refusal(load_name: str, closing: str) -> list[dict]:
	"""Errors when closing tender `closing` would leave the load with no open offer and a transition rule refuses the
	move back to Planning (brief 0034); checked before anything is written."""
	if category_of(frappe.db.get_value("Load Order", load_name, "status")) != "Tendering":
		return []
	if frappe.db.exists("Tender", {"load_order": load_name, "status": ["in", OPEN], "name": ["!=", closing]}):
		return []
	return move_to_category(load_name, "Planning", source="System", dry_run=True)["errors"]
