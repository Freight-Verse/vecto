# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0048 part 2: Records Returned became text, so a call that returns no list keeps it empty. As a number it
stored 0 for those calls, which the log showed as "0 results"; a stored 0 can't tell the two apart, so it is cleared.
"""

import frappe


def execute():
	call = frappe.qb.DocType("Vecto Tool Call")
	frappe.qb.update(call).set(call.result_count, None).where(call.result_count == "0").run()
