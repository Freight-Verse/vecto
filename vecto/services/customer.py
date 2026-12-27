# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Customers (brief 0021): search, one customer, and credit. "Customer" is the UI word for the Shipper DocType.

Credit used = open loads (sell of loads without a submitted Sales Invoice) + unpaid invoices (outstanding of
submitted Sales Invoices of the linked ERPNext Customer). Each load counts once: as open until its invoice is
submitted, then through the invoice. Amounts are in the customer's currency (its ERPNext Customer's billing
currency, else the site's); loads and invoices in another currency are counted, not added (brief 0018).
Warn only: nothing here blocks a load.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, cstr, flt, get_url_to_form, nowdate

from vecto.exceptions import VectoError
from vecto.services import load_activity, load_query
from vecto.services.sorting import sort_key
from vecto.services.status import get_status
from vecto.services.titles import add_titles, like_text

MAX_LIMIT = 50
RECENT_DAYS = 90
SORTABLE = {
	"shipper_name",
	"credit_status",
	"customer_code",
	"billing_city",
	"payment_terms",
	"open_loads",
	"credit_used",
	"credit_limit",
	"credit_percent",
	"revenue_90d",
	"last_pickup",
}
CREDIT_STATUSES = ("good", "near", "over", "none")
DEFAULT_SORT = [{"field": "shipper_name", "dir": "asc"}]


def text_filters(query: str) -> list:
	"""What a customer is found by, as `or_filters`; shared by the list and Search Everything."""
	like = f"%{like_text(query)}%"
	return [["shipper_name", "like", like], ["customer_code", "like", like]]


def open_load_counts(shippers: list[str]) -> dict:
	"""{customer: open loads the user may read}, as the customer list counts them."""
	return {name: figures["open_loads"] for name, figures in _readable_figures(shippers).items()}


def search_customers(
	*,
	query: str | None = None,
	credit_status: list[str] | None = None,
	payment_terms: str | None = None,
	billing_city: str | None = None,
	sort: list[dict] | None = None,
	limit: int = 20,
	cursor: str | None = None,
) -> dict:
	"""Customers the user can read, with board 45's columns. Returns {items, total, next_cursor, has_more}.

	Credit is computed for every match so it can be filtered and sorted; customers are hundreds, not millions.
	"""
	limit = max(1, min(cint(limit) or 20, MAX_LIMIT))
	offset = load_query._decode_cursor(cursor)
	unknown = [s for s in credit_status or [] if s not in CREDIT_STATUSES]
	if unknown:
		raise VectoError(
			"INVALID_FILTER",
			_("Unknown credit status {0}").format(", ".join(unknown)),
			_("Use one of: {0}").format(", ".join(CREDIT_STATUSES)),
		)
	sort = sort or DEFAULT_SORT
	for part in sort:
		if part.get("field") not in SORTABLE or part.get("dir", "asc") not in ("asc", "desc"):
			raise VectoError(
				"INVALID_SORT",
				_("Can't sort by {0}").format(part.get("field")),
				_("Sort by one of: {0}").format(", ".join(sorted(SORTABLE))),
			)

	filters = {}
	if payment_terms:
		filters["payment_terms"] = payment_terms
	if billing_city:
		filters["billing_city"] = billing_city
	or_filters = text_filters(query) if query else None
	rows = frappe.get_list(
		"Shipper",
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name",
			"shipper_name",
			"customer_code",
			"billing_city",
			"billing_state",
			"payment_terms",
			"credit_limit",
			"erpnext_customer",
		],
		limit_page_length=0,
	)
	stats = _stats(rows)
	items = [_list_item(row, stats[row.name]) for row in rows]
	if credit_status is not None:  # [] is a filter too: no status allowed, no customer
		items = [i for i in items if i["credit_status"] in credit_status]
	for part in reversed(sort):
		field, reverse = part["field"], part.get("dir", "asc") == "desc"
		# Empty values last whichever way the column is sorted.
		items.sort(key=lambda i: sort_key(i.get(field)), reverse=reverse)
		items.sort(key=lambda i: i.get(field) in (None, ""))
	page = items[offset : offset + limit]
	has_more = len(items) > offset + limit
	return {
		"items": page,
		"total": len(items),
		"next_cursor": load_query._encode_cursor(offset + limit) if has_more else None,
		"has_more": has_more,
	}


