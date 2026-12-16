# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Customer tools (brief 0021): REST, Frappe's /api/v2/mcp `call_method`, the in-app chat. Thin adapters only.

"Customer" is the UI word for the Shipper DocType; record IDs are Shipper IDs.
"""

from typing import Literal

import frappe

from vecto.api.load import _list_arg
from vecto.mcp.registry import vecto_tool
from vecto.services import customer

CreditStatus = Literal["good", "near", "over", "none"]


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search(
	query: str | None = None,
	credit_status: list[CreditStatus] | str | None = None,
	payment_terms: str | None = None,
	billing_city: str | None = None,
	sort: list[dict] | str | None = None,
	limit: int = 20,
	cursor: str | None = None,
) -> dict:
	"""READ: find customers (shippers) the user can see, with credit, open loads and revenue.

	Use to answer "which customers…" questions (near their credit limit, on given payment terms) or to get a
	customer ID before vecto.api.customer.get. For one known customer, call vecto.api.customer.get.

	Args:
		query: Text matched against the customer name and code.
		credit_status: One or more of good, near (at the warning percent of the limit), over (above the
			limit), none (no credit limit).
		payment_terms: Payment Terms Template name, e.g. "Net 30".
		billing_city: Billing city, exact match.
		sort: List of {field, dir}; field one of shipper_name, customer_code, billing_city, payment_terms,
			open_loads, credit_used, credit_limit, credit_percent, revenue_90d, last_pickup; dir asc or desc.
			Defaults to name, A to Z.
		limit: Page size, 1 to 50. Defaults to 20.
		cursor: next_cursor from the previous page.

	Returns:
		{items: [{name, shipper_name, customer_code, billing_city, billing_state, payment_terms, erpnext_customer,
		currency, credit_limit, credit_used, credit_percent, credit_status, open_loads, revenue_90d, last_pickup,
		url}], total, next_cursor, has_more}. Money is in `currency`, the customer's billing currency.
		credit_used counts every open load and unpaid invoice of the customer; open_loads, revenue_90d and
		last_pickup count only loads the user may read. Errors: INVALID_FILTER, INVALID_SORT, INVALID_CURSOR.
	"""
	return customer.search_customers(
		query=query,
		credit_status=_list_arg(credit_status),
		payment_terms=payment_terms,
		billing_city=billing_city,
		sort=_list_arg(sort),
		limit=limit,
		cursor=cursor,
	)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def get(customer_id: str) -> dict:
	"""READ: one customer with contacts, shipping addresses, credit, the last 90 days and recent loads.

	Use after search, or when the user names a customer. Includes `modified` and `editable` for an update.

	Args:
		customer_id: Shipper record ID (`name` from vecto.api.customer.search).

	Returns:
		The search fields plus {phone, email, billing_address_line_1, billing_zip, erpnext_customer_title,
		portal_user (+_title), contacts [{name, contact_name, phone, email, role}], shipping_addresses [{name,
		label, address_line_1, city, state, zip, is_default}], credit (as vecto.api.customer.credit),
		last_90_days {loads, revenue, currency, average_margin_pct, on_time_pct (null until deliveries record
		actual times)}, top_lanes [{origin (+_title), destination (+_title), loads}], recent_loads (as
		vecto.api.load.search items), activity [{at, kind, by, by_title, changes | text}], modified, editable,
		can_edit_credit}.
	"""
	return customer.get_customer(customer_id)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def credit(customer_id: str) -> dict:
	"""READ: a customer's credit used against its limit. Warn only: Vecto never blocks a load on credit.

	Use before booking a load for a customer, or when asked how much credit a customer has left.

	Args:
		customer_id: Shipper record ID.

	Returns:
		{currency, limit, open_loads, unpaid_invoices, used, available, percent, status, warning_percent,
		open_load_count, other_currency_loads, other_currency_invoices}. open_loads is the sell of the customer's
		loads with no submitted Sales Invoice (drafts still count; cancelled loads only when billable);
		unpaid_invoices is the outstanding amount of submitted Sales Invoices. Each load counts once. Amounts
		are in `currency`; loads and invoices in another currency are counted in other_currency_*, not added.
		status: good, near, over, or none when there is no limit (limit, available and percent are then null).
	"""
	return customer.credit(customer_id)
