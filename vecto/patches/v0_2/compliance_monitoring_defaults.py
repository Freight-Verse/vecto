# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0029: existing Compliance Regions get the daily re-check on, with a limit of 500 calls a run. Migrate adds the
columns with these defaults; this makes sure of it for a region left empty or at 0 calls. A value someone already set
is kept; running the patch again changes nothing."""

import frappe

DEFAULTS = {"recheck_daily": 1, "daily_check_limit": 500}


def execute():
	table = frappe.qb.DocType("Compliance Region")
	for field, value in DEFAULTS.items():
		(frappe.qb.update(table).set(table[field], value).where(table[field].isnull())).run()
	(frappe.qb.update(table).set(table.daily_check_limit, 500).where(table.daily_check_limit == 0)).run()
