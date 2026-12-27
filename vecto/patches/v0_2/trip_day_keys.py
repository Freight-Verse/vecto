import frappe

from vecto.services import dispatch


def execute():
	"""Give open trips their unique day keys, and In Progress trips their running keys, oldest first: a later trip that shares a driver
	or vehicle and day with an older one (saved before the check held on every save) stays unkeyed."""
	frappe.reload_doc("vecto_dispatch", "doctype", "trip")
	for name in frappe.get_all(
		"Trip", filters={"status": ["!=", "Completed"]}, order_by="creation asc", pluck="name"
	):
		doc = frappe.get_doc("Trip", name)
		dispatch.set_day_keys(doc, legacy=True)
		frappe.db.set_value(
			"Trip",
			name,
			{f: doc.get(f) for _field, f, _code in dispatch.DAY_KEYS + dispatch.RUNNING_KEYS},
			update_modified=False,
		)
