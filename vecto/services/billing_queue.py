# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""The Billing Queue (brief 0040 part 1, boards 28, 210 to 210b): delivered loads still to invoice or waiting for their
invoice to be paid, with the customer invoice's status read from ERPNext, and Create Invoices for several at once."""

from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime, get_system_timezone

from vecto.services import billing
from vecto.services.load_edit import _error
from vecto.services.preview import realtime_mark, rollback_quietly
from vecto.services.time_zones import location_zones

QUEUE_CATEGORIES = ("Delivered", "Billing")
# Computed from the load and its ERPNext invoices; not configurable vocabulary (ADR-0006 covers stored statuses).
INVOICE_STATES = ("waiting_for_pod", "no_customer_rate", "ready", "draft", "submitted")
TO_INVOICE = ("waiting_for_pod", "no_customer_rate", "ready")  # no open customer invoice: the default view
INVOICE_FILTERS = ("to_invoice", "all", *INVOICE_STATES)
CARRIER_STATES = ("waiting", "draft", "submitted")
QUEUE_SORTS = {
	"load_number": "load_number",
	"customer": "customer_title",
	"delivered": "delivered",
	"customer_rate": "customer_rate",
	"carrier_cost": "carrier_cost",
	"margin": "margin",
	"margin_percent": "margin_percent",
	"invoice_status": "invoice_status",
}
# The reason a skipped load shows: the one that tells most (an invoiced load is also no longer Delivered).
SKIP_ORDER = {
	code: i
	for i, code in enumerate(
		("ALREADY_INVOICED", "NO_POD", "NO_CUSTOMER_RATE", "NOT_BILLABLE", "BILLING_SETUP")
	)
}
MAX_RUN = 50  # loads per Create Invoices run


