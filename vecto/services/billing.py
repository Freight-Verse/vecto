# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Invoices from loads (brief 0020): draft ERPNext Sales and Purchase Invoices, linked to the load.

ERPNext is the ledger: Vecto builds the draft with ERPNext's own APIs and never submits it. Lines follow
`compute_load_totals`, so the invoice equals the load's total sell (customer) or total buy (carrier). A dry run does
everything inside a savepoint and rolls back, so the preview carries ERPNext's own validation.
"""

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_url_to_form, getdate, nowdate
from frappe.utils.messages import clear_last_message

from vecto.services import charges
from vecto.services.load_lifecycle import move_to_category, transition
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.status import default_status, error, get_status

SALES_FROM = ("Delivered",)  # plus a billable cancellation
# A load whose customer invoice was cancelled stays in Billing when the person who cancelled may not change it; it
# is invoiced again from there (maintainer decision 2026-12-29), with the same POD and rate checks.
REINVOICE_FROM = ("Billing",)
PURCHASE_FROM = ("Delivered", "Billing", "Closed")
CUSTOMER_SIDE = charges.CUSTOMER_SIDE
CARRIER_SIDE = charges.CARRIER_SIDE
DOCTYPE = {"sales": "Sales Invoice", "purchase": "Purchase Invoice"}
LINK = {"sales": "sales_invoice", "purchase": "purchase_invoice"}  # on Load Accessorial Detail


class BillingError(frappe.ValidationError):
	pass


class TotalsMismatch(BillingError):
	pass


class TaxSetup(BillingError):
	"""A freight bill with tax, and no purchase tax template to post it to."""


class ChangedSincePreview(BillingError):
	pass


def _flag(value) -> bool | None:
	"""A yes/no sent as JSON or text; anything else is None, which matches nothing."""
	if isinstance(value, bool):
		return value
	return {"1": True, "true": True, "0": False, "false": False}.get(cstr(value).strip().lower())


def _differs(expect: dict, load, doc, party: str, created, submit: bool, precision: int) -> bool:
	"""The invoice about to be made isn't the one a preview showed: amount, currency, submit mode, the load's shipper
	(read under the lock), or its ERPNext party. A preview that created the party (`party_new`) has no name for it:
	then the invoice must create it too, or use one this request created for an earlier load of the same shipper."""
	if not isinstance(expect, dict) or "party" not in expect:
		return True  # a preview always says its party: null when it creates one
	# A preview that showed no party (`party` null) created it; `party_new` says so too.
	if expect.get("party_new") or not expect.get("party"):
		made_here = frappe.flags.get("vecto_parties_created") or {}
		if not created and made_here.get(load.shipper) != party:
			return True  # the shipper was linked to an existing customer since the preview
		if created and cstr(expect.get("customer_title")) != cstr(doc.get("customer_name")):
			return True  # the shipper was renamed since: the customer made isn't the one the preview named
	return (
		not isinstance(expect, dict)
		or cstr(expect.get("shipper")) != cstr(load.shipper)
		or flt(expect.get("amount"), precision) != flt(doc.net_total, precision)
		or cstr(expect.get("currency")) != cstr(doc.currency)
		or _flag(expect.get("submit")) != submit
		or (bool(expect.get("party")) and cstr(expect.get("party")) != cstr(party))
	)


# --- lines ----------------------------------------------------------------------------------------------------
def invoice_lines(load, side: str, *, supplemental: bool = False) -> list[dict]:
	"""[{item_code, description, qty, rate, charge}] for `side` ("sales" or "purchase"), matching
	compute_load_totals: linehaul, fuel and the approved charges of that side not yet on an invoice, each charge on
	its charge code's Item. A supplemental invoice has only those charges (brief 0038)."""
	items = _items()
	open_charges = uninvoiced_charges(load, side)
	if supplemental:
		return [_charge_line(load, row, items, side) for row in open_charges]
	if load.rate_override:
		# The typed total, less the charges still on another invoice of this side (a supplemental one).
		line = _line(
			items["linehaul_item"], _("Freight for {0}").format(load.load_number), 1, _expected(load, side)
		)
		return [{**line, "charges": [r.name for r in open_charges]}]
	base, fsc = ("sell_rate", "fsc_sell") if side == "sales" else ("buy_rate", "fsc_buy")
	lines = []
	if flt(load.get(base)):
		lines.append(
			_line(items["linehaul_item"], _("Linehaul {0}").format(load.load_number), 1, load.get(base))
		)
	if flt(load.get(fsc)):
		lines.append(
			_line(items["fsc_item"], _("Fuel surcharge {0}").format(load.load_number), 1, load.get(fsc))
		)
	return lines + [_charge_line(load, row, items, side) for row in open_charges]


def uninvoiced_charges(load, side: str) -> list:
	"""The load's approved charges with an amount on `side`, not yet on an invoice of that side."""
	return [
		r
		for r in load.get("accessorials") or []
		if charges.counts(r) and charges.side_amount(r, side) and not r.get(LINK[side])
	]


def _charge_line(load, row, items: dict, side: str) -> dict:
	item = _charge_items(load).get(row.accessorial) or items["accessorial_item"]
	text = " · ".join(filter(None, [row.accessorial, row.description])) or _("Accessorial")
	qty, rate = flt(row.quantity or 1), charges.side_rate(row, side)
	if qty != int(qty) and _whole_numbers_only(item):
		# The Item's unit takes whole numbers only (Nos): one line for the amount, the quantity in the description.
		text = _("{0} ({1} at {2})").format(text, qty, rate)
		qty, rate = 1, flt(qty * rate)
	return {**_line(item, text, qty, rate), "charges": [row.name]}


def _whole_numbers_only(item: str) -> bool:
	uom = frappe.db.get_value("Item", item, "stock_uom")
	return bool(uom and frappe.db.get_value("UOM", uom, "must_be_whole_number"))


def _charge_items(load) -> dict:
	"""{charge code: its Item}, in one query for the load's charges."""
	names = list({r.accessorial for r in load.get("accessorials") or [] if r.accessorial})
	if not names:
		return {}
	return dict(
		frappe.get_all("Accessorial", filters={"name": ["in", names]}, fields=["name", "item"], as_list=True)
	)


