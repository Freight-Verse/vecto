# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0035: a location's single contact becomes a contact row, and its free-text operating hours move to its notes
for someone to enter as hours rows. The old columns stay in the table (Frappe doesn't drop them); nothing reads them."""

import frappe


def execute():
	columns = [
		c for c in ("contact_name", "phone", "operating_hours") if frappe.db.has_column("TMS Location", c)
	]
	if not columns:
		return
	location = frappe.qb.DocType("TMS Location")
	rows = frappe.qb.from_(location).select(location.name, location.notes, *columns).run(as_dict=True)
	with_contacts = set(
		frappe.get_all("TMS Location Contact Detail", filters={"parenttype": "TMS Location"}, pluck="parent")
	)
	for row in rows:
		name, phone = (row.get("contact_name") or "").strip(), (row.get("phone") or "").strip()
		if (name or phone) and row.name not in with_contacts:
			frappe.get_doc(
				{
					"doctype": "TMS Location Contact Detail",
					"parent": row.name,
					"parenttype": "TMS Location",
					"parentfield": "contacts",
					"idx": 1,
					"contact_name": name or "Main Line",  # stored data, not a label
					"phone": phone or None,
				}
			).db_insert()
		hours = (row.get("operating_hours") or "").strip()
		if hours and hours not in (row.notes or ""):
			notes = "\n".join(filter(None, [row.notes, f"Operating hours: {hours}"]))
			frappe.db.set_value("TMS Location", row.name, "notes", notes, update_modified=False)
