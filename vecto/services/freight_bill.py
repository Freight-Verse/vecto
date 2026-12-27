# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Freight bills (brief 0040 part 2): a carrier's invoice for a load, entered by hand, audited line by line against
the load's carrier side, then approved into the ERPNext Purchase Invoice, or disputed.

Agreed amounts come from the load: linehaul, fuel and the approved carrier charges not yet invoiced. Each billed line
is checked with the same tolerance as a whole bill (`billing.tolerance`, TMS Settings → Billing). Approve starts at
the smaller of billed and agreed; a line the load doesn't have (Not Agreed) is Accepted, which adds an approved carrier
charge to the load, or Cut. Statuses are configurable; the rules use their fixed category (ADR-0006). Vecto sends
nothing to the carrier.
"""

import math

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, fmt_money, get_datetime, get_url_to_form, getdate, today

from vecto.services import billing, charges, numbering
from vecto.services.load import resolve_load
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.titles import add_titles

CATEGORIES = ("Received", "Disputed", "Approved", "Posted", "Cancelled")
OPEN = ("Received", "Disputed")  # still to decide: the To Review view
DONE = ("Approved", "Posted")  # a Purchase Invoice exists; the lines are fixed
LINE_TYPES = ("Linehaul", "Fuel Surcharge", "Charge")
# The line check that needs the most attention first: the bill's Audit column.
CHECK_ORDER = (
	"Not Agreed",
	"Over Agreed",
	"Under Agreed",
	"Missing From Bill",
	"Within Tolerance",
	"Matches",
)
MATCHED = ("Matches", "Within Tolerance")
MAX_RUN = 50  # bills per Approve Matched run
SORTS = {
	"bill_number": "bill_number",
	"carrier": "carrier_title",
	"load": "load_number",
	"billed": "billed_total",
	"agreed": "agreed_total",
	"difference": "difference",
	"due_date": "due_date",
	"bill_date": "bill_date",
	"audit": "audit",
	"status": "status",
}


class FreightBillError(frappe.ValidationError):
	pass


# --- statuses -----------------------------------------------------------------------------------------------------
def category_of(status: str | None) -> str | None:
	return frappe.db.get_value("Freight Bill Status", status, "category") if status else None


def _set_status(doc, category: str) -> None:
	"""A service's move: the category's default status, checked again under the status lock when the bill saves
	(validate_bill), so a status moved to another category in Settings meanwhile is refused, not saved."""
	doc.status = default_status(category)
	doc.flags.vecto_category = category


def _locked_category(status: str | None) -> str | None:
	"""The status's category as committed now, under a shared lock on the status until this save ends: a Settings
	change of its category waits for the save, and the save for the change (freight_bill_status.validate)."""
	if not status:
		return None
	rows = frappe.db.sql(
		"select category from `tabFreight Bill Status` where name = %s lock in share mode", (status,)
	)
	return rows[0][0] if rows else None


def default_status(category: str) -> str:
	"""The default active status of a category, else its first active one."""
	rows = frappe.get_all(
		"Freight Bill Status",
		filters={"category": category, "is_active": 1},
		fields=["name", "is_default_for_category"],
		order_by="is_default_for_category desc, sequence asc, name asc",
		limit=1,
	)
	if not rows:
		raise FreightBillError(_("No active Freight Bill Status in category {0}.").format(_(category)))
	return rows[0].name


def statuses_in(categories) -> list[str]:
	return frappe.get_all("Freight Bill Status", filters={"category": ["in", list(categories)]}, pluck="name")


def can_manage(user: str | None = None) -> bool:
	"""TMS Finance and TMS Admins enter, approve and dispute freight bills (brief 0040)."""
	return charges.can_approve(user)


# --- the audit ----------------------------------------------------------------------------------------------------
def agreed_lines(load, exclude_bill: str | None = None) -> list[dict]:
	"""What the load agreed to pay the carrier, by line: [{line_type, accessorial, agreed, load_charge}], less what
	the load's other approved bills already paid. A load whose totals are entered by hand has one Linehaul line for
	its carrier total."""
	paid = _paid_on_other_bills(load.name, exclude_bill)
	if _invoiced_without_a_bill(load.name):
		# The load's carrier invoice was made from the load (brief 0020), not from a bill: its linehaul and fuel are
		# paid; only charges approved since are still agreed.
		return [
			_agreed("Charge", row.accessorial, charges.side_amount(row, "purchase"), row.name)
			for row in billing.uninvoiced_charges(load, "purchase")
		]
	if load.rate_override:
		if not paid:
			return [_agreed("Linehaul", None, billing._expected(load, "purchase"))]
		# Charges approved since keep their code, so a later bill matches them; the rest of the typed total is linehaul.
		late = [
			_agreed("Charge", row.accessorial, charges.side_amount(row, "purchase"), row.name)
			for row in billing.uninvoiced_charges(load, "purchase")
		]
		left = flt(flt(load.total_buy) - sum(paid.values()) - sum(a["agreed"] for a in late), 2)
		return ([_agreed("Linehaul", None, left)] if left > 0 else []) + late
	out = []
	linehaul = flt(flt(load.buy_rate) - paid.get("Linehaul", 0), 2)
	if linehaul > 0:
		out.append(_agreed("Linehaul", None, linehaul))
	fuel = flt(flt(load.fsc_buy) - paid.get("Fuel Surcharge", 0), 2)
	if fuel > 0:
		out.append(_agreed("Fuel Surcharge", None, fuel))
	for row in billing.uninvoiced_charges(load, "purchase"):
		out.append(_agreed("Charge", row.accessorial, charges.side_amount(row, "purchase"), row.name))
	return out


def _invoiced_without_a_bill(load_name: str) -> bool:
	"""The load has a main carrier invoice (draft or submitted) that no freight bill approved into."""
	invoice = frappe.qb.DocType("Purchase Invoice")
	names = (
		frappe.qb.from_(invoice)
		.select(invoice.name)
		.where(
			(invoice.vecto_load_order == load_name)
			& (invoice.docstatus < 2)
			& (invoice.vecto_supplemental == 0)
		)
		.for_update()  # the latest committed invoices, as in _paid_on_other_bills
		.run(pluck=True)
	)
	return any(not billing.from_freight_bill(name) for name in names)


def _paid_on_other_bills(load_name: str, exclude_bill: str | None) -> dict:
	"""What the load's other Approved and Posted bills approved, by line type. Not limited to what the user may read:
	it decides what is still owed."""
	done = statuses_in(DONE)
	paid: dict = {}
	if not done:
		return paid
	bill, line = frappe.qb.DocType("Freight Bill"), frappe.qb.DocType("Freight Bill Line")
	query = (
		frappe.qb.from_(line)
		.join(bill)
		.on(line.parent == bill.name)
		.select(line.line_type, line.approved)
		.where((line.parenttype == "Freight Bill") & (bill.load_order == load_name) & bill.status.isin(done))
	)
	if exclude_bill:
		query = query.where(bill.name != exclude_bill)
	# A locking read: the latest committed bills, as approve holds the load's lock (see approve).
	for row in query.for_update().run(as_dict=True):
		paid[row.line_type] = flt(paid.get(row.line_type, 0) + flt(row.approved), 2)
	return paid


def _agreed(line_type: str, accessorial: str | None, amount, load_charge: str | None = None) -> dict:
	return {
		"line_type": line_type,
		"accessorial": accessorial,
		"agreed": flt(amount, 2),
		"load_charge": load_charge,
	}


def _assign(pool: list[dict], rows: list) -> dict:
	"""{row index: agreed line}. With one code on the load more than once, matching never depends on row order: first
	each line keeps the charge it was matched to before, then exact amounts pair up, then the rest take the closest.
	What is matched leaves `pool`."""
	matched: dict = {}

	def take(i, agreed):
		matched[i] = agreed
		pool.remove(agreed)

	for i, row in enumerate(rows):  # 1: the saved link
		kept = next(
			(
				a
				for a in pool
				if _key(a) == _key(row) and a["load_charge"] and a["load_charge"] == row.get("load_charge")
			),
			None,
		)
		if kept:
			take(i, kept)
	for i, row in enumerate(rows):  # 2: the same amount
		if i not in matched:
			exact = next(
				(
					a
					for a in pool
					if _key(a) == _key(row) and flt(a["agreed"], 2) == flt(row.get("billed"), 2)
				),
				None,
			)
			if exact:
				take(i, exact)
	for i, row in enumerate(rows):  # 3: the closest amount
		if i not in matched:
			same = [a for a in pool if _key(a) == _key(row)]
			if same:
				take(i, min(same, key=lambda a: abs(flt(a["agreed"]) - flt(row.get("billed")))))
	return matched


def _key(row) -> tuple:
	return (row.get("line_type"), row.get("accessorial") if row.get("line_type") == "Charge" else None)


def check_line(billed, agreed) -> str:
	"""Matches, Within Tolerance, Over Agreed or Under Agreed for a billed line with an agreed amount."""
	billed, agreed = flt(billed, 2), flt(agreed, 2)
	if billed == agreed:
		return "Matches"
	if billing.within_tolerance(billed, agreed):
		return "Within Tolerance"
	return "Over Agreed" if billed > agreed else "Under Agreed"


def default_approved(row) -> float:
	"""What Approve starts at: the smaller of billed and agreed; a Not Agreed line pays the billed amount once
	Accepted, nothing until then or when Cut."""
	if row.get("check") == "Not Agreed":
		return flt(row.get("billed")) if row.get("decision") == "Accepted" else 0.0
	return min(flt(row.get("billed")), flt(row.get("agreed")))


def audit(doc, load=None) -> None:
	"""Check every billed line against the load and add a Missing From Bill line for each agreed one the carrier
	didn't bill. A line the user already approved keeps its amount; a new one starts at `default_approved`."""
	load = load or frappe.get_doc("Load Order", doc.load_order)
	pool = agreed_lines(load, None if doc.is_new() else doc.name)
	# An accepted line keeps its link only to a carrier charge of this load with the same code.
	own = {
		c.name
		for c in load.get("accessorials") or []
		if c.billable_to in ("Carrier", "Both")
		and not c.get("purchase_invoice")  # not paid by another invoice
		for row in doc.get("lines") or []
		if row.load_charge == c.name and row.accessorial == c.accessorial
	}
	kept = [r for r in doc.get("lines") or [] if r.check != "Missing From Bill" or flt(r.billed)]
	matches = _assign(pool, kept)
	for i, row in enumerate(kept):
		if row.check == "Missing From Bill":
			row.check = None  # billed since: checked again below
		match = matches.get(i)
		if match:
			was_unmatched = row.check in (None, "Not Agreed") and not row.load_charge
			# Approve still at the default for the old agreed amount: nobody chose it, so it follows the new one.
			at_default = row.approved is not None and flt(row.approved, 2) == flt(default_approved(row), 2)
			moved = flt(match["agreed"], 2) != flt(row.agreed, 2)
			row.agreed, row.load_charge = match["agreed"], match["load_charge"]
			row.check, row.decision = check_line(row.billed, row.agreed), None
			if was_unmatched or (moved and at_default):
				row.approved = (
					None  # agreed since it was entered, or agreed at another amount: its default, below
				)
		elif row.decision == "Accepted" and row.load_charge in own:
			row.check = "Not Agreed"  # accepted on this bill: the load's charge came from it
		else:
			if row.load_charge:  # accepted onto a charge that is now paid elsewhere: Finance decides again
				row.decision, row.approved = None, None
			row.agreed, row.load_charge, row.check = None, None, "Not Agreed"
		if row.approved is None:
			row.approved = default_approved(row)
		if row.decision == "Cut":
			row.approved = 0  # before the totals below
	doc.set("lines", [])
	for row in kept:
		doc.append("lines", row)
	for missing in pool:
		doc.append(
			"lines",
			{**missing, "billed": 0, "approved": 0, "check": "Missing From Bill", "description": None},
		)
	for row in doc.lines:
		row.currency = doc.currency
	doc.billed_total = flt(sum(flt(r.billed) for r in doc.lines), 2)
	doc.agreed_total = flt(sum(flt(r.agreed) for r in doc.lines), 2)
	doc.approved_total = flt(sum(flt(r.approved) for r in doc.lines), 2)
	doc.payable_total = payable(doc)
	checks = [r.check for r in doc.lines if r.check]
	doc.audit = min(checks, key=CHECK_ORDER.index) if checks else None


