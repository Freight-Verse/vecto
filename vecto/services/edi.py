# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""EDI (brief 0047): X12 with trading partners. A partner's 204 becomes a Shipment Order; a dispatcher answers with a
990; Vecto tells the partner where the freight is (214) and bills it (210); every functional group is acknowledged
(997) and the partner's 997s close our messages.

Vecto holds no connection to partners (decision 1): inbound X12 is posted by a connector or uploaded, outbound
messages wait Queued until a connector collects them (`outbox`) and reports them sent or failed.

Message statuses are the X12 exchange's own fixed states, not business vocabulary (DECISION_LOG 2026-12-30).
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, cstr, flt, get_datetime, now_datetime

from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.vecto_edi import x12
from vecto.vecto_edi.x12 import s204, s210, s214, s990, s997

MESSAGE = "EDI Message"
PARTNER = "EDI Partner"
ADMIN_ROLES = {"TMS Admin", "System Manager"}
RESPOND_ROLES = ADMIN_ROLES | {"Dispatcher", "Account Manager"}
CONNECTOR = "EDI Connector"
READ_SETS = {"204", "997"}  # what Vecto reads from partners
MAX_BYTES = 2 * 1024 * 1024
MAX_SETS = 200
ATTENTION = ("Needs Response", "Error", "Rejected")
CONTROL_SEQUENCES = ("EDI Interchange", "EDI Group", "EDI Transaction")
SEQUENCE_SLUG = "_control_seq"
PARTNER_FIELDS = (
	"partner_name",
	"shipper",
	"is_active",
	"usage",
	"isa_qualifier",
	"isa_id",
	"gs_id",
	"receives_204",
	"sends_990",
	"sends_214",
	"sends_210",
	"default_equipment",
	"respond_within_hours",
	"notes",
)


class EDIError(frappe.ValidationError):
	pass


# Who --------------------------------------------------------------------------------------------------------------
def _roles() -> set:
	return set(frappe.get_roles())


def can_manage() -> bool:
	return frappe.session.user == "Administrator" or bool(_roles() & ADMIN_ROLES)


def can_respond() -> bool:
	return frappe.session.user == "Administrator" or bool(_roles() & RESPOND_ROLES)


def is_connector() -> bool:
	return CONNECTOR in _roles()


def can_read() -> bool:
	return (can_respond() or is_connector()) and frappe.has_permission(MESSAGE, "read")


