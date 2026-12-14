# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Invoices from loads (brief 0020): draft ERPNext Sales and Purchase Invoices, linked to the load.

ERPNext is the ledger: Vecto builds the draft with ERPNext's own APIs and never submits it. Lines follow
`compute_load_totals`, so the invoice equals the load's total sell (customer) or total buy (carrier). A dry run does
everything inside a savepoint and rolls back, so the preview carries ERPNext's own validation.
"""

import frappe
from frappe import _
from frappe.utils import cstr, flt, get_url_to_form, getdate, nowdate
from frappe.utils.messages import clear_last_message

from vecto.services.load_lifecycle import move_to_category, transition
from vecto.services.preview import field_change, preview
from vecto.services.status import default_status, error, get_status

SALES_FROM = ("Delivered",)  # plus a billable cancellation
PURCHASE_FROM = ("Delivered", "Billing", "Closed")
CUSTOMER_SIDE = (None, "", "Customer", "Both")
CARRIER_SIDE = ("Carrier", "Both")


class BillingError(frappe.ValidationError):
	pass


class TotalsMismatch(BillingError):
	pass


# --- lines ----------------------------------------------------------------------------------------------------
def invoice_lines(load, side: str) -> list[dict]:
	"""[{item_code, description, qty, rate}] for `side` ("sales" or "purchase"), matching compute_load_totals."""
	items = _items()
	if load.rate_override:
		total = load.total_sell if side == "sales" else load.total_buy
		return [_line(items["linehaul_item"], _("Freight for {0}").format(load.load_number), 1, total)]
	base, fsc, sides = (
		("sell_rate", "fsc_sell", CUSTOMER_SIDE) if side == "sales" else ("buy_rate", "fsc_buy", CARRIER_SIDE)
	)
	lines = []
	if flt(load.get(base)):
		lines.append(
			_line(items["linehaul_item"], _("Linehaul {0}").format(load.load_number), 1, load.get(base))
		)
	if flt(load.get(fsc)):
		lines.append(
			_line(items["fsc_item"], _("Fuel surcharge {0}").format(load.load_number), 1, load.get(fsc))
		)
	for row in load.get("accessorials") or []:
		if row.billable_to in sides and flt(row.rate):
			lines.append(
				_line(
					items["accessorial_item"],
					" · ".join(filter(None, [row.accessorial, row.description])) or _("Accessorial"),
					flt(row.quantity or 1),
					row.rate,
				)
			)
	return lines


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
		first.update(qty=1, rate=amount, description=f"{first['description']}; {line['description']}")
	return list(merged.values())


def _line(item_code: str, description: str, qty: float, rate: float) -> dict:
	return {"item_code": item_code, "description": description, "qty": flt(qty), "rate": flt(rate)}


# --- open invoices ----------------------------------------------------------------------------------------------
def open_invoices(doctype: str, load_name: str, exclude: str | None = None) -> list[str]:
	"""Draft or submitted (not cancelled) invoices of `doctype` that link the load."""
	filters = {"vecto_load_order": load_name, "docstatus": ["<", 2]}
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
]


def load_invoices(load_name: str) -> list[dict]:
	"""The load's Sales and Purchase Invoices, newest first.

	A user who may read the invoice DocType gets the full row (party, url). Anyone else who may read the load gets a
	summary of the load's own invoices: number, status, date, totals; no party and no link (maintainer, 2026-12-15:
	ERPNext has no read-only invoice role, and its permissions stay untouched).
	"""
	if not frappe.has_permission("Load Order", "read", load_name):
		return []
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
def sales_invoice(load_name: str, *, submit: bool = False, dry_run: bool = True) -> dict:
	"""Preview or create the customer's draft Sales Invoice; the load moves to Billing.

	Returns {ok, dry_run, replayed, load, invoice, invoice_url, lines, net_total, currency, party_created, preview,
	errors}. Codes: NOT_BILLABLE, ALREADY_INVOICED, BILLING_SETUP, TOTALS_MISMATCH, VALIDATION.
	"""
	load = _load(load_name, "Sales Invoice")
	result = _result(load, dry_run)
	status = get_status(load.status)
	errors = []
	if not status or not (
		status.category in SALES_FROM or (status.category == "Cancelled" and status.billable_cancellation)
	):
		errors.append(
			error(
				"NOT_BILLABLE",
				_("{0} is {1}: a customer invoice is made once the load is delivered.").format(
					load.load_number, load.status
				),
			)
		)
	if open_invoices("Sales Invoice", load.name):
		errors.append(
			error("ALREADY_INVOICED", _("{0} already has a customer invoice.").format(load.load_number))
		)
	errors += _setup_errors()
	if errors:
		result["errors"] = errors
		return result
	return _create(load, "sales", result, dry_run, submit=submit)


def purchase_invoice(
	load_name: str,
	*,
	bill_no: str | None = None,
	bill_date: str | None = None,
	submit: bool = False,
	dry_run: bool = True,
) -> dict:
	"""Preview or create the carrier's draft Purchase Invoice. No status change.

	Codes: NOT_BILLABLE, NO_CARRIER, ALREADY_BILLED, BILLING_SETUP, TOTALS_MISMATCH, VALIDATION.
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
	return _create(load, "purchase", result, dry_run, submit=submit, bill_no=bill_no, bill_date=bill_date)