def merge_same_items(lines: list[dict]) -> list[dict]:
	"""One line per item: ERPNext refuses a Purchase Invoice with the same item twice unless Buying Settings allows
	it. Merged lines keep the total (qty 1, rate = the sum) and join the descriptions."""
	merged: dict = {}
	for line in lines:
		if line["item_code"] not in merged:
			merged[line["item_code"]] = dict(line)
			continue
		first = merged[line["item_code"]]
		amount = flt(first["qty"] * first["rate"]) + flt(line["qty"] * line["rate"])
		first.update(
			qty=1,
			rate=amount,
			description=f"{first['description']}; {line['description']}",
			charges=first.get("charges", []) + line.get("charges", []),
		)
	return list(merged.values())


def _line(item_code: str, description: str, qty: float, rate: float) -> dict:
	return {"item_code": item_code, "description": description, "qty": flt(qty), "rate": flt(rate)}


# --- open invoices ----------------------------------------------------------------------------------------------
def open_invoices(
	doctype: str,
	load_name: str,
	exclude: str | None = None,
	*,
	supplemental: bool | None = False,
) -> list[str]:
	"""Draft or submitted (not cancelled) invoices of `doctype` that link the load: the main one by default,
	supplemental ones with supplemental=True, both with None. A plain read: a locking one on this non-unique index takes
	gap locks, and two requests invoicing different loads could deadlock on their inserts."""
	if not load_name:
		return []
	filters = {"vecto_load_order": load_name, "docstatus": ["<", 2]}
	if supplemental is not None:
		filters["vecto_supplemental"] = 1 if supplemental else 0
	if exclude:
		filters["name"] = ["!=", exclude]
	return frappe.get_all(doctype, filters=filters, pluck="name")


SUMMARY_FIELDS = [
	"name",
	"status",
	"docstatus",
	"posting_date",
	"grand_total",
	"outstanding_amount",
	"currency",
	"vecto_supplemental",
]


def load_invoices(load_name: str) -> list[dict]:
	"""The load's Sales and Purchase Invoices, newest first.

	A user who may read the invoice DocType gets the full row (party, url). Anyone else who may read the load gets a
	summary of the load's own invoices: number, status, date, totals; no party and no link (maintainer, 2026-12-15:
	ERPNext has no read-only invoice role, and its permissions stay untouched).
	"""
	if not load_name or not frappe.has_permission("Load Order", "read", load_name):
		return []  # an empty name would read the DocType's permission and match every invoice without a load
	out = []
	for doctype, party in (("Sales Invoice", "customer"), ("Purchase Invoice", "supplier")):
		full = bool(frappe.has_permission(doctype, "read"))
		reader = (
			frappe.get_list if full else frappe.get_all
		)  # get_all: the summary, for this load's invoices only
		for row in reader(
			doctype,
			filters={"vecto_load_order": load_name},
			fields=SUMMARY_FIELDS + ([party] if full else []),
			order_by="creation desc",
		):
			row.update(
				doctype=doctype,
				party=row.pop(party) if full else None,
				url=get_url_to_form(doctype, row.name) if full else None,
				summary_only=not full,
			)
			out.append(row)
	return out


# --- create -------------------------------------------------------------------------------------------------------
def sales_invoice(
	load_name: str, *, submit: bool | None = None, expect: dict | None = None, dry_run: bool = True
) -> dict:
	"""Preview or create the customer's draft Sales Invoice; the load moves to Billing. `expect` ({amount, currency,
	shipper, party, submit} from a preview) refuses an invoice that would differ from it, checked on the invoice as built
	under the load's lock.

	Returns {ok, dry_run, replayed, load, invoice, invoice_url, lines, net_total, currency, shipper, party, party_created,
	preview, errors}. Codes: NOT_BILLABLE, NO_POD, NO_CUSTOMER_RATE, ALREADY_INVOICED, BILLING_SETUP, TOTALS_MISMATCH,
	CHANGED_SINCE_PREVIEW, VALIDATION.
	"""
	load = _load(load_name, "Sales Invoice")
	result = _result(load, dry_run)
	status = get_status(load.status)
	errors = []
	if not may_sales_invoice(status):
		errors.append(
			error(
				"NOT_BILLABLE",
				_("{0} is {1}: a customer invoice is made once the load is delivered.").format(
					load.load_number, load.status
				),
			)
		)
	if (
		status
		and status.category in REINVOICE_FROM
		and not frappe.has_permission("Load Order", "write", load)  # the locked document, not a fresh read
	):
		# Invoicing from Delivered checks this through the move to Billing; a load already in Billing skips that move.
		errors.append(
			error(
				"NOT_PERMITTED",
				_("Not permitted to change {0}.").format(load.load_number),
				_("Ask someone who can edit loads to invoice it."),
			)
		)
	errors += sales_blockers(load, status)
	if open_invoices("Sales Invoice", load.name):
		errors.append(
			error("ALREADY_INVOICED", _("{0} already has a customer invoice.").format(load.load_number))
		)
	errors += _setup_errors()
	if errors:
		result["errors"] = errors
		return result
	return _create(load, "sales", result, dry_run, submit=submit, expect=expect)


def may_sales_invoice(status) -> bool:
	"""Whether a load in this status may get its customer invoice: delivered, a billable cancellation, or left in
	Billing by a cancelled invoice. The Billing tab and the invoice action use this one rule."""
	return bool(status) and (
		status.category in (*SALES_FROM, *REINVOICE_FROM)
		or (status.category == "Cancelled" and bool(status.billable_cancellation))
	)


def _status_log(load) -> list:
	"""The load's Load Status Log rows; read from the database when the load came from a field query."""
	rows = load.get("status_log")
	if rows is None and load.get("name"):
		rows = frappe.get_all(
			"Load Status Log",
			filters={"parenttype": "Load Order", "parent": load.name},
			fields=["status", "timestamp", "idx"],
		)
	return rows or []


def needs_pod(status, log_rows, statuses: dict | None = None) -> bool:
	"""A delivered load needs its POD for the customer invoice; a billable cancellation (no delivery) doesn't. A load
	left in Billing by a cancelled invoice needs it as the status it had before Billing did."""
	if status.category in SALES_FROM:
		return True
	if status.category in REINVOICE_FROM:
		look = statuses.get if statuses is not None else get_status
		came_from = status_before_billing(log_rows, statuses, fallback=False)
		before = (look(came_from) if came_from else None) or {}  # unknown history: the POD is needed
		return not (before.get("category") == "Cancelled" and before.get("billable_cancellation"))
	return False


