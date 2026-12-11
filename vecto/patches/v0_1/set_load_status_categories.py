# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

import frappe

# Categories for the statuses Phase 1-2 seeded by name (install.py / the old fixture). Names are used
# only to recognise those rows; anything else gets Planning and is reported in the migrate log.
KNOWN = {
	"Draft": "Draft",
	"Quoting": "Planning",
	"Tendered": "Tendering",
	"Confirmed": "Covered",
	"In Transit": "In Transit",
	"Delivered": "Delivered",
	"Invoiced": "Billing",
	"Cancelled": "Cancelled",
}


def execute():
	"""Give every existing Load Status a category and one default per category; fill portal labels."""
	rows = frappe.get_all(
		"Load Status", fields=["name", "category", "is_active", "customer_label", "carrier_label"]
	)
	for row in rows:
		values = {}
		if not row.category:
			values["category"] = KNOWN.get(row.name, "Planning")
			if row.name not in KNOWN:
				print(f"Load Status {row.name!r} had no category; set to Planning. Review it in Load Status.")
		if not row.customer_label:
			values["customer_label"] = row.name
		if not row.carrier_label:
			values["carrier_label"] = row.name
		if values:
			frappe.db.set_value("Load Status", row.name, values, update_modified=False)

	for category in set(frappe.get_all("Load Status", pluck="category")):
		if frappe.db.exists("Load Status", {"category": category, "is_default_for_category": 1}):
			continue
		preferred = next((n for n, c in KNOWN.items() if c == category), None)
		active = frappe.get_all(
			"Load Status",
			filters={"category": category, "is_active": 1},
			order_by="sequence asc",
			pluck="name",
		)
		default = preferred if preferred in active else (active[0] if active else None)
		if default:
			frappe.db.set_value("Load Status", default, "is_default_for_category", 1, update_modified=False)