def _create(load, side: str, result: dict, dry_run: bool, *, submit: bool = False, **extra) -> dict:
	"""Build, check and insert the invoice; with `submit`, submit it too (maintainer, 2026-12-15: finance may submit
	when saving). Submitting needs ERPNext's own submit permission."""
	sales = side == "sales"
	doctype = "Sales Invoice" if sales else "Purchase Invoice"
	if submit and not frappe.has_permission(doctype, "submit"):
		raise frappe.PermissionError(_("Not permitted to submit a {0}").format(_(doctype)))
	lines = invoice_lines(load, side)
	if not sales and not frappe.db.get_single_value("Buying Settings", "allow_multiple_items"):
		lines = merge_same_items(lines)
	expected = flt(load.total_sell if sales else load.total_buy)
	result.update(
		lines=[{**line, "amount": flt(line["qty"] * line["rate"])} for line in lines], currency=load.currency
	)
	frappe.db.savepoint("vecto_billing")
	try:
		party, created = (
			ensure_customer(load, load.shipper) if sales else ensure_supplier(load, load.assigned_carrier)
		)
		doc = _build(doctype, load, party, lines, **extra)
		precision = doc.precision("net_total") or 2
		if flt(doc.net_total, precision) != flt(expected, precision):
			raise TotalsMismatch(
				_("The invoice comes to {0} but the load's total is {1}.").format(doc.net_total, expected)
			)
		doc.insert()
		if submit:
			doc.submit()  # posts to the ledger; a dry run rolls it back with everything else
		changes = [
			field_change(doctype, None, "net_total", None, doc.net_total),
			field_change(doctype, None, "docstatus", None, _("Submitted") if submit else _("Draft")),
		]
		if created:
			changes.insert(0, field_change(created[0], None, "created", None, created[1]))
		if sales:
			before = load.status
			moved = move_to_category(load.name, "Billing", source="System")
			if not moved["ok"]:
				raise BillingError(moved["errors"][0]["message"])
			after = frappe.db.get_value("Load Order", load.name, "status")
			changes.append(field_change("Load Order", load.name, "status", before, after))
	except BillingError as e:
		frappe.db.rollback(save_point="vecto_billing")
		code = "TOTALS_MISMATCH" if isinstance(e, TotalsMismatch) else "VALIDATION"
		result["errors"] = [error(code, cstr(e))]
		return result
	except frappe.ValidationError as e:
		frappe.db.rollback(save_point="vecto_billing")
		clear_last_message()
		result["errors"] = [error("VALIDATION", cstr(e) or _("ERPNext refused the invoice."))]
		return result
	result.update(
		ok=True,
		submitted=bool(submit),
		net_total=doc.net_total,
		party_created=({"doctype": created[0], "name": created[1]} if created else None),
		preview=preview(changes=changes),
	)
	if dry_run:
		frappe.db.rollback(save_point="vecto_billing")  # everything ran; nothing stays
		return result
	result.update(invoice=doc.name, invoice_url=get_url_to_form(doctype, doc.name))
	return result


def _build(doctype: str, load, party: str, lines: list[dict], bill_no=None, bill_date=None):
	settings = frappe.get_cached_doc("TMS Settings")
	sales = doctype == "Sales Invoice"
	account_field, account = (
		("income_account", settings.default_freight_income_account)
		if sales
		else ("expense_account", settings.default_carrier_cost_account)
	)
	if account and frappe.db.get_value("Account", account, "company") != settings.default_company:
		account = None  # an account of another company would be refused; ERPNext's default applies
	doc = frappe.new_doc(doctype)
	doc.update(
		{
			"company": settings.default_company,
			"customer" if sales else "supplier": party,
			"posting_date": nowdate(),
			"set_posting_time": 1,
			"currency": load.currency,
			"vecto_load_order": load.name,
			"remarks": _("Load {0}").format(load.load_number),
		}
	)
	if not sales:
		doc.bill_no = bill_no
		doc.bill_date = getdate(bill_date) if bill_date else None
	for line in lines:
		row = doc.append(
			"items", {**line, "uom": frappe.db.get_value("Item", line["item_code"], "stock_uom")}
		)
		if account:
			row.set(account_field, account)
	doc.set_missing_values()
	doc.calculate_taxes_and_totals()
	return doc


# --- parties (G5: created on first use) --------------------------------------------------------------------
def ensure_customer(load, shipper: str) -> tuple[str, tuple | None]:
	linked = frappe.db.get_value("Shipper", shipper, "erpnext_customer")
	if linked:
		return linked, None
	name = frappe.db.get_value("Shipper", shipper, "shipper_name")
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
def on_sales_invoice_gone(doc, method=None) -> None:
	"""Sales Invoice on_cancel / on_trash: with no other open customer invoice, the load goes back to the status it
	had before Billing. A user who may not change the load gets a comment on it instead; the cancel still goes
	through (ERPNext's action isn't blocked by Vecto's permissions)."""
	load_name = doc.get("vecto_load_order")
	if not load_name or not frappe.db.exists("Load Order", load_name):
		return
	if open_invoices("Sales Invoice", load_name, exclude=doc.name):
		return
	load = frappe.get_doc("Load Order", load_name)
	status = get_status(load.status)
	if not status or status.category != "Billing":
		return
	previous = _status_before_billing(load)
	note = _("Customer invoice {0} was cancelled; move {1} back to {2}.").format(
		doc.name, load.load_number, previous
	)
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
	rows = sorted(load.get("status_log") or [], key=lambda r: (str(r.timestamp or ""), r.idx))
	for i in range(len(rows) - 1, 0, -1):
		if (get_status(rows[i].status) or {}).get("category") == "Billing":
			before = rows[i - 1].status
			if (get_status(before) or {}).get("category") in ("Delivered", "Cancelled"):
				return before
			break
	return default_status("Delivered")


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
	# Row lock until the transaction ends, so two users can't both pass the "already invoiced" check.
	frappe.db.get_value("Load Order", load_name, "name", for_update=True)
	return frappe.get_doc("Load Order", load_name)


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