def get_customer(name: str) -> dict:
	"""One customer: details, contacts, shipping addresses, links, credit, last 90 days, top lanes, recent loads,
	activity and whether the user may edit it."""
	_check_read(name)
	doc = frappe.get_doc("Shipper", name)
	row = frappe._dict(doc.as_dict())
	stats = _stats([row])[name]
	recent = _recent_loads(name)
	return {
		**_list_item(row, stats),
		"phone": doc.phone,
		"email": doc.email,
		"billing_address_line_1": doc.billing_address_line_1,
		"billing_zip": doc.billing_zip,
		"erpnext_customer_title": frappe.db.get_value("Customer", doc.erpnext_customer, "customer_name")
		if doc.erpnext_customer
		else None,
		"portal_user": doc.portal_user,
		"portal_user_title": frappe.db.get_value("User", doc.portal_user, "full_name")
		if doc.portal_user
		else None,
		"contacts": [
			{f: c.get(f) for f in ("name", "contact_name", "phone", "email", "role")} for c in doc.contacts
		],
		"shipping_addresses": [
			{f: a.get(f) for f in ("name", "label", "address_line_1", "city", "state", "zip", "is_default")}
			for a in doc.shipping_addresses
		],
		"credit": stats["credit"],
		"last_90_days": _last_90_days(recent, stats["credit"]["currency"]),
		"top_lanes": _top_lanes(recent),
		"recent_loads": load_query.search_loads(
			shipper=name, sort=[{"field": "pickup_date", "dir": "desc"}], limit=10
		)["items"],
		"activity": load_activity.record_activity("Shipper", name, limit=10),
		"modified": cstr(doc.modified),
		"editable": bool(frappe.has_permission("Shipper", "write", name)),
		"can_edit_credit": can_edit_credit(),
	}


def credit(shipper: str) -> dict:
	"""{currency, limit, open_loads, unpaid_invoices, used, available, percent, status, open_load_count,
	other_currency_loads, other_currency_invoices}. Status: good, near (at the warning percent), over (above
	100%) or none (no limit)."""
	_check_read(shipper)
	row = frappe.db.get_value("Shipper", shipper, ["name", "credit_limit", "erpnext_customer"], as_dict=True)
	return _stats([row])[shipper]["credit"]


def credit_status(shipper: str | None) -> dict | None:
	"""Credit for a load's customer, for the New Load preview and the Load Form; None when there is nothing to
	warn about or the user can't read the customer."""
	if not shipper or not frappe.db.exists("Shipper", shipper):
		return None
	if not frappe.has_permission("Shipper", "read", shipper):
		return None
	return credit(shipper)


def can_edit_credit() -> bool:
	"""Credit limit and payment terms belong to finance (brief 0021)."""
	return bool({"TMS Finance", "TMS Admin", "System Manager"} & set(frappe.get_roles()))


def _check_read(name: str) -> None:
	if not name or not frappe.db.exists("Shipper", name):
		raise frappe.DoesNotExistError(_("Customer {0} not found").format(name))
	if not frappe.has_permission("Shipper", "read", name):
		raise frappe.PermissionError(_("Not permitted to read customer {0}").format(name))


