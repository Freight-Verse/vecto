# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Who the Vecto app is for (brief 0025): Frappe's apps screen and the page after login ask this."""

import frappe

APP_RECORDS = ("Load Order", "Shipper", "Carrier")


def can_use_vecto() -> bool:
	"""A System User who can read at least one of the records the app is about. It only decides what is offered;
	every request is still checked."""
	if frappe.get_cached_value("User", frappe.session.user, "user_type") != "System User":
		return False
	return any(frappe.has_permission(doctype, "read") for doctype in APP_RECORDS)
