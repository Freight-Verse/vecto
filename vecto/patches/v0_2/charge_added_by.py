# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0038 part 2: a charge keeps who added it and when (`added_by`, `added_on`). Frappe gives child rows the
load's creation and owner, the best there is for charges already saved."""

import frappe


def execute():
	detail = frappe.qb.DocType("Load Accessorial Detail")
	(
		frappe.qb.update(detail)
		.set(detail.added_by, detail.owner)
		.set(detail.added_on, detail.creation)
		.where(detail.added_on.isnull())
		.run()
	)
