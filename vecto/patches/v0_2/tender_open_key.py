# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Fill Tender.open_key on the open tenders saved before it: one per load and carrier, the oldest, so the unique key
holds. A second open offer to the same carrier from before keeps no key and can still be answered or cancelled."""

import frappe

from vecto.services.tendering import OPEN


def execute():
	frappe.reload_doc("vecto", "doctype", "tender")
	taken = set()
	for row in frappe.get_all(
		"Tender",
		filters={"status": ["in", OPEN], "open_key": ["is", "not set"]},
		fields=["name", "load_order", "carrier"],
		order_by="creation asc",
	):
		key = f"{row.load_order}:{row.carrier}"
		if key in taken or frappe.db.exists("Tender", {"open_key": key}):
			continue
		frappe.db.set_value("Tender", row.name, "open_key", key, update_modified=False)
		taken.add(key)