def _stats(rows: list) -> dict:
	"""Credit and load figures per customer, in a few grouped queries."""
	names = [r.name for r in rows]
	currencies = _currencies(rows)
	open_loads = _open_loads(names)
	unpaid = _unpaid({r.erpnext_customer for r in rows if r.erpnext_customer})
	readable = _readable_figures(names)
	warn_at = frappe.db.get_single_value("TMS Settings", "credit_warning_percent")
	warn_at = 90.0 if warn_at is None else flt(warn_at)  # a saved 0 means warn from the first amount
	out = {}
	for row in rows:
		currency = currencies[row.name]
		loads = open_loads.get(row.name, [])
		invoices = unpaid.get(row.erpnext_customer, []) if row.erpnext_customer else []
		open_amount = flt(sum(flt(l.total_sell) for l in loads if l.currency == currency), 2)
		# ERPNext keeps an invoice's outstanding amount in its receivable account's currency.
		unpaid_amount = flt(sum(flt(i.outstanding_amount) for i in invoices if _owed_in(i) == currency), 2)
		used = flt(open_amount + unpaid_amount, 2)
		limit = flt(row.credit_limit, 2)
		percent = flt(used / limit * 100, 1) if limit else None  # for display; the status compares amounts
		if not limit:
			status = "none"
		elif used > limit:
			status = "over"
		elif flt(used * 100, 6) >= flt(warn_at * limit, 6):  # no float division at the threshold
			status = "near"
		else:
			status = "good"
		out[row.name] = {
			"credit": {
				"currency": currency,
				"limit": limit or None,
				"open_loads": open_amount,
				"unpaid_invoices": unpaid_amount,
				"used": used,
				"available": flt(limit - used, 2) if limit else None,
				"percent": percent,
				"status": status,
				"warning_percent": warn_at,
				"open_load_count": len(loads),
				"other_currency_loads": sum(1 for l in loads if l.currency != currency),
				"other_currency_invoices": sum(1 for i in invoices if _owed_in(i) != currency),
			},
			**readable.get(row.name, {"revenue_90d": 0, "last_pickup": None, "open_loads": 0}),
		}
		out[row.name]["revenue_90d"] = flt(out[row.name].pop("revenue", {}).get(currency, 0), 2)
	return out


def _currencies(rows: list) -> dict:
	"""The customer's billing currency, else the site's (the same default a new load gets)."""
	customers = [r.erpnext_customer for r in rows if r.erpnext_customer]
	billing = dict(
		frappe.get_all(
			"Customer",
			filters={"name": ["in", customers or [""]]},
			fields=["name", "default_currency"],
			as_list=True,
		)
	)
	site = frappe.db.get_default("currency")
	return {r.name: billing.get(r.erpnext_customer) or site for r in rows}


def _counted_statuses(*, closed: bool = False) -> list[str]:
	"""Statuses whose loads count: every category but Cancelled, plus billable cancellations (the same rule
	billing uses). Closed loads are done and invoiced, so they count for history (`closed=True`), not credit."""
	counted = []
	for name in frappe.get_all("Load Status", pluck="name"):
		status = get_status(name)
		if status.category == "Cancelled" and not status.billable_cancellation:
			continue
		if status.category == "Closed" and not closed:
			continue
		counted.append(name)
	return counted or [""]


def _open_loads(shippers: list[str]) -> dict:
	"""Loads per customer without a submitted Sales Invoice. All of the customer's loads count, not only those
	the user may read: credit is one figure per customer, and only totals leave this function. The caller
	checked read permission on the customer (brief 0021)."""
	if not shippers:
		return {}
	loads = frappe.get_all(
		"Load Order",
		filters={"shipper": ["in", shippers], "status": ["in", _counted_statuses()]},
		fields=["name", "shipper", "total_sell", "currency"],
	)
	invoiced = set(
		frappe.get_all(
			"Sales Invoice",
			filters={"vecto_load_order": ["in", [l.name for l in loads] or [""]], "docstatus": 1},
			pluck="vecto_load_order",
		)
	)
	out = {}
	for load in loads:
		if load.name not in invoiced:
			out.setdefault(load.shipper, []).append(load)
	return out


def _unpaid(customers: set) -> dict:
	"""Submitted Sales Invoices with an outstanding amount, per ERPNext Customer. Totals only, as above."""
	if not customers:
		return {}
	rows = frappe.get_all(
		"Sales Invoice",
		filters={"customer": ["in", list(customers)], "docstatus": 1, "outstanding_amount": ["!=", 0]},
		fields=["customer", "outstanding_amount", "currency", "party_account_currency"],
	)
	out = {}
	for row in rows:
		out.setdefault(row.customer, []).append(row)
	return out


def _owed_in(invoice) -> str:
	"""The currency of an invoice's outstanding amount: its receivable account's."""
	return invoice.party_account_currency or invoice.currency