def sales_blockers(load, status=None) -> list[dict]:
	"""What keeps a load that may be invoiced from its customer invoice (brief 0040, boards 209, 209a, 210b): the
	POD, then the customer rate. The Billing tab shows the same list, so the screen and the rule agree."""
	status = status or get_status(load.status)
	out = []
	if status and not load.pod_received and needs_pod(status, _status_log(load)):
		# A billable cancellation has no delivery, so it needs no POD.
		out.append(
			error(
				"NO_POD",
				_("{0} has no POD yet: a customer invoice is made once the POD is received.").format(
					load.load_number
				),
				_("Mark the POD received on the load first."),
			)
		)
	if flt(load.total_sell) <= 0:
		out.append(
			error(
				"NO_CUSTOMER_RATE",
				_("{0} has no customer rate: there is nothing to invoice.").format(load.load_number),
				_("Enter the customer rate on the load first."),
			)
		)
	return out


def purchase_invoice(
	load_name: str,
	*,
	bill_no: str | None = None,
	bill_date: str | None = None,
	bill_amount: float | None = None,
	submit: bool | None = None,
	lines: list[dict] | None = None,
	due_date: str | None = None,
	tax: float | None = None,
	dry_run: bool = True,
) -> dict:
	"""Preview or create the carrier's Purchase Invoice. No status change. With `bill_amount` (the carrier's bill
	total), a bill further from the approved cost than the tolerance in TMS Settings is refused. With `lines`
	([{item_code, description, qty, rate, charges}], from an approved freight bill, brief 0040) the invoice has those
	lines and amounts instead of the load's carrier side, and `due_date` (the carrier's) is the invoice's. With `tax`
	(the freight bill's tax amount) the invoice's taxes are that amount, on the carrier's purchase tax template.

	Codes: NOT_BILLABLE, NO_CARRIER, ALREADY_BILLED, BILLING_SETUP, BILL_MISMATCH, TOTALS_MISMATCH, TAX_SETUP,
	VALIDATION.
	"""
	load = _load(load_name, "Purchase Invoice")
	result = _result(load, dry_run)
	status = get_status(load.status)
	errors = []
	if not status or status.category not in PURCHASE_FROM:
		errors.append(
			error(
				"NOT_BILLABLE",
				_("{0} is {1}: the carrier bill is made once the load is delivered.").format(
					load.load_number, load.status
				),
			)
		)
	if not load.assigned_carrier:
		errors.append(error("NO_CARRIER", _("{0} has no carrier.").format(load.load_number)))
	if open_invoices("Purchase Invoice", load.name):
		errors.append(error("ALREADY_BILLED", _("{0} already has a carrier bill.").format(load.load_number)))
	errors += _setup_errors()
	if errors:
		result["errors"] = errors
		return result
	return _create(
		load,
		"purchase",
		result,
		dry_run,
		submit=submit,
		bill_amount=bill_amount,
		bill_no=bill_no,
		bill_date=bill_date,
		due_date=due_date,
		tax=tax,
		given_lines=lines,
	)


def supplemental_invoice(
	load_name: str,
	side: str,
	*,
	bill_no: str | None = None,
	bill_date: str | None = None,
	bill_amount: float | None = None,
	submit: bool | None = None,
	lines: list[dict] | None = None,
	due_date: str | None = None,
	tax: float | None = None,
	dry_run: bool = True,
) -> dict:
	"""Preview or create a supplemental invoice (brief 0038): approved charges of `side` that came after its invoice
	was submitted, on a second invoice for the same load. No status change. With `lines` (a later freight bill's
	approved lines, brief 0040) and `due_date`, the invoice has those, as purchase_invoice does.

	Codes: INVALID_SIDE, NOT_SUBMITTED, NOTHING_TO_BILL, BILLING_SETUP, BILL_MISMATCH, VALIDATION.
	"""
	if side not in DOCTYPE:
		raise frappe.ValidationError(_("side must be sales or purchase"))
	load = _load(load_name, DOCTYPE[side])
	result = _result(load, dry_run)
	main = open_invoices(DOCTYPE[side], load.name)
	errors = []
	if not main or frappe.db.get_value(DOCTYPE[side], main[0], "docstatus") != 1:
		errors.append(
			error(
				"NOT_SUBMITTED",
				_("{0} has no submitted {1} yet.").format(load.load_number, _(DOCTYPE[side])),
				_("Approved charges go on the first invoice, or on its draft."),
			)
		)
	elif lines is None and not uninvoiced_charges(load, side):
		errors.append(
			error(
				"NOTHING_TO_BILL", _("{0} has no approved charges left to invoice.").format(load.load_number)
			)
		)
	errors += _setup_errors()
	if errors:
		result["errors"] = errors
		return result
	extra = (
		{"bill_no": bill_no, "bill_date": bill_date, "due_date": due_date, "tax": tax}
		if side == "purchase"
		else {}
	)
	return _create(
		load,
		side,
		result,
		dry_run,
		submit=submit,
		bill_amount=bill_amount,
		supplemental=True,
		given_lines=lines,
		**extra,
	)


