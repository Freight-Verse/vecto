# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Search Everything (brief 0026): REST, Frappe's /api/v2/mcp `call_method`, the in-app chat. Thin adapter only."""

import frappe

from vecto.mcp.registry import vecto_tool
from vecto.services import global_search


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def everything(query: str, limit: int = 5) -> dict:
	"""READ: find loads, carriers and customers the user can see by one text, best matches first.

	Use for "find Acme" or "open load 42", when the kind of record isn't known, or to get an ID for the `get` tools.
	To filter or sort one kind, use vecto.api.load.search, vecto.api.carrier.search or vecto.api.customer.search.
	Returns {query, groups: [{type, items: [{id, title, subtitle, note, tone}], total}]}; `type` is load, carrier or
	customer, `note` the load status, the carrier's compliance or the customer's open loads. No match: no groups.

	Args:
		query: At least 2 characters. Loads: load number, PO number, customer, location or carrier name. Carriers:
			name, MC or USDOT number. Customers: name or customer code.
		limit: Items per type, 1 to 20. `total` counts every match.
	"""
	return global_search.search_everything(query, limit)
