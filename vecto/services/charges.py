# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Charges on a load beyond linehaul and fuel (brief 0038): charge codes, planned and unplanned charges, approval.

A charge added before the load is delivered is part of the agreed rate: planned and approved. One added from
Delivered on (detention, a lumper, a TONU on a cancelled load) is unplanned: it is approved at once when its charge
code allows the amount and its receipt is there, and otherwise waits for TMS Finance or a TMS Admin. Only approved
charges count in the load's totals, its margin and its invoices. Rules read the charge code's flags, never its name
(ADR-0006).
"""

import math

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime
from frappe.utils.messages import clear_last_message

from vecto.services.load_edit import _error as error
from vecto.services.preview import field_change, preview
from vecto.services.status import category_of

PLANNED_CATEGORIES = ("Draft", "Planning", "Tendering", "Covered", "Dispatched", "In Transit")
LOCKED_CATEGORIES = ("Billing", "Closed")
APPROVER_ROLES = {"TMS Admin", "TMS Finance", "System Manager"}
CUSTOMER_SIDE = (None, "", "Customer", "Both")
CARRIER_SIDE = ("Carrier", "Both")
# Set only by this service and by billing (invoice links); Desk, REST and the generic tools can't change them.
APPROVAL_FIELDS = ("planned", "approval", "approved_by", "approval_note", "sales_invoice", "purchase_invoice")
# What a charge is: changing any of these after delivery needs approval again (brief 0038).
TERM_FIELDS = ("accessorial", "quantity", "rate", "billable_to", "receipt")
CODE_FIELDS = (
	"name",
	"accessorial_name",
	"item",
	"charge_type",
	"unit",
	"quantity_from",
	"free_quantity",
	"default_amount",
	"billable_to",
	"needs_receipt",
	"auto_approve_limit",
	"is_active",
	"description",
)
HOUR_STEP = 0.25  # suggested hours round up to the quarter hour


# --- charge codes -------------------------------------------------------------------------------------------------
def check_code(doc) -> None:
	"""Accessorial validate: amounts can't be negative; a percent charge goes to one side."""
	for field in ("free_quantity", "default_amount", "auto_approve_limit"):
		if flt(doc.get(field)) < 0:
			frappe.throw(_("{0} can't be negative.").format(_(doc.meta.get_label(field))))
	if doc.charge_type == "Percent of Linehaul" and doc.billable_to == "Both":
		frappe.throw(_("A Percent of Linehaul charge goes to the customer or to the carrier, not both."))
	if doc.quantity_from == "Hours at Stop" and doc.charge_type != "Per Unit":
		frappe.throw(_("Hours at Stop needs the Per Unit charge type."))


def codes(include_inactive: bool = False) -> dict:
	"""{codes: [charge code], can_edit}. Charge codes are configuration every load user reads."""
	if not frappe.has_permission("Accessorial", "read"):
		raise frappe.PermissionError(_("Not permitted to read charge codes"))
	filters = {} if include_inactive else {"is_active": 1}
	rows = frappe.get_list(
		"Accessorial", filters=filters, fields=list(CODE_FIELDS), order_by="accessorial_name asc", limit=0
	)
	return {"codes": rows, "can_edit": bool(frappe.has_permission("Accessorial", "write"))}


def _code(name: str | None):
	if not name:
		return None
	return frappe.db.get_value("Accessorial", name, list(CODE_FIELDS), as_dict=True)