def _create(
	load,
	side: str,
	result: dict,
	dry_run: bool,
	*,
	submit: bool | None = None,
	bill_amount: float | None = None,
	supplemental: bool = False,
	given_lines: list[dict] | None = None,
	expect: dict | None = None,
	**extra,
) -> dict:
	"""Build, check and insert the invoice. `submit` None follows TMS Settings → New Invoices; an explicit submit
	needs ERPNext's own submit permission, the setting without it leaves a draft (maintainer, 2026-12-15 and
	2026-12-24)."""
	sales = side == "sales"
	doctype = DOCTYPE[side]
	notes = []
	if submit is None:
		submit = frappe.db.get_single_value("TMS Settings", "invoice_submit") == "Submit"
		if submit and not frappe.has_permission(doctype, "submit"):
			submit = False
			notes.append(_("Saved as a draft: you can't submit a {0}.").format(_(doctype)))
	elif submit and not frappe.has_permission(doctype, "submit"):
		raise frappe.PermissionError(_("Not permitted to submit a {0}").format(_(doctype)))
	lines = given_lines if given_lines is not None else invoice_lines(load, side, supplemental=supplemental)
	if not sales and not frappe.db.get_single_value("Buying Settings", "allow_multiple_items"):
		lines = merge_same_items(lines)
	expected = (
		flt(sum(flt(line["qty"] * line["rate"]) for line in lines))
		if supplemental or given_lines is not None
		else _expected(load, side)
	)
	if bill_amount not in (None, ""):
		mismatch = bill_mismatch(flt(bill_amount), expected, load.currency)
		if mismatch:
			result["errors"] = [mismatch]
			return result
		if flt(bill_amount) != expected:
			notes.append(
				_(
					"The carrier billed {0}; the invoice is for the approved {1}, within the tolerance."
				).format(flt(bill_amount), expected)
			)
	result.update(
		lines=[
			{**{k: v for k, v in line.items() if k != "charges"}, "amount": flt(line["qty"] * line["rate"])}
			for line in lines
		],
		currency=load.currency,
	)
	mark = realtime_mark()
	frappe.db.savepoint("vecto_billing")
	try:
		party, created = (
			ensure_customer(load, load.shipper) if sales else ensure_supplier(load, load.assigned_carrier)
		)
		doc = _build(doctype, load, party, lines, supplemental=supplemental, **extra)
		precision = doc.precision("net_total") or 2
		if flt(doc.net_total, precision) != flt(expected, precision):
			raise TotalsMismatch(
				_("The invoice comes to {0} but the load's total is {1}.").format(doc.net_total, expected)
			)
		if created and not dry_run:  # a preview's party is rolled back: only one really made counts
			# For this shipper only: another shipper with the same name may find it by name, and isn't its owner.
			frappe.flags.vecto_parties_created = {
				**(frappe.flags.get("vecto_parties_created") or {}),
				load.shipper: party,
			}
		if expect is not None and _differs(expect, load, doc, party, created, bool(submit), precision):
			raise ChangedSincePreview(
				_("{0} changed since the preview: preview again to see what it invoices now.").format(
					load.load_number
				)
			)
		doc.insert()
		if extra.get("tax") is not None:
			added = flt(sum(posted_tax(t) for t in doc.taxes if t.add_deduct_tax != "Deduct"), precision)
			if added != flt(extra["tax"], precision):  # ERPNext added or changed a tax on save
				raise TotalsMismatch(
					_("The invoice's taxes come to {0}, not the bill's {1}.").format(added, flt(extra["tax"]))
				)
			withheld = sum(
				posted_tax(t)
				for t in doc.taxes
				if t.add_deduct_tax == "Deduct" and t.get("is_tax_withholding_account")
			)
			# Submitted below before the bill links it: the checks check_purchase_invoice makes on a later submit.
			if flt(doc.write_off_amount, precision) or flt(doc.grand_total + withheld, precision) != flt(
				expected + flt(extra["tax"]), precision
			):
				raise TotalsMismatch(
					_("The invoice pays {0}, not the bill's {1}.").format(
						doc.grand_total, flt(expected + flt(extra["tax"]), precision)
					)
				)
		for line in lines:
			for charge in line.get("charges") or []:
				frappe.db.set_value(
					"Load Accessorial Detail", charge, LINK[side], doc.name, update_modified=False
				)
		if submit:
			doc.submit()  # posts to the ledger; a dry run rolls it back with everything else
		changes = [
			field_change(doctype, None, "net_total", None, doc.net_total),
			field_change(doctype, None, "docstatus", None, _("Submitted") if submit else _("Draft")),
		]
		if created:
			changes.insert(0, field_change(created[0], None, "created", None, created[1]))
		if sales and not supplemental and (get_status(load.status) or {}).get("category") != "Billing":
			before = load.status
			moved = move_to_category(load.name, "Billing", source="System")
			if not moved["ok"]:
				raise BillingError(moved["errors"][0]["message"])
			after = frappe.db.get_value("Load Order", load.name, "status")
			changes.append(field_change("Load Order", load.name, "status", before, after))
	except BillingError as e:
		rollback_quietly("vecto_billing", mark)
		code = (
			"TOTALS_MISMATCH"
			if isinstance(e, TotalsMismatch)
			else "TAX_SETUP"
			if isinstance(e, TaxSetup)
			else "CHANGED_SINCE_PREVIEW"
			if isinstance(e, ChangedSincePreview)
			else "VALIDATION"
		)
		result["errors"] = [error(code, cstr(e))]
		return result
	except frappe.UniqueValidationError as e:
		if "vecto_main_of" not in cstr(e):
			rollback_quietly("vecto_billing", mark)
			clear_last_message()
			result["errors"] = [error("VALIDATION", cstr(e) or _("ERPNext refused the invoice."))]
			return result
		# Another request made the load's main invoice of this kind while this one waited: the database's unique key
		# (`vecto_main_of`) refuses a second, whatever this transaction's snapshot shows.
		rollback_quietly("vecto_billing", mark)
		clear_last_message()
		result["errors"] = [
			error(
				"ALREADY_INVOICED" if side == "sales" else "ALREADY_BILLED",
				_("{0} already has a {1}.").format(load.load_number, _(DOCTYPE[side])),
				_("Reload to see it."),
			)
		]
		return result
	except frappe.ValidationError as e:
		rollback_quietly("vecto_billing", mark)
		clear_last_message()
		result["errors"] = [error("VALIDATION", cstr(e) or _("ERPNext refused the invoice."))]
		return result
	result.update(
		ok=True,
		submitted=bool(submit),
		net_total=doc.net_total,
		party=party,
		shipper=load.shipper,
		party_created=({"doctype": created[0], "name": created[1]} if created else None),
		preview=preview(changes=changes, notifications=notes),
	)
	if dry_run:
		rollback_quietly("vecto_billing", mark)  # everything ran; nothing stays
		return result
	result.update(invoice=doc.name, invoice_url=get_url_to_form(doctype, doc.name))
	return result


