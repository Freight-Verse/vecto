# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Phase 1-2 install hooks — roles and default masters."""

import frappe

from vecto.mcp.instructions import set_default_agent_instructions
from vecto.services.layout import ensure_default_layouts
from vecto.services.numbering import ensure_sequences

TMS_ROLES = [
	"TMS Admin",
	"Dispatcher",
	"Carrier Manager",
	"TMS Finance",
	"TMS Customer",
	"TMS Carrier Portal",
	# Brief 0018 part c (G1). Vecto Agent has no DocType permissions: it marks automation users, which act with
	# the person's other roles (ADR-0007).
	"Account Manager",
	"Tracking Rep",
	"Vecto Agent",
]

# Defaults per category (ADR-0006). Users rename, add and hide statuses freely; these names are used only
# to find the rows this installer created. A category that already has any status gets no new default.
DEFAULT_LOAD_STATUSES = [
	{"status_name": "Draft", "category": "Draft", "sequence": 10, "color": "Gray", "default": 1},
	{"status_name": "Quoting", "category": "Planning", "sequence": 20, "color": "Blue", "default": 1},
	{"status_name": "Tendered", "category": "Tendering", "sequence": 30, "color": "Cyan", "default": 1},
	{"status_name": "Confirmed", "category": "Covered", "sequence": 40, "color": "Purple", "default": 1},
	{"status_name": "Dispatched", "category": "Dispatched", "sequence": 45, "color": "Blue", "default": 1},
	{"status_name": "In Transit", "category": "In Transit", "sequence": 50, "color": "Orange", "default": 1},
	{"status_name": "Delivered", "category": "Delivered", "sequence": 60, "color": "Green", "default": 1},
	{"status_name": "Invoiced", "category": "Billing", "sequence": 70, "color": "Yellow", "default": 1},
	{"status_name": "Closed", "category": "Closed", "sequence": 80, "color": "Gray", "default": 1},
	{"status_name": "Cancelled", "category": "Cancelled", "sequence": 90, "color": "Red", "default": 1},
	{
		"status_name": "TONU",
		"category": "Cancelled",
		"sequence": 95,
		"color": "Pink",
		"billable_cancellation": 1,
	},
]


# Seeded when missing (ADR-0006: users rename and add; never fixtures). Brief 0014.
DEFAULT_EQUIPMENT_TYPES = ["Dry Van", "Reefer", "Flatbed", "Step Deck", "LTL", "Container", "RGN"]
DEFAULT_APPOINTMENT_STATUSES = [
	{"status_name": "Not Needed", "category": "Not Needed", "sequence": 10},
	{"status_name": "Needed", "category": "Needed", "sequence": 20},
	{"status_name": "Requested", "category": "Requested", "sequence": 30},
	{"status_name": "Confirmed", "category": "Confirmed", "sequence": 40},
]


def after_install():
	ensure_sequences()
	set_default_agent_instructions()
	create_tms_roles()
	create_default_load_statuses()
	create_default_equipment_types()
	create_default_appointment_statuses()
	set_default_weight_uom()
	ensure_default_layouts()
	frappe.db.commit()


def after_migrate():
	ensure_sequences()
	set_default_agent_instructions()
	create_tms_roles()
	create_default_load_statuses()
	create_default_equipment_types()
	create_default_appointment_statuses()
	set_default_weight_uom()
	ensure_default_layouts()


def create_tms_roles():
	"""Ensure TMS roles exist and are assignable from User."""
	portal_roles = {"TMS Customer", "TMS Carrier Portal", "Vecto Agent"}  # no Desk
	for role_name in TMS_ROLES:
		if frappe.db.exists("Role", role_name):
			continue
		doc = frappe.get_doc(
			{
				"doctype": "Role",
				"role_name": role_name,
				"desk_access": 0 if role_name in portal_roles else 1,
			}
		)
		doc.insert(ignore_permissions=True)


def create_default_load_statuses():
	"""Insert missing default Load Statuses. Never overwrites or re-creates rows users renamed."""
	if not frappe.db.exists("DocType", "Load Status"):
		return

	for row in DEFAULT_LOAD_STATUSES:
		if frappe.db.exists("Load Status", row["status_name"]):
			continue
		if row.get("default") and frappe.db.exists("Load Status", {"category": row["category"]}):
			continue
		if row.get("billable_cancellation") and frappe.db.exists("Load Status", {"billable_cancellation": 1}):
			continue
		frappe.get_doc(
			{
				"doctype": "Load Status",
				"status_name": row["status_name"],
				"category": row["category"],
				"is_default_for_category": row.get("default", 0),
				"billable_cancellation": row.get("billable_cancellation", 0),
				"sequence": row["sequence"],
				"color": row["color"],
				"is_active": 1,
			}
		).insert(ignore_permissions=True)


def create_default_equipment_types():
	"""Insert the default equipment types once; a site that has any keeps its own list."""
	if not frappe.db.exists("DocType", "Equipment Type") or frappe.db.count("Equipment Type"):
		return
	for name in DEFAULT_EQUIPMENT_TYPES:
		frappe.get_doc({"doctype": "Equipment Type", "equipment_name": name, "is_active": 1}).insert(
			ignore_permissions=True  # install/migrate hook, runs as Administrator
		)


def create_default_appointment_statuses():
	"""One default status per category; a category that already has a status gets none."""
	if not frappe.db.exists("DocType", "Appointment Status"):
		return
	for row in DEFAULT_APPOINTMENT_STATUSES:
		if frappe.db.exists("Appointment Status", {"category": row["category"]}):
			continue
		if frappe.db.exists("Appointment Status", row["status_name"]):
			continue
		frappe.get_doc(
			{"doctype": "Appointment Status", **row, "is_default_for_category": 1, "is_active": 1}
		).insert(ignore_permissions=True)  # install/migrate hook, runs as Administrator


def set_default_weight_uom():
	"""Default weight unit: Pound when ERPNext's UOM list has it and nothing is set yet."""
	if not frappe.db.exists("DocType", "TMS Settings"):
		return
	if frappe.db.get_single_value("TMS Settings", "default_weight_uom"):
		return
	if frappe.db.exists("UOM", "Pound"):
		frappe.db.set_single_value("TMS Settings", "default_weight_uom", "Pound")