def payable(doc) -> float:
	"""What the Purchase Invoice pays: the approved lines plus the tax on the carrier's invoice."""
	return flt(flt(doc.approved_total) + flt(doc.tax), 2)


def validate_bill(doc) -> None:
	"""Freight Bill validate: the rules hold for every save, also from Desk and the generic tools."""
	load = frappe.db.get_value(
		"Load Order", doc.load_order, ["name", "load_number", "assigned_carrier", "currency"], as_dict=True
	)
	if not load:
		frappe.throw(_("Load {0} not found.").format(doc.load_order), frappe.DoesNotExistError)
	if load.assigned_carrier != doc.carrier:
		frappe.throw(
			_("{0} isn't carried by {1}: pick a load with this carrier.").format(
				load.load_number, _carrier_title(doc.carrier)
			),
			FreightBillError,
		)
	doc.currency = doc.currency or load.currency
	if doc.currency != load.currency:  # no conversion: a currency given that isn't the load's is refused
		frappe.throw(
			_("{0} is in {1}: enter its freight bill in {1}.").format(load.load_number, load.currency),
			FreightBillError,
		)
	doc.status = doc.status or default_status("Received")
	doc.carrier_invoice = cstr(doc.carrier_invoice).strip()
	# Row lock on the carrier until the transaction ends, so two people can't both enter the same invoice number.
	frappe.db.get_value("Carrier", doc.carrier, "name", for_update=True)
	duplicate = duplicate_of(doc.carrier, doc.carrier_invoice, doc.name)
	if duplicate:
		frappe.throw(
			_("{0} from {1} is already on freight bill {2}.").format(
				doc.carrier_invoice, _carrier_title(doc.carrier), duplicate
			),
			FreightBillError,
		)
	before = None if doc.is_new() else doc.get_doc_before_save()
	# Locked first: every check below reads the status's category as committed now (_locked_category).
	moved_to = _locked_category(doc.status)
	if doc.flags.vecto_category and moved_to != doc.flags.vecto_category:
		frappe.throw(
			_("{0} was moved to category {1} in Settings just now. Try again.").format(doc.status, moved_to),
			FreightBillError,
		)
	doc.tax = flt(doc.tax, 2)  # to the cent, as To Pay, the preview and the invoice read it
	if before and not doc.flags.vecto_freight_bill:
		check_plain_edit(doc, before, moved_to)
	if doc.is_new() and not (doc.flags.vecto_freight_bill or doc.flags.vecto_freight_bill_entered):
		reset_plain_insert(doc, moved_to)
	if doc.attachment and doc.attachment != (before.attachment if before else None):
		_check_attachment(doc)
	if not doc.flags.vecto_freight_bill:
		# Approve and the invoice's own events set these; a plain save (Desk, REST, generic tools) keeps them.
		if cstr(doc.purchase_invoice) != cstr(before.purchase_invoice if before else None):
			frappe.throw(
				_("The Purchase Invoice is set by Approve and cleared by cancelling the invoice in ERPNext."),
				FreightBillError,
			)
		saved = {r.name: r.load_charge for r in (before.get("lines") if before else None) or []}
		for row in doc.get("lines") or []:
			row.load_charge = saved.get(row.name)
	before_category = category_of(before.status) if before else None
	if moved_to in DONE and moved_to != before_category and not doc.flags.vecto_freight_bill:
		frappe.throw(
			_("A bill is {0} through Approve in Vecto, which creates its Purchase Invoice.").format(
				_(moved_to)
			),
			FreightBillError,
		)
	if (
		before
		and category_of(before.status) in DONE
		and moved_to not in DONE
		and before.purchase_invoice
		and not doc.flags.vecto_freight_bill
	):
		frappe.throw(
			_(
				"{0} is on Purchase Invoice {1}: cancel the invoice in ERPNext to review the bill again."
			).format(doc.bill_number, before.purchase_invoice),
			FreightBillError,
		)
	if before and category_of(before.status) in DONE and not doc.flags.vecto_freight_bill:
		moved = [f for f in FIXED_ONCE_INVOICED if cstr(before.get(f)) != cstr(doc.get(f))] + [
			f for f in TOTALS if flt(before.get(f), 2) != flt(doc.get(f), 2)
		]
		if moved:
			frappe.throw(
				_("{0} is {1}: its {2} can't change, as its Purchase Invoice {3} is for them.").format(
					doc.bill_number,
					before.status,
					", ".join(_(doc.meta.get_label(f)) for f in moved),
					before.purchase_invoice,
				),
				FreightBillError,
			)
		if _lines_signature(before) != _lines_signature(doc):
			frappe.throw(
				_("{0} is {1}: its lines are on Purchase Invoice {2}.").format(
					doc.bill_number, before.status, before.purchase_invoice
				),
				FreightBillError,
			)
	for row in doc.get("lines") or []:
		if row.line_type == "Charge" and not row.accessorial:
			frappe.throw(_("Row {0}: pick the charge code.").format(row.idx), FreightBillError)
		if flt(row.billed) < 0 or flt(row.approved) < 0:
			frappe.throw(_("Row {0}: amounts are 0 or more.").format(row.idx), FreightBillError)
	if flt(doc.tax) < 0:
		frappe.throw(_("Tax is 0 or more."), FreightBillError)
	if not doc.due_date:
		doc.due_date = due_from_terms(doc.carrier, doc.bill_date)
	staying_cancelled = before_category == "Cancelled" and moved_to == "Cancelled"
	if (moved_to not in DONE and not staying_cancelled) or doc.is_new():
		audit(
			doc
		)  # a cancelled bill keeps the audit it had; reopened, it is audited against the load as it is now
	for row in doc.lines:
		if row.decision == "Cut":
			row.approved = 0  # Finance rejected it: never paid, whatever a save sends
		if flt(row.approved) > flt(row.billed):
			frappe.throw(
				_("Row {0}: {1} is more than the {2} billed.").format(row.idx, row.approved, row.billed),
				FreightBillError,
			)
		if row.agreed is not None and flt(row.approved) > flt(row.agreed) and not cstr(row.reason).strip():
			frappe.throw(
				_("Row {0}: give the reason for approving more than the agreed {1}.").format(
					row.idx, row.agreed
				),
				FreightBillError,
			)


# A plain save (Desk, REST, the generic tools) of a saved bill may correct only these: what the carrier's invoice says.
# Everything else is Vecto's: the load, carrier and currency (enter a new bill instead), the status (Dispute, Resolve,
# Approve, the invoice's events), the audit, totals and amounts to pay, the dispute, the Purchase Invoice.
PLAIN_EDITABLE = {
	"Received": ("carrier_invoice", "bill_date", "due_date", "tax", "attachment"),
	"Disputed": ("carrier_invoice", "bill_date", "due_date", "attachment"),
	"Approved": ("attachment",),
	"Posted": ("attachment",),
	"Cancelled": ("attachment",),
}
PLAIN_LINE_EDITABLE = (
	"description",
	"billed",
)  # a Received bill's typo in the carrier's figures; audited again
# Vecto's own results: a plain save puts back their saved values (an open bill's audit then works them out again), so
# a value sent for them changes nothing, neither the result nor what the audit starts from.
RESTORED = ("audit", "billed_total", "agreed_total", "approved_total", "payable_total")
LINE_RESTORED = ("agreed", "check", "load_charge", "currency")
FRAMEWORK = {"modified", "modified_by", "lines", "idx"}