def _build(
	doctype: str,
	load,
	party: str,
	lines: list[dict],
	bill_no=None,
	bill_date=None,
	supplemental=False,
	due_date=None,
	tax=None,
):
	settings = frappe.get_cached_doc("TMS Settings")
	sales = doctype == "Sales Invoice"
	doc = frappe.new_doc(doctype)
	doc.update(
		{
			"company": settings.default_company,
			"customer" if sales else "supplier": party,
			"posting_date": nowdate(),
			"set_posting_time": 1,
			"currency": load.currency,
			"vecto_load_order": load.name,
			"vecto_supplemental": 1 if supplemental else 0,
			"remarks": (_("Supplemental for load {0}") if supplemental else _("Load {0}")).format(
				load.load_number
			),
		}
	)
	if not sales:
		doc.bill_no = bill_no
		doc.bill_date = getdate(bill_date) if bill_date else None
	for line in lines:
		values = {k: v for k, v in line.items() if k != "charges"}
		doc.append("items", {**values, "uom": frappe.db.get_value("Item", line["item_code"], "stock_uom")})
	set_line_accounts(doc, doc.items)
	doc.set_missing_values()
	if due_date:
		# The carrier's invoice says when it is due: one payment on that date, not the Supplier's terms.
		doc.payment_terms_template = None
		doc.set("payment_schedule", [])
		doc.due_date = getdate(due_date)
	if tax is not None and not sales:
		set_freight_tax(doc, flt(tax))
	doc.calculate_taxes_and_totals()
	return doc


def posted_tax(row) -> float:
	"""A tax row's amount as posted: after an invoice discount where one applies (ERPNext keeps the amount before it in
	`tax_amount`), and 0 when the discount takes it to 0."""
	after = row.get("tax_amount_after_discount_amount")
	return flt(row.tax_amount if after is None else after)


def purchase_tax_template(doc) -> str | None:
	"""The ERPNext Purchase Taxes and Charges Template for this carrier's invoice: the one ERPNext picked (Tax Rule or
	the Supplier's), else one for the Supplier's tax category, else the company's default."""
	from erpnext.accounts.party import set_taxes

	supplier_category, group = frappe.db.get_value(
		"Supplier", doc.supplier, ["tax_category", "supplier_group"]
	) or (None, None)
	category = doc.get("tax_category") or supplier_category  # the invoice's: an address may set its own
	# The Tax Rules for this invoice's date first: ERPNext's own pick on the new invoice reads them without a date.
	template = set_taxes(
		doc.supplier,
		"Supplier",
		doc.posting_date,
		doc.company,
		supplier_group=group,  # a Tax Rule for another supplier group doesn't apply
		tax_category=category,
		billing_address=doc.get("supplier_address"),  # this invoice's addresses, not the Supplier's defaults
		shipping_address=doc.get("shipping_address"),
	)
	# Not the template ERPNext picked when the invoice was set up: it read the Tax Rules without a date, so it may be
	# from an expired or future rule.
	if not template:
		filters = {"company": doc.company, "disabled": 0}
		# Only one that applies: of two for the category, which accounts the tax posts to isn't known (TAX_SETUP).
		for found in (
			{**filters, "tax_category": category} if category else None,
			# The company's default, if it isn't for another tax category.
			{**filters, "is_default": 1, "tax_category": ["in", ["", category or ""]]},
		):
			names = (
				frappe.get_all("Purchase Taxes and Charges Template", filters=found, pluck="name", limit=2)
				if found
				else []
			)
			if names:
				template = names[0] if len(names) == 1 else None
				break
	return template


def set_freight_tax(doc, tax: float) -> None:
	"""A freight bill's tax on its Purchase Invoice: the carrier's invoice says how much, the template where it posts.
	ERPNext first works out the template's own amounts for this invoice (each row on its own base: the net total, a
	previous row, a fixed amount); the bill's tax is then split over the added rows in those proportions (CGST and
	SGST, say), each row taking its share of what is left so the rows add up to the tax. No tax: no tax rows.
	Withholding (TDS) stays ERPNext's, from the Supplier's Tax Withholding Category."""
	from erpnext.controllers.accounts_controller import _get_taxes_and_charges

	template = purchase_tax_template(doc) if tax else None  # before clearing: ERPNext's own pick comes first
	doc.set("taxes", [])
	doc.taxes_and_charges = None
	# The bill says the tax: ERPNext doesn't add more on save (Item Tax Templates, with "add taxes from item tax template").
	doc.flags.dont_auto_add_taxes = True
	doc.disable_rounded_total = 1  # pays the approved lines plus the tax to the cent, as the bill showed
	if not tax:
		return
	rows = _get_taxes_and_charges("Purchase Taxes and Charges Template", template) if template else []
	if not rows:
		raise TaxSetup(
			_(
				"The bill has {0} tax, and no purchase tax template applies to {1}. Set one in ERPNext."
			).format(tax, doc.supplier)
		)
	# The whole template as ERPNext would charge it on this invoice (rows refer to earlier rows by position); the
	# added rows' amounts are the proportions.
	for row in rows:
		doc.append("taxes", row)
	doc.calculate_taxes_and_totals()
	shares = [
		(t, flt(t.tax_amount))
		for t in doc.taxes
		if t.add_deduct_tax != "Deduct"
		and t.category in ("Total", "Valuation and Total")
		and flt(t.tax_amount) > 0
	]
	doc.set("taxes", [])
	if not shares:  # exempt or zero-rated here: no account to post the carrier's tax to
		raise TaxSetup(
			_("The bill has {0} tax, and {1}'s purchase tax template charges none on this invoice.").format(
				tax, doc.supplier
			)
		)
	precision = doc.precision("tax_amount", "taxes") or 2
	left, weight_left = flt(tax, precision), sum(w for _t, w in shares)
	for i, (row, weight) in enumerate(shares):
		amount = left if i == len(shares) - 1 else flt(left * weight / weight_left, precision)
		left, weight_left = flt(left - amount, precision), weight_left - weight
		doc.append(
			"taxes",
			{
				"charge_type": "Actual",
				"category": row.category,  # Valuation and Total stays so: a non-recoverable tax is still capitalised
				"add_deduct_tax": "Add",
				"account_head": row.account_head,
				"description": row.description or row.account_head,
				"cost_center": row.cost_center,
				"tax_amount": amount,
			},
		)
	doc.taxes_and_charges = template


