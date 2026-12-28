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
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime, get_system_timezone, now_datetime
from frappe.utils.messages import clear_last_message

from vecto.services import record_edit
from vecto.services.load_edit import _error as error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.record_edit import RecordSpec
from vecto.services.status import category_of
from vecto.services.time_zones import iso, location_zones, to_local

PLANNED_CATEGORIES = ("Draft", "Planning", "Tendering", "Covered", "Dispatched", "In Transit")
LOCKED_CATEGORIES = ("Billing", "Closed")
APPROVER_ROLES = {"TMS Admin", "TMS Finance", "System Manager"}
CUSTOMER_SIDE = (None, "", "Customer", "Both")
CARRIER_SIDE = ("Carrier", "Both")
# Set only by this service and by billing (invoice links); Desk, REST and the generic tools can't change them.
APPROVAL_FIELDS = ("planned", "approval", "approved_by", "approval_note", "sales_invoice", "purchase_invoice")
# What a charge is: changing any of these after delivery needs approval again (brief 0038).
TERM_FIELDS = ("accessorial", "quantity", "rate", "carrier_rate", "billable_to", "receipt")
MONEY_FIELDS = ("quantity", "rate", "carrier_rate")
CODE_FIELDS = (
	"name",
	"accessorial_name",
	"item",
	"charge_type",
	"unit",
	"quantity_from",
	"free_quantity",
	"default_amount",
	"default_carrier_amount",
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
	for field in ("free_quantity", "default_amount", "default_carrier_amount", "auto_approve_limit"):
		if flt(doc.get(field)) < 0:
			frappe.throw(_("{0} can't be negative.").format(_(doc.meta.get_label(field))))
	if doc.charge_type == "Percent of Linehaul" and doc.billable_to == "Both":
		frappe.throw(_("A Percent of Linehaul charge goes to the customer or to the carrier, not both."))
	if doc.quantity_from == "Hours at Stop" and doc.charge_type != "Per Unit":
		frappe.throw(_("Hours at Stop needs the Per Unit charge type."))


def codes(include_inactive: bool = False) -> dict:
	"""{codes: [charge code], can_edit, options: {charge_type, quantity_from, billable_to}}. Charge codes are
	configuration every load user reads."""
	if not frappe.has_permission("Accessorial", "read"):
		raise frappe.PermissionError(_("Not permitted to read charge codes"))
	filters = {} if include_inactive else {"is_active": 1}
	rows = frappe.get_list(
		"Accessorial",
		filters=filters,
		fields=[*CODE_FIELDS, "modified"],
		order_by="accessorial_name asc",
		limit=0,
	)
	meta = frappe.get_meta("Accessorial")
	return {
		"codes": [{**r, "modified": str(r.modified)} for r in rows],
		"can_edit": bool(frappe.has_permission("Accessorial", "write")),
		# The Select options, from the DocType, so the screens offer what the server accepts.
		"options": {
			f: [o for o in (meta.get_field(f).options or "").split("\n") if o]
			for f in ("charge_type", "quantity_from", "billable_to")
		},
	}


# The name is the code's ID: set when it is added; turn a code off and add another to rename it.
EDITABLE_CODE_FIELDS = tuple(f for f in CODE_FIELDS if f not in ("name", "accessorial_name"))
CODE_SPEC = RecordSpec(
	doctype="Accessorial",
	key="charge_code",
	noun="charge code",
	title_field="accessorial_name",
	fields=("accessorial_name", *EDITABLE_CODE_FIELDS),
)
CODE_EDIT_SPEC = RecordSpec(
	doctype="Accessorial",
	key="charge_code",
	noun="charge code",
	title_field="accessorial_name",
	fields=EDITABLE_CODE_FIELDS,
)


def save_code(name: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Add a charge code (`name` empty) or change one, preview first. Whoever may write charge codes (TMS Admin,
	System Manager); the DocType's permissions decide."""
	if not frappe.has_permission("Accessorial", "create" if not name else "write"):
		return {
			"ok": False,
			"dry_run": bool(dry_run),
			"replayed": False,
			"charge_code": name or None,
			"modified": None,
			"url": None,
			"preview": None,
			"errors": [error("NOT_PERMITTED", _("You can't change charge codes."), _("Ask a TMS Admin."))],
		}
	if name:
		return record_edit.update(CODE_EDIT_SPEC, name, values, modified=modified, dry_run=dry_run)
	return record_edit.create(CODE_SPEC, values, dry_run=dry_run)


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


def side_rate(row, side: str) -> float:
	"""The rate a charge bills the customer (`rate`) or pays the carrier (`carrier_rate`); 0 off its side."""
	if not on_side(row, side):
		return 0.0
	return flt(row.get("rate") if side == "sales" else row.get("carrier_rate"))


def side_amount(row, side: str) -> float:
	return flt(flt(row.get("quantity") or 1) * side_rate(row, side), 2)


def amounts(row) -> tuple[float, float]:
	"""(customer, carrier) amounts of a charge."""
	return side_amount(row, "sales"), side_amount(row, "purchase")


def code_carrier_amount(code) -> float:
	"""A charge code's default carrier rate: its own, or the default amount when it has none."""
	return flt(code.get("default_carrier_amount")) or flt(code.get("default_amount"))


def normalise(row) -> None:
	"""Each side's rate only on its side: a carrier rate left out of a new charge is the customer rate (one rate for
	both, as before brief 0038 part 2); a Customer charge pays the carrier nothing and a Carrier one bills nothing."""
	if row.get("billable_to") in CARRIER_SIDE and row.get("carrier_rate") is None:
		row.carrier_rate = flt(row.get("rate"))
	if row.get("billable_to") not in CARRIER_SIDE:
		row.carrier_rate = 0
	if row.get("billable_to") not in CUSTOMER_SIDE:
		row.rate = 0


def auto_approved(code, total: float, receipt: str | None) -> bool:
	"""An unplanned charge is approved at once when its code allows the amount (the larger of its two sides) and its
	receipt, a file uploaded to Vecto, is there."""
	limit = flt(code.auto_approve_limit) if code else 0
	if limit <= 0 or flt(total) > limit:
		return False
	return not (code and code.needs_receipt) or is_receipt(receipt)


def is_receipt(url: str | None) -> bool:
	return bool(url) and bool(frappe.db.exists("File", {"file_url": url}))


def planned_now(status: str | None) -> bool:
	return category_of(status) in PLANNED_CATEGORIES


def moment(value) -> str | None:
	"""A stored (system time) datetime as ISO 8601 with its offset, so a browser in another zone reads the same
	moment (AGENTS §4)."""
	if not value:
		return None
	return get_datetime(value).replace(tzinfo=ZoneInfo(get_system_timezone())).isoformat()


def stamp_added(doc, saved: dict) -> None:
	"""Who added each charge and when. Frappe gives child rows the load's own creation and owner, so a charge keeps
	its own: a new row gets the session user and now; a saved row keeps what it had, whatever the caller posts."""
	for row in doc.get("accessorials") or []:
		old = saved.get(row.name)
		if old:
			row.added_by, row.added_on = old.get("added_by"), old.get("added_on")
		else:
			row.added_by, row.added_on = frappe.session.user, now_datetime()


def classify(doc) -> None:
	"""Load Order validate. New charges added outside this service (Desk, REST, the generic tools) get planned and
	approval by the rule; saved charges keep the approval and invoice fields this service and billing set, whatever
	the caller posts (a form opened before an invoice was made posts the old empty links). From delivery on, a
	saved charge whose terms change is unplanned and goes through the approval rule again; one already on an
	invoice can't change or be removed."""
	before = doc.get_doc_before_save()
	saved = {r.name: r for r in (before.get("accessorials") if before else []) or []}
	stamp_added(doc, saved)
	if doc.flags.get("vecto_charges"):
		return
	status = before.status if before else doc.status
	doc.flags.charges_approved = []  # approved here, after delivery: on_update adds them to a draft invoice
	posted = {r.name for r in doc.get("accessorials") or []}
	for name, old in saved.items():
		invoice = old.get("sales_invoice") or old.get("purchase_invoice")
		if (
			name not in posted
			and old.get("planned")
			and cint(doc.get("rate_override"))
			and not planned_now(status)
		):
			frappe.throw(
				_(
					"Charge {0} is in the totals entered by hand and can't be removed after delivery. Change the "
					"totals instead."
				).format(old.idx)
			)
		if name not in posted and invoice:
			frappe.throw(
				_("Charge {0} is on invoice {1} and can't be removed. Credit it in ERPNext instead.").format(
					old.idx, invoice
				)
			)
	for row in doc.get("accessorials") or []:
		old = saved.get(row.name)
		if not old or _terms_changed(row, old):
			normalise(row)
		if not old or _terms_changed(row, old):
			_check_terms(row, agreed=doc.flags.get("vecto_agreed_codes") or ())
		if old:
			for field in APPROVAL_FIELDS:
				row.set(field, old.get(field))
			if not _terms_changed(row, old) or planned_now(status):
				continue
			if old.get("planned") and cint(doc.get("rate_override")):
				frappe.throw(
					_(
						"Charge {0} is in the totals entered by hand and can't change after delivery. Add a new "
						"charge for the difference."
					).format(row.idx)
				)
			invoice = old.get("sales_invoice") or old.get("purchase_invoice")
			if invoice:
				frappe.throw(
					_(
						"Charge {0} is on invoice {1} and can't change. Add a new charge, or credit it in ERPNext."
					).format(row.idx, invoice)
				)
			# A rejected charge changed (a new receipt, say) goes back to finance, still showing who rejected it and
			# why; it stays theirs to decide through later edits too (Pending with a decider is a resubmission).
			resubmitted = old.get("approval") == "Rejected" or (
				old.get("approval") == "Pending" and old.get("approved_by")
			)
			if not resubmitted:
				row.approved_by = row.approval_note = None
		else:
			for field in ("approved_by", "approval_note", "sales_invoice", "purchase_invoice"):
				row.set(field, None)
		total = max(amounts(row))
		if doc.is_new() or planned_now(status):
			row.planned, row.approval = 1, "Approved"
		else:
			row.planned = 0
			resubmitted = bool(old) and bool(row.get("approved_by"))  # kept above only for a rejected charge
			row.approval = (
				"Approved"
				if not resubmitted and auto_approved(_code(row.accessorial), total, row.receipt)
				else "Pending"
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


def _check_terms(row, agreed=()) -> None:
	"""As `add`, for a charge saved directly: an active code, a quantity above 0 and a rate of 0 or more. A reduction is a
	credit note in ERPNext, not a negative charge. `agreed` codes may be retired: a load made from a won quote keeps the
	charges the customer accepted (quote.create_load)."""
	code = _code(row.accessorial)
	if row.accessorial and not (code and (code.is_active or row.accessorial in agreed)):
		frappe.throw(_("Charge {0}: {1} isn't an active charge code.").format(row.idx, row.accessorial))
	if row.get("quantity") is None:
		row.quantity = 1  # left empty: one unit, stored as billed
	if flt(row.quantity) <= 0 or flt(row.rate) < 0 or flt(row.carrier_rate) < 0:
		frappe.throw(_("Charge {0}: the quantity must be above 0 and the rates 0 or more.").format(row.idx))


def _terms_changed(row, old) -> bool:
	return any(
		(flt(row.get(f)) != flt(old.get(f))) if f in MONEY_FIELDS else cstr(row.get(f)) != cstr(old.get(f))
		for f in TERM_FIELDS
	)


def suggest_quantity(load_name: str, accessorial: str, stop: int) -> dict:
	"""For an Hours at Stop charge code: the hours at stop `stop` (its sequence) from the later of arrival and the
	appointment start to departure, less the free time, rounded up to the quarter hour. Returns {quantity, hours,
	free, start, end, errors}."""
	_load(load_name, "read")
	code = _code(accessorial)
	out = {
		"quantity": None,
		"hours": None,
		"free": None,
		"start": None,
		"end": None,
		"arrival": None,
		"window_start": None,
		"window_end": None,
		"departure": None,
		"errors": [],
	}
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
		["actual_datetime", "actual_departure", "window_start", "window_end", "location"],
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
	zone = location_zones([row.location]).get(row.location) or get_system_timezone()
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
		# The stop's times in the facility's own time zone, as the Load Form shows them (brief 0018).
		**{
			key: iso(to_local(value, zone)) if value else None
			for key, value in (
				("arrival", row.actual_datetime),
				("departure", row.actual_departure),
				("window_start", row.window_start),
				("window_end", row.window_end),
			)
		},
	)
	return out


# --- reads for the screens ----------------------------------------------------------------------------------------
PENDING_REASONS = ("receipt", "limit", "always", "review")


def pending_reason(code, row, receipts: set | None = None) -> str | None:
	"""Why a pending charge waits: its receipt is missing, it is over the code's automatic limit, the code always
	asks, or someone must review it (a draft invoice the user who added it couldn't edit)."""
	if row.get("approval") != "Pending":
		return None
	receipt = row.get("receipt")
	has_receipt = (receipt in receipts) if receipts is not None else is_receipt(receipt)
	if code and code.get("needs_receipt") and not has_receipt:
		return "receipt"
	limit = flt(code.get("auto_approve_limit")) if code else 0
	if limit <= 0:
		return "always"
	if max(amounts(row)) > limit:
		return "limit"
	return "review"


def load_charges(doc) -> dict:
	"""The Billing tab's charges (brief 0038 part 2, board 219): each charge with its two sides, approval, receipt
	and invoices; the pending amounts apart; the approved charges not yet invoiced per side, with that side's main
	invoice; and what this user can do. The caller has checked the user may read the load."""
	from vecto.services import billing

	rows = doc.get("accessorials") or []
	code_names = list({r.accessorial for r in rows if r.accessorial})
	codes_by_name = {
		c.name: c
		for c in frappe.get_all(
			"Accessorial", filters={"name": ["in", code_names or [""]]}, fields=list(CODE_FIELDS)
		)
	}
	receipts = _receipts([r.receipt for r in rows])
	people = _people({r.added_by for r in rows} | {r.approved_by for r in rows})
	out_rows, pending = [], {"count": 0, "sell": 0.0, "buy": 0.0}
	for r in sorted(rows, key=lambda r: r.idx):
		code = codes_by_name.get(r.accessorial)
		sell, buy = amounts(r)
		if r.approval == "Pending":
			pending["count"] += 1
			pending["sell"] += sell
			pending["buy"] += buy
		out_rows.append(
			{
				"name": r.name,
				"accessorial": r.accessorial,
				"description": r.description,
				"quantity": flt(r.quantity or 1),
				"unit": code.unit if code else None,
				"rate": flt(r.rate),
				"carrier_rate": flt(r.carrier_rate),
				"sell": sell,
				"buy": buy,
				"billable_to": r.billable_to or "Customer",
				"planned": bool(r.planned),
				"approval": r.approval or "Approved",
				"approval_note": r.approval_note,
				"approved_by": people.get(r.approved_by) if r.approved_by else None,
				"added_by": people.get(r.added_by) if r.added_by else None,
				"receipt": r.receipt,
				"receipt_name": (r.receipt or "").rsplit("/", 1)[-1] or None,
				"sales_invoice": r.sales_invoice,
				"purchase_invoice": r.purchase_invoice,
				"why_pending": pending_reason(code, r, receipts),
			}
		)
	uninvoiced = {}
	for side in ("sales", "purchase"):
		open_rows = billing.uninvoiced_charges(doc, side)
		main = billing.open_invoices(billing.DOCTYPE[side], doc.name)
		submitted = bool(main) and frappe.db.get_value(billing.DOCTYPE[side], main[0], "docstatus") == 1
		uninvoiced[side] = {
			"count": len(open_rows),
			"amount": flt(sum(side_amount(r, side) for r in open_rows), 2),
			"invoice": main[0] if main else None,
			"submitted": submitted,
			# A supplemental invoice is offered once the main invoice is submitted (board 223).
			"can_supplement": submitted
			and bool(open_rows)
			and bool(frappe.has_permission(billing.DOCTYPE[side], "create")),
		}
	can_write = bool(frappe.has_permission("Load Order", "write", doc.name))
	locked = category_of(doc.status) in LOCKED_CATEGORIES
	return {
		# Linehaul and fuel, the agreed rate: shown above the charges (board 219). With rate_override the totals are
		# typed in and these are informational.
		"base": {
			"sell_rate": flt(doc.sell_rate),
			"buy_rate": flt(doc.buy_rate),
			"fsc_sell": flt(doc.fsc_sell),
			"fsc_buy": flt(doc.fsc_buy),
			"rate_override": bool(doc.rate_override),
		},
		"rows": out_rows,
		"pending": {**pending, "sell": flt(pending["sell"], 2), "buy": flt(pending["buy"], 2)},
		"uninvoiced": uninvoiced,
		"planned_now": planned_now(doc.status) and not locked,
		"can_add": can_write and (not locked or can_approve()),
		"can_approve": can_write and can_approve(),
		"invoice_submit": frappe.db.get_single_value("TMS Settings", "invoice_submit") or "Save as Draft",
	}


PENDING_SORTS = {
	"added": "added_at",
	"load_number": "load_number",
	"accessorial": "accessorial",
	"amount": "amount",
}


def pending_list(
	*,
	search: str | None = None,
	reason: str | None = None,
	carrier: str | None = None,
	sort: list | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""Charges to Approve (board 222): pending charges on the loads this user may read, oldest first. Returns
	{items: [{name (the charge's row id), load, load_number, customer, customer_title, carrier, carrier_title,
	accessorial, description, quantity, unit, rate, carrier_rate, sell, buy, amount (the larger side), billable_to,
	why_pending, added_by, added, currency}], total, next_cursor, has_more, can_approve}."""
	if reason and reason not in PENDING_REASONS:
		raise frappe.ValidationError(_("reason is one of {0}").format(", ".join(PENDING_REASONS)))
	if not frappe.has_permission("Load Order", "read"):
		raise frappe.PermissionError(_("Not permitted to read loads"))
	detail = "`tabLoad Accessorial Detail`"
	filters = [["Load Accessorial Detail", "approval", "=", "Pending"]]
	if carrier:
		filters.append(["Load Order", "assigned_carrier", "=", carrier])
	or_filters = None
	if cstr(search).strip():
		like = f"%{cstr(search).strip()}%"
		or_filters = [
			["Load Order", "load_number", "like", like],
			["Load Accessorial Detail", "accessorial", "like", like],
			["Load Accessorial Detail", "description", "like", like],
		]
	found = frappe.get_list(
		"Load Order",
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name as load",
			"load_number",
			"shipper",
			"assigned_carrier",
			"currency",
			f"{detail}.name as charge",
			f"{detail}.accessorial",
			f"{detail}.description",
			f"{detail}.quantity",
			f"{detail}.rate",
			f"{detail}.carrier_rate",
			f"{detail}.billable_to",
			f"{detail}.receipt",
			f"{detail}.approval",
			f"{detail}.added_by",
			f"{detail}.added_on",
		],
		order_by=f"{detail}.added_on asc, {detail}.name asc",  # ties keep one order across pages
		limit=0,  # every pending charge: the reason filter, sort and paging run on them below, so a cap would hide some
	)
	code_names = list({r.accessorial for r in found if r.accessorial})
	codes_by_name = {
		c.name: c
		for c in frappe.get_all(
			"Accessorial", filters={"name": ["in", code_names or [""]]}, fields=list(CODE_FIELDS)
		)
	}
	receipts = _receipts([r.receipt for r in found])
	rows = []
	for r in found:
		why = pending_reason(codes_by_name.get(r.accessorial), r, receipts)
		if reason and why != reason:
			continue
		sell, buy = amounts(r)
		code = codes_by_name.get(r.accessorial)
		rows.append(
			{
				"name": r.charge,
				"load": r.load,
				"load_number": r.load_number,
				"customer": r.shipper,
				"carrier": r.assigned_carrier,
				"accessorial": r.accessorial,
				"description": r.description,
				"quantity": flt(r.quantity or 1),
				"unit": code.unit if code else None,
				"rate": flt(r.rate),
				"carrier_rate": flt(r.carrier_rate),
				"sell": sell,
				"buy": buy,
				"amount": max(sell, buy),
				"billable_to": r.billable_to or "Customer",
				"why_pending": why,
				"owner": r.added_by,
				"added": moment(r.added_on),
				"added_at": get_datetime(r.added_on) if r.added_on else None,  # the sort key; not returned
				"currency": r.currency,
			}
		)
	for spec in reversed(sort or []):
		field = PENDING_SORTS.get((spec or {}).get("field"))
		if not field:
			raise frappe.ValidationError(_("sort field is one of {0}").format(", ".join(PENDING_SORTS)))
		# Empty values last, compared among themselves as equal (None can't be ordered).
		rows.sort(
			key=lambda r, f=field: (r[f] is None, 0 if r[f] is None else r[f]),
			reverse=(spec.get("dir") == "desc"),
		)
	start = cint(cursor)
	size = max(1, min(cint(limit) or 30, 50))
	page = rows[start : start + size]
	titles = _titles(page)
	people = _people({r["owner"] for r in page if r["owner"]})
	for r in page:
		r["customer_title"] = titles["Shipper"].get(r["customer"])
		r["carrier_title"] = titles["Carrier"].get(r["carrier"])
		r.pop("added_at")
		owner = r.pop("owner")
		r["added_by"] = people.get(owner) if owner else None
	more = start + size < len(rows)
	return {
		"items": page,
		"total": len(rows),
		"next_cursor": str(start + size) if more else None,
		"has_more": more,
		"can_approve": can_approve(),
	}


def _receipts(urls) -> set:
	"""The receipt URLs that are files uploaded to Vecto, in one query."""
	urls = [u for u in urls if u]
	if not urls:
		return set()
	return set(frappe.get_all("File", filters={"file_url": ["in", urls]}, pluck="file_url"))


def _people(users) -> dict:
	users = [u for u in users if u]
	if not users:
		return {}
	return {
		u.name: u.full_name or u.name
		for u in frappe.get_all("User", filters={"name": ["in", users]}, fields=["name", "full_name"])
	}


def _titles(rows: list[dict]) -> dict:
	out = {"Shipper": {}, "Carrier": {}}
	for doctype, key, title in (
		("Shipper", "customer", "shipper_name"),
		("Carrier", "carrier", "carrier_name"),
	):
		names = list({r[key] for r in rows if r[key]})
		if names:
			out[doctype] = dict(
				frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", title], as_list=True)
			)
	return out


# --- writes -------------------------------------------------------------------------------------------------------
def add(
	load_name: str,
	accessorial: str,
	*,
	quantity: float | None = None,
	rate: float | None = None,
	carrier_rate: float | None = None,
	billable_to: str | None = None,
	description: str | None = None,
	receipt: str | None = None,
	stop: int | None = None,
	as_amount: bool = False,
	dry_run: bool = True,
) -> dict:
	"""Add a charge to a load, preview first. `rate` bills the customer and `carrier_rate` pays the carrier; defaults
	come from the charge code, and a Carrier charge given only `rate` pays that. An Hours at Stop code with `stop`
	suggests the quantity. `as_amount` takes the rates as money even for a Percent of Linehaul code (an amount a
	carrier billed and Finance accepted). Returns {ok, dry_run, replayed, load, charge, approval, preview, errors}."""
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
	if code.charge_type == "Percent of Linehaul" and not as_amount:
		if billable_to == "Both":
			result["errors"] = [
				error("INVALID_VALUE", _("A Percent of Linehaul charge goes to the customer or the carrier."))
			]
			return result
		percent = flt(code.default_amount if rate is None else rate)
		if billable_to == "Customer":
			quantity, rate, carrier_rate = 1, flt(flt(load.sell_rate) * percent / 100, 2), 0
		else:
			quantity, rate, carrier_rate = 1, 0, flt(flt(load.buy_rate) * percent / 100, 2)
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
	if billable_to == "Carrier" and carrier_rate is None:
		carrier_rate = rate  # one rate given for a carrier charge: what the carrier is paid
	rate = flt(code.default_amount) if rate is None else flt(rate)
	carrier_rate = code_carrier_amount(code) if carrier_rate is None else flt(carrier_rate)
	if billable_to == "Customer":
		carrier_rate = 0
	elif billable_to == "Carrier":
		rate = 0
	if quantity <= 0 or rate < 0 or carrier_rate < 0:
		result["errors"] = [
			error("INVALID_VALUE", _("The quantity must be above 0 and the rates 0 or more."))
		]
		return result
	if receipt and not is_receipt(receipt):
		result["errors"] = [
			error("INVALID_VALUE", _("The receipt must be a file uploaded to Vecto."), _("Upload it first."))
		]
		return result
	total = max(flt(quantity * rate, 2), flt(quantity * carrier_rate, 2))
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
			"carrier_rate": carrier_rate,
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
	return _save(load, row, result, dry_run, notes, adding=True)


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
	return _save(load, row, result, dry_run, [], adding=False)


def _held_by_draft(load_name: str, billable_to: str | None) -> str | None:
	from vecto.services import billing

	return billing.locked_draft(load_name, frappe._dict(billable_to=billable_to))


def _why_pending(code, total: float, receipt: str | None) -> str:
	if code.needs_receipt and not receipt:
		return _("It waits for approval: {0} needs a receipt.").format(code.accessorial_name)
	if flt(code.auto_approve_limit) > 0:
		return _("It waits for approval: it's over {0}'s automatic approval.").format(code.accessorial_name)
	return _("It waits for approval by TMS Finance or a TMS Admin.")


def _save(load, row, result: dict, dry_run: bool, notes: list, *, adding: bool) -> dict:
	from vecto.services import billing

	before = {f: flt(load.get(f)) for f in ("total_sell", "total_buy", "margin")}
	changes = []
	if adding:
		changes.append(field_change("Load Order", load.name, "charge", None, _charge_text(row)))
	changes.append(
		field_change(
			"Load Order", load.name, "approval", None if adding else "Pending", _(row.approval or "Approved")
		)
	)
	mark = realtime_mark()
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
		rollback_quietly("vecto_charges", mark)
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
		rollback_quietly("vecto_charges", mark)
		result["charge"] = None
	return result


def _charge_text(row) -> str:
	""" "Detention · 2.25 Hour: customer 135.0, carrier 112.5"."""
	sell, buy = amounts(row)
	unit = frappe.db.get_value("Accessorial", row.accessorial, "unit") if row.accessorial else None
	sides = [
		_("customer {0}").format(sell) if on_side(row, "sales") else None,
		_("carrier {0}").format(buy) if on_side(row, "purchase") else None,
	]
	return _("{0} · {1}: {2}").format(
		row.accessorial,
		" ".join(filter(None, [str(flt(row.quantity)), unit])),
		", ".join(filter(None, sides)),
	)


def _load(load_name: str, ptype: str):
	if not load_name or not frappe.db.exists("Load Order", load_name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load_name))
	if not frappe.has_permission("Load Order", ptype, load_name):
		raise frappe.PermissionError(_("Not permitted to change charges on Load Order {0}").format(load_name))
	if ptype == "write":
		# The row lock billing._load takes: an invoice being made can't link charges this save would then overwrite.
		# Read with the lock, so the charges' invoice links are the ones committed while this request waited; write
		# permission is checked again on that version.
		doc = frappe.get_doc("Load Order", load_name, for_update=True)
		if not frappe.has_permission("Load Order", ptype, doc):
			raise frappe.PermissionError(
				_("Not permitted to change charges on Load Order {0}").format(load_name)
			)
		return doc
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