def _result(dry_run) -> dict:
	return {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": []}


def _refuse(result: dict, code: str, message: str, hint: str | None = None, field: str | None = None) -> dict:
	result["errors"] = [_error(code, message, hint, field=field)]
	return result


@contextmanager
def _as_system():
	"""A partner's tender acts with the authority a TMS Admin gave the partner, not the connector user's (who may only
	post X12): the order it creates or changes is made as Administrator (DECISION_LOG 2026-12-30, brief 0047
	decisions 5 and 6). Only the 204 step runs inside this."""
	user = frappe.session.user
	# set_user also resets the request's form_dict and session data: keep the caller's and put them back.
	kept = (frappe.local.session.sid, frappe.local.form_dict, frappe.local.session.data)
	frappe.set_user("Administrator")
	try:
		yield
	finally:
		frappe.set_user(user)
		frappe.local.session.sid, frappe.local.form_dict, frappe.local.session.data = kept


# Every door ---------------------------------------------------------------------------------------------------------
def check_service_write(doc) -> None:
	"""EDI Message validate: messages change only through this service, never in Desk, REST or the generic tools."""
	if not doc.flags.vecto_edi:
		frappe.throw(_("EDI Messages change only through EDI."), frappe.PermissionError)


def _save(doc) -> None:
	doc.flags.vecto_edi = True
	# The service's own record: each function checks who may act before it saves (can_respond, is_connector, …).
	doc.flags.ignore_permissions = True
	doc.insert() if doc.is_new() else doc.save()


def validate_partner(doc) -> None:
	"""EDI Partner validate: IDs as X12 carries them, and one active partner per ISA qualifier and ID."""
	doc.isa_qualifier = cstr(doc.isa_qualifier).strip().upper()
	doc.isa_id = cstr(doc.isa_id).strip().upper()
	doc.gs_id = cstr(doc.gs_id).strip().upper() or doc.isa_id
	if len(doc.isa_qualifier) != 2:
		frappe.throw(_("The ISA qualifier has two characters, like ZZ or 02."), EDIError)
	if not doc.isa_id or len(doc.isa_id) > 15:
		frappe.throw(_("The ISA ID has 1 to 15 characters."), EDIError)
	# One active partner per ISA qualifier and ID, held by a unique key (inactive ones keep no key).
	doc.identity_key = f"{doc.isa_qualifier}:{doc.isa_id}" if cint(doc.is_active) else None
	if cint(doc.respond_within_hours) < 0:
		frappe.throw(_("Respond Within can't be negative."), EDIError)
	if cint(doc.is_active):
		other = frappe.db.get_value(
			PARTNER,
			{
				"isa_qualifier": doc.isa_qualifier,
				"isa_id": doc.isa_id,
				"is_active": 1,
				"name": ("!=", doc.name or ""),
			},
			"partner_name",
		)
		if other:
			frappe.throw(
				_("{0} already uses ISA {1} {2}.").format(other, doc.isa_qualifier, doc.isa_id), EDIError
			)


# Settings and control numbers ---------------------------------------------------------------------------------------
def ensure_sequences() -> None:
	"""Control number sequences (install and migrate: CREATE SEQUENCE is DDL and commits)."""
	from frappe.database.sequence import create_sequence

	for name in CONTROL_SEQUENCES:
		create_sequence(name, slug=SEQUENCE_SLUG, check_not_exists=True, start_value=1)
	if not frappe.db.has_index("tabEDI Message", "edi_message_tender"):
		frappe.db.add_unique(MESSAGE, ["tender_key"], constraint_name="edi_message_tender")
	if not frappe.db.has_index("tabEDI Message", "edi_message_control"):
		# Only one message per partner, direction and control numbers: the same interchange posted twice at once
		# can't create two orders.
		frappe.db.add_unique(
			MESSAGE,
			["partner", "direction", "isa_control", "gs_control", "st_control"],
			constraint_name="edi_message_control",
		)


def _next(name: str) -> int:
	from frappe.database.sequence import get_next_val

	return cint(get_next_val(name, slug=SEQUENCE_SLUG))


def ours() -> dict:
	s = frappe.get_cached_doc("TMS Settings")
	isa_id = cstr(s.get("edi_isa_id")).strip().upper()
	return {
		"qualifier": cstr(s.get("edi_isa_qualifier")).strip().upper() or "ZZ",
		"isa_id": isa_id,
		"gs_id": cstr(s.get("edi_gs_id")).strip().upper() or isa_id,
		"scac": cstr(s.get("edi_scac")).strip().upper(),
	}


def _missing_settings() -> str | None:
	me = ours()
	if not me["isa_id"] or not me["scac"]:
		return _("Set Our ISA ID and Our SCAC in Settings → EDI.")
	return None


# Receiving ----------------------------------------------------------------------------------------------------------
def receive(raw: str, *, channel: str = "API", dry_run: bool = True) -> dict:
	"""Take an interchange from a partner. Each transaction set becomes a message; a 204 creates its Shipment Order
	and a 997 closes ours. Every functional group but a 997 gets a 997 back. The same interchange again creates
	nothing and returns the first messages (`duplicate`). Codes: NOT_PERMITTED, NOT_SET_UP, TOO_LARGE, INVALID,
	UNKNOWN_PARTNER, NOT_FOR_US, WRONG_USAGE."""
	result = _result(dry_run)
	if not (can_manage() or is_connector()):
		return _refuse(result, "NOT_PERMITTED", _("Only a TMS Admin or an EDI connector can post X12."))
	missing = _missing_settings()
	if missing:
		return _refuse(result, "NOT_SET_UP", missing, _("The partner resends once it's set."))
	text = cstr(raw)
	if len(text.encode()) > MAX_BYTES:
		return _refuse(
			result, "TOO_LARGE", _("The interchange is over 2 MB."), _("Send it in smaller interchanges.")
		)
	try:
		ic = x12.parse(text)
	except x12.X12Error as e:
		return _refuse(result, "INVALID", str(e))
	partner = _partner_for(ic.sender)
	if not partner:
		return _refuse(
			result,
			"UNKNOWN_PARTNER",
			_("No active trading partner sends as ISA {0} {1}.").format(*ic.sender),
			_("Add the partner in EDI → Trading Partners."),
		)
	me = ours()
	if (ic.receiver[0].upper(), ic.receiver[1].upper()) != (me["qualifier"], me["isa_id"]):
		return _refuse(
			result,
			"NOT_FOR_US",
			_("The interchange is addressed to {0} {1}, not {2} {3}.").format(
				ic.receiver[0], ic.receiver[1], me["qualifier"], me["isa_id"]
			),
		)
	wrong = _usage_problem(ic, partner)
	if wrong:
		return _refuse(
			result, "WRONG_USAGE", wrong, _("Ask the partner to resend it, or change the partner's Usage.")
		)
	sets = [(g, t) for g in ic.groups for t in g.transactions]
	seen, twice = set(), None
	for g, t in sets:
		if (g.control, t.control) in seen:
			twice = (g.control, t.control)
		seen.add((g.control, t.control))
	if twice:
		return _refuse(
			result,
			"INVALID",
			_("ST control {1} appears twice in group {0}.").format(*twice),
			_("Ask the partner to resend it with a control number per set."),
		)
	if not sets:
		return _refuse(result, "INVALID", _("The interchange holds no transaction set."))
	if len(sets) > MAX_SETS:
		return _refuse(
			result,
			"TOO_LARGE",
			_("The interchange holds {0} transaction sets; Vecto takes up to {1}.").format(
				len(sets), MAX_SETS
			),
			_("Send it in smaller interchanges."),
		)
	earlier = _received(partner.name, ic.control)
	if earlier:
		result.update(ok=True, duplicate=True, messages=[shape(m) for m in earlier])
		result["preview"] = preview(
			changes=[],
			notifications=[
				_("ISA {0} from {1} was received before: nothing new.").format(
					ic.control, partner.partner_name
				)
			],
		)
		return result
	notes = []
	for _g, t in sets:
		if t.set_id not in READ_SETS:
			notes.append(
				_("{0} {1}: Vecto doesn't read this set; the 997 rejects it.").format(t.set_id, t.control)
			)
		else:
			notes.append(_("{0} {1} from {2}.").format(t.set_id, t.control, partner.partner_name))
	if any(g.gs.get(1) != "FA" for g in ic.groups):
		notes.append(_("A 997 goes back to {0}.").format(partner.partner_name))
	result["preview"] = preview(changes=[], notifications=notes)
	if dry_run:
		result["ok"] = True
		return result
	messages = []
	frappe.db.savepoint("vecto_edi_receive")
	try:
		for g, t in sets:
			msg = frappe.new_doc(MESSAGE)
			msg.update(
				{
					"partner": partner.name,
					"direction": "In",
					"x12_set": t.set_id if t.set_id in READ_SETS else None,
					"status": "Received",
					"channel": channel if channel in ("API", "Upload", "Connector") else "API",
					# The interchange is kept once, on its first message; the others read it there (raw_of).
					"raw": text if not messages else None,
					"isa_control": ic.control,
					"gs_control": g.control,
					"st_control": t.control,
					"error": "\n".join(e["message"] for e in ic.errors) or None,
				}
			)
			if t.set_id not in READ_SETS:
				# Kept so the same interchange again is a duplicate, and the list shows what came.
				msg.status = "Error"
				msg.error = _("Vecto doesn't read {0} transaction sets; the 997 rejects it.").format(t.set_id)
			elif ic.errors:
				msg.status = "Error"
				msg.checks = json.dumps(
					[{"name": "envelope", "ok": False, "text": "; ".join(e["message"] for e in ic.errors)}]
				)
			_save(msg)
			messages.append(msg)
	except frappe.UniqueValidationError:
		# The same interchange committed by another request while this one parsed: that one answers it.
		frappe.db.rollback(save_point="vecto_edi_receive")
		frappe.clear_last_message()
		earlier = _received(partner.name, ic.control)
		if not earlier:
			return _refuse(
				result, "INVALID", _("The interchange repeats a control number; nothing was kept.")
			)
		result.update(ok=True, duplicate=True, messages=[shape(m) for m in earlier])
		return result
	for msg in messages:
		if msg.status == "Error" or not msg.x12_set:
			continue
		tx = _transaction(ic, msg)
		if msg.x12_set == "204":
			_process_204(msg, partner, tx, ic)
		else:
			_process_997(msg, partner, tx)
	_acknowledge(ic, partner, messages)
	result.update(ok=True, duplicate=False, messages=[shape(m) for m in messages])
	return result


def _usage_problem(ic: x12.Interchange, partner) -> str | None:
	"""ISA15 is P or T, and matches the partner's Usage: a test file never changes a real order, nor a production one
	lands on a test partner."""
	flag = cstr(ic.isa.get(15)).strip().upper()
	if flag not in ("P", "T"):
		return _("ISA15 is {0}: Vecto takes only P (production) or T (test).").format(flag or "empty")
	usage = "Test" if flag == "T" else "Production"
	if usage != (partner.usage or "Production"):
		return _("The interchange is marked {0} (ISA15), but {1} is set up for {2}.").format(
			usage, partner.partner_name, partner.usage or "Production"
		)
	return None


def raw_of(msg) -> str:
	"""A message's X12: its own, or for a received set the interchange stored on that interchange's first message."""
	if msg.raw or msg.direction != "In":
		return cstr(msg.raw)
	return cstr(
		frappe.db.get_value(
			MESSAGE,
			{"partner": msg.partner, "direction": "In", "isa_control": msg.isa_control, "raw": ("is", "set")},
			"raw",
		)
	)


def _partner_changed(ic: x12.Interchange, partner) -> tuple[str, str] | None:
	"""The partner may have changed since its 204 came: it must still be active, send as that ISA ID and have the same
	usage, or a test tender gets a production answer or another recipient gets the shipment. (code, message)."""
	if not cint(partner.is_active) or (partner.isa_qualifier, partner.isa_id) != tuple(
		x.upper() for x in ic.sender
	):
		return "NOT_SET_UP", _("{0} is inactive or no longer sends as this ISA ID.").format(
			partner.partner_name
		)
	wrong = _usage_problem(ic, partner)
	return ("WRONG_USAGE", wrong) if wrong else None


def _partner_for(sender: tuple[str, str]):
	name = frappe.db.get_value(
		PARTNER, {"isa_qualifier": sender[0].upper(), "isa_id": sender[1].upper(), "is_active": 1}, "name"
	)
	return frappe.get_doc(PARTNER, name) if name else None


def _received(partner: str, isa_control: str) -> list:
	names = frappe.get_all(
		MESSAGE,
		filters={"partner": partner, "direction": "In", "isa_control": isa_control},
		pluck="name",
		order_by="creation asc",
	)
	return [frappe.get_doc(MESSAGE, n) for n in names]


def _transaction(ic: x12.Interchange, msg):
	for g in ic.groups:
		if g.control != msg.gs_control:
			continue
		for t in g.transactions:
			if t.control == msg.st_control:
				return t
	return None


def _check(name: str, ok: bool, text: str) -> dict:
	return {"name": name, "ok": bool(ok), "text": text}


def _process_204(msg, partner, tx, ic) -> None:
	"""Read a 204 and create, change or cancel its Shipment Order. A 204 that fails a check creates nothing; it waits
	in Error for Reprocess (board 93)."""
	data = s204.read(tx)
	msg.shipment_id = data["shipment_id"]
	checks = [_check("envelope", True, _("ISA {0} is new · 997 queued").format(ic.control))]
	problems = list(data["problems"])
	if not cint(partner.receives_204):
		problems.append(
			{"field": "partner", "message": _("{0} isn't set to send 204s.").format(partner.partner_name)}
		)
	if not data["purpose"]:
		problems.append({"field": "purpose", "message": _("The 204 has no purpose (B2A).")})
	elif data["purpose"] not in ("Original", "Change", "Replace", "Cancel"):
		problems.append(
			{
				"field": "purpose",
				"message": _("Vecto doesn't handle B2A purpose {0}.").format(data["purpose"]),
			}
		)
	problems += _allocate_totals(data)
	problems += _weight_problems(data)
	stops, matched = _match_stops(data["stops"], partner)
	problems += _to_facility_clock(stops)
	address_problems = [p for p in problems if p["field"] == "address"] + [
		{"field": "address", "message": s["problem"]} for s in stops if s.get("problem")
	]
	checks.append(
		_check(
			"addresses",
			not address_problems,
			"; ".join(p["message"] for p in address_problems)
			+ (
				_(" Fix the facility or ask {0} to resend.").format(partner.partner_name)
				if address_problems
				else ""
			)
			if address_problems
			else _("All stops matched to TMS Locations"),
		)
	)
	existing = _order_for(partner.name, data["shipment_id"], exclude=msg.name)
	purpose = data["purpose"]
	duplicate = purpose == "Original" and existing
	checks.append(
		_check(
			"duplicate",
			not duplicate,
			_("An earlier 204 already made {0}.").format(_order_number(existing))
			if duplicate
			else _("No earlier 204 for {0}").format(data["shipment_id"] or "—"),
		)
	)
	other = [p for p in problems if p["field"] != "address"]
	checks.append(
		_check(
			"required",
			not other,
			"; ".join(p["message"] for p in other) if other else _("Weight, dates and references present"),
		)
	)
	msg.parsed = json.dumps(_parsed_fields(data, partner, stops, matched))
	msg.checks = json.dumps(checks)
	failed = [c for c in checks if not c["ok"]]
	if failed:
		msg.status = "Error"
		msg.error = "; ".join(c["text"] for c in failed)
		_save(msg)
		return
	if (partner.usage or "Production") == "Test":
		# A test tender is read, checked and answered (997, 990) so the partner can certify the exchange, but it never
		# creates, changes or cancels a Shipment Order (maintainer, 2026-12-30).
		checks.append(_check("order", True, _("Test interchange: no Shipment Order is made.")))
		msg.checks = json.dumps(checks)
		msg.error = None
		if purpose != "Original":
			_close_earlier(msg)
		_wait_or_close(msg, partner, purpose)
		return
	if purpose == "Cancel":
		outcome = _cancel_order(existing, data["shipment_id"])
	elif purpose in ("Change", "Replace") and existing:
		outcome = _change_order(existing, data, partner, stops)
	elif purpose in ("Change", "Replace"):
		outcome = {"ok": False, "error": _("No earlier 204 for {0} to change.").format(data["shipment_id"])}
	else:
		claim = _claim_tender(msg, partner)
		outcome = claim or _create_order(data, partner, stops)
	if not outcome["ok"]:
		msg.status = "Error"
		msg.tender_key = None
		msg.error = outcome["error"]
		checks.append(_check("order", False, outcome["error"]))
		msg.checks = json.dumps(checks)
		_save(msg)
		return
	msg.shipment_order = outcome.get("order") or existing
	msg.error = None
	if purpose != "Original":
		_close_earlier(msg)
	_wait_or_close(msg, partner, purpose)


def _wait_or_close(msg, partner, purpose: str) -> None:
	"""A cancel needs no answer; any other 204 waits for its 990 within the partner's hours."""
	if purpose == "Cancel":
		msg.status = "Parsed"
	else:
		msg.status = "Needs Response"
		msg.due_at = add_to_date(now_datetime(), hours=cint(partner.respond_within_hours) or 0)
	_save(msg)


def _allocate_totals(data: dict) -> list[dict]:
	"""AT8 gives the tender's weight and pieces (or, without AT8, the pickups' S5s do); the order counts them per
	delivery. With one delivery they are its; with several and none given per stop, Vecto can't share them out, so
	the tender waits in Error rather than making an order with nothing on it."""
	deliveries = [s for s in data["stops"] if s.get("stop_type") == "Delivery"]
	pickups = [s for s in data["stops"] if s.get("stop_type") == "Pickup"]
	problems = []
	for field in ("weight", "pieces"):
		total, source, unit = flt(data[field]), "AT8", data["weight_unit"]
		if not total:
			total, source = flt(sum(flt(s.get(field)) for s in pickups), 3), _("the pickups")
			unit = next(
				(s.get("weight_unit") for s in pickups if flt(s.get("weight")) and s.get("weight_unit")), ""
			)
			unit = unit or data["weight_unit"]
		if not total or not deliveries:
			continue
		given = flt(sum(flt(s.get(field)) for s in deliveries), 3)
		if not given and len(deliveries) == 1:
			deliveries[0][field] = total
			if field == "weight":
				deliveries[0]["weight_unit"] = deliveries[0].get("weight_unit") or unit
		elif not given:
			problems.append(
				{
					"field": field,
					"message": _("{0} give the total {1} but no delivery says its share (S5).").format(
						source, _(field)
					),
				}
			)
		elif given != flt(total, 3):
			problems.append(
				{
					"field": field,
					"message": _("The deliveries add up to {0} {1}; {2} say {3}.").format(
						f"{given:g}", _(field), source, f"{total:g}"
					),
				}
			)
	return problems


def _weighted_units(data: dict) -> set:
	"""The unit of every weight the tender gives: AT8's, and each stop's (or AT8's when the stop names none)."""
	units = {data["weight_unit"]} if data["weight"] else set()
	for s in data["stops"]:
		if flt(s.get("weight")):
			units.add(s.get("weight_unit") or data["weight_unit"])
	return units


def _tender_unit(data: dict) -> str:
	"""The one unit the tender's weights use (_weight_problems has checked there is one), else none."""
	units = _weighted_units(data)
	return next(iter(units)) if len(units) == 1 else ""


def _weight_problems(data: dict) -> list[dict]:
	"""Weight and its unit stay together (AGENTS.md): one known unit for the whole tender, or it waits in Error."""
	units = _weighted_units(data)
	if "" in units or None in units:
		return [{"field": "weight", "message": _("A weight has no unit Vecto knows (L or K).")}]
	missing = [u for u in units if u and not frappe.db.exists("UOM", u)]
	if missing:
		return [{"field": "weight", "message": _("The unit {0} isn't set up as a UOM.").format(missing[0])}]
	if len(units) > 1:
		return [
			{
				"field": "weight",
				"message": _("Weights come in more than one unit ({0}).").format(", ".join(sorted(units))),
			}
		]
	return []


def _close_earlier(msg) -> None:
	"""A change or cancel supersedes the earlier 204s for the shipment still waiting for a 990: they can't be answered
	any more."""
	for name in frappe.get_all(
		MESSAGE,
		filters={
			"partner": msg.partner,
			"direction": "In",
			"x12_set": "204",
			"shipment_id": msg.shipment_id,
			"status": "Needs Response",
			"name": ("!=", msg.name),
		},
		pluck="name",
	):
		old = frappe.get_doc(MESSAGE, name)
		old.status = "Parsed"
		old.due_at = None
		old.error = _("Superseded by {0}.").format(msg.message_number)
		_save(old)


def _instant(value: str, stop: dict):
	"""A stop time as a moment, to compare: with its offset if it has one, else on the facility's clock."""
	from datetime import datetime
	from zoneinfo import ZoneInfo

	at = datetime.fromisoformat(value)
	if at.tzinfo is None:
		zone = (
			stop.get("location") and frappe.db.get_value("TMS Location", stop["location"], "time_zone")
		) or (frappe.utils.get_system_timezone())
		at = at.replace(tzinfo=ZoneInfo(zone))
	return at


def _to_facility_clock(stops: list[dict]) -> list[dict]:
	"""Times the partner gave in another zone (G62-05) as the facility's wall clock, which the order stores."""
	from datetime import datetime, timedelta, timezone
	from zoneinfo import ZoneInfo

	problems = []
	for s in stops:
		for key in ("start", "end"):
			source = s.pop(f"{key}_zone", None)
			if not source or not s.get(key):
				continue
			if not s.get("location"):
				continue  # unmatched: already a problem
			zone = (
				frappe.db.get_value("TMS Location", s["location"], "time_zone")
				or frappe.utils.get_system_timezone()
			)
			if source[0] in "+-":
				sign = -1 if source[0] == "-" else 1
				hours, minutes = source[1:].split(":")
				tz = timezone(sign * timedelta(hours=int(hours), minutes=int(minutes)))
			else:
				tz = ZoneInfo(source)
			at = datetime.strptime(s[key], "%Y-%m-%d %H:%M:%S").replace(tzinfo=tz)
			if isinstance(tz, ZoneInfo) and at.utcoffset() != at.replace(fold=1).utcoffset():
				# CT, ET… name a region: its repeated or skipped hour names no single moment (as with LT).
				problems.append(
					{
						"field": "stops",
						"message": _(
							"Stop {0}: {1} {2} happens twice or never in {3} (clocks change)."
						).format(s["sequence"], s[key], source, source),
					}
				)
				continue
			# Kept with its UTC offset: in the hour that repeats when clocks go back, the wall clock alone names
			# two moments, and the order's save would refuse it.
			s[key] = at.astimezone(ZoneInfo(zone)).isoformat(sep=" ")
		if s.get("end") and s.get("start") and _instant(s["end"], s) < _instant(s["start"], s):
			problems.append(
				{
					"field": "stops",
					"message": _("Stop {0}: the window ends before it starts.").format(s["sequence"]),
				}
			)
	return problems


def _norm_zip(value) -> str:
	return cstr(value).replace(" ", "").replace("-", "").upper()


def _match_stops(stops: list[dict], partner) -> tuple[list[dict], int]:
	"""Each stop's TMS Location: the same ZIP (first five digits) and the same name or street. Never a new facility:
	no match, or more than one, is a problem to fix (board 93)."""
	out, matched = [], 0
	for s in stops:
		s = dict(s)
		zip_code = cstr(s.get("zip")).strip()
		if not s204.ZIP.match(zip_code):
			out.append(s)  # read() already reported the ZIP
			continue
		us = zip_code[:5].isdigit()
		# US: the first five digits. Canada: the whole postal code, with or without its space on either side.
		key = zip_code[:5] if us else _norm_zip(zip_code)
		rows = frappe.get_all(
			"TMS Location",
			filters={"zip_code": ("like", f"{key if us else key[:3]}%")},
			fields=["name", "location_name", "address_line_1", "zip_code", "shipper", "city", "state"],
		)
		if not us:
			rows = [row for row in rows if _norm_zip(row.zip_code) == key]
		name, street = cstr(s.get("name")).strip().lower(), cstr(s.get("street")).strip().lower()
		hits = [
			r
			for r in rows
			if (name and cstr(r.location_name).strip().lower() == name)
			or (street and cstr(r.address_line_1).strip().lower() == street)
		]
		if len(hits) > 1:
			own = [r for r in hits if r.shipper == partner.shipper]
			hits = own if len(own) == 1 else hits
		if len(hits) == 1:
			s["location"] = hits[0].name
			s["location_title"] = hits[0].location_name
			matched += 1
		elif hits:
			s["problem"] = _("Stop {0}: {1} matches {2} facilities.").format(
				s["sequence"], s["name"] or zip_code, len(hits)
			)
		else:
			s["problem"] = _("Stop {0}: no facility named {1} at ZIP {2}.").format(
				s["sequence"], s["name"] or s["street"] or "—", zip_code
			)
		out.append(s)
	return out, matched


def _parsed_fields(data: dict, partner, stops: list[dict], matched: int) -> list[dict]:
	"""What board 91 shows under Parsed Into Vecto: [{key, label, value, ref}]. Labels are translated when read."""
	rows = [
		{"key": "shipment_id", "label": "Shipment ID", "value": data["shipment_id"], "ref": "B2"},
		{"key": "purpose", "label": "Purpose", "value": data["purpose"], "ref": "B2A"},
		{"key": "customer", "label": "Customer", "value": _shipper_title(partner.shipper), "ref": "ISA06"},
		{"key": "po", "label": "Customer PO", "value": data["po"], "ref": "L11"},
	]
	for s in stops:
		place = s.get("location_title") or s.get("name") or "—"
		where = ", ".join(x for x in (s.get("city"), s.get("state")) if x)
		value = " · ".join(
			x
			for x in (
				f"{place} · {where} {s.get('zip') or ''}".strip(),
				(s.get("start") or "")[:16],
				_weight_text(s.get("weight"), s.get("weight_unit")),
			)
			if x
		)
		rows.append(
			{
				"key": f"stop_{s['sequence']}",
				"label": s["stop_type"] or "Stop",
				"value": value,
				"ref": s["ref"],
			}
		)
	rows.append(
		{
			"key": "weight",
			"label": "Weight · Pieces",
			"value": " · ".join(
				x
				for x in (
					_weight_text(data["weight"], data["weight_unit"]),
					f"{int(data['pieces'])}" if data["pieces"] else "",
				)
				if x
			),
			"ref": "AT8",
		}
	)
	rows.append({"key": "payment", "label": "Payment", "value": data["payment"], "ref": "B2"})
	rows.append(
		{
			"key": "equipment",
			"label": "Equipment",
			"value": _("{0} (from partner default)").format(partner.default_equipment)
			if partner.default_equipment
			else "",
			"ref": "",
		}
	)
	rows.append(
		{
			"key": "facilities",
			"label": "Facilities Matched",
			"value": _("{0} of {1}").format(matched, len(stops)),
			"ref": "N1/N4",
		}
	)
	return rows


def _weight_text(value, unit) -> str:
	if not value:
		return ""
	return f"{flt(value):,.0f} {'lb' if unit == 'Pound' else 'kg' if unit == 'Kg' else ''}".strip()


def _shipper_title(shipper: str | None) -> str:
	return cstr(frappe.db.get_value("Shipper", shipper, "shipper_name")) if shipper else ""


def _order_for(partner: str, shipment_id: str, exclude: str | None = None) -> str | None:
	"""The Shipment Order an earlier 204 with this shipment ID made, if any."""
	if not shipment_id:
		return None
	rows = frappe.get_all(
		MESSAGE,
		filters={
			"partner": partner,
			"direction": "In",
			"x12_set": "204",
			"shipment_id": shipment_id,
			"shipment_order": ("is", "set"),
			"name": ("!=", exclude or ""),
		},
		pluck="shipment_order",
		order_by="creation desc",
		limit=1,
	)
	return rows[0] if rows else None


def _order_number(order: str | None) -> str:
	return cstr(frappe.db.get_value("Shipment Order", order, "shipment_number")) if order else ""


def _order_values(data: dict, partner, stops: list[dict]) -> dict:
	unit = _tender_unit(data)
	values = {
		"shipper": partner.shipper,
		"customer_po": data["po"] or data["shipment_id"],
		"equipment_type": partner.default_equipment or None,
		"weight_uom": unit or None,  # checked by _weight_problems
		"stops": [
			{
				"stop_type": s["stop_type"],
				"location": s["location"],
				"window_start": s["start"],
				"window_end": s["end"],
				"weight": s.get("weight") or 0,
				"pieces": s.get("pieces") or 0,
				"reference": s.get("reference") or None,
			}
			for s in sorted(stops, key=lambda s: cint(s["sequence"]))
		],
	}
	if data["commodity"] and frappe.db.exists("Commodity", data["commodity"]):
		values["commodity"] = data["commodity"]
	return {k: v for k, v in values.items() if v is not None}


def _first_error(result: dict) -> str:
	errors = result.get("errors") or []
	return cstr(errors[0].get("message")) if errors else _("The Shipment Order couldn't be saved.")


def _claim_tender(msg, partner) -> dict | None:
	"""One order per partner and shipment ID, held by a unique key on the message that makes it: two originals at the
	same time can't both create one. None when this message holds it; else the outcome to report."""
	msg.tender_key = f"{partner.name}:{msg.shipment_id}"
	frappe.db.savepoint("vecto_edi_tender")
	try:
		_save(msg)
	except frappe.UniqueValidationError:
		frappe.db.rollback(save_point="vecto_edi_tender")
		frappe.clear_last_message()
		msg.tender_key = None
		return {
			"ok": False,
			"error": _("An earlier 204 for {0} already made its order.").format(msg.shipment_id),
		}
	return None


def _create_order(data: dict, partner, stops: list[dict]) -> dict:
	from vecto.services import shipment_order

	values = _order_values(data, partner, stops)
	with _as_system():
		out = shipment_order.save(None, values, dry_run=False, source="EDI 204")
	if not out["ok"]:
		return {"ok": False, "error": _first_error(out)}
	return {"ok": True, "order": out["order"]["name"]}


def _change_order(order: str, data: dict, partner, stops: list[dict]) -> dict:
	from vecto.services import shipment_order

	values = _order_values(data, partner, stops)
	values.pop("shipper", None)
	with _as_system():
		if cint(frappe.db.get_value("Shipment Order", order, "loads_count")):
			return {
				"ok": False,
				"error": _("{0} is already split into loads: change it in Vecto.").format(
					_order_number(order)
				),
			}
		out = shipment_order.save(order, values, dry_run=False)
	if not out["ok"] and (out.get("errors") or [{}])[0].get("code") != "NO_CHANGE":
		return {"ok": False, "error": _first_error(out)}
	return {"ok": True, "order": order}


def _cancel_order(order: str | None, shipment_id: str) -> dict:
	from vecto.services import shipment_order

	if not order:
		return {"ok": False, "error": _("No earlier 204 for {0} to cancel.").format(shipment_id)}
	with _as_system():
		out = shipment_order.cancel(order, reason=_("Cancelled by the customer's 204."), dry_run=False)
	if not out["ok"]:
		return {"ok": False, "error": _first_error(out)}
	return {"ok": True, "order": order}


def _process_997(msg, partner, tx) -> None:
	"""The partner's 997: our messages in the group it answers become Acknowledged, or Rejected."""
	data = s997.read(tx)
	msg.parsed = json.dumps(
		[
			{"key": "group", "label": "Group", "value": data["group_control"], "ref": "AK1"},
			{"key": "result", "label": "Result", "value": data["group"], "ref": "AK9"},
		]
	)
	answered_set = s997.set_for(data["functional_id"])
	ours_ = frappe.get_all(
		MESSAGE,
		filters={
			"partner": partner.name,
			"direction": "Out",
			"gs_control": data["group_control"],
			"x12_set": answered_set or "",
		},
		fields=["name", "st_control", "status"],
	)
	if data["sets"]:
		ours_ = [
			row
			for row in ours_
			if row.st_control in data["sets"] and data["set_ids"].get(row.st_control) == answered_set
		]
	problem = None
	unsent = [row for row in ours_ if row.status not in ("Sent", "Acknowledged", "Rejected")]
	if set(data["set_ids"]) - set(data["sets"]):
		problem = _("An AK2 in the 997 has no AK5.")
	elif not answered_set:
		problem = _("The 997 answers functional group {0}, which Vecto doesn't send.").format(
			data["functional_id"] or "—"
		)
	elif not ours_:
		problem = _("No {0} of ours has group control {1}.").format(answered_set, data["group_control"])
	elif unsent:
		# The connector sent it and the 997 came before its mark_sent: the 997 waits, and mark_sent applies it.
		msg.status = "Received"
		msg.error = _("Waits for {0} to be reported sent.").format(answered_set)
		_save(msg)
		return
	elif data["group"] not in ("A", "E", "P", "R") or any(
		code not in ("A", "E", "R", "M", "W", "X") for code in data["sets"].values()
	):
		problem = _("The 997 has no valid result (AK9 or AK5).")
	if problem:
		msg.status = "Error"
		msg.error = problem
		_save(msg)
		return
	for row in ours_:
		# The set's own AK5, else the group's AK9; A and E (accepted with errors) accept it.
		code = data["sets"].get(row.st_control) or data["group"]
		out = frappe.get_doc(MESSAGE, row.name)
		if code in ("A", "E"):
			out.status = "Acknowledged"
			out.ack_status = "997 received"
		else:
			out.status = "Rejected"
			out.ack_status = "Rejected by 997"
			out.error = _("{0}'s 997 rejected it ({1}).").format(partner.partner_name, code or "R")
		_save(out)
	msg.replies_to = ours_[0].name
	msg.status = "Parsed"
	_save(msg)


def _acknowledge(ic: x12.Interchange, partner, messages: list) -> None:
	"""One 997 per functional group that isn't itself a 997: sets with envelope errors or that Vecto doesn't read are
	rejected (AK5 R); business checks (an unknown address) don't reject the syntax (board 93: "997 sent")."""
	for g in ic.groups:
		if g.gs.get(1) == "FA":
			continue
		mine = [m for m in messages if m.gs_control == g.control]
		rejected = {t.control for t in g.transactions if t.set_id not in READ_SETS}
		if ic.errors:
			rejected |= {t.control for t in g.transactions}
		body = s997.build(g, rejected)
		_outbound(partner, "997", body, replies_to=mine[0].name if mine else None)
		for m in mine:
			m.ack_status = "997 queued"
			_save(m)


# Outbound -----------------------------------------------------------------------------------------------------------
def _outbound(partner, set_id: str, body: list[list], **links):
	"""A Queued message with its envelope and fresh control numbers. Without our ISA ID and SCAC it waits in Error,
	so the EDI list shows what to set."""
	msg = frappe.new_doc(MESSAGE)
	msg.update(
		{
			"partner": partner.name,
			"direction": "Out",
			"x12_set": set_id,
			**{k: v for k, v in links.items() if v},
		}
	)
	missing = _missing_settings()
	if missing:
		msg.status = "Error"
		msg.error = missing
		msg.raw = "\n".join(x12.segment(*s) for s in body)
		_save(msg)
		return msg
	me = ours()
	isa, gs, st = _next("EDI Interchange"), _next("EDI Group"), (_next("EDI Transaction") - 1) % 9999 + 1
	msg.raw = x12.envelope(
		sender=(me["qualifier"], me["isa_id"]),
		receiver=(partner.isa_qualifier, partner.isa_id),
		gs_sender=me["gs_id"],
		gs_receiver=partner.gs_id or partner.isa_id,
		usage=partner.usage,
		isa_control=isa,
		gs_control=gs,
		set_id=set_id,
		transactions=[(st, body)],
		now=now_datetime(),
	)
	msg.isa_control, msg.gs_control, msg.st_control = f"{isa:09d}", str(gs), f"{st:04d}"
	msg.status = "Queued"
	msg.ack_status = None if set_id == "997" else "Waiting for 997"
	_save(msg)
	return msg


def respond(
	name: str, *, accept: bool, reason: str | None = None, modified: str | None = None, dry_run=True
) -> dict:
	"""Answer a 204 with a 990: Accept keeps the Shipment Order, Decline cancels it. Once per 204. Codes: NOT_FOUND,
	NOT_PERMITTED, RECORD_CHANGED, NOT_OPEN, ALREADY_ANSWERED, REASON_REQUIRED, NOT_SET_UP, WRONG_USAGE, plus the order's own."""
	result = _result(dry_run)
	if not can_respond():
		return _refuse(result, "NOT_PERMITTED", _("You can't answer load tenders."))
	if not frappe.db.exists(MESSAGE, name):
		return _refuse(result, "NOT_FOUND", _("EDI Message {0} not found.").format(name))
	msg = frappe.get_doc(MESSAGE, name, for_update=True)
	if not frappe.has_permission(MESSAGE, "read", msg):
		return _refuse(result, "NOT_PERMITTED", _("You can't read this message."))
	if modified and get_datetime(modified) != get_datetime(msg.modified):
		return _refuse(
			result, "RECORD_CHANGED", _("Someone changed this message since you opened it."), _("Reload.")
		)
	if msg.direction != "In" or msg.x12_set != "204" or msg.status != "Needs Response":
		return _refuse(result, "NOT_OPEN", _("{0} doesn't wait for a 990.").format(msg.message_number))
	if frappe.db.exists(MESSAGE, {"replies_to": msg.name, "x12_set": "990"}):
		return _refuse(result, "ALREADY_ANSWERED", _("{0} was answered already.").format(msg.message_number))
	if msg.shipment_order:
		from vecto.services.shipment_order import category_of

		if category_of(frappe.db.get_value("Shipment Order", msg.shipment_order, "status")) == "Cancelled":
			return _refuse(
				result, "NOT_OPEN", _("{0} is cancelled.").format(_order_number(msg.shipment_order))
			)
	reason = cstr(reason).strip()
	if not accept and not reason:
		return _refuse(result, "REASON_REQUIRED", _("Say why you decline."), field="reason")
	partner = frappe.get_doc(PARTNER, msg.partner)
	try:
		changed = _partner_changed(x12.parse(raw_of(msg)), partner)
	except x12.X12Error:
		changed = ("NOT_SET_UP", _("The 204's interchange can't be read."))
	if changed:
		return _refuse(result, *changed)
	if not cint(partner.sends_990):
		return _refuse(result, "NOT_SET_UP", _("{0} isn't set to get 990s.").format(partner.partner_name))
	missing = _missing_settings()
	if missing:
		return _refuse(result, "NOT_SET_UP", missing)
	order_number = _order_number(msg.shipment_order)
	body = s990.build(
		scac=ours()["scac"],
		shipment_id=msg.shipment_id,
		date=str(now_datetime().date()),
		accept=bool(accept),
		order_number=order_number,
		reason=reason,
	)
	changes = [field_change(MESSAGE, msg.name, "status", msg.status, "Parsed")]
	mark = realtime_mark()
	frappe.db.savepoint("vecto_edi_respond")
	if not accept and msg.shipment_order:
		from vecto.services import shipment_order

		out = shipment_order.cancel(msg.shipment_order, reason=reason, dry_run=False)
		if not out["ok"]:
			rollback_quietly("vecto_edi_respond", mark)
			result["errors"] = out["errors"]
			return result
		changes += out["preview"]["changes"]
	verb = _("Accept") if accept else _("Decline")
	result["preview"] = preview(
		changes=changes,
		notifications=[
			_("Queues a 990 ({0}) to {1}; it's marked sent when the connector sends it.").format(
				verb, partner.partner_name
			)
		],
	)
	result["x12"] = "\n".join(x12.segment(*s) for s in body)
	if dry_run:
		rollback_quietly("vecto_edi_respond", mark)
		result["ok"] = True
		return result
	answer = _outbound(partner, "990", body, replies_to=msg.name, shipment_order=msg.shipment_order)
	msg.status = "Parsed"
	_save(msg)
	result.update(ok=True, message=shape(msg), answer=shape(answer))
	return result


def reprocess(name: str, *, modified: str | None = None, dry_run=True) -> dict:
	"""Read a 204 in Error again, after its facility or the partner was fixed (board 93). Codes: NOT_FOUND,
	NOT_PERMITTED, RECORD_CHANGED, NOT_ERROR, INVALID, NOT_SET_UP, WRONG_USAGE,
	STALE."""
	result = _result(dry_run)
	if not can_respond():
		return _refuse(result, "NOT_PERMITTED", _("You can't reprocess EDI messages."))
	if not frappe.db.exists(MESSAGE, name):
		return _refuse(result, "NOT_FOUND", _("EDI Message {0} not found.").format(name))
	msg = frappe.get_doc(MESSAGE, name, for_update=True)
	if not frappe.has_permission(MESSAGE, "read", msg):
		return _refuse(result, "NOT_PERMITTED", _("You can't read this message."))
	if modified and get_datetime(modified) != get_datetime(msg.modified):
		return _refuse(
			result, "RECORD_CHANGED", _("Someone changed this message since you opened it."), _("Reload.")
		)
	if msg.direction != "In" or msg.x12_set != "204" or msg.status != "Error":
		return _refuse(result, "NOT_ERROR", _("Only a 204 in Error is reprocessed."))
	try:
		ic = x12.parse(raw_of(msg))
	except x12.X12Error as e:
		return _refuse(result, "INVALID", str(e))
	if ic.errors:
		return _refuse(
			result,
			"INVALID",
			_("The interchange itself is broken: ask {0} to resend.").format(msg.partner),
		)
	tx = _transaction(ic, msg)
	partner = frappe.get_doc(PARTNER, msg.partner)
	changed = _partner_changed(ic, partner)
	if changed:
		return _refuse(result, *changed)
	newer = frappe.get_all(
		MESSAGE,
		filters={
			"partner": msg.partner,
			"direction": "In",
			"x12_set": "204",
			"shipment_id": msg.shipment_id or s204.read(tx)["shipment_id"],
			"shipment_order": ("is", "set"),
			"creation": (">", msg.creation),
		},
		pluck="message_number",
		limit=1,
	)
	if newer and s204.read(tx)["purpose"] != "Original":
		# An older change applied now would overwrite what the newer one set.
		return _refuse(result, "STALE", _("{0} is newer and already applied.").format(newer[0]))
	mark = realtime_mark()
	frappe.db.savepoint("vecto_edi_reprocess")
	before, order_before = msg.status, msg.shipment_order
	_process_204(msg, partner, tx, ic)
	changes = [field_change(MESSAGE, msg.name, "status", before, msg.status)]
	if msg.shipment_order != order_before:
		changes.append(
			field_change(
				MESSAGE,
				msg.name,
				"shipment_order",
				_order_number(order_before) if order_before else None,
				_order_number(msg.shipment_order) if msg.shipment_order else None,
			)
		)
	result["preview"] = preview(changes=changes, notifications=[_reprocess_note(msg, partner, tx)])
	result["message"] = shape(msg)
	if dry_run:
		rollback_quietly("vecto_edi_reprocess", mark)
	result["ok"] = True
	return result


def _reprocess_note(msg, partner, tx) -> str:
	"""What reading the 204 again does to its Shipment Order, in words: the dialog says nothing else about it."""
	if msg.status == "Error":
		return _("It still stops at a check: {0}").format(msg.error or "")
	purpose = s204.read(tx)["purpose"]
	if (partner.usage or "Production") == "Test":
		if purpose == "Cancel":
			return _("A test cancel: no Shipment Order is cancelled, and it needs no 990.")
		return _("A test tender: no Shipment Order is made or changed; the 204 then waits for a test 990.")
	order = _order_number(msg.shipment_order) if msg.shipment_order else "—"
	if purpose == "Cancel":
		return _("Cancels Shipment Order {0}. A cancel needs no 990.").format(order)
	if purpose in ("Change", "Replace"):
		return _("Changes Shipment Order {0}; the 204 then waits for a 990.").format(order)
	return _("Makes Shipment Order {0}; the 204 then waits for a 990.").format(order)


# 214 and 210, from Vecto's own events ------------------------------------------------------------------------------
def _edi_partner_of_load(load_name: str, flag: str):
	"""The partner whose 204 made the load's Shipment Order, if it wants `flag` (sends_214 / sends_210)."""
	order = frappe.db.get_value("Load Order", load_name, "shipment_order")
	if not order:
		return None, None
	row = frappe.get_all(
		MESSAGE,
		filters={"direction": "In", "x12_set": "204", "shipment_order": order},
		fields=["name", "partner", "shipment_id"],
		order_by="creation desc",
		limit=1,
	)
	if not row:
		return None, None
	partner = frappe.get_doc(PARTNER, row[0].partner)
	if not cint(partner.is_active) or not cint(partner.get(flag)):
		return None, None
	tender = frappe.get_doc(MESSAGE, row[0].name)
	try:
		changed = _partner_changed(x12.parse(raw_of(tender)), partner)
	except x12.X12Error:
		changed = ("NOT_SET_UP", _("The 204's interchange can't be read."))
	if changed:
		# Not sent to the partner's new ID or usage: shown in the EDI list as an Error to sort out.
		_unsendable(
			partner,
			"214" if flag == "sends_214" else "210",
			changed[1],
			load_order=load_name,
			shipment_order=order,
		)
		return None, None
	return partner, row[0].shipment_id


def _unsendable(partner, set_id: str, error: str, **links) -> None:
	msg = frappe.new_doc(MESSAGE)
	msg.update(
		{
			"partner": partner.name,
			"direction": "Out",
			"x12_set": set_id,
			"status": "Error",
			"error": error,
			**{k: v for k, v in links.items() if v},
		}
	)
	_save(msg)


def on_load_event(doc, method=None) -> None:
	"""Load Event after_insert: a 214 when the event's type has an X12 code and the load came from a partner's 204.
	A failure here never stops the check call; it's logged."""
	try:
		_queue_214(doc)
	except Exception:
		frappe.log_error(
			title=_("EDI 214 not queued"), reference_doctype="Load Event", reference_name=doc.name
		)


def _queue_214(doc) -> None:
	from vecto.services.time_zones import to_local

	partner, shipment_id = _edi_partner_of_load(doc.load_order, "sends_214")
	if not partner:
		return
	codes = frappe.db.get_value(
		"Load Event Type", doc.event_type, ["x12_status_code", "x12_status_code_delivery"], as_dict=True
	)
	if not codes or not (codes.x12_status_code or codes.x12_status_code_delivery):
		return
	stop = (
		frappe.db.get_value("Load Stop Detail", doc.stop, ["stop_type", "location", "sequence"], as_dict=True)
		if doc.stop
		else None
	)
	code = (
		codes.x12_status_code_delivery
		if stop and stop.stop_type == "Delivery" and codes.x12_status_code_delivery
		else codes.x12_status_code
	)
	if not code:
		return
	place = (
		frappe.db.get_value("TMS Location", stop.location, ["city", "state", "time_zone"], as_dict=True)
		if stop and stop.location
		else None
	)
	zone = (place and place.time_zone) or frappe.utils.get_system_timezone()
	when = to_local(doc.event_time, zone)
	load = frappe.db.get_value("Load Order", doc.load_order, ["load_number", "shipment_order"], as_dict=True)
	reference = _order_stop_reference(load.shipment_order, doc.load_order, stop) if stop else ""
	body = s214.build(
		scac=ours()["scac"],
		load_number=load.load_number,
		shipment_id=shipment_id,
		order_number=_order_number(load.shipment_order),
		status_code=code,
		when=str(when)[:19] if when else str(doc.event_time)[:19],
		zone="LT",
		city=cstr(place.city) if place else "",
		state=cstr(place.state) if place else "",
		stop_reference=reference,
	)
	_outbound(partner, "214", body, load_order=doc.load_order, shipment_order=load.shipment_order)


def _order_stop_reference(order: str | None, load: str, stop) -> str:
	"""The partner's reference for the event's stop. A split load's stops are the order's pickup, then its deliveries in
	order, so the load's stop n is that place in the order; a load visiting one facility twice still gets the right
	visit. A load whose stops were changed since (the place no longer matches) gets none."""
	if not order:
		return ""
	rows = frappe.get_all(
		"Shipment Order Stop",
		filters={"parent": order, "parenttype": "Shipment Order"},
		fields=["stop_type", "location", "reference", "load"],
		order_by="idx asc",
	)
	pickups = [r for r in rows if r.stop_type == "Pickup"]
	visits = pickups[:1] + [r for r in rows if r.stop_type == "Delivery" and r.load == load]
	index = cint(stop.sequence) - 1
	if 0 <= index < len(visits) and visits[index].location == stop.location:
		return cstr(visits[index].reference)
	return ""


def on_sales_invoice_cancel(doc, method=None) -> None:
	"""Sales Invoice on_cancel: a 210 for it that hasn't gone out never will (a cancelling 210 is out of scope)."""
	for name in frappe.get_all(
		MESSAGE, filters={"sales_invoice": doc.name, "direction": "Out", "status": "Queued"}, pluck="name"
	):
		frappe.db.set_value(
			MESSAGE,
			name,
			{
				"status": "Error",
				"leased_until": None,
				"lease_token": None,
				"error": _("Not sent: invoice {0} was cancelled.").format(doc.name),
			},
		)


def on_sales_invoice_submit(doc, method=None) -> None:
	"""Sales Invoice on_submit: a 210 for a load that came from a partner's 204. Never blocks the invoice; logged."""
	try:
		_queue_210(doc)
	except Exception:
		frappe.log_error(
			title=_("EDI 210 not queued"), reference_doctype="Sales Invoice", reference_name=doc.name
		)


def _queue_210(doc) -> None:
	load_name = doc.get("vecto_load_order")
	if not load_name:
		return
	partner, shipment_id = _edi_partner_of_load(load_name, "sends_210")
	if not partner:
		return
	load = frappe.db.get_value(
		"Load Order", load_name, ["po_number", "weight", "weight_uom", "shipment_order"], as_dict=True
	)
	payment = ""
	latest = frappe.get_all(
		MESSAGE,
		filters={"direction": "In", "x12_set": "204", "shipment_order": load.shipment_order},
		pluck="parsed",
		order_by="creation desc",
		limit=1,
	)  # the tender as last changed
	for row in json.loads((latest[0] if latest else None) or "[]"):
		if row.get("key") == "payment":
			payment = row.get("value") or ""
	body = s210.build(
		scac=ours()["scac"],
		invoice=doc.name,
		shipment_id=shipment_id,
		payment=payment,
		date=str(doc.posting_date),
		total=doc.grand_total,
		currency=doc.currency,
		po=load.po_number or "",
		bill_to=doc.customer_name or doc.customer,
		lines=[
			{"description": i.description or i.item_name, "amount": i.amount} for i in doc.get("items") or []
		],
		weight=load.weight,
		weight_unit=load.weight_uom,
	)
	_outbound(
		partner, "210", body, load_order=load_name, sales_invoice=doc.name, shipment_order=load.shipment_order
	)


# The connector's outbox ---------------------------------------------------------------------------------------------
LEASE_MINUTES = 10


def _addressed_to(raw: str) -> tuple[str | None, str | None]:
	try:
		return x12.parse(raw).receiver
	except x12.X12Error:
		return None, None


def outbox(limit: int = 20, *, dry_run=True) -> dict:
	"""Queued messages, oldest first, with their raw X12 and the partner's IDs. The commit claims them for
	LEASE_MINUTES so a second connector polling at the same time doesn't get (and send) them too; a claim nobody
	reports sent or failed comes back after the lease. The dry run lists what a claim would take. Codes: NOT_PERMITTED.
	"""
	result = _result(dry_run)
	if not (can_manage() or is_connector()):
		return _refuse(result, "NOT_PERMITTED", _("Only a TMS Admin or an EDI connector reads the outbox."))
	limit = max(1, min(cint(limit) or 20, 50))
	now = now_datetime()
	free = {"direction": "Out", "status": "Queued"}
	fields = ["name", "message_number", "partner", "x12_set", "raw", "attempts", "creation"]
	if dry_run:
		rows = frappe.get_all(
			MESSAGE,
			filters=free,
			or_filters=[["leased_until", "is", "not set"], ["leased_until", "<", now]],
			fields=fields,
			order_by="creation asc",
			limit=limit,
		)
		lease = None
	else:
		lease = frappe.generate_hash(length=20)
		until = add_to_date(now, minutes=LEASE_MINUTES)
		# One statement claims the rows, so two connectors can't take the same message.
		frappe.db.sql(
			"""update `tabEDI Message` set lease_token=%(lease)s, leased_until=%(until)s
			where direction='Out' and status='Queued' and (leased_until is null or leased_until < %(now)s)
			order by creation asc limit %(limit)s""",
			{"lease": lease, "until": until, "now": now, "limit": limit},
		)
		rows = frappe.get_all(MESSAGE, filters={"lease_token": lease}, fields=fields, order_by="creation asc")
	partners = {
		p.name: p
		for p in frappe.get_all(
			PARTNER,
			filters={"name": ("in", list({r.partner for r in rows}) or [""])},
			fields=["name", "partner_name"],
		)
	}
	result.update(
		ok=True,
		lease=lease,
		leased_until=str(add_to_date(now, minutes=LEASE_MINUTES)) if lease else None,
		messages=[
			{
				"name": r.name,
				"message_number": r.message_number,
				"x12_set": r.x12_set,
				"partner": r.partner,
				"partner_name": partners[r.partner].partner_name if r.partner in partners else None,
				# Where the envelope itself is addressed, even if the partner's IDs changed since it was queued.
				"isa_qualifier": _addressed_to(r.raw)[0],
				"isa_id": _addressed_to(r.raw)[1],
				"attempts": cint(r.attempts),
				"raw": r.raw,
			}
			for r in rows
		],
	)
	return result


def _lease_problem(msg, lease: str | None) -> str | None:
	"""A message another connector holds (its claim hasn't run out) is reported only with that claim's lease."""
	if msg.lease_token and msg.leased_until and get_datetime(msg.leased_until) > now_datetime():
		if cstr(lease) != msg.lease_token:
			return _("{0} is claimed by another outbox poll until {1}.").format(
				msg.message_number, msg.leased_until
			)
	return None


def mark_sent(name: str, *, channel: str = "Connector", lease: str | None = None, dry_run=True) -> dict:
	"""A queued message went out. Again on a Sent one changes nothing. A sent 997 marks what it answered "997 sent".
	Codes: NOT_PERMITTED, NOT_FOUND, NOT_QUEUED, LEASE_TAKEN."""
	result = _result(dry_run)
	if not (can_manage() or is_connector()):
		return _refuse(
			result, "NOT_PERMITTED", _("Only a TMS Admin or an EDI connector marks messages sent.")
		)
	if not frappe.db.exists(MESSAGE, name):
		return _refuse(result, "NOT_FOUND", _("EDI Message {0} not found.").format(name))
	msg = frappe.get_doc(MESSAGE, name, for_update=True)
	if msg.direction == "Out" and msg.status in ("Sent", "Acknowledged", "Rejected"):
		result.update(ok=True, message=shape(msg), preview=preview(changes=[]))
		return result
	if msg.direction != "Out" or msg.status != "Queued":
		return _refuse(result, "NOT_QUEUED", _("{0} isn't waiting to be sent.").format(msg.message_number))
	taken = _lease_problem(msg, lease)
	if taken:
		return _refuse(result, "LEASE_TAKEN", taken, _("Report it with the lease from your outbox call."))
	result["preview"] = preview(changes=[field_change(MESSAGE, msg.name, "status", msg.status, "Sent")])
	if dry_run:
		result["ok"] = True
		return result
	msg.status = "Sent"
	msg.sent_at = now_datetime()
	msg.channel = channel if channel in ("Connector", "Download") else "Connector"
	msg.error = None
	_save(msg)
	if msg.x12_set == "997":
		for m in frappe.get_all(
			MESSAGE,
			filters={"partner": msg.partner, "direction": "In", **_answered_group(msg)},
			pluck="name",
		):
			frappe.db.set_value(MESSAGE, m, "ack_status", "997 sent", update_modified=False)
	else:
		_apply_waiting_997s(msg)
	result.update(ok=True, message=shape(frappe.get_doc(MESSAGE, msg.name)))
	return result


def _apply_waiting_997s(sent) -> None:
	"""A partner's 997 that came before our mark_sent, now that the message it answers is sent."""
	partner = frappe.get_doc(PARTNER, sent.partner)
	for row in frappe.get_all(
		MESSAGE,
		filters={"partner": sent.partner, "direction": "In", "x12_set": "997", "status": "Received"},
		fields=["name"],
		order_by="creation asc",
	):
		ack = frappe.get_doc(MESSAGE, row.name)
		if not any(
			f.get("key") == "group" and f.get("value") == sent.gs_control
			for f in json.loads(ack.parsed or "[]")
		):
			continue
		try:
			ic = x12.parse(raw_of(ack))
		except x12.X12Error:
			continue
		tx = _transaction(ic, ack)
		if tx:
			_process_997(ack, partner, tx)


def _answered_group(ack) -> dict:
	"""The interchange and functional group a 997 of ours answers."""
	row = (
		frappe.db.get_value(MESSAGE, ack.replies_to, ["isa_control", "gs_control"], as_dict=True)
		if ack.replies_to
		else None
	)
	return {"isa_control": row.isa_control, "gs_control": row.gs_control} if row else {"name": ""}


def mark_failed(name: str, *, error: str, lease: str | None = None, dry_run=True) -> dict:
	"""A send failed: the message stays Queued for another try, with the error and one more attempt. Codes:
	NOT_PERMITTED, NOT_FOUND, NOT_QUEUED, REQUIRED, LEASE_TAKEN."""
	result = _result(dry_run)
	if not (can_manage() or is_connector()):
		return _refuse(result, "NOT_PERMITTED", _("Only a TMS Admin or an EDI connector reports failures."))
	if not cstr(error).strip():
		return _refuse(result, "REQUIRED", _("Say what failed."), field="error")
	if not frappe.db.exists(MESSAGE, name):
		return _refuse(result, "NOT_FOUND", _("EDI Message {0} not found.").format(name))
	msg = frappe.get_doc(MESSAGE, name, for_update=True)
	if msg.direction != "Out" or msg.status != "Queued":
		return _refuse(result, "NOT_QUEUED", _("{0} isn't waiting to be sent.").format(msg.message_number))
	taken = _lease_problem(msg, lease)
	if taken:
		return _refuse(result, "LEASE_TAKEN", taken, _("Report it with the lease from your outbox call."))
	result["preview"] = preview(
		changes=[field_change(MESSAGE, msg.name, "attempts", cint(msg.attempts), cint(msg.attempts) + 1)]
	)
	if dry_run:
		result["ok"] = True
		return result
	msg.attempts = cint(msg.attempts) + 1
	# Wait before the next try (5, 10, 20… minutes, at most an hour), so one failing message doesn't fill every poll.
	msg.leased_until = add_to_date(now_datetime(), minutes=min(5 * 2 ** (msg.attempts - 1), 60))
	msg.lease_token = None
	msg.error = cstr(error).strip()[:1000]
	_save(msg)
	result.update(ok=True, message=shape(msg))
	return result


# Reads --------------------------------------------------------------------------------------------------------------
ROW_FIELDS = (
	"name",
	"message_number",
	"status",
	"partner",
	"direction",
	"x12_set",
	"shipment_id",
	"shipment_order",
	"load_order",
	"ack_status",
	"due_at",
	"creation",
	"modified",
)


def _titles(doctype: str, names: set, field: str) -> dict:
	names = {n for n in names if n}
	if not names:
		return {}
	return dict(
		frappe.get_all(doctype, filters={"name": ("in", list(names))}, fields=["name", field], as_list=True)
	)


def shape_rows(rows) -> list[dict]:
	"""Messages for a list: partner, order and load titles read once for all rows."""
	partners = _titles(PARTNER, {r.get("partner") for r in rows}, "partner_name")
	orders = _titles("Shipment Order", {r.get("shipment_order") for r in rows}, "shipment_number")
	loads = _titles("Load Order", {r.get("load_order") for r in rows}, "load_number")
	labels = set_labels()
	return [
		{
			"name": r.get("name"),
			"message_number": r.get("message_number"),
			"status": r.get("status"),
			"partner": r.get("partner"),
			"partner_name": partners.get(r.get("partner")),
			"direction": r.get("direction"),
			"x12_set": r.get("x12_set"),
			"set_label": labels.get(r.get("x12_set"), r.get("x12_set")),
			"shipment_id": r.get("shipment_id"),
			"shipment_order": r.get("shipment_order"),
			"shipment_number": orders.get(r.get("shipment_order")),
			"load_order": r.get("load_order"),
			"load_number": loads.get(r.get("load_order")),
			"ack_status": r.get("ack_status"),
			"due_at": str(r.get("due_at")) if r.get("due_at") else None,
			"time": str(r.get("creation")) if r.get("creation") else None,
			"modified": str(r.get("modified")) if r.get("modified") else None,
			"url": f"/vecto/edi/{r.get('name')}" if r.get("name") else None,
		}
		for r in rows
	]


def shape(m) -> dict:
	return shape_rows([{f: m.get(f) for f in ROW_FIELDS}])[0]


def set_labels() -> dict:
	return {
		"204": _("204 Load Tender"),
		"990": _("990 Response"),
		"214": _("214 Status"),
		"210": _("210 Invoice"),
		"997": _("997 Acknowledgement"),
	}


def _count(filters: dict, or_filters: dict | None = None) -> int:
	rows = frappe.get_list(
		MESSAGE, filters=filters, or_filters=or_filters, fields=[{"COUNT": "name", "as": "total"}]
	)
	return cint((rows or [{}])[0].get("total"))


STATUSES = ("Received", "Parsed", "Needs Response", "Error", "Queued", "Sent", "Acknowledged", "Rejected")
SORTS = {
	"message_number": "message_number",
	"status": "status",
	"partner": "partner_sort",  # the partner's name, as the list shows it, not its ID
	"x12_set": "x12_set",
	"direction": "direction",
	"creation": "creation",
}


def search(
	*,
	view: str = "attention",
	query: str | None = None,
	partner: str | None = None,
	x12_set: str | None = None,
	status: str | None = None,
	sort: list | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""Messages, newest first: {items, total, next_cursor, has_more, attention_count}. Views: attention (Needs
	Response, Error, Rejected), all, in, out."""
	if not can_read():
		raise frappe.PermissionError(_("You can't read EDI messages."))
	filters: dict = {}
	if view == "attention":
		filters["status"] = ("in", ATTENTION)
	elif view in ("in", "out"):
		filters["direction"] = view.capitalize()
	if status:
		if status not in STATUSES:
			raise frappe.ValidationError(_("Unknown EDI message status {0}").format(status))
		# Within the view: a status outside Needs Attention finds nothing there, as the toolbar says.
		keep = [status] if view != "attention" or status in ATTENTION else []
		filters["status"] = ("in", keep or [""])
	if partner:
		filters["partner"] = partner
	if x12_set:
		filters["x12_set"] = x12_set
	or_filters = None
	q = cstr(query).strip()
	if q:
		like = f"%{q}%"
		or_filters = {"message_number": ("like", like), "shipment_id": ("like", like)}
		# Every matching partner, not get_list's default 20.
		partners = frappe.get_list(
			PARTNER, filters={"partner_name": ("like", like)}, pluck="name", limit_page_length=0
		)
		if partners:
			or_filters["partner"] = ("in", partners)
	order = []
	fields = list(ROW_FIELDS)
	if sort and (not isinstance(sort, list) or not all(isinstance(s, dict) for s in sort)):
		raise frappe.ValidationError(_("Sort is a list of {field, dir}."))
	for s in sort or []:
		field = SORTS.get(cstr((s or {}).get("field")))
		if not field:
			raise frappe.ValidationError(
				_("Can't sort EDI messages by {0}").format(cstr((s or {}).get("field")))
			)
		way = "asc" if cstr(s.get("dir")).lower() == "asc" else "desc"
		if field == "partner_sort":
			if "partner.partner_name as partner_sort" not in fields:
				fields.append("partner.partner_name as partner_sort")
			order.append(f"partner_sort {way}")
		else:
			order.append(f"`tab{MESSAGE}`.`{field}` {way}")
	# Ties keep one order across pages.
	order += [f"`tab{MESSAGE}`.`creation` desc", f"`tab{MESSAGE}`.`name` desc"]
	total = _count(filters, or_filters)
	start = cint(cursor) if cursor else 0
	size = max(1, min(cint(limit) or 30, 50))
	rows = frappe.get_list(
		MESSAGE,
		filters=filters,
		or_filters=or_filters,
		fields=fields,
		order_by=", ".join(order),
		limit_start=start,
		limit_page_length=size,
	)
	items = shape_rows(rows)
	more = start + len(items) < total
	return {
		"items": items,
		"total": total,
		"next_cursor": str(start + len(items)) if more else None,
		"has_more": more,
		"attention_count": _count({"status": ("in", ATTENTION)}),  # what this user may read
	}


def resolve(ref: str) -> str | None:
	if frappe.db.exists(MESSAGE, ref):
		return ref
	return frappe.db.get_value(MESSAGE, {"message_number": ref}, "name")


def get(ref: str) -> dict:
	"""One message: raw X12, what Vecto read with each field's segment, the checks, the partner, its 990 and 997s,
	and what the reader may do."""
	if not can_read():
		raise frappe.PermissionError(_("You can't read EDI messages."))
	name = resolve(ref)
	if not name:
		raise frappe.DoesNotExistError(_("EDI Message {0} not found").format(ref))
	m = frappe.get_doc(MESSAGE, name)
	frappe.has_permission(MESSAGE, "read", m, throw=True)
	parsed = json.loads(m.parsed or "[]")
	for row in parsed:
		row["label"] = _(row.get("label") or "")
	partner = frappe.get_doc(PARTNER, m.partner) if m.partner else None
	replies = frappe.get_all(
		MESSAGE, filters={"replies_to": m.name}, fields=list(ROW_FIELDS), order_by="creation asc"
	)
	out = shape(m)
	out.update(
		raw=raw_of(m),
		# The interchange can hold several sets: these say which ST…SE is this message.
		st_control=m.st_control,
		gs_control=m.gs_control,
		parsed=parsed,
		checks=json.loads(m.checks or "[]"),
		error=m.error,
		channel=m.channel,
		sent_at=str(m.sent_at) if m.sent_at else None,
		attempts=cint(m.attempts),
		replies=shape_rows(replies),
		partner_detail=partner_shape(partner) if partner else None,
		can_respond=can_respond()
		and m.direction == "In"
		and m.x12_set == "204"
		and m.status == "Needs Response",
		can_reprocess=can_respond() and m.direction == "In" and m.x12_set == "204" and m.status == "Error",
	)
	return out


# Partners -----------------------------------------------------------------------------------------------------------
def partner_shape(p, shipper_name: str | None = None) -> dict:
	out = {f: p.get(f) for f in PARTNER_FIELDS}
	out.update(
		name=p.name,
		shipper_name=shipper_name if shipper_name is not None else _shipper_title(p.shipper),
		modified=str(p.modified) if p.modified else None,
		documents=[
			label
			for flag, label in (
				("receives_204", "204 in"),
				("sends_990", "990 out"),
				("sends_214", "214 out"),
				("sends_210", "210 out"),
			)
			if cint(p.get(flag))
		],
	)
	return out


def partner_list() -> dict:
	if not frappe.has_permission(PARTNER, "read") or not (can_respond() or is_connector()):
		raise frappe.PermissionError(_("You can't read trading partners."))
	rows = frappe.get_list(
		PARTNER,
		fields=["name", "modified", *PARTNER_FIELDS],
		order_by="partner_name asc",
		limit_page_length=500,
	)
	shippers = _titles("Shipper", {r.shipper for r in rows}, "shipper_name")
	out = []
	for r in rows:
		shaped = partner_shape(r, shippers.get(r.shipper))
		out.append(shaped)
	return {"partners": out, "can_manage": can_manage()}


def partner_get(name: str) -> dict:
	if not frappe.db.exists(PARTNER, name):
		raise frappe.DoesNotExistError(_("Trading partner {0} not found").format(name))
	doc = frappe.get_doc(PARTNER, name)
	frappe.has_permission(PARTNER, "read", doc, throw=True)
	return partner_shape(doc)


def partner_save(name: str | None, values: dict, *, modified: str | None = None, dry_run=True) -> dict:
	"""Add a trading partner (`name` empty) or change one, preview first. TMS Admins only. Codes: NOT_PERMITTED,
	NOT_FOUND, RECORD_CHANGED, UNKNOWN_FIELD, NO_CHANGE, VALIDATION."""
	result = _result(dry_run)
	if not can_manage() or not frappe.has_permission(PARTNER, "write"):
		return _refuse(result, "NOT_PERMITTED", _("Only a TMS Admin manages trading partners."))
	unknown = [f for f in (values or {}) if f not in PARTNER_FIELDS]
	if unknown:
		return _refuse(
			result, "UNKNOWN_FIELD", _("Unknown field: {0}").format(", ".join(unknown)), field=unknown[0]
		)
	if name:
		if not frappe.db.exists(PARTNER, name):
			return _refuse(result, "NOT_FOUND", _("Trading partner {0} not found.").format(name))
		doc = frappe.get_doc(PARTNER, name, for_update=True)
		if modified and get_datetime(modified) != get_datetime(doc.modified):
			return _refuse(
				result, "RECORD_CHANGED", _("Someone changed this partner since you opened it."), _("Reload.")
			)
	else:
		doc = frappe.new_doc(PARTNER)
	before = {f: doc.get(f) for f in PARTNER_FIELDS}
	for field, value in (values or {}).items():
		doc.set(field, value)
	mark = realtime_mark()
	frappe.db.savepoint("vecto_edi_partner")
	try:
		doc.insert() if doc.is_new() else doc.save()
	except (frappe.ValidationError, frappe.LinkValidationError) as e:
		rollback_quietly("vecto_edi_partner", mark)
		frappe.clear_last_message()
		return _refuse(result, "VALIDATION", cstr(e) or _("The partner couldn't be saved."))
	changes = [
		field_change(PARTNER, doc.name if name else None, f, before[f], doc.get(f))
		for f in PARTNER_FIELDS
		if cstr(before[f] if before[f] is not None else "")
		!= cstr(doc.get(f) if doc.get(f) is not None else "")
	]
	if name and not changes:
		rollback_quietly("vecto_edi_partner", mark)
		return _refuse(result, "NO_CHANGE", _("Nothing to change."))
	result.update(ok=True, preview=preview(changes=changes), partner=partner_shape(doc))
	if dry_run:
		rollback_quietly("vecto_edi_partner", mark)
		if not name:
			result["partner"]["name"] = None
	return result