def set_line_accounts(doc, rows) -> None:
	"""The TMS Settings freight income or carrier cost account on each line whose Item has no account of its own for
	the company: a charge code's Item with its own income or expense account posts there (brief 0038), and ERPNext
	fills it in."""
	settings = frappe.get_cached_doc("TMS Settings")
	field, account = (
		("income_account", settings.default_freight_income_account)
		if doc.doctype == "Sales Invoice"
		else ("expense_account", settings.default_carrier_cost_account)
	)
	if not account or frappe.db.get_value("Account", account, "company") != doc.company:
		return  # none set, or of another company (it would be refused): ERPNext's defaults apply
	own = set(
		frappe.get_all(
			"Item Default",
			filters={
				"parenttype": "Item",
				"parent": ["in", list({r.item_code for r in rows})],
				"company": doc.company,
				field: ["is", "set"],
			},
			pluck="parent",
		)
	)
	for row in rows:
		if row.item_code not in own:
			row.set(field, account)


def _expected(load, side: str) -> float:
	"""The side's total less the approved charges already on an invoice of that side."""
	total = flt(load.total_sell if side == "sales" else load.total_buy)
	invoiced = sum(
		charges.side_amount(r, side)
		for r in load.get("accessorials") or []
		if charges.counts(r) and r.get(LINK[side])
	)
	return flt(total - invoiced)


def bill_mismatch(bill_amount: float, approved: float, currency: str | None) -> dict | None:
	"""BILL_MISMATCH when the carrier's bill is further from the approved cost than both tolerances in TMS Settings
	(an amount and a percent of the approved cost; a bill within either passes)."""
	difference = flt(bill_amount - approved, 2)
	if within_tolerance(bill_amount, approved):
		return None
	return error(
		"BILL_MISMATCH",
		_("The carrier billed {0} {1}; the approved cost is {2} ({3} difference).").format(
			currency or "", bill_amount, approved, difference
		),
		_(
			"Add the missing charges (unplanned ones wait for approval), or ask the carrier to correct the bill."
		),
	)


def tolerance(agreed: float) -> float:
	"""How far a billed amount may be from `agreed`: the larger of the amount and the percent of `agreed` in TMS
	Settings → Billing. The same rule for a whole bill and for each line of a freight bill (brief 0040)."""
	settings = frappe.get_cached_doc("TMS Settings")
	return flt(
		max(
			flt(settings.get("bill_tolerance_amount")),
			flt(agreed) * flt(settings.get("bill_tolerance_percent")) / 100,
		),
		2,
	)


def within_tolerance(billed: float, agreed: float) -> bool:
	return abs(flt(flt(billed) - flt(agreed), 2)) <= tolerance(agreed)


def charge_approved(load, row) -> list[str]:
	"""A charge was approved after the load had an invoice: on a draft of its side it is added as a line; after a
	submitted one it waits for a supplemental invoice. Returns the notes for the preview."""
	notes = []
	for side in ("sales", "purchase"):
		if row.get(LINK[side]) or not charges.side_amount(row, side):
			continue
		if side == "purchase" and frappe.flags.vecto_charge_for_freight_bill:
			continue  # accepted on a freight bill: that bill's own invoice takes it (freight_bill._approve)
		doctype = DOCTYPE[side]
		invoices = open_invoices(doctype, load.name, supplemental=None)
		reviewed = [n for n in invoices if side == "purchase" and from_freight_bill(n)]
		invoices = [n for n in invoices if n not in reviewed]
		draft = next((n for n in invoices if frappe.db.get_value(doctype, n, "docstatus") == 0), None)
		if reviewed and not invoices:
			# The invoice holds what Finance approved on the carrier's bill: a later charge goes on the next bill.
			notes.append(
				_("{0} {1} is from freight bill {2}: this goes on the carrier's next bill.").format(
					_(doctype), reviewed[0], from_freight_bill(reviewed[0])
				)
			)
		elif draft and frappe.has_permission(doctype, "write", draft):
			doc = frappe.get_doc(doctype, draft)
			line = _charge_line(load, row, _items(), side)
			values = {k: v for k, v in line.items() if k != "charges"}
			same = next((i for i in doc.items if i.item_code == line["item_code"]), None)
			if (
				same
				and side == "purchase"
				and not frappe.db.get_single_value("Buying Settings", "allow_multiple_items")
			):
				# As merge_same_items: ERPNext refuses the same item twice on a Purchase Invoice here.
				same.update(
					{
						"rate": flt(same.qty * same.rate) + flt(values["qty"] * values["rate"]),
						"qty": 1,
						"description": f"{same.description}; {values['description']}",
					}
				)
			else:
				added = doc.append(
					"items", {**values, "uom": frappe.db.get_value("Item", line["item_code"], "stock_uom")}
				)
				set_line_accounts(doc, [added])
				doc.set_missing_values()
			doc.calculate_taxes_and_totals()
			doc.save()
			frappe.db.set_value(
				"Load Accessorial Detail", row.name, LINK[side], doc.name, update_modified=False
			)
			notes.append(_("Added to draft {0} {1}.").format(_(doctype), doc.name))
		elif invoices and not draft:
			notes.append(
				_("{0} {1} is submitted: this goes on a supplemental invoice.").format(
					_(doctype), invoices[0]
				)
			)
	return notes


def from_freight_bill(purchase_invoice: str) -> str | None:
	"""The freight bill (its number) approved into this Purchase Invoice, if any (brief 0040)."""
	if not frappe.db.exists("DocType", "Freight Bill"):
		return None
	return frappe.db.get_value("Freight Bill", {"purchase_invoice": purchase_invoice}, "bill_number")


def locked_draft(load_name: str, row) -> str | None:
	"""A draft invoice of the charge's side that this user can't edit. An approval then can't add the charge to it, so
	the charge waits for finance instead of being approved past the draft (brief 0038)."""
	for side in ("sales", "purchase"):
		if not charges.on_side(row, side) or row.get(LINK[side]):
			continue
		doctype = DOCTYPE[side]
		for name in open_invoices(doctype, load_name, supplemental=None):
			if side == "purchase" and from_freight_bill(name):
				continue  # an approval doesn't join it (charge_approved)
			if frappe.db.get_value(doctype, name, "docstatus") == 0 and not frappe.has_permission(
				doctype, "write", name
			):
				return name
	return None