# --- rules --------------------------------------------------------------------------------------------------------
def can_approve(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(APPROVER_ROLES & set(frappe.get_roles(user)))


def counts(row) -> bool:
	"""Whether a charge counts in totals and invoices: approved, or from before approval existed."""
	return (row.get("approval") or "Approved") == "Approved"


def on_side(row, side: str) -> bool:
	return row.get("billable_to") in (CUSTOMER_SIDE if side == "sales" else CARRIER_SIDE)


def auto_approved(code, total: float, receipt: str | None) -> bool:
	"""An unplanned charge is approved at once when its code allows the amount and its receipt, a file uploaded to
	Vecto, is there."""
	limit = flt(code.auto_approve_limit) if code else 0
	if limit <= 0 or flt(total) > limit:
		return False
	return not (code and code.needs_receipt) or is_receipt(receipt)


def is_receipt(url: str | None) -> bool:
	return bool(url) and bool(frappe.db.exists("File", {"file_url": url}))


def planned_now(status: str | None) -> bool:
	return category_of(status) in PLANNED_CATEGORIES


def classify(doc) -> None:
	"""Load Order validate. New charges added outside this service (Desk, REST, the generic tools) get planned and
	approval by the rule; saved charges keep the approval and invoice fields this service and billing set, whatever
	the caller posts (a form opened before an invoice was made posts the old empty links). From delivery on, a
	saved charge whose terms change is unplanned and goes through the approval rule again; one already on an
	invoice can't change or be removed."""
	if doc.flags.get("vecto_charges"):
		return
	before = doc.get_doc_before_save()
	saved = {r.name: r for r in (before.get("accessorials") if before else []) or []}
	status = before.status if before else doc.status
	doc.flags.charges_approved = []  # approved here, after delivery: on_update adds them to a draft invoice
	posted = {r.name for r in doc.get("accessorials") or []}
	for name, old in saved.items():
		invoice = old.get("sales_invoice") or old.get("purchase_invoice")
		if name not in posted and invoice:
			frappe.throw(
				_("Charge {0} is on invoice {1} and can't be removed. Credit it in ERPNext instead.").format(
					old.idx, invoice
				)
			)
	for row in doc.get("accessorials") or []:
		old = saved.get(row.name)
		if not old or _terms_changed(row, old):
			_check_terms(row)
		if old:
			for field in APPROVAL_FIELDS:
				row.set(field, old.get(field))
			if not _terms_changed(row, old) or planned_now(status):
				continue
			invoice = old.get("sales_invoice") or old.get("purchase_invoice")
			if invoice:
				frappe.throw(
					_(
						"Charge {0} is on invoice {1} and can't change. Add a new charge, or credit it in ERPNext."
					).format(row.idx, invoice)
				)
			row.approved_by = row.approval_note = None
		else:
			for field in ("approved_by", "approval_note", "sales_invoice", "purchase_invoice"):
				row.set(field, None)
		total = flt(row.quantity or 1) * flt(row.rate)
		if doc.is_new() or planned_now(status):
			row.planned, row.approval = 1, "Approved"
		else:
			row.planned = 0
			row.approval = (
				"Approved" if auto_approved(_code(row.accessorial), total, row.receipt) else "Pending"
			)
			if row.approval == "Approved" and not doc.is_new() and _held_by_draft(doc.name, row.billable_to):
				row.approval = "Pending"  # finance adds it to the draft this user can't edit
			if row.approval == "Approved":
				doc.flags.charges_approved.append(row)


def sync_approved(doc) -> None:
	"""Load Order on_update: charges approved by `classify` (saved outside this service) join a draft invoice of
	their side, as approvals through this service do."""
	from vecto.services import billing

	for row in doc.flags.get("charges_approved") or []:
		billing.charge_approved(doc, row)
	doc.flags.charges_approved = []


def _check_terms(row) -> None:
	"""As `add`, for a charge saved directly: an active code, a quantity above 0 and a rate of 0 or more. A reduction is a
	credit note in ERPNext, not a negative charge."""
	code = _code(row.accessorial)
	if row.accessorial and not (code and code.is_active):
		frappe.throw(_("Charge {0}: {1} isn't an active charge code.").format(row.idx, row.accessorial))
	if flt(row.quantity or 1) <= 0 or flt(row.rate) < 0:
		frappe.throw(_("Charge {0}: the quantity must be above 0 and the rate 0 or more.").format(row.idx))


def _terms_changed(row, old) -> bool:
	return any(
		(flt(row.get(f)) != flt(old.get(f)))
		if f in ("quantity", "rate")
		else cstr(row.get(f)) != cstr(old.get(f))
		for f in TERM_FIELDS
	)


def suggest_quantity(load_name: str, accessorial: str, stop: int) -> dict:
	"""For an Hours at Stop charge code: the hours at stop `stop` (its sequence) from the later of arrival and the
	appointment start to departure, less the free time, rounded up to the quarter hour. Returns {quantity, hours,
	free, start, end, errors}."""
	_load(load_name, "read")
	code = _code(accessorial)
	out = {"quantity": None, "hours": None, "free": None, "start": None, "end": None, "errors": []}
	if not code or code.quantity_from != "Hours at Stop":
		out["errors"] = [
			error(
				"NOT_HOURLY",
				_("{0} isn't counted in hours at a stop.").format(accessorial or _("This charge")),
			)
		]
		return out
	row = frappe.db.get_value(
		"Load Stop Detail",
		{"parent": load_name, "parenttype": "Load Order", "sequence": cint(stop)},
		["actual_datetime", "actual_departure", "window_start"],
		as_dict=True,
	)
	if not row or not (row.actual_datetime and row.actual_departure):
		out["errors"] = [
			error(
				"NO_TIMES",
				_("Stop {0} has no actual arrival and departure.").format(stop),
				_("Record them on the stop first."),
			)
		]
		return out
	start = max(get_datetime(row.actual_datetime), get_datetime(row.window_start or row.actual_datetime))
	end = get_datetime(row.actual_departure)
	hours = max(0.0, (end - start).total_seconds() / 3600)
	free = flt(code.free_quantity)
	billable = max(0.0, hours - free)
	out.update(
		quantity=math.ceil(round(billable / HOUR_STEP, 6)) * HOUR_STEP,
		hours=flt(hours, 2),
		free=free,
		start=str(start),
		end=str(end),
	)
	return out


# --- writes -------------------------------------------------------------------------------------------------------
def add(
	load_name: str,
	accessorial: str,
	*,
	quantity: float | None = None,
	rate: float | None = None,
	billable_to: str | None = None,
	description: str | None = None,
	receipt: str | None = None,
	stop: int | None = None,
	dry_run: bool = True,
) -> dict:
	"""Add a charge to a load, preview first. Defaults come from the charge code; an Hours at Stop code with `stop`
	suggests the quantity. Returns {ok, dry_run, replayed, load, charge, approval, preview, errors}."""
	result = _result(load_name, dry_run)
	load = _load(load_name, "write")
	locked = category_of(load.status) in LOCKED_CATEGORIES
	if locked and not can_approve():
		result["errors"] = [
			error(
				"NOT_PERMITTED",
				_("{0} is in {1}: only TMS Finance or a TMS Admin adds charges now.").format(
					load.load_number, load.status
				),
			)
		]
		return result
	code = _code(accessorial)
	if not code or not code.is_active:
		result["errors"] = [
			error(
				"UNKNOWN_CHARGE",
				_("{0} isn't an active charge code.").format(accessorial),
				_("Use one from vecto.api.charge.search."),
			)
		]
		return result
	billable_to = billable_to or code.billable_to
	if billable_to not in ("Customer", "Carrier", "Both"):
		result["errors"] = [error("INVALID_VALUE", _("Billable To is Customer, Carrier or Both."))]
		return result
	if code.charge_type == "Percent of Linehaul":
		if billable_to == "Both":
			result["errors"] = [
				error("INVALID_VALUE", _("A Percent of Linehaul charge goes to the customer or the carrier."))
			]
			return result
		base = load.sell_rate if billable_to == "Customer" else load.buy_rate
		quantity, rate = 1, flt(flt(base) * flt(code.default_amount if rate is None else rate) / 100, 2)
	elif quantity is None and stop is not None and code.quantity_from == "Hours at Stop":
		suggestion = suggest_quantity(load.name, code.name, stop)
		if suggestion["errors"]:
			result["errors"] = suggestion["errors"]
			return result
		quantity = suggestion["quantity"]
		if not quantity:
			result["errors"] = [
				error(
					"NO_BILLABLE_TIME",
					_("Stop {0} took {1} hours, within the {2} hours free.").format(
						stop, suggestion["hours"], suggestion["free"]
					),
				)
			]
			return result
	quantity = 1 if quantity is None else flt(quantity)
	rate = flt(code.default_amount) if rate is None else flt(rate)
	if quantity <= 0 or rate < 0:
		result["errors"] = [error("INVALID_VALUE", _("The quantity must be above 0 and the rate 0 or more."))]
		return result
	if receipt and not is_receipt(receipt):
		result["errors"] = [
			error("INVALID_VALUE", _("The receipt must be a file uploaded to Vecto."), _("Upload it first."))
		]
		return result
	total = flt(quantity * rate, 2)
	planned = planned_now(load.status) and not locked
	approval = "Approved" if planned or auto_approved(code, total, receipt) else "Pending"
	held = _held_by_draft(load.name, billable_to) if approval == "Approved" and not planned else None
	if held:
		approval = "Pending"
	row = load.append(
		"accessorials",
		{
			"accessorial": code.name,
			"description": description,
			"quantity": quantity,
			"rate": rate,
			"billable_to": billable_to,
			"receipt": receipt,
			"planned": 1 if planned else 0,
			"approval": approval,
			"approved_by": frappe.session.user if approval == "Approved" and not planned else None,
			"approval_note": _("Within {0}'s automatic approval").format(code.accessorial_name)
			if approval == "Approved" and not planned
			else None,
		},
	)
	notes = []
	if held:
		notes.append(
			_("It waits for approval: you can't edit the draft invoice {0} it would join.").format(held)
		)
	elif approval == "Pending":
		notes.append(_why_pending(code, total, receipt))
	return _save(load, row, result, dry_run, notes, action=_("added"))


def approve(load_name: str, charge: str, *, note: str | None = None, dry_run: bool = True) -> dict:
	"""Approve a pending charge. TMS Finance or a TMS Admin."""
	return _decide(load_name, charge, "Approved", note, dry_run)


def reject(load_name: str, charge: str, *, reason: str, dry_run: bool = True) -> dict:
	"""Reject a pending charge, with the reason; it stays on the load, counts nowhere and marks a disputed line."""
	if not cstr(reason).strip():
		result = _result(load_name, dry_run)
		result["errors"] = [
			error("REASON_REQUIRED", _("Give the reason the charge is rejected."), field="reason")
		]
		return result
	return _decide(load_name, charge, "Rejected", reason, dry_run)


def _decide(load_name: str, charge: str, approval: str, note: str | None, dry_run: bool) -> dict:
	result = _result(load_name, dry_run)
	load = _load(load_name, "write")
	if not can_approve():
		result["errors"] = [
			error("NOT_PERMITTED", _("Only TMS Finance or a TMS Admin approves charges."), None)
		]
		return result
	row = next((r for r in load.get("accessorials") or [] if r.name == charge), None)
	if not row:
		result["errors"] = [
			error("CHARGE_NOT_FOUND", _("{0} has no charge {1}.").format(load.load_number, charge))
		]
		return result
	if row.approval != "Pending":
		result["errors"] = [
			error("NOT_PENDING", _("The charge is already {0}.").format(_(row.approval or "Approved")))
		]
		return result
	if approval == "Approved":
		from vecto.services import billing

		draft = billing.locked_draft(load.name, row)
		if draft:
			result["errors"] = [
				error(
					"NOT_PERMITTED",
					_("Approving adds the charge to draft invoice {0}, which you can't edit.").format(draft),
					_("Ask someone who edits invoices in ERPNext."),
				)
			]
			return result
	row.approval, row.approved_by, row.approval_note = (
		approval,
		frappe.session.user,
		cstr(note).strip() or None,
	)
	return _save(load, row, result, dry_run, [], action=_(approval.lower()))


def _held_by_draft(load_name: str, billable_to: str | None) -> str | None:
	from vecto.services import billing

	return billing.locked_draft(load_name, frappe._dict(billable_to=billable_to))


def _why_pending(code, total: float, receipt: str | None) -> str:
	if code.needs_receipt and not receipt:
		return _("It waits for approval: {0} needs a receipt.").format(code.accessorial_name)
	if flt(code.auto_approve_limit) > 0:
		return _("It waits for approval: it's over {0}'s automatic approval.").format(code.accessorial_name)
	return _("It waits for approval by TMS Finance or a TMS Admin.")


def _save(load, row, result: dict, dry_run: bool, notes: list, *, action: str) -> dict:
	from vecto.services import billing

	before = {f: flt(load.get(f)) for f in ("total_sell", "total_buy", "margin")}
	changes = [
		field_change(
			"Load Order",
			load.name,
			"charge",
			None,
			_("{0}: {1} at {2}, {3}").format(row.accessorial, flt(row.quantity), flt(row.rate), action),
		)
	]
	frappe.db.savepoint("vecto_charges")
	try:
		load.flags.vecto_charges = True
		load.save()
		for field, old in before.items():
			if flt(load.get(field)) != old:
				changes.append(field_change("Load Order", load.name, field, old, flt(load.get(field))))
		if counts(row):
			notes += billing.charge_approved(load, row)
	except frappe.ValidationError as e:
		frappe.db.rollback(save_point="vecto_charges")
		clear_last_message()
		result["errors"] = [error("VALIDATION", cstr(e) or _("The charge couldn't be saved."))]
		return result
	result.update(
		ok=True,
		charge=row.name,
		approval=row.approval,
		preview=preview(changes=changes, notifications=notes),
	)
	if dry_run:
		frappe.db.rollback(save_point="vecto_charges")
		result["charge"] = None
	return result


def _load(load_name: str, ptype: str):
	if not load_name or not frappe.db.exists("Load Order", load_name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load_name))
	if not frappe.has_permission("Load Order", ptype, load_name):
		raise frappe.PermissionError(_("Not permitted to change charges on Load Order {0}").format(load_name))
	if ptype == "write":
		# The row lock billing._load takes: an invoice being made can't link charges this save would then overwrite.
		frappe.db.get_value("Load Order", load_name, "name", for_update=True)
	return frappe.get_doc("Load Order", load_name)


def _result(load_name: str, dry_run: bool) -> dict:
	return {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"load": load_name,
		"charge": None,
		"approval": None,
		"preview": None,
		"errors": [],
	}