def check_plain_edit(doc, before, moved_to: str | None = None) -> None:
	"""A saved bill changed without going through Vecto's actions: only what the carrier's invoice says may change,
	and only while the bill is open; its status only to another status of the same category, to Cancelled while open,
	or back to Received from Cancelled. Anything else is refused, naming the fields."""
	category = category_of(before.status)
	old = {r.name: r for r in before.get("lines") or []}
	for field in RESTORED:
		doc.set(field, before.get(field))
	for row in doc.get("lines") or []:
		was = old.get(row.name)
		if was:
			for field in LINE_RESTORED:
				row.set(field, was.get(field))
			if flt(row.billed, 2) != flt(was.billed, 2):
				row.approved = None  # a corrected billed amount: the audit starts its Approve again from it
	allowed = set(PLAIN_EDITABLE.get(category, ())) | FRAMEWORK | {"status"}
	refused = [
		f.fieldname
		for f in doc.meta.fields
		if f.fieldname not in allowed
		and f.fieldtype not in ("Section Break", "Column Break", "Tab Break", "Table")
		and cstr(doc.get(f.fieldname)) != cstr(before.get(f.fieldname))
		and not (
			f.fieldtype == "Currency" and flt(doc.get(f.fieldname), 2) == flt(before.get(f.fieldname), 2)
		)
	]
	after = moved_to if moved_to is not None else category_of(doc.status)
	if doc.status != before.status and not _plain_status_move(category, after):
		refused.append("status")
	new = doc.get("lines") or []
	if [r.name for r in new] != [r.name for r in before.get("lines") or []]:
		refused.append("lines")
	else:
		# A disputed bill's figures change through Record Corrected Bill, which checks what we said we'd pay.
		editable = set(PLAIN_LINE_EDITABLE) if category == "Received" else set()
		for row in new:
			was = old[row.name]
			for f in row.meta.fields:
				name = f.fieldname
				corrected = "billed" in editable and flt(row.billed, 2) != flt(was.billed, 2)
				if name in editable or name in FRAMEWORK or (name == "approved" and corrected):
					continue  # a corrected line's Approve was cleared above, for the audit to work out again
				same = (
					flt(row.get(name), 2) == flt(was.get(name), 2)
					if f.fieldtype == "Currency" and row.get(name) is not None and was.get(name) is not None
					else cstr(row.get(name)) == cstr(was.get(name))
				)
				if not same:
					refused.append("lines")
					break
			else:
				continue
			break
	if refused:
		labels = ", ".join(dict.fromkeys(_(doc.meta.get_label(f)) for f in refused))
		frappe.throw(
			_("{0} is {1}: {2} can't be changed here. Use the bill's actions in Vecto.").format(
				doc.bill_number, before.status, labels
			),
			FreightBillError,
		)


def reset_plain_insert(doc, category: str | None = None) -> None:
	"""A bill inserted without Vecto's Create (Desk, REST, the generic tools) is what the carrier billed and nothing
	more: it starts Received, and the audit works out every check, agreed and approved amount from the load. Values
	sent for them, a decision, a dispute or a Purchase Invoice would let the sender set what Approve pays."""
	if (category if category is not None else category_of(doc.status)) not in (None, "Received"):
		frappe.throw(
			_("A new freight bill starts Received; Dispute and Approve move it in Vecto."), FreightBillError
		)
	doc.dispute_reason = doc.pay_amount = None
	for row in doc.get("lines") or []:
		row.check = row.agreed = row.approved = row.decision = row.reason = row.load_charge = None


def _plain_status_move(before: str | None, after: str | None) -> bool:
	"""Renaming within a category, cancelling an open bill, or reopening a cancelled one."""
	return (
		before == after
		or (before in OPEN and after == "Cancelled")
		or (before == "Cancelled" and after == "Received")
	)


FIXED_ONCE_INVOICED = ("load_order", "carrier", "carrier_invoice", "currency", "bill_date", "due_date")
TOTALS = ("billed_total", "agreed_total", "approved_total", "tax", "payable_total")


def _lines_signature(doc) -> list:
	return [
		(
			r.line_type,
			r.accessorial,
			flt(r.billed),
			flt(r.approved),
			r.agreed if r.agreed is None else flt(r.agreed),
			r.check,
			r.decision,
			cstr(r.reason),
		)
		for r in doc.get("lines") or []
	]


def duplicate_of(carrier: str, carrier_invoice: str, exclude: str | None = None) -> str | None:
	"""The bill number of another freight bill (not cancelled) with this carrier invoice number from this carrier."""
	if not carrier or not cstr(carrier_invoice).strip():
		return None
	filters = {"carrier": carrier, "carrier_invoice": cstr(carrier_invoice).strip()}
	cancelled = statuses_in(["Cancelled"])
	if cancelled:
		filters["status"] = ["not in", cancelled]
	if exclude:
		filters["name"] = ["!=", exclude]
	# A locking read: under the carrier's row lock (validate_bill) it sees bills committed since this transaction
	# began, so two people can't both enter the same invoice number.
	return frappe.db.get_value("Freight Bill", filters, "bill_number", for_update=True)


INVOICE_FILE_TYPES = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff")


def _check_attachment(doc) -> None:
	"""The carrier's invoice is a private file on this site: one already on the bill, or one the user just uploaded
	unattached, which moves onto the bill. Never an outside URL or another record's file: a file on the load would be
	readable by everyone who reads the load (Tracking Reps, Account Managers), not only by those who read bills."""
	url = cstr(doc.attachment)
	files = frappe.get_all(
		"File",
		filters={"file_url": url},
		fields=["name", "attached_to_doctype", "attached_to_name", "owner", "is_private"],
		limit_page_length=0,
	)
	if not url.startswith("/private/files/"):
		files = []
	if not url.lower().endswith(INVOICE_FILE_TYPES):
		# The carrier's invoice is a PDF or a scan of it; the bill page shows a PDF inline, never another file type.
		frappe.throw(_("Attach the carrier's invoice as a PDF or an image."), FreightBillError)
	if any((f.attached_to_doctype, f.attached_to_name) == ("Freight Bill", doc.name) for f in files):
		return
	staged = next(
		(f for f in files if not f.attached_to_doctype and f.is_private and f.owner == frappe.session.user),
		None,
	)
	if not staged:
		frappe.throw(_("Attach the carrier's invoice as a PDF uploaded for this bill."), FreightBillError)
	# The upload is the user's own and still unattached: it becomes the bill's, readable as the bill is.
	frappe.db.set_value(
		"File", staged.name, {"attached_to_doctype": "Freight Bill", "attached_to_name": doc.name}
	)


def bills_for_load(load: str, carrier: str, exclude: str | None = None) -> list[str]:
	"""Other freight bills (not cancelled) from this carrier for this load: entering one more is warned (205b)."""
	filters = {"load_order": load, "carrier": carrier}
	cancelled = statuses_in(["Cancelled"])
	if cancelled:
		filters["status"] = ["not in", cancelled]
	if exclude:
		filters["name"] = ["!=", exclude]
	return frappe.get_all("Freight Bill", filters=filters, pluck="bill_number", order_by="creation asc")


def due_from_terms(carrier: str, bill_date) -> str | None:
	"""The due date from the carrier's ERPNext Supplier payment terms (decision 6); None without terms."""
	supplier = frappe.db.get_value("Carrier", carrier, "erpnext_supplier") if carrier else None
	if not supplier or not bill_date:
		return None
	from erpnext.accounts.party import get_due_date

	company = frappe.db.get_single_value("TMS Settings", "default_company")
	terms = frappe.db.get_value("Supplier", supplier, "payment_terms")
	if not terms:
		return None
	return cstr(get_due_date(bill_date, "Supplier", supplier, company, bill_date)) or None


