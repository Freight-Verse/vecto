# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Sorting computed list rows (Customers, Carriers): one key for numbers, text and empty values."""

from frappe.utils import cstr


def sort_key(value):
	"""Numbers by value, then text case-insensitively; empty values sort as their own group."""
	if value is None or value == "":
		return (2, 0, "")
	if isinstance(value, int | float):
		return (0, value, "")
	return (1, 0, cstr(value).lower())