def set_main_key(doc, method=None) -> None:
	"""Sales or Purchase Invoice validate (every insert and save, also through REST): a main invoice made from a load (by
	Vecto, in Desk, or amended from a cancelled one) holds the load's main-invoice key, worked out from its load and
	supplemental flag as they are now; a supplemental one has none. The database then refuses a second open main
	invoice of that kind for the load (install.MAIN_KEY). A cancelled invoice has given its key up."""
	if doc.docstatus == 2 or not frappe.db.has_column(doc.doctype, "vecto_main_of"):
		return
	main = doc.get("vecto_load_order") and not cint(doc.get("vecto_supplemental"))
	before = None if doc.is_new() else doc.get_doc_before_save()
	if (
		main
		and before
		and not before.get("vecto_main_of")
		and before.get("vecto_load_order") == doc.vecto_load_order
		and not cint(before.get("vecto_supplemental"))
	):
		return  # a second main invoice from before the key, unchanged: it waits for the key (_hand_over_main_key)
	doc.vecto_main_of = doc.vecto_load_order if main else None


def release_main_key(doc, method=None) -> None:
	"""Sales or Purchase Invoice on_cancel / on_trash: the invoice gives up the load's main-invoice key, so a replacement
	can be made. On a site that already had two open main invoices for the load (from before the key), the other one
	takes it over."""
	load_name = doc.get("vecto_main_of")
	if load_name:
		frappe.db.set_value(doc.doctype, doc.name, "vecto_main_of", None, update_modified=False)
		_hand_over_main_key(doc.doctype, load_name, doc.name)


def main_key_moved(doc, method=None) -> None:
	"""Sales or Purchase Invoice on_update: a draft that gave up its key (made supplemental, or moved to another load)
	hands it to the load's other open main invoice, if one is left from before the key."""
	before = doc.get_doc_before_save()
	old = before.get("vecto_main_of") if before else None
	if old and old != doc.get("vecto_main_of"):
		_hand_over_main_key(doc.doctype, old, doc.name)


def _hand_over_main_key(doctype: str, load_name: str, exclude: str) -> None:
	"""The load's oldest other open main invoice without a key takes it. One conditional update: the invoice is checked
	again as it is when written, so one made supplemental or moved meanwhile doesn't take it."""
	for name in frappe.get_all(
		doctype,
		filters={
			"vecto_load_order": load_name,
			"vecto_supplemental": 0,
			"docstatus": ["<", 2],
			"name": ["!=", exclude],
		},
		pluck="name",
		order_by="creation asc",
	):
		table = frappe.qb.DocType(doctype)
		frappe.qb.update(table).set(table.vecto_main_of, load_name).where(
			(table.name == name)
			& table.vecto_main_of.isnull()
			& (table.vecto_load_order == load_name)
			& (table.vecto_supplemental == 0)
			& (table.docstatus < 2)
		).run()
		if frappe.db.sql("select row_count()")[0][0]:
			return


def clear_charge_links(doc, method=None) -> None:
	"""Sales or Purchase Invoice on_cancel / on_trash: its charges are open to invoice again."""
	field = "sales_invoice" if doc.doctype == "Sales Invoice" else "purchase_invoice"
	for name in frappe.get_all("Load Accessorial Detail", filters={field: doc.name}, pluck="name"):
		frappe.db.set_value("Load Accessorial Detail", name, field, None, update_modified=False)


# --- parties (G5: created on first use) --------------------------------------------------------------------
def ensure_customer(load, shipper: str) -> tuple[str, tuple | None]:
	# A locking read by key: the link and name as they are now, not as before the load's lock. Always after the load's
	# lock (a batch takes its loads', then its shippers', each in ID order), so two requests can't wait on each other.
	row = frappe.db.get_value("Shipper", shipper, ["erpnext_customer", "shipper_name"], for_update=True)
	linked, name = row or (None, None)
	if linked:
		return linked, None
	existing = frappe.db.get_value("Customer", {"customer_name": name})
	created = None
	if not existing:
		if not frappe.has_permission("Customer", "create"):
			raise frappe.PermissionError(
				_("Not permitted to create the customer {0} in ERPNext").format(name)
			)
		existing = (
			frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": name,
					"customer_type": "Company",
					"customer_group": _leaf("Customer Group", "Selling Settings", "customer_group"),
					"territory": _leaf("Territory", "Selling Settings", "territory"),
					"default_currency": load.currency,
				}
			)
			.insert()
			.name
		)
		created = ("Customer", existing)
	_link("Shipper", shipper, "erpnext_customer", existing)
	return existing, created


def ensure_supplier(load, carrier: str) -> tuple[str, tuple | None]:
	linked = frappe.db.get_value("Carrier", carrier, "erpnext_supplier")
	if linked:
		return linked, None
	name = frappe.db.get_value("Carrier", carrier, "carrier_name")
	existing = frappe.db.get_value("Supplier", {"supplier_name": name})
	created = None
	if not existing:
		if not frappe.has_permission("Supplier", "create"):
			raise frappe.PermissionError(
				_("Not permitted to create the supplier {0} in ERPNext").format(name)
			)
		existing = (
			frappe.get_doc(
				{
					"doctype": "Supplier",
					"supplier_name": name,
					"supplier_type": "Company",
					"supplier_group": _leaf("Supplier Group", "Buying Settings", "supplier_group"),
					"default_currency": load.currency,
				}
			)
			.insert()
			.name
		)
		created = ("Supplier", existing)
	_link("Carrier", carrier, "erpnext_supplier", existing)
	return existing, created


def _link(doctype: str, name: str, field: str, value: str) -> None:
	"""Store the ERPNext party on the Shipper or Carrier. Billing data, not a detail edit: allowed to a user who may
	read the record and create that party (DECISION_LOG 2026-12-15, brief 0020), so finance can bill a carrier it
	may not otherwise edit."""
	party = "Customer" if field == "erpnext_customer" else "Supplier"
	if not (frappe.has_permission(doctype, "read", name) and frappe.has_permission(party, "create")):
		raise frappe.PermissionError(_("Not permitted to link {0} {1} to ERPNext").format(_(doctype), name))
	frappe.db.set_value(doctype, name, field, value, update_modified=False)