# --- reads --------------------------------------------------------------------------------------------------------
def search(
	*,
	query: str | None = None,
	view: str = "to_review",
	status: str | None = None,
	carrier: str | None = None,
	load: str | None = None,
	sort: list | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""Freight bills this user may read. `view` to_review (Received and Disputed) or all. Returns {items, total,
	next_cursor, has_more, can_create}."""
	if view not in ("to_review", "all"):
		raise frappe.ValidationError(_("view is to_review or all"))
	if not frappe.has_permission("Freight Bill", "read"):
		raise frappe.PermissionError(_("Not permitted to read freight bills"))
	filters = {}
	if view == "to_review":
		filters["status"] = ["in", statuses_in(OPEN) or [""]]
	if status:
		filters["status"] = status
	if carrier:
		filters["carrier"] = carrier
	if load:
		filters["load_order"] = resolve_load(load)
	text = cstr(query).strip()
	or_filters = None
	if text:
		like = f"%{text}%"
		or_filters = {"bill_number": ["like", like], "carrier_invoice": ["like", like]}
		# Only loads and carriers this user may read (a hidden load number mustn't find its bill), and every one of
		# them: a cap here would drop bills past it from the results and the total.
		loads = frappe.get_list(
			"Load Order", filters={"load_number": ["like", like]}, pluck="name", limit_page_length=0
		)
		if loads:
			or_filters["load_order"] = ["in", loads]
		carriers = frappe.get_list(
			"Carrier", filters={"carrier_name": ["like", like]}, pluck="name", limit_page_length=0
		)
		if carriers:
			or_filters["carrier"] = ["in", carriers]
	rows = frappe.get_list(
		"Freight Bill",
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name",
			"bill_number",
			"carrier",
			"load_order",
			"carrier_invoice",
			"bill_date",
			"due_date",
			"currency",
			"status",
			"audit",
			"billed_total",
			"agreed_total",
			"approved_total",
			"tax",
			"payable_total",
			"purchase_invoice",
			"creation",
		],
		order_by="creation desc",
		limit=0,
	)
	items = _items(rows)
	items = _sorted(items, sort)
	start = cint(cursor) if cursor else 0
	size = max(1, min(cint(limit) or 30, 50))
	page = items[start : start + size]
	more = start + size < len(items)
	return {
		"items": page,
		"total": len(items),
		"next_cursor": str(start + size) if more else None,
		"has_more": more,
		"can_create": bool(frappe.has_permission("Freight Bill", "create")) and can_manage(),
	}


def _items(rows) -> list[dict]:
	loads = dict(
		frappe.get_list(  # load numbers only for loads the user may read
			"Load Order",
			filters={"name": ["in", list({r.load_order for r in rows}) or [""]]},
			fields=["name", "load_number"],
			as_list=True,
			limit_page_length=0,  # every load on this page of bills, not get_list's first 20
		)
	)
	carriers = _carrier_titles({r.carrier for r in rows})
	statuses = _status_info({r.status for r in rows})
	payments = _payments({r.purchase_invoice for r in rows if r.purchase_invoice})
	out = []
	for r in rows:
		info = statuses.get(r.status) or {}
		out.append(
			{
				"name": r.name,
				"bill_number": r.bill_number,
				"carrier": r.carrier,
				"carrier_title": carriers.get(r.carrier),
				"load": r.load_order,
				"load_number": loads.get(r.load_order),
				"carrier_invoice": r.carrier_invoice,
				"bill_date": cstr(r.bill_date) or None,
				"due_date": cstr(r.due_date) or None,
				"currency": r.currency,
				"status": r.status,
				"status_category": info.get("category"),
				"status_color": info.get("color"),
				"audit": r.audit,
				"billed": flt(r.billed_total),
				"agreed": flt(r.agreed_total),
				"approved": flt(r.approved_total),
				"tax": flt(r.tax),
				"payable": flt(r.payable_total) or flt(flt(r.approved_total) + flt(r.tax), 2),
				"difference": flt(flt(r.billed_total) - flt(r.agreed_total), 2),
				"purchase_invoice": r.purchase_invoice,
				"payment": payments.get(r.purchase_invoice),
				"url": f"/vecto/freight-bills/{r.bill_number}",
			}
		)
	return out


def _sorted(items: list[dict], sort: list | None) -> list[dict]:
	"""Stable sort with None last; unknown fields are refused."""
	for spec in reversed(sort or []):
		field = SORTS.get(cstr(spec.get("field")))
		if not field:
			raise frappe.ValidationError(_("Sort by one of {0}").format(", ".join(SORTS)))
		key = {"carrier_title": "carrier_title", "load_number": "load_number"}.get(field, field)
		key = {"billed_total": "billed", "agreed_total": "agreed"}.get(key, key)
		desc = cstr(spec.get("dir")).lower() == "desc"
		present = [i for i in items if i.get(key) is not None]
		absent = [i for i in items if i.get(key) is None]
		present.sort(key=lambda i: i[key], reverse=desc)
		items = present + absent
	return items


def get(name: str) -> dict:
	"""One freight bill with its lines, checks, payment and what this user may do. `name` is the ID or FB number."""
	doc = _doc(name, "read")
	load = frappe.get_doc("Load Order", doc.load_order)
	if category_of(doc.status) not in DONE:
		audit(doc, load)  # fresh: the load may have changed since the bill was saved
	return _shape(doc, load)


def _shape(doc, load) -> dict:
	category = category_of(doc.status)
	info = _status_info({doc.status}).get(doc.status) or {}
	open_ = category in OPEN
	manage = can_manage() and bool(frappe.has_permission("Freight Bill", "write", doc.name))
	lines = [
		{
			"name": r.name,
			"line_type": r.line_type,
			"accessorial": r.accessorial,
			"charge": r.accessorial if r.line_type == "Charge" else _(r.line_type),
			"description": r.description,
			"billed": flt(r.billed),
			"agreed": None if r.agreed is None else flt(r.agreed),
			"approved": flt(r.approved),
			"check": r.check,
			"check_text": check_text(r, load, doc.currency),
			"decision": r.decision,
			"reason": r.reason,
			"load_charge": r.load_charge,
		}
		for r in doc.lines
	]
	undecided = [r for r in doc.lines if r.check == "Not Agreed" and not r.decision]
	return {
		"name": doc.name,
		"bill_number": doc.bill_number,
		"carrier": doc.carrier,
		"carrier_title": _carrier_title(doc.carrier),
		"load": load.name,
		"load_number": load.load_number,
		"lane": _lane(load),
		"carrier_invoice": doc.carrier_invoice,
		"bill_date": cstr(doc.bill_date) or None,
		"due_date": cstr(doc.due_date) or None,
		"currency": doc.currency,
		"status": doc.status,
		"status_category": category,
		"status_color": info.get("color"),
		"audit": doc.audit,
		"billed": flt(doc.billed_total),
		"agreed": flt(doc.agreed_total),
		"approved": flt(doc.approved_total),
		"tax": flt(doc.tax),
		# An invoiced bill pays what was stored with its invoice (rounded, for one posted before tax was added).
		"payable": flt(doc.payable_total) if category in DONE and doc.payable_total else payable(doc),
		"lines": lines,
		"checks": checks(doc, load),
		"dispute_reason": doc.dispute_reason,
		"pay_amount": None if doc.pay_amount is None else flt(doc.pay_amount),
		"dispute_message": dispute_message(doc, load) if category == "Disputed" else None,
		"purchase_invoice": doc.purchase_invoice,
		"purchase_invoice_url": get_url_to_form("Purchase Invoice", doc.purchase_invoice)
		if doc.purchase_invoice
		else None,
		"payment": _payments({doc.purchase_invoice}).get(doc.purchase_invoice)
		if doc.purchase_invoice
		else None,
		"attachment": doc.attachment,
		"entered_by": frappe.utils.get_fullname(doc.owner),
		"entered_on": charges.moment(doc.creation),  # with its offset: read the same in any browser zone
		"modified": cstr(doc.modified),
		"other_bills": bills_for_load(doc.load_order, doc.carrier, doc.name),
		"can_approve": manage and open_ and not undecided,
		"can_dispute": manage and category == "Received",
		"can_resolve": manage and category == "Disputed",
		"undecided": [r.name for r in undecided],
		"url": f"/vecto/freight-bills/{doc.bill_number}",
	}


def check_text(row, load, currency: str | None) -> str:
	"""The line's check in words, as boards 206 to 206b say it."""

	def money(v):
		return fmt_money(flt(v), currency=currency)

	allowed = money(frappe.db.get_single_value("TMS Settings", "bill_tolerance_amount"))
	percent = _percent(frappe.db.get_single_value("TMS Settings", "bill_tolerance_percent"))
	within = _("within {0} or {1}%").format(allowed, percent)
	difference = flt(flt(row.billed) - flt(row.agreed), 2)
	signed = ("+" if difference > 0 else "-") + money(abs(difference))
	return {
		"Matches": _("Same as the load's buy side"),
		"Within Tolerance": _("{0} · {1}").format(signed, within),
		"Over Agreed": _("{0} over agreed · more than {1} or {2}%").format(
			money(difference), allowed, percent
		),
		"Under Agreed": _("{0} under agreed · more than {1} or {2}%").format(
			money(-difference), allowed, percent
		),
		"Not Agreed": _("Accepted on this bill: an approved carrier charge on {0}.").format(load.load_number)
		if row.decision == "Accepted"
		else _("No agreed amount on {0}. Accept or cut it before approving.").format(load.load_number),
		"Missing From Bill": _(
			"Agreed {0} but not on the bill. Nothing to pay unless the carrier bills it."
		).format(money(row.agreed)),
	}.get(row.check or "", "")


def _percent(value) -> str:
	"""2 for 2.0, 2.5 for 2.5: a percent as people write it."""
	return f"{flt(value):g}"


def checks(doc, load) -> list[dict]:
	"""The Checks panel (boards 206 to 206c): POD, duplicate invoice number, tolerance."""
	duplicate = duplicate_of(doc.carrier, doc.carrier_invoice, doc.name)
	outside = [r for r in doc.lines if r.check in ("Over Agreed", "Under Agreed") and r.agreed is not None]
	allowed = fmt_money(
		flt(frappe.db.get_single_value("TMS Settings", "bill_tolerance_amount")), currency=doc.currency
	)
	percent = _percent(frappe.db.get_single_value("TMS Settings", "bill_tolerance_percent"))
	return [
		{
			"key": "pod_received",
			"ok": bool(load.pod_received),
			"label": _("POD Received"),
			"text": _("Marked received on {0}").format(load.load_number)
			if load.pod_received
			else _("{0} has no POD yet.").format(load.load_number),
		},
		{
			"key": "duplicate_invoice",
			"ok": not duplicate,
			"label": _("Duplicate Invoice Number"),
			"text": _("Also on freight bill {0}").format(duplicate)
			if duplicate
			else _("No other freight bill has {0} from {1}").format(
				doc.carrier_invoice, _carrier_title(doc.carrier)
			),
		},
		{
			"key": "within_tolerance",
			"ok": not outside,
			"label": _("Within Tolerance"),
			"text": _("Tolerance {0} or {1}% per line (Settings → Billing). {2}").format(
				allowed,
				percent,
				_("Every billed line with an agreed amount is within it.")
				if not outside
				else ", ".join(f"{r.accessorial or _(r.line_type)} {r.check}" for r in outside),
			),
		},
	]


def dispute_message(doc, load) -> str:
	"""A message Finance copies to tell the carrier (Vecto sends nothing, board 207)."""
	return _(
		"Hello {0}, about your invoice {1} for load {2}: {3} We will pay {4}. Please send a corrected invoice or reply "
		"if you disagree."
	).format(
		_carrier_title(doc.carrier),
		doc.carrier_invoice,
		load.load_number,
		cstr(doc.dispute_reason).strip(),
		fmt_money(flt(doc.pay_amount), currency=doc.currency)
		+ (
			_(" plus {0} tax").format(fmt_money(flt(doc.tax), currency=doc.currency)) if flt(doc.tax) else ""
		),  # the charges in dispute are before tax; the tax is paid as billed
	)


# --- writes -------------------------------------------------------------------------------------------------------
def _result(dry_run: bool) -> dict:
	return {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"preview": None,
		"errors": [],
		"bill": None,
	}


def _not_permitted(result: dict, what: str) -> dict:
	result["errors"] = [
		_error("NOT_PERMITTED", _("Only TMS Finance or a TMS Admin {0} freight bills.").format(what))
	]
	return result


def money(value) -> float | None:
	"""An amount as sent, or None when it isn't a finite number (flt would read it as 0)."""
	if isinstance(value, bool):
		return None
	try:
		amount = float(value)
	except TypeError, ValueError:
		return None
	return flt(amount, 2) if math.isfinite(amount) else None


def parse_lines(lines: list[dict] | None) -> tuple[list[dict], list[dict]]:
	"""[{charge, billed, description}] as entered (charge Linehaul, Fuel Surcharge or a charge code) into bill rows,
	and the errors."""
	rows, errors = [], []
	for i, line in enumerate(lines or [], start=1):
		charge = cstr(line.get("charge") or line.get("accessorial") or line.get("line_type")).strip()
		billed = line.get("billed", line.get("amount"))
		if not charge:
			errors.append(_error("INVALID_VALUE", _("Line {0}: pick the charge.").format(i), field="lines"))
			continue
		if billed in (None, "") or money(billed) is None or money(billed) < 0:
			errors.append(
				_error("INVALID_VALUE", _("Line {0}: the amount is 0 or more.").format(i), field="lines")
			)
			continue
		if charge in ("Linehaul", "Fuel Surcharge"):
			row = {"line_type": charge, "accessorial": None}
		elif frappe.db.get_value("Accessorial", charge, "is_active"):
			row = {"line_type": "Charge", "accessorial": charge}
		else:
			errors.append(
				_error(
					"UNKNOWN_CHARGE",
					_("Line {0}: {1} isn't Linehaul, Fuel Surcharge or an active charge code.").format(
						i, charge
					),
					_("Use one from vecto.api.charge.search."),
					field="lines",
				)
			)
			continue
		rows.append(
			{**row, "billed": flt(billed, 2), "description": cstr(line.get("description")).strip() or None}
		)
	if not rows and not errors:
		errors.append(
			_error("NO_LINES", _("Enter at least one charge from the carrier's invoice."), field="lines")
		)
	return rows, errors


def create(values: dict, *, dry_run: bool = True) -> dict:
	"""Enter a carrier's invoice (205): preview, then save. Codes: NOT_PERMITTED, LOAD_NOT_FOUND, WRONG_CARRIER,
	DUPLICATE_INVOICE, NO_LINES, UNKNOWN_CHARGE, INVALID_VALUE, VALIDATION. `other_bills` warns of another bill from
	this carrier for the load (205b)."""
	result = _result(dry_run)
	if not frappe.has_permission("Freight Bill", "create") or not can_manage():
		return _not_permitted(result, _("enter"))
	values = values or {}
	load_name = resolve_load(cstr(values.get("load")))
	if not load_name or not frappe.db.exists("Load Order", load_name):
		result["errors"] = [_error("LOAD_NOT_FOUND", _("No such load."), field="load")]
		return result
	if not frappe.has_permission("Load Order", "read", load_name):
		result["errors"] = [_error("LOAD_NOT_FOUND", _("No such load you can read."), field="load")]
		return result
	load = frappe.get_doc("Load Order", load_name)
	carrier = cstr(values.get("carrier")) or load.assigned_carrier
	errors = []
	if not carrier or load.assigned_carrier != carrier:
		errors.append(
			_error(
				"WRONG_CARRIER",
				_("{0} isn't carried by {1}.").format(
					load.load_number, _carrier_title(carrier) or carrier or "—"
				),
				_("Pick a load with this carrier."),
				field="load",
			)
		)
	invoice = cstr(values.get("carrier_invoice")).strip()
	if not invoice:
		errors.append(
			_error("INVALID_VALUE", _("Enter the carrier's invoice number."), field="carrier_invoice")
		)
	elif carrier and duplicate_of(carrier, invoice):
		errors.append(
			_error(
				"DUPLICATE_INVOICE",
				_("{0} from {1} is already on freight bill {2}.").format(
					invoice, _carrier_title(carrier), duplicate_of(carrier, invoice)
				),
				_("Open that bill instead; a carrier's invoice is entered once."),
				field="carrier_invoice",
			)
		)
	if not values.get("bill_date"):
		values = {**values, "bill_date": today()}  # the site's business date, not the browser's or UTC
	rows, line_errors = parse_lines(values.get("lines"))
	errors += line_errors
	tax = money(values.get("tax")) if values.get("tax") not in (None, "") else 0.0
	if tax is None or tax < 0:
		errors.append(_error("INVALID_VALUE", _("Tax is an amount, 0 or more."), field="tax"))
	if errors:
		result["errors"] = errors
		return result
	doc = frappe.get_doc(
		{
			"doctype": "Freight Bill",
			"carrier": carrier,
			"load_order": load.name,
			"currency": load.currency,  # set, so a site default currency doesn't fill it in
			"carrier_invoice": invoice,
			"bill_date": getdate(values.get("bill_date")),
			"due_date": getdate(values["due_date"]) if values.get("due_date") else None,
			"attachment": values.get("attachment") or None,
			"tax": tax,
			"lines": rows,
		}
	)
	doc.flags.vecto_freight_bill_entered = (
		True  # entered through Vecto: validate_bill keeps its lines as given
	)
	doc.flags.vecto_category = "Received"  # checked under the status lock when it saves (_set_status)
	mark = realtime_mark()
	frappe.db.savepoint("vecto_freight_bill")
	try:
		if (
			dry_run
		):  # checked as a save would, without inserting: a preview uses no document number (ADR-0008)
			doc.bill_number = numbering.render(
				numbering.number_format("Freight Bill"), numbering.peek("Freight Bill")
			)
			validate_bill(doc)
		else:
			doc.insert()
	except frappe.ValidationError as e:
		rollback_quietly("vecto_freight_bill", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The freight bill couldn't be saved."))]
		return result
	others = bills_for_load(load.name, carrier, doc.name)
	notes = (
		[
			_("{0} already has a bill from {1}: {2}.").format(
				load.load_number, _carrier_title(carrier), ", ".join(others)
			)
		]
		if others
		else []
	)
	result.update(
		ok=True,
		other_bills=others,
		preview=preview(
			changes=[
				field_change("Freight Bill", None, "bill_number", None, doc.bill_number),
				field_change("Freight Bill", None, "status", None, doc.status),
				field_change("Freight Bill", None, "billed_total", None, doc.billed_total),
				field_change("Freight Bill", None, "audit", None, doc.audit),
				*[
					field_change(
						"Freight Bill Line",
						None,
						r.accessorial or r.line_type,
						None,
						f"{flt(r.billed)} · {r.check}",
					)
					for r in doc.lines
				],
			],
			notifications=notes,
		),
		bill=_shape(doc, load),
	)
	if dry_run:
		rollback_quietly("vecto_freight_bill", mark)
		result["bill"]["name"] = None
	return result


def approve(
	name: str,
	lines: list[dict] | None = None,
	*,
	modified: str | None = None,
	expected: float | None = None,
	dry_run: bool = True,
) -> dict:
	"""Approve a bill into the carrier's Purchase Invoice (206c): preview, then create it with the approved amounts.
	`lines` [{line, approved, reason, decision}] edits rows first (decision Accepted or Cut for a Not Agreed line).
	`modified`: the bill as previewed; a bill changed since is refused (RECORD_CHANGED), so the invoice is the preview's.
	`expected`: the amount the preview showed; the load can change what is agreed without touching the bill (a charge
	approved since), so a different amount to pay is refused too (RECORD_CHANGED).
	Codes: NOT_PERMITTED, RECORD_CHANGED, NOT_OPEN, NOT_DECIDED, CANT_ACCEPT, REASON_REQUIRED, INVALID_VALUE,
	NOTHING_TO_PAY, and the Purchase Invoice's own (NOT_BILLABLE, ALREADY_BILLED, BILLING_SETUP, VALIDATION)."""
	result = _result(dry_run)
	doc = _doc(name, "write")
	if not can_manage():
		return _not_permitted(result, _("approve"))
	# Row locks on the bill, then its load, until the transaction ends. Locking reads (FOR UPDATE) see the latest
	# committed rows, not this transaction's snapshot, so two approvals can't both read the same balance to pay.
	doc = frappe.get_doc("Freight Bill", doc.name, for_update=True)  # the bill first: its load can't move now
	load = frappe.get_doc("Load Order", doc.load_order, for_update=True)
	if _changed_since(doc, modified, result):
		return result
	category = category_of(doc.status)
	if category not in OPEN:
		result["errors"] = [
			_error(
				"NOT_OPEN",
				_("{0} is {1}: only a Received or Disputed bill is approved.").format(
					doc.bill_number, doc.status
				),
			)
		]
		return result
	audit(doc, load)
	errors = _apply_edits(doc, lines)
	if errors:
		result["errors"] = errors
		return result
	undecided = [r for r in doc.lines if r.check == "Not Agreed" and not r.decision]
	if undecided:
		result["errors"] = [
			_error(
				"NOT_DECIDED",
				_("Accept or cut {0} before approving.").format(
					", ".join(r.accessorial or _(r.line_type) for r in undecided)
				),
			)
		]
		return result
	bad = [r for r in doc.lines if r.decision == "Accepted" and r.line_type != "Charge"]
	if bad:
		result["errors"] = [
			_error(
				"CANT_ACCEPT",
				_("{0} isn't on {1}: change the load's carrier rate, or cut the line.").format(
					", ".join(_(r.line_type) for r in bad), load.load_number
				),
			)
		]
		return result
	if expected is not None and payable(doc) != flt(expected, 2):  # what the invoice pays, tax included
		result["errors"] = [
			_error(
				"RECORD_CHANGED",
				_("{0} would now pay {1}, not the {2} you previewed.").format(
					doc.bill_number,
					fmt_money(payable(doc), currency=doc.currency),
					fmt_money(flt(expected), currency=doc.currency),
				),
				_("The load changed since. Preview again."),
			)
		]
		return result
	mark = realtime_mark()
	frappe.db.savepoint("vecto_freight_bill_approve")
	try:
		changes, notes = _approve(doc, load)
	except FreightBillError as e:
		rollback_quietly("vecto_freight_bill_approve", mark)
		frappe.clear_last_message()
		result["errors"] = (
			e.args[0] if e.args and isinstance(e.args[0], list) else [_error("VALIDATION", cstr(e))]
		)
		return result
	except frappe.ValidationError as e:
		rollback_quietly("vecto_freight_bill_approve", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The bill couldn't be approved."))]
		return result
	result.update(ok=True, preview=preview(changes=changes, notifications=notes), bill=_shape(doc, load))
	if dry_run:
		rollback_quietly("vecto_freight_bill_approve", mark)
	return result


def _apply_edits(doc, lines: list[dict] | None) -> list[dict]:
	by_name = {r.name: r for r in doc.lines}
	errors = []
	for edit in lines or []:
		row = by_name.get(cstr(edit.get("line")))
		if not row:
			errors.append(
				_error("INVALID_VALUE", _("{0} has no line {1}.").format(doc.bill_number, edit.get("line")))
			)
			continue
		if "decision" in edit:
			decision = cstr(edit.get("decision")) or None
			if decision not in (None, "Accepted", "Cut"):
				errors.append(_error("INVALID_VALUE", _("A decision is Accepted or Cut."), field="decision"))
				continue
			if row.check != "Not Agreed" and decision:
				errors.append(
					_error("INVALID_VALUE", _("Only a Not Agreed line is accepted or cut."), field="decision")
				)
				continue
			row.decision = decision
			row.approved = default_approved(row)
		if "reason" in edit:
			row.reason = cstr(edit.get("reason")).strip() or None
		if edit.get("approved") not in (None, ""):
			if money(edit.get("approved")) is None:
				errors.append(
					_error("INVALID_VALUE", _("The approved amount is a number."), field="approved")
				)
				continue
			if row.check == "Not Agreed" and row.decision != "Accepted":
				continue  # a cut or undecided line pays nothing
			row.approved = money(edit.get("approved"))
	for row in doc.lines:
		if flt(row.approved) < 0 or flt(row.approved) > flt(row.billed):
			errors.append(
				_error(
					"INVALID_VALUE",
					_("{0}: approve 0 to the {1} billed.").format(
						row.accessorial or _(row.line_type), flt(row.billed)
					),
					field="approved",
				)
			)
		elif row.agreed is not None and flt(row.approved) > flt(row.agreed) and not row.reason:
			errors.append(
				_error(
					"REASON_REQUIRED",
					_("{0}: give the reason for approving more than the agreed {1}.").format(
						row.accessorial or _(row.line_type), flt(row.agreed)
					),
					field="reason",
				)
			)
	doc.approved_total = flt(sum(flt(r.approved) for r in doc.lines), 2)
	doc.payable_total = payable(doc)
	if not errors and doc.approved_total <= 0:
		errors.append(
			_error("NOTHING_TO_PAY", _("Nothing on {0} is approved to pay.").format(doc.bill_number))
		)
	return errors


def _approve(doc, load) -> tuple[list[dict], list[str]]:
	"""Inside the caller's savepoint: accepted charges onto the load, the Purchase Invoice, the bill to Approved."""
	notes = []
	before_buy = flt(load.total_buy)
	for row in doc.lines:
		if row.decision != "Accepted" or row.load_charge:
			continue
		# This bill's invoice takes the charge: charge_approved doesn't add it to another draft (billing.py).
		frappe.flags.vecto_charge_for_freight_bill = True
		try:
			added = charges.add(
				load.name,
				row.accessorial,
				carrier_rate=flt(row.billed),
				billable_to="Carrier",
				as_amount=True,  # the money the carrier billed, not the code's percent
				description=_("Freight bill {0}").format(doc.bill_number),
				dry_run=False,
			)
			if not added["ok"]:
				raise FreightBillError(added["errors"])
			if added["approval"] != "Approved":
				approved = charges.approve(
					load.name,
					added["charge"],
					note=_("Accepted on freight bill {0}").format(doc.bill_number),
					dry_run=False,
				)
				if not approved["ok"]:
					raise FreightBillError(approved["errors"])
		finally:
			frappe.flags.vecto_charge_for_freight_bill = False
		row.load_charge = added["charge"]
		notes.append(
			_("{0} {1} is added to {2} as an approved carrier charge.").format(
				row.accessorial, flt(row.billed), load.load_number
			)
		)
	load = frappe.get_doc("Load Order", load.name)
	main = billing.open_invoices("Purchase Invoice", load.name)
	args = {
		"bill_no": doc.carrier_invoice,
		"bill_date": cstr(doc.bill_date),
		"due_date": cstr(doc.due_date) if doc.due_date else None,
		"lines": _invoice_lines(doc, load),
		"tax": flt(doc.tax),
		"dry_run": False,
	}
	if not main:
		invoice = billing.purchase_invoice(load.name, **args)
	elif frappe.db.get_value("Purchase Invoice", main[0], "docstatus") == 0:
		raise FreightBillError(
			[
				_error(
					"FIRST_INVOICE_DRAFT",
					_("{0}'s carrier invoice {1} is still a draft.").format(load.load_number, main[0]),
					_("Submit it in ERPNext first; this bill then goes on a supplemental invoice."),
				)
			]
		)
	else:
		# A later bill for the load (an extra charge): its own supplemental Purchase Invoice.
		invoice = billing.supplemental_invoice(load.name, "purchase", **args)
	if not invoice["ok"]:
		raise FreightBillError(invoice["errors"])
	before_status = doc.status
	# A submitted invoice fired its on_submit before the bill linked it, so the bill is Posted here.
	_set_status(doc, "Posted" if invoice.get("submitted") else "Approved")
	doc.purchase_invoice = invoice["invoice"]
	doc.flags.vecto_freight_bill = True
	doc.save()
	state = _("Submitted") if invoice.get("submitted") else _("Draft")
	items = ", ".join(
		f"{r.accessorial or _(r.line_type)} {fmt_money(flt(r.approved), currency=doc.currency)}"
		for r in doc.lines
		if flt(r.approved)
	)
	changes = [
		field_change("Freight Bill", doc.name, "status", before_status, doc.status),
		field_change(
			"Purchase Invoice",
			None,
			"created",
			None,
			f"{invoice['invoice']} · {state} · {fmt_money(payable(doc), currency=doc.currency)}",
		),
		field_change("Purchase Invoice", None, "items", None, items),
		field_change("Load Order", load.name, "carrier_pay", before_buy, doc.approved_total),
	]
	notes += (invoice.get("preview") or {}).get("notifications") or []
	if not invoice.get("submitted"):
		notes.append(
			_("Finance submits the draft in ERPNext; then the bill reads Posted. Approving is not paying.")
		)
	return changes, notes


def _invoice_lines(doc, load) -> list[dict]:
	"""The Purchase Invoice lines: one per approved amount, each charge on its charge code's Item."""
	items = billing._items()
	codes = billing._charge_items(load)
	own = {row.load_charge for row in doc.lines if row.load_charge}
	# A hand-entered total includes the load's approved carrier charges: its Linehaul line carries them, as
	# billing.invoice_lines does, so they are marked invoiced and no supplemental invoice bills them again.
	included = (
		[r.name for r in billing.uninvoiced_charges(load, "purchase") if r.name not in own]
		if load.rate_override
		else []
	)
	# An agreed charge Finance approved at 0 was reviewed on this bill: it is linked to the invoice too, so no
	# supplemental invoice pays it later. A Missing From Bill charge stays open for a later bill.
	reviewed = [
		row.load_charge
		for row in doc.lines
		if row.load_charge and flt(row.approved) <= 0 and row.check != "Missing From Bill"
	]
	out = []
	for row in doc.lines:
		if flt(row.approved) <= 0:
			continue
		if row.line_type == "Linehaul":
			item, text = items["linehaul_item"], _("Linehaul {0}").format(load.load_number)
		elif row.line_type == "Fuel Surcharge":
			item, text = items["fsc_item"], _("Fuel surcharge {0}").format(load.load_number)
		else:
			item = codes.get(row.accessorial) or items["accessorial_item"]
			text = " · ".join(filter(None, [row.accessorial, row.description]))
		out.append(
			{
				"item_code": item,
				"description": f"{text} ({doc.bill_number})",
				"qty": 1,
				"rate": flt(row.approved),
				"charges": [row.load_charge]
				if row.load_charge
				else (included if row.line_type == "Linehaul" else []),
			}
		)
	if out and reviewed:
		out[0]["charges"] = [*out[0]["charges"], *reviewed]
	return out


def dispute(
	name: str,
	reason: str,
	pay_amount: float | None = None,
	*,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Dispute a Received bill (207): record the reason and what we'll pay. Sends nothing to the carrier.
	`modified`: the bill as previewed; a bill changed since is refused (RECORD_CHANGED).
	Codes: NOT_PERMITTED, RECORD_CHANGED, NOT_OPEN, REASON_REQUIRED, INVALID_VALUE, VALIDATION."""
	result = _result(dry_run)
	doc = _doc(name, "write")
	if not can_manage():
		return _not_permitted(result, _("dispute"))
	doc = frappe.get_doc(
		"Freight Bill", doc.name, for_update=True
	)  # a locking read: the latest committed bill
	if _changed_since(doc, modified, result):
		return result
	if category_of(doc.status) != "Received":
		result["errors"] = [
			_error(
				"NOT_OPEN",
				_("{0} is {1}: only a Received bill is disputed.").format(doc.bill_number, doc.status),
			)
		]
		return result
	if not cstr(reason).strip():
		result["errors"] = [_error("REASON_REQUIRED", _("Say why the bill is disputed."), field="reason")]
		return result
	load = frappe.get_doc("Load Order", doc.load_order)
	audit(doc, load)
	pay = doc.approved_total if pay_amount in (None, "") else money(pay_amount)
	if pay is None or pay < 0 or pay > flt(doc.billed_total):
		result["errors"] = [
			_error(
				"INVALID_VALUE",
				_("We pay 0 to the {0} billed.").format(flt(doc.billed_total)),
				field="pay_amount",
			)
		]
		return result
	before = doc.status
	_set_status(doc, "Disputed")
	doc.dispute_reason, doc.pay_amount = cstr(reason).strip(), pay
	changes = [
		field_change("Freight Bill", doc.name, "status", before, doc.status),
		field_change("Freight Bill", doc.name, "dispute_reason", None, doc.dispute_reason),
		field_change("Freight Bill", doc.name, "pay_amount", None, pay),
	]
	notes = [_("Vecto sends nothing to the carrier; tell them by phone or email.")]
	return _save(doc, load, result, dry_run, changes, notes, message=True)


def resolve(
	name: str,
	action: str,
	*,
	lines: list[dict] | None = None,
	carrier_invoice: str | None = None,
	bill_date: str | None = None,
	tax: float | None = None,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Resolve a disputed bill (207a, 207b): `corrected` records the carrier's corrected bill (its lines replace the
	billed ones, audited again, back to Received; `tax` its tax, when given); `accept_as_billed` approves every line at the billed amount.
	`modified`: the bill as previewed; a bill changed since is refused (RECORD_CHANGED).
	Codes: NOT_PERMITTED, RECORD_CHANGED, NOT_OPEN, INVALID_VALUE, NO_LINES, UNKNOWN_CHARGE, DUPLICATE_INVOICE, and
	approve's."""
	result = _result(dry_run)
	if action not in ("corrected", "accept_as_billed"):
		raise frappe.ValidationError(_("action is corrected or accept_as_billed"))
	doc = _doc(name, "write")
	if not can_manage():
		return _not_permitted(result, _("resolve"))
	if _changed_since(doc, modified, result):
		return result
	if category_of(doc.status) != "Disputed":
		result["errors"] = [
			_error(
				"NOT_OPEN",
				_("{0} is {1}: only a Disputed bill is resolved.").format(doc.bill_number, doc.status),
			)
		]
		return result
	if action == "accept_as_billed":
		audit(doc)  # in memory: the load may have agreed a charge since the dispute, as approve() will see
		reason = doc.dispute_reason or _("Accepted as billed")
		edits = []
		for r in doc.lines:
			if r.check == "Missing From Bill":
				continue
			edit = {"line": r.name, "reason": r.reason or _("Accepted as billed: {0}").format(reason)}
			if r.check == "Not Agreed":
				edit["decision"] = "Accepted"
			edit["approved"] = flt(r.billed)
			edits.append(edit)
		return approve(doc.name, edits, modified=modified, dry_run=dry_run)
	rows, errors = parse_lines(lines)
	new_tax = doc.tax if tax in (None, "") else money(tax)
	if new_tax is None or new_tax < 0:
		errors.append(_error("INVALID_VALUE", _("Tax is an amount, 0 or more."), field="tax"))
	invoice = cstr(carrier_invoice).strip() or doc.carrier_invoice
	if invoice != doc.carrier_invoice and duplicate_of(doc.carrier, invoice, doc.name):
		errors.append(
			_error(
				"DUPLICATE_INVOICE",
				_("{0} from {1} is already on freight bill {2}.").format(
					invoice, _carrier_title(doc.carrier), duplicate_of(doc.carrier, invoice, doc.name)
				),
				field="carrier_invoice",
			)
		)
	if errors:
		result["errors"] = errors
		return result
	load = frappe.get_doc("Load Order", doc.load_order)
	before = {
		"status": doc.status,
		"billed_total": doc.billed_total,
		"tax": doc.tax,
		"carrier_invoice": doc.carrier_invoice,
	}
	doc.carrier_invoice = invoice
	doc.tax = new_tax
	if bill_date and getdate(bill_date) != getdate(doc.bill_date):
		from_terms = doc.due_date and cstr(doc.due_date) == cstr(due_from_terms(doc.carrier, doc.bill_date))
		doc.bill_date = getdate(bill_date)
		if from_terms:
			doc.due_date = (
				None  # came from the carrier's terms: worked out again from the new date (validate_bill)
			)
	_set_status(doc, "Received")
	doc.set("lines", rows)
	audit(doc, load)
	changes = [
		field_change("Freight Bill", doc.name, field, old, doc.get(field))
		for field, old in before.items()
		if doc.get(field) != old
	]
	changes.append(field_change("Freight Bill", doc.name, "audit", None, doc.audit))
	return _save(doc, load, result, dry_run, changes, [])


def _save(doc, load, result: dict, dry_run: bool, changes: list, notes: list, message: bool = False) -> dict:
	doc.flags.vecto_freight_bill = True  # Dispute and Resolve: their own checks ran, not a plain edit
	mark = realtime_mark()
	frappe.db.savepoint("vecto_freight_bill")
	try:
		doc.save()
	except frappe.ValidationError as e:
		rollback_quietly("vecto_freight_bill", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The freight bill couldn't be saved."))]
		return result
	result.update(ok=True, preview=preview(changes=changes, notifications=notes), bill=_shape(doc, load))
	if message:
		result["message"] = dispute_message(doc, load)
	if dry_run:
		rollback_quietly("vecto_freight_bill", mark)
	return result


def _changed_since(doc, modified: str | None, result: dict) -> bool:
	"""A bill changed since the caller's preview is refused, so what is created is what the preview showed."""
	if not modified or get_datetime(modified) == get_datetime(doc.modified):
		return False
	result["errors"] = [
		_error(
			"RECORD_CHANGED",
			_("Someone changed {0} since you previewed it.").format(doc.bill_number),
			_("Preview again to approve the bill as it is now."),
		)
	]
	return True


def approve_matched(
	names: list[str], *, versions: dict | None = None, amounts: dict | None = None, dry_run: bool = True
) -> dict:
	"""Approve the selected bills whose every line Matches or is Within Tolerance (211c, 211a); the others are
	skipped with the reason. Each bill on its own: one failing doesn't stop the rest. `versions` {bill: modified} from
	the preview's approve rows: a bill changed since is skipped (RECORD_CHANGED) rather than approved unseen; `amounts`
	{bill: amount} likewise, so a bill whose amount moved with its load is not approved at a sum nobody saw. Returns
	{ok, dry_run, preview: {approve: [...], skip: [...]}, results, errors}. Codes: NO_BILLS, TOO_MANY_BILLS,
	NOTHING_TO_APPROVE."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"preview": None,
		"results": [],
		"errors": [],
	}
	names = list(dict.fromkeys(n for n in names or [] if n))
	if not names:
		result["errors"] = [_error("NO_BILLS", _("Select the freight bills to approve."))]
		return result
	if len(names) > MAX_RUN:
		result["errors"] = [
			_error("TOO_MANY_BILLS", _("Approve at most {0} bills at a time.").format(MAX_RUN))
		]
		return result
	if not can_manage():
		return _not_permitted(result, _("approve"))
	ready, skip = [], []
	for ref in names:
		name = _resolve(ref)
		if not name or not frappe.has_permission("Freight Bill", "read", name):
			skip.append(
				{"bill": ref, "bill_number": ref, "code": "NOT_FOUND", "reason": _("No such freight bill.")}
			)
			continue
		doc = frappe.get_doc("Freight Bill", name)
		row = {"bill": doc.name, "bill_number": doc.bill_number}
		if not frappe.has_permission("Load Order", "read", doc.load_order):
			skip.append({**row, "code": "NOT_FOUND", "reason": _("No such freight bill.")})
			continue  # as _doc: no audit of a load the user can't read
		if category_of(doc.status) not in OPEN:
			skip.append({**row, "code": "NOT_OPEN", "reason": _("Already {0}").format(doc.status)})
			continue
		audit(doc)
		worst = [r.check for r in doc.lines if r.check and r.check not in MATCHED]
		if worst:
			first = min(worst, key=CHECK_ORDER.index)
			skip.append({**row, "code": "NOT_MATCHED", "reason": _(first)})
			continue
		check = _run_one(doc.name, dry_run=True)
		if check["ok"]:
			ready.append(
				{
					**row,
					"carrier_title": _carrier_title(doc.carrier),
					"amount": flt(check["bill"]["payable"]),  # what its invoice pays, tax included
					"currency": doc.currency,
					"modified": cstr(doc.modified),
				}
			)
		else:
			skip.append({**row, "code": check["errors"][0]["code"], "reason": check["errors"][0]["message"]})
	result["preview"] = {"approve": ready, "skip": skip}
	if not ready:
		result["errors"] = [
			_error(
				"NOTHING_TO_APPROVE",
				_("None of these bills can be approved as matched."),
				_("See why each is skipped."),
			)
		]
		return result
	if dry_run:
		result["ok"] = True
		return result
	for row in ready:
		if versions is not None and row["bill"] not in versions:
			# A version map names the bills the caller previewed for approval; one that only matches since isn't run.
			result["results"].append(
				{
					"bill": row["bill"],
					"bill_number": row["bill_number"],
					"ok": False,
					"purchase_invoice": None,
					"errors": [
						_error(
							"RECORD_CHANGED",
							_("{0} wasn't in the preview's approvals.").format(row["bill_number"]),
							_("Preview again to approve it."),
						)
					],
				}
			)
			continue
		done = _run_one(
			row["bill"],
			modified=(versions or {}).get(row["bill"]),
			expected=(amounts or {}).get(row["bill"]),
			dry_run=False,
		)
		result["results"].append(
			{
				"bill": row["bill"],
				"bill_number": row["bill_number"],
				"ok": bool(done["ok"]),
				"purchase_invoice": (done.get("bill") or {}).get("purchase_invoice"),
				"errors": done["errors"],
			}
		)
	result["ok"] = any(r["ok"] for r in result["results"])
	return result


def _run_one(name: str, *, modified: str | None = None, expected: float | None = None, dry_run: bool) -> dict:
	"""One bill of an Approve Matched run, isolated: an exception skips only that bill."""
	mark = realtime_mark()
	frappe.db.savepoint("vecto_freight_bill_run")
	try:
		done = approve(name, modified=modified, expected=expected, dry_run=dry_run)
	except Exception as e:  # one bill failing (an ERPNext error) must not stop the others
		rollback_quietly("vecto_freight_bill_run", mark)
		frappe.clear_last_message()
		denied = isinstance(e, frappe.PermissionError)
		return {
			"ok": False,
			"bill": None,
			"errors": [_error("NOT_PERMITTED" if denied else "VALIDATION", cstr(e) or _("Not approved."))],
		}
	if not done["ok"]:
		rollback_quietly("vecto_freight_bill_run", mark)
	return done


# --- ERPNext events -----------------------------------------------------------------------------------------------
def on_purchase_invoice_submit(doc, method=None) -> None:
	"""Purchase Invoice on_submit: its freight bill reads Posted."""
	_follow_invoice(doc.name, "Posted")


def on_purchase_invoice_gone(doc, method=None) -> None:
	"""Purchase Invoice on_cancel / on_trash: its freight bill is open again, to approve anew or dispute."""
	_follow_invoice(doc.name, "Received", clear=True)


def keep_bill_tax(doc, method=None) -> None:
	"""Purchase Invoice before_validate: an invoice a freight bill approved into keeps the bill's tax. ERPNext doesn't
	add Item Tax Template taxes to it on a later save, as it didn't when Approve made it (billing.set_freight_tax)."""
	if (
		doc.get("vecto_load_order")
		and not doc.is_new()
		and frappe.db.exists("Freight Bill", {"purchase_invoice": doc.name})
	):
		doc.flags.dont_auto_add_taxes = True


def check_purchase_invoice(doc, method=None) -> None:
	"""Purchase Invoice before_submit: an invoice a freight bill approved into pays what the bill approved. Edited in
	ERPNext since (another amount), it is refused until it matches again or the bill is approved anew."""
	if not frappe.db.exists("DocType", "Freight Bill"):
		return
	bill = frappe.db.get_value(
		"Freight Bill",
		{"purchase_invoice": doc.name},
		["bill_number", "approved_total", "tax", "carrier", "currency", "load_order"],
		as_dict=True,
	)
	if not bill:
		return
	supplier = frappe.db.get_value("Carrier", bill.carrier, "erpnext_supplier")
	if doc.vecto_load_order != bill.load_order:
		frappe.throw(
			_("{0} is for freight bill {1}: it stays on that bill's load.").format(
				doc.name, bill.bill_number
			),
			FreightBillError,
			title=_("Not What Was Approved"),
		)
	if doc.supplier != supplier or doc.currency != bill.currency:
		frappe.throw(
			_("{0} is for freight bill {1}: its supplier is {2} and its currency {3}.").format(
				doc.name, bill.bill_number, supplier, bill.currency
			),
			FreightBillError,
			title=_("Not What Was Approved"),
		)
	precision = doc.precision("net_total") or 2
	if flt(doc.net_total, precision) != flt(bill.approved_total, precision):
		frappe.throw(
			_("{0} is for freight bill {1}, approved at {2}; it now comes to {3}.").format(
				doc.name, bill.bill_number, flt(bill.approved_total, 2), flt(doc.net_total, 2)
			),
			FreightBillError,
			title=_("Not What Was Approved"),
		)
	# Taxes added to the total are the bill's tax, no more; a deduction only ERPNext's withholding (from the
	# Supplier's Tax Withholding Category), never one typed onto the invoice to pay less than approved.
	legit = _withholding_accounts(doc)
	typed = [
		t
		for t in doc.get("taxes") or []
		if t.add_deduct_tax == "Deduct"
		and billing.posted_tax(t)  # a withholding row ERPNext cleared when TDS was turned off deducts nothing
		and not (t.get("is_tax_withholding_account") and t.account_head in legit)
	]
	if typed:
		frappe.throw(
			_(
				"{0} is for freight bill {1}: a deduction other than tax withholding isn't on the approved bill."
			).format(doc.name, bill.bill_number),
			FreightBillError,
			title=_("Not What Was Approved"),
		)
	added = flt(
		sum(
			billing.posted_tax(t)
			for t in doc.get("taxes") or []
			if t.add_deduct_tax != "Deduct" and t.category in ("Total", "Valuation and Total")
		),
		precision,
	)
	if flt(doc.get("write_off_amount"), precision):
		frappe.throw(
			_(
				"{0} is for freight bill {1}: a write-off isn't on the approved bill. Settle a difference on payment."
			).format(doc.name, bill.bill_number),
			FreightBillError,
			title=_("Not What Was Approved"),
		)
	withheld = flt(
		sum(
			billing.posted_tax(t)
			for t in doc.get("taxes") or []
			if t.add_deduct_tax == "Deduct"
			and t.get("is_tax_withholding_account")
			and t.account_head in legit
		),
		precision,
	)
	# What the supplier is owed, rounded as ERPNext pays it, plus what is withheld for tax: the approved lines and tax.
	owed = flt(
		doc.grand_total if doc.disable_rounded_total else (doc.rounded_total or doc.grand_total), precision
	)
	if added == flt(bill.tax, precision) and flt(owed + withheld, precision) != flt(
		flt(bill.approved_total) + flt(bill.tax), precision
	):
		frappe.throw(
			_("{0} is for freight bill {1}, to pay {2}; it now pays {3}.").format(
				doc.name, bill.bill_number, flt(flt(bill.approved_total) + flt(bill.tax), 2), owed
			),
			FreightBillError,
			title=_("Not What Was Approved"),
		)
	if added != flt(bill.tax, precision):
		frappe.throw(
			_("{0} is for freight bill {1}, with {2} tax; its taxes now come to {3}.").format(
				doc.name, bill.bill_number, flt(bill.tax, 2), added
			),
			FreightBillError,
			title=_("Not What Was Approved"),
		)


def _withholding_accounts(doc) -> set:
	"""The accounts ERPNext withholds tax to on this invoice (ERPNext v16): those of the Tax Withholding Categories its
	items and withholding entries name, for the company, when the invoice applies withholding (ERPNext works out the
	amounts on save). A deduction marked withholding on any other account was typed in."""
	if not doc.get("apply_tds") or doc.get("override_tax_withholding_entries"):
		return set()  # none, or amounts typed over ERPNext's: not the withholding ERPNext works out
	categories = {r.get("tax_withholding_category") for r in doc.get("items") or []} | {
		r.get("tax_withholding_category") for r in doc.get("tax_withholding_entries") or []
	}
	categories.discard(None)
	categories.discard("")
	if not categories:
		return set()
	return set(
		frappe.get_all(
			"Tax Withholding Account",
			filters={
				"parent": ["in", list(categories)],
				"parenttype": "Tax Withholding Category",
				"company": doc.company,
			},
			pluck="account",
		)
	)


def check_delete(doc) -> None:
	"""A bill on a live Purchase Invoice is its audit record: cancel or delete the invoice first."""
	if doc.purchase_invoice and frappe.db.get_value(
		"Purchase Invoice", doc.purchase_invoice, "docstatus"
	) in (0, 1):
		frappe.throw(
			_("{0} is on Purchase Invoice {1}: cancel or delete the invoice in ERPNext first.").format(
				doc.bill_number, doc.purchase_invoice
			),
			FreightBillError,
		)


def _follow_invoice(invoice: str, category: str, clear: bool = False) -> None:
	if not frappe.db.exists("DocType", "Freight Bill"):
		return
	for bill, approved, tax in frappe.get_all(
		"Freight Bill",
		filters={"purchase_invoice": invoice},
		fields=["name", "approved_total", "tax"],
		as_list=True,
	):
		values = {"status": default_status(category)}
		if (
			_locked_category(values["status"]) != category
		):  # moved in Settings meanwhile: the invoice action retries
			frappe.throw(
				_("{0} was moved to another category in Settings just now. Try again.").format(
					values["status"]
				),
				FreightBillError,
			)
		if clear:
			# Open again: it pays its approved lines and tax, not what the gone invoice posted.
			values.update(purchase_invoice=None, payable_total=flt(flt(approved) + flt(tax), 2))
		# ERPNext's own action on the invoice decides the bill's state: who submits or cancels the invoice may not
		# edit freight bills, and the bill only mirrors it, so it is set directly (not a user edit).
		frappe.db.set_value("Freight Bill", bill, values)
		frappe.get_doc("Freight Bill", bill).add_comment(
			"Info", _("Purchase Invoice {0}: the bill is now {1}.").format(invoice, values["status"])
		)


# --- helpers ------------------------------------------------------------------------------------------------------
def _resolve(ref: str) -> str | None:
	if not ref:
		return None
	if frappe.db.exists("Freight Bill", ref):
		return ref
	return frappe.db.get_value("Freight Bill", {"bill_number": ref}, "name")


def _doc(ref: str, ptype: str):
	name = _resolve(cstr(ref))
	if not name:
		raise frappe.DoesNotExistError(_("Freight bill {0} not found").format(ref))
	if not frappe.has_permission("Freight Bill", ptype, name):
		raise frappe.PermissionError(_("Not permitted to {0} freight bill {1}").format(ptype, ref))
	doc = frappe.get_doc("Freight Bill", name)
	# A bill is audited against its load (lane, POD, rates): no bill without the load's read permission.
	if not frappe.has_permission("Load Order", "read", doc.load_order):
		raise frappe.PermissionError(_("Not permitted to read the load of freight bill {0}").format(ref))
	return doc


def _lane(load) -> str | None:
	row = add_titles([{"origin": load.get("origin"), "destination": load.get("destination")}])[0]
	return " → ".join(filter(None, [row.get("origin_title"), row.get("destination_title")])) or None


def _carrier_title(carrier: str | None) -> str | None:
	return frappe.db.get_value("Carrier", carrier, "carrier_name") if carrier else None


def _carrier_titles(names) -> dict:
	names = [n for n in names if n]
	if not names:
		return {}
	return dict(
		frappe.get_all(
			"Carrier", filters={"name": ["in", names]}, fields=["name", "carrier_name"], as_list=True
		)
	)


def _status_info(names) -> dict:
	names = [n for n in names if n]
	if not names:
		return {}
	return {
		r.name: r
		for r in frappe.get_all(
			"Freight Bill Status", filters={"name": ["in", names]}, fields=["name", "category", "color"]
		)
	}


def _payments(invoices) -> dict:
	"""{Purchase Invoice: {status, outstanding, total, submitted}} from ERPNext, in one query: Unpaid, Partly Paid,
	Paid, Draft (208a). Only invoices the user may read: payment details follow Purchase Invoice permissions."""
	invoices = [i for i in invoices if i]
	if not invoices or not frappe.has_permission("Purchase Invoice", "read"):
		return {}
	rows = frappe.get_list(
		"Purchase Invoice",
		filters={"name": ["in", invoices]},
		fields=[
			"name",
			"status",
			"docstatus",
			"outstanding_amount",
			"grand_total",
			"rounded_total",
			"currency",
			"party_account_currency",
			"conversion_rate",
		],
		limit_page_length=0,  # every invoice asked for, not get_list's first 20
	)
	return {r.name: _payment(r) for r in rows}


def _payment(row) -> dict:
	"""Outstanding and total in the invoice's own currency: ERPNext keeps outstanding in the payable account's currency,
	so a foreign-currency invoice's outstanding is converted back with its rate (AGENTS §4: explicit currency)."""
	outstanding = flt(row.outstanding_amount)
	if row.party_account_currency and row.party_account_currency != row.currency and flt(row.conversion_rate):
		outstanding = outstanding / flt(row.conversion_rate)
	return {
		"status": row.status,
		"submitted": row.docstatus == 1,
		"outstanding": flt(outstanding, 2),
		# ERPNext's outstanding is against the rounded total when the invoice is rounded.
		"total": flt(row.get("rounded_total") or row.grand_total),
		"currency": row.currency,
	}
