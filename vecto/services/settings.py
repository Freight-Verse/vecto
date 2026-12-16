# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Reading TMS Settings."""

import frappe
from frappe.utils import cint


def int_setting(field: str, default: int) -> int:
	"""A TMS Settings number where 0 is a valid choice; `default` when it was never saved.

	frappe.db.get_single_value returns 0 for an unset Int, so it can't tell the two apart: look at what is stored.
	"""
	value = frappe.db.get_singles_dict("TMS Settings").get(field)
	return default if value in (None, "") else cint(value)
