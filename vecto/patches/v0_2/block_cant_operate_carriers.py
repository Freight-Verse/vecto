# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0028 (DECISION_LOG 2026-12-19): a carrier FMCSA says can't operate is Blocked. Regions seeded before this
used Review, so they move to Blocked, and Require Fresh Check Before Tender starts on (DECISION_LOG 2026-12-19). Runs
once; no site used the regions yet."""

import frappe


def execute():
	if not frappe.db.exists("DocType", "Compliance Region"):
		return
	for name in frappe.get_all("Compliance Region", pluck="name"):
		frappe.db.set_value(
			"Compliance Region",
			name,
			{"cant_operate_state": "Blocked", "require_fresh_check": 1},
			update_modified=False,
		)
