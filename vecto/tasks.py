# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Scheduled tasks for Vecto."""

import frappe
from frappe.utils import now_datetime


def expire_pending_tenders():
	"""Hourly: expire overdue Pending tenders; loads left without an open tender go back to Planning (0017)."""
	from vecto.services.tendering import expire_pending

	expire_pending()


def expire_quotes():
	"""Daily: Draft and Sent quotes past their Valid Until date move to Expired (brief 0041)."""
	from vecto.services.quote import expire_quotes

	expire_quotes()


def recheck_carriers():
	"""Daily: re-check active carriers against their region's registry and record what changed (brief 0029)."""
	from vecto.services.compliance_monitor import run_daily

	run_daily()


def run_exception_rules():
	"""Every 5 minutes: open, close and wake load exceptions from what Vecto knows (brief 0042)."""
	from vecto.services.exceptions import run_rules

	run_rules()
