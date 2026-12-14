# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Scheduled tasks for Vecto."""

import frappe
from frappe.utils import now_datetime


def expire_pending_tenders():
	"""Hourly: expire overdue Pending tenders; loads left without an open tender go back to Planning (0017)."""
	from vecto.services.tendering import expire_pending

	expire_pending()