def _readable_figures(shippers: list[str]) -> dict:
	"""Open load count, revenue per currency (last 90 days) and last pickup, from loads the user may read."""
	if not shippers:
		return {}
	counted, history = _counted_statuses(), _counted_statuses(closed=True)
	since, today = add_days(nowdate(), 1 - RECENT_DAYS), nowdate()
	rows = frappe.get_list(
		"Load Order",
		filters={"shipper": ["in", shippers]},
		fields=["name", "shipper", "status", "pickup_date", "total_sell", "currency"],
		limit_page_length=0,
	)
	invoiced = set(
		frappe.get_all(
			"Sales Invoice",
			filters={"vecto_load_order": ["in", [r.name for r in rows] or [""]], "docstatus": 1},
			pluck="vecto_load_order",
		)
	)
	out = {}
	for row in rows:
		figures = out.setdefault(
			row.shipper, {"open_loads": 0, "revenue": {}, "last_pickup": None, "revenue_90d": 0}
		)
		if row.status in counted and row.name not in invoiced:
			figures["open_loads"] += 1
		# History: picked up by today; future pickups only count towards credit.
		if row.status in history and row.pickup_date and cstr(row.pickup_date) <= today:
			if cstr(row.pickup_date) >= since:
				figures["revenue"][row.currency] = figures["revenue"].get(row.currency, 0) + flt(
					row.total_sell
				)
			if cstr(row.pickup_date) > cstr(figures["last_pickup"] or ""):
				figures["last_pickup"] = row.pickup_date
	return out


def _list_item(row, stats: dict) -> dict:
	credit = stats["credit"]
	return {
		"name": row.name,
		"shipper_name": row.shipper_name,
		"customer_code": row.customer_code,
		"billing_city": row.billing_city,
		"billing_state": row.billing_state,
		"payment_terms": row.payment_terms,
		"erpnext_customer": row.erpnext_customer,
		"currency": credit["currency"],
		"credit_limit": credit["limit"],
		"credit_used": credit["used"],
		"credit_percent": credit["percent"],
		"credit_status": credit["status"],
		"open_loads": stats["open_loads"],
		"revenue_90d": stats["revenue_90d"],
		"last_pickup": stats["last_pickup"],
		"url": get_url_to_form("Shipper", row.name),
	}


def _recent_loads(shipper: str) -> list:
	"""The customer's loads picked up in the last 90 days (up to today) that the user may read, Closed included."""
	counted = set(_counted_statuses(closed=True))
	rows = frappe.get_list(
		"Load Order",
		filters={
			"shipper": shipper,
			"pickup_date": ["between", [add_days(nowdate(), 1 - RECENT_DAYS), nowdate()]],
		},
		fields=["name", "status", "origin", "destination", "total_sell", "margin", "currency"],
		limit_page_length=0,
	)
	return add_titles([r for r in rows if r.status in counted])


def _last_90_days(loads: list, currency: str) -> dict:
	"""{loads, revenue, average_margin_pct, on_time_pct}; on-time is None until delivery stops record actuals."""
	same = [l for l in loads if l.currency == currency]
	revenue = flt(sum(flt(l.total_sell) for l in same), 2)
	margin = flt(sum(flt(l.margin) for l in same), 2)
	stops = frappe.get_all(
		"Load Stop Detail",
		filters={
			"parent": ["in", [l.name for l in loads] or [""]],
			"parenttype": "Load Order",
			"stop_type": "Delivery",
			"actual_datetime": ["is", "set"],
			"window_end": ["is", "set"],
		},
		fields=["actual_datetime", "window_end"],
	)  # child rows of loads already read through get_list
	on_time = sum(1 for s in stops if s.actual_datetime <= s.window_end)
	return {
		"loads": len(loads),
		"revenue": revenue,
		"currency": currency,
		"average_margin_pct": flt(margin / revenue * 100, 1) if revenue else None,
		"on_time_pct": flt(on_time / len(stops) * 100, 1) if stops else None,
	}


def _top_lanes(loads: list, top: int = 3) -> list[dict]:
	lanes = {}
	for load in loads:
		if load.origin and load.destination:
			key = (load.origin, load.destination)
			lane = lanes.setdefault(
				key,
				{
					"origin": load.origin,
					"origin_title": load.origin_title,
					"destination": load.destination,
					"destination_title": load.destination_title,
					"loads": 0,
				},
			)
			lane["loads"] += 1
	return sorted(lanes.values(), key=lambda lane: -lane["loads"])[:top]