def queue(
	*,
	query: str | None = None,
	invoice_status: str | None = None,
	customer: str | None = None,
	carrier: str | None = None,
	sort: list | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""The loads in the Billing Queue that this user may read. Returns {items: [{name, load_number, customer,
	customer_title, carrier, carrier_title, delivered (ISO with the facility's offset), pod_received, customer_rate,
	carrier_cost, margin, margin_percent, currency, invoice_status, invoice, invoice_cancelled, carrier_bill,
	purchase_invoice}], total,
	next_cursor, has_more, can_invoice}. With no invoice_status (or to_invoice) only loads with no open customer
	invoice are listed (brief 0040, Ready to Invoice); all lists every state."""
	invoice_status = invoice_status or "to_invoice"
	if invoice_status not in INVOICE_FILTERS:
		raise frappe.ValidationError(_("invoice_status is one of {0}").format(", ".join(INVOICE_FILTERS)))
	wanted = {"to_invoice": TO_INVOICE, "all": INVOICE_STATES}.get(invoice_status, (invoice_status,))
	if not frappe.has_permission("Load Order", "read"):
		raise frappe.PermissionError(_("Not permitted to read loads"))
	category = dict(
		frappe.get_all(
			"Load Status",
			filters={"category": ["in", QUEUE_CATEGORIES]},
			fields=["name", "category"],
			as_list=True,
		)
	)
	statuses = list(category)
	filters = [["Load Order", "status", "in", statuses or [""]]]
	if customer:
		filters.append(["Load Order", "shipper", "=", customer])
	if carrier:
		filters.append(["Load Order", "assigned_carrier", "=", carrier])
	or_filters = None
	text = cstr(query).strip()
	if text:
		like = f"%{text}%"
		or_filters = [["Load Order", "load_number", "like", like], ["Load Order", "po_number", "like", like]]
		shippers = frappe.get_all("Shipper", filters={"shipper_name": ["like", like]}, pluck="name")
		if shippers:
			or_filters.append(["Load Order", "shipper", "in", shippers])
	found = frappe.get_list(
		"Load Order",
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name",
			"load_number",
			"shipper",
			"assigned_carrier",
			"currency",
			"total_sell",
			"total_buy",
			"pod_received",
			"status",
		],
		order_by="load_number asc",
		limit=0,  # every queued load: the status filter, sort and paging run below, so a cap would hide some
	)
	names = [r.name for r in found]
	sales = _invoices("Sales Invoice", names)
	reinvoice = [r.name for r in found if category.get(r.status) == "Billing" and r.name not in sales]
	cancelled = _cancelled_invoices(reinvoice)
	pod_needed = _pod_needed(reinvoice, category)
	purchases = _invoices("Purchase Invoice", names)
	delivered = _delivered(names)
	titles = _titles(found)
	rows = []
	for r in found:
		invoice = sales.get(r.name)
		state = _invoice_state(r, invoice, pod_needed.get(r.name, True))
		if state not in wanted:
			continue
		bill = purchases.get(r.name)
		sell, buy = flt(r.total_sell), flt(r.total_buy)
		margin = flt(sell - buy, 2)
		rows.append(
			{
				"name": r.name,
				"load_number": r.load_number,
				"customer": r.shipper,
				"customer_title": titles["Shipper"].get(r.shipper),
				"carrier": r.assigned_carrier,
				"carrier_title": titles["Carrier"].get(r.assigned_carrier),
				"delivered": delivered.get(r.name),
				"pod_received": bool(r.pod_received),
				"customer_rate": sell,
				"carrier_cost": buy,
				"margin": margin,
				"margin_percent": flt(margin / sell * 100, 1) if sell else None,
				"currency": r.currency,
				"invoice_status": state,
				"invoice": invoice.name if invoice else None,
				# still in Billing with no open customer invoice: its invoice was cancelled, to invoice again
				"invoice_cancelled": r.name in cancelled,
				"carrier_bill": ("submitted" if bill.docstatus == 1 else "draft") if bill else "waiting",
				"purchase_invoice": bill.name if bill else None,
			}
		)
	if not sort:  # board 28: by customer, then load number (found is already in load-number order)
		rows.sort(key=lambda r: (r["customer_title"] is None, _key(r["customer_title"] or "")))
	for spec in reversed(sort or []):
		field = QUEUE_SORTS.get((spec or {}).get("field"))
		if not field:
			raise frappe.ValidationError(_("sort field is one of {0}").format(", ".join(QUEUE_SORTS)))
		# Empty values last, compared among themselves as equal (None can't be ordered).
		rows.sort(
			key=lambda r, f=field: (r[f] is None, 0 if r[f] is None else _key(r[f])),
			reverse=(spec.get("dir") == "desc"),
		)
	start = cint(cursor)
	size = max(1, min(cint(limit) or 30, 50))
	more = start + size < len(rows)
	return {
		"items": rows[start : start + size],
		"total": len(rows),
		"next_cursor": str(start + size) if more else None,
		"has_more": more,
		"can_invoice": bool(frappe.has_permission("Sales Invoice", "create")),
	}


def create_invoices(loads: list[str], *, expected: dict | None = None, dry_run: bool = True) -> dict:
	"""Preview (dry run) or make the customer invoice of each load, through `billing.sales_invoice`. A load that
	can't be invoiced is skipped with its reason; one load failing doesn't stop the others.

	Returns {ok, dry_run, replayed, preview: {create: [{load, load_number, customer, customer_title, amount, currency,
	submit}], skip: [{load, load_number, code, reason, invoice}]}, results: [{load, load_number, ok, invoice, errors}],
	errors}. Codes: NO_LOADS, TOO_MANY_LOADS, NOTHING_TO_INVOICE; per skipped load NOT_FOUND or a code of
	billing.sales_invoice (NO_POD, NO_CUSTOMER_RATE, ALREADY_INVOICED, NOT_BILLABLE…), and CHANGED_SINCE_PREVIEW when
	`expected` ({load: {amount, currency, customer, party, submit}} from the preview) no longer matches the invoice
	billing.sales_invoice builds under the load's lock, or leaves the load out."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"preview": None,
		"results": [],
		"errors": [],
	}
	names = list(dict.fromkeys(n for n in (loads or []) if n))  # each once, in the order given
	if not names:
		result["errors"] = [_error("NO_LOADS", _("Choose the loads to invoice."))]
		return result
	if len(names) > MAX_RUN:
		result["errors"] = [
			_error("TOO_MANY_LOADS", _("Create at most {0} invoices at a time.").format(MAX_RUN))
		]
		return result
	if not frappe.has_permission("Sales Invoice", "create"):
		raise frappe.PermissionError(_("Not permitted to create a Sales Invoice"))
	# The row locks of every load the user may read, then of their shippers, each in one order (by ID, by primary key:
	# no gap locks). Taken one by one as each is invoiced, two runs could each hold one and wait for the other.
	readable = sorted(
		frappe.get_list("Load Order", filters={"name": ["in", names]}, pluck="name", limit_page_length=0)
	)  # every one, stated: a run takes up to 50
	if readable:
		load = frappe.qb.DocType("Load Order")
		locked = (
			frappe.qb.from_(load)
			.select(load.name, load.shipper)
			.where(load.name.isin(readable))
			.orderby(load.name)
			.for_update()
			.run(as_dict=True)
		)
		shippers = sorted({r.shipper for r in locked if r.shipper})
		if shippers:
			shipper = frappe.qb.DocType("Shipper")
			query = frappe.qb.from_(shipper).select(shipper.name).where(shipper.name.isin(shippers))
			query.orderby(shipper.name).for_update().run()
	info = {
		r.name: r
		for r in frappe.get_all(
			"Load Order", filters={"name": ["in", names]}, fields=["name", "load_number", "shipper"]
		)
	}
	customers = dict(
		frappe.get_all(
			"Shipper",
			filters={"name": ["in", list({r.shipper for r in info.values() if r.shipper}) or [""]]},
			fields=["name", "shipper_name"],
			as_list=True,
		)
	)
	create, skip = [], []
	for name in names:
		row = info.get(name)
		if not row or not frappe.has_permission("Load Order", "read", name):
			skip.append(
				{
					"load": name,
					"load_number": name,
					"code": "NOT_FOUND",
					"reason": _("No such load you can read."),
				}
			)
			continue
		mark = realtime_mark()
		frappe.db.savepoint("billing_queue_check")
		try:
			check = billing.sales_invoice(name, dry_run=True)
		except (
			Exception
		) as e:  # one load failing (a missing ERPNext Customer it may not create) skips only that load
			rollback_quietly("billing_queue_check", mark)
			frappe.clear_last_message()
			denied = isinstance(e, frappe.PermissionError)
			check = {
				"ok": False,
				"errors": [
					_error(
						"NOT_PERMITTED" if denied else "VALIDATION",
						cstr(e) or _("This load can't be invoiced."),
					)
				],
			}
		if check["ok"]:
			create.append(
				{
					"load": name,
					"load_number": row.load_number,
					# The shipper the invoice service read under the load's lock, not the list's earlier read.
					"customer": check.get("shipper"),
					"customer_title": customers.get(check.get("shipper"))
					or frappe.db.get_value("Shipper", check.get("shipper"), "shipper_name"),
					# The ERPNext Customer it goes to; when the preview creates one it has no name yet, only that intent.
					"party": None if check.get("party_created") else check.get("party"),
					"party_new": bool(check.get("party_created")),
					"amount": check.get("net_total"),
					"currency": check.get("currency"),
					"submit": bool(check.get("submitted")),
				}
			)
		else:
			first = min(check["errors"], key=lambda e: SKIP_ORDER.get(e["code"], len(SKIP_ORDER)))
			already = first["code"] == "ALREADY_INVOICED"
			skip.append(
				{
					"load": name,
					"load_number": row.load_number,
					"code": first["code"],
					"reason": first["message"],
					"invoice": (billing.open_invoices("Sales Invoice", name) or [None])[0]
					if already
					else None,
				}
			)
	result["preview"] = {"create": create, "skip": skip}
	if not create:
		result["errors"] = [
			_error(
				"NOTHING_TO_INVOICE",
				_("None of these loads can be invoiced now."),
				_("See why each is skipped."),
			)
		]
		return result
	if dry_run:
		result["ok"] = True
		return result
	for row in create:
		if expected is not None and not isinstance(expected.get(row["load"]), dict):
			row["skip"] = _("{0} wasn't in the preview: preview again to see what it invoices now.").format(
				row["load_number"]
			)
	for row in create:
		if row.get("skip"):
			result["results"].append(
				{
					"load": row["load"],
					"load_number": row["load_number"],
					"ok": False,
					"invoice": None,
					"errors": [_error("CHANGED_SINCE_PREVIEW", row["skip"])],
				}
			)
			continue
		mark = realtime_mark()
		frappe.db.savepoint("billing_queue_invoice")
		try:
			# The preview's values are checked on the invoice as built under the load's lock (billing.sales_invoice).
			seen = expected.get(row["load"]) if expected is not None else None
			if seen is not None:
				seen = {**seen, "shipper": seen.get("customer")}  # the preview's Vecto customer (Shipper)
			done = billing.sales_invoice(row["load"], expect=seen, dry_run=False)
		except Exception as e:  # one load failing (an ERPNext error) must not stop the others
			rollback_quietly("billing_queue_invoice", mark)
			frappe.clear_last_message()
			done = {"ok": False, "invoice": None, "errors": [_error("VALIDATION", str(e))]}
		if not done["ok"]:
			rollback_quietly("billing_queue_invoice", mark)
		result["results"].append(
			{
				"load": row["load"],
				"load_number": row["load_number"],
				"ok": bool(done["ok"]),
				"invoice": done.get("invoice"),
				"errors": done.get("errors") or [],
			}
		)
	result["ok"] = any(r["ok"] for r in result["results"])
	if not result["ok"]:  # nothing made: say why at the top, as the dialog shows only that
		changed = all(e["code"] == "CHANGED_SINCE_PREVIEW" for r in result["results"] for e in r["errors"])
		result["errors"] = [
			_error(
				"CHANGED_SINCE_PREVIEW",
				_("These loads changed since the preview: nothing was invoiced."),
				_("Preview again to see what they invoice now."),
			)
			if changed
			else _error("NOTHING_CREATED", _("No invoice was created."), _("See why for each load."))
		]
	return result


def _invoice_state(row, invoice, pod_needed: bool = True) -> str:
	if invoice:
		return "submitted" if invoice.docstatus == 1 else "draft"
	if flt(row.total_sell) <= 0:
		return "no_customer_rate"
	if pod_needed and not row.pod_received:
		return "waiting_for_pod"
	return "ready"


def _cancelled_invoices(loads: list[str]) -> set:
	"""Loads in Billing with no open customer invoice that had one cancelled: a load moved to Billing by hand, with
	no invoice yet, isn't one."""
	if not loads:
		return set()
	return set(
		frappe.get_all(
			"Sales Invoice",
			filters={"vecto_load_order": ["in", loads], "docstatus": 2, "vecto_supplemental": 0},
			pluck="vecto_load_order",
		)
	)


def _pod_needed(loads: list[str], category: dict) -> dict:
	"""For loads in Billing with no open invoice: whether the next invoice needs the POD (billing.needs_pod), from
	all their status logs in one query."""
	if not loads:
		return {}
	logs: dict[str, list] = {name: [] for name in loads}
	for row in frappe.get_all(
		"Load Status Log",
		filters={"parenttype": "Load Order", "parent": ["in", loads]},
		fields=["parent", "status", "timestamp", "idx"],
	):
		logs[row.parent].append(row)
	statuses = {
		s.name: s for s in frappe.get_all("Load Status", fields=["name", "category", "billable_cancellation"])
	}  # one read for every log row
	billing_status = next((s for s, c in category.items() if c == "Billing"), None)
	status = statuses.get(billing_status)
	return {
		name: billing.needs_pod(status, rows, statuses) if status else True for name, rows in logs.items()
	}


def _invoices(doctype: str, loads: list[str]) -> dict:
	"""Each load's main open invoice (draft or submitted), in one query. Its number and state only, as the load's
	Billing tab shows them to anyone who may read the load (billing.load_invoices)."""
	if not loads:
		return {}
	out = {}
	for inv in frappe.get_all(
		doctype,
		filters={"vecto_load_order": ["in", loads], "docstatus": ["<", 2], "vecto_supplemental": 0},
		fields=["name", "vecto_load_order", "docstatus"],
		order_by="creation asc",
	):
		out[inv.vecto_load_order] = inv
	return out


def _delivered(loads: list[str]) -> dict:
	"""When each load arrived at its last delivery stop in route order (sequence, then row), in that facility's time
	zone, in one query."""
	if not loads:
		return {}
	stops = frappe.get_all(
		"Load Stop Detail",
		filters={"parent": ["in", loads], "parenttype": "Load Order", "stop_type": "Delivery"},
		fields=["parent", "location", "actual_datetime", "idx", "sequence"],
	)
	zones = location_zones([s.location for s in stops if s.location])
	out = {}
	for s in sorted(stops, key=lambda s: (s.parent, s.sequence or 0, s.idx or 0)):  # as the load's route
		if s.actual_datetime:  # the last delivery with a time wins
			out[s.parent] = _at(s.actual_datetime, zones.get(s.location))
	return out


def _at(value, zone: str) -> str:
	"""A stored (system-time) datetime as ISO 8601 in the facility's zone, with its offset: the date shown is the
	facility's, and a browser elsewhere reads the same moment."""
	system = ZoneInfo(get_system_timezone())
	return get_datetime(value).replace(tzinfo=system).astimezone(ZoneInfo(zone)).isoformat()


def _titles(rows) -> dict:
	out = {"Shipper": {}, "Carrier": {}}
	for doctype, key, title in (
		("Shipper", "shipper", "shipper_name"),
		("Carrier", "assigned_carrier", "carrier_name"),
	):
		names = list({r[key] for r in rows if r[key]})
		if names:
			out[doctype] = dict(
				frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", title], as_list=True)
			)
	return out


def _key(value):
	return value.lower() if isinstance(value, str) else value