def _leaf(doctype: str, settings: str, field: str) -> str | None:
	preferred = frappe.db.get_single_value(settings, field)
	if preferred:
		return preferred
	return frappe.db.get_value(doctype, {"is_group": 0}, order_by="lft asc") or frappe.db.get_value(
		doctype, {}, order_by="lft asc"
	)


# --- undo billing when the customer invoice goes --------------------------------------------------------------
def check_sales_invoice_pod(doc, method=None) -> None:
	"""Sales Invoice before_insert: a delivered load's customer invoice needs its POD, also when it is made in Desk
	or through the generic tools (brief 0040). Supplemental invoices and credit notes are left alone, and so are
	invoices saved before the rule."""
	name = doc.get("vecto_load_order")
	if not name or doc.get("vecto_supplemental") or doc.get("is_return"):
		return
	load = frappe.db.get_value(
		"Load Order", name, ["name", "load_number", "status", "pod_received", "total_sell"], as_dict=True
	)
	if not load:
		return
	no_pod = next((e for e in sales_blockers(load) if e["code"] == "NO_POD"), None)
	if no_pod:
		frappe.throw(no_pod["message"], frappe.ValidationError, title=_("No POD"))


def on_sales_invoice_gone(doc, method=None) -> None:
	"""Sales Invoice on_cancel / on_trash: with no other open customer invoice, the load goes back to the status it
	had before Billing. A user who may not change the load gets a comment on it instead; the cancel still goes
	through (ERPNext's action isn't blocked by Vecto's permissions)."""
	clear_charge_links(doc)
	load_name = doc.get("vecto_load_order")
	if not load_name or not frappe.db.exists("Load Order", load_name) or doc.get("vecto_supplemental"):
		return
	if open_invoices("Sales Invoice", load_name, exclude=doc.name):
		return
	load = frappe.get_doc("Load Order", load_name)
	status = get_status(load.status)
	if not status or status.category != "Billing":
		return
	previous = _status_before_billing(load)
	note = _(
		"Customer invoice {0} was cancelled. {1} stays in {2} and is back in the Billing Queue to invoice again."
	).format(doc.name, load.load_number, load.status)
	if not frappe.has_permission("Load Order", "write", load_name):
		load.add_comment("Comment", note)
		return
	moved = transition(
		load_name,
		previous,
		source="System",
		undo_billing=True,
		reason=_("Customer invoice {0} cancelled").format(doc.name),
	)
	if not moved["ok"]:
		load.add_comment("Comment", note)


def _status_before_billing(load) -> str:
	"""The status the load had before Billing (Delivered, or Cancelled for a billable cancellation); the Delivered
	default when the log doesn't say."""
	return status_before_billing(load.get("status_log") or [])


def status_before_billing(log_rows, statuses: dict | None = None, *, fallback: bool = True) -> str | None:
	"""_status_before_billing from the load's Load Status Log rows (status, timestamp, idx), so a list can read many
	loads' logs in one query; `statuses` ({name: {category, billable_cancellation}}) saves a lookup per row. Moves
	between Billing statuses are skipped back to where the load came from."""
	look = statuses.get if statuses is not None else get_status

	def category(name):
		return (look(name) or {}).get("category")

	rows = sorted(log_rows, key=lambda r: (str(r.timestamp or ""), r.idx))
	i = len(rows) - 1
	while i > 0 and category(rows[i].status) != "Billing":  # the latest move into Billing
		i -= 1
	while i > 0 and category(rows[i - 1].status) == "Billing":
		i -= 1
	if (
		i > 0
		and category(rows[i].status) == "Billing"
		and category(rows[i - 1].status) in ("Delivered", "Cancelled")
	):
		return rows[i - 1].status
	return default_status("Delivered") if fallback else None  # None: the log doesn't say


# --- company ----------------------------------------------------------------------------------------------------------
def complete_company_defaults(company: str) -> None:
	"""Fill a company's missing default accounts with ERPNext's own routine. Company setup commits part of its work,
	so a rolled-back setup (a failed demo load, a test) can leave a company without them."""
	doc = frappe.get_doc("Company", company)
	if doc.default_income_account and (
		doc.stock_received_but_not_billed or not doc.enable_perpetual_inventory
	):
		return
	doc.update_default_account = 1
	doc.set_default_accounts()


# --- helpers -------------------------------------------------------------------------------------------------------
def _load(load_name: str, doctype: str):
	if not frappe.db.exists("Load Order", load_name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load_name))
	if not frappe.has_permission("Load Order", "read", load_name):
		raise frappe.PermissionError(_("Not permitted to read Load Order {0}").format(load_name))
	if not frappe.has_permission(doctype, "create"):
		raise frappe.PermissionError(_("Not permitted to create a {0}").format(_(doctype)))
	# Row lock until the transaction ends, so two users can't both pass the "already invoiced" check; the load is
	# read with the lock too, since a plain read keeps the snapshot from before the wait. Read permission is checked
	# again on that version: a field it depends on (the shipper) may have changed while this request waited.
	doc = frappe.get_doc("Load Order", load_name, for_update=True)
	if not frappe.has_permission("Load Order", "read", doc):
		raise frappe.PermissionError(_("Not permitted to read Load Order {0}").format(load_name))
	return doc


def _items() -> dict:
	settings = frappe.get_cached_doc("TMS Settings")
	return {f: settings.get(f) for f in ("linehaul_item", "fsc_item", "accessorial_item")}


def _setup_errors() -> list[dict]:
	settings = frappe.get_cached_doc("TMS Settings")
	missing = [
		f for f in ("default_company", "linehaul_item", "fsc_item", "accessorial_item") if not settings.get(f)
	]
	if not missing:
		return []
	return [
		error(
			"BILLING_SETUP",
			_("Billing isn't set up: TMS Settings needs {0}.").format(", ".join(missing)),
			_("Set them in TMS Settings."),
		)
	]


def _result(load, dry_run: bool) -> dict:
	return {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"load": load.name,
		"invoice": None,
		"invoice_url": None,
		"lines": [],
		"net_total": None,
		"currency": load.currency,
		"party_created": None,
		"submitted": False,
		"preview": None,
		"errors": [],
	}
