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
	"Claims Manager",  # brief 0044: works claims
	"EDI Connector",  # brief 0047: an API user that posts inbound X12 and works the outbox, nothing else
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

# Brief 0040: one status per freight bill category; rename freely (ADR-0006).
DEFAULT_FREIGHT_BILL_STATUSES = [
	{"status_name": "Received", "category": "Received", "sequence": 10, "color": "Blue"},
	{"status_name": "Disputed", "category": "Disputed", "sequence": 20, "color": "Orange"},
	{"status_name": "Approved", "category": "Approved", "sequence": 30, "color": "Green"},
	{"status_name": "Posted", "category": "Posted", "sequence": 40, "color": "Gray"},
	{"status_name": "Cancelled", "category": "Cancelled", "sequence": 50, "color": "Red"},
]
DEFAULT_CLAIM_STATUSES = [
	{
		"status_name": "Collecting Evidence",
		"category": "Collecting Evidence",
		"sequence": 10,
		"color": "Gray",
	},
	{"status_name": "Under Review", "category": "Under Review", "sequence": 20, "color": "Yellow"},
	{"status_name": "Filed With Carrier", "category": "Filed", "sequence": 30, "color": "Blue"},
	{"status_name": "Settled", "category": "Settled", "sequence": 40, "color": "Green"},
	{"status_name": "Denied", "category": "Denied", "sequence": 50, "color": "Red"},
]
DEFAULT_QUOTE_STATUSES = [
	{"status_name": "Draft", "category": "Draft", "sequence": 10, "color": "Gray"},
	{"status_name": "Sent", "category": "Sent", "sequence": 20, "color": "Blue"},
	{"status_name": "Won", "category": "Won", "sequence": 30, "color": "Green"},
	{"status_name": "Lost", "category": "Lost", "sequence": 40, "color": "Red"},
	{"status_name": "Expired", "category": "Expired", "sequence": 50, "color": "Yellow"},
]


DEFAULT_LOAD_EVENT_TYPES = [
	# X12 214 codes (brief 0047): X6 en route, X3/X1 arrived at pickup/delivery, AF departed pickup, D1 delivered,
	# SD delayed.
	{"event_type_name": "Check Call", "category": "Check Call", "sequence": 10, "x12_status_code": "X6"},
	{
		"event_type_name": "Arrival",
		"category": "Arrival",
		"sequence": 20,
		"x12_status_code": "X3",
		"x12_status_code_delivery": "X1",
	},
	{
		"event_type_name": "Departure",
		"category": "Departure",
		"sequence": 30,
		"x12_status_code": "AF",
		"x12_status_code_delivery": "D1",
	},
	{"event_type_name": "Delay", "category": "Delay", "sequence": 40, "x12_status_code": "SD"},
	{"event_type_name": "Note", "category": "Note", "sequence": 50},
]

DEFAULT_EXCEPTION_TYPES = [
	{
		"exception_type_name": "Late for Pickup",
		"rule": "late_pickup",
		"severity": "Critical",
		"color": "Red",
		"act_within_minutes": 30,
	},
	{
		"exception_type_name": "Late Delivery Risk",
		"rule": "late_delivery",
		"severity": "Warning",
		"color": "Yellow",
		"act_within_minutes": 60,
	},
	{
		"exception_type_name": "Missed Appointment",
		"rule": "missed_appointment",
		"severity": "Critical",
		"color": "Red",
		"act_within_minutes": 30,
	},
	{
		"exception_type_name": "Check Call Overdue",
		"rule": "check_call_overdue",
		"severity": "Warning",
		"color": "Orange",
		"act_within_minutes": 30,
	},
	{
		"exception_type_name": "Carrier Fell Off",
		"rule": "carrier_fell_off",
		"severity": "Critical",
		"color": "Red",
		"act_within_minutes": 180,
	},
	{
		"exception_type_name": "Detention Building",
		"rule": "detention",
		"severity": "Warning",
		"color": "Yellow",
		"act_within_minutes": 60,
	},
	{
		"exception_type_name": "POD Missing",
		"rule": "pod_missing",
		"severity": "Warning",
		"color": "Yellow",
		"act_within_minutes": 1440,
	},
	{
		"exception_type_name": "Reefer Temperature",
		"rule": "manual",
		"severity": "Critical",
		"color": "Red",
		"act_within_minutes": 30,
	},
	{
		"exception_type_name": "Document Problem",
		"rule": "manual",
		"severity": "Warning",
		"color": "Yellow",
		"act_within_minutes": 1440,
	},
	{
		"exception_type_name": "Other",
		"rule": "manual",
		"severity": "Info",
		"color": "Gray",
		"act_within_minutes": 240,
	},
]
DEFAULT_EXCEPTION_REASONS = [
	{"reason_name": "Carrier Delay", "category": "Carrier"},
	{"reason_name": "Shipper Delay", "category": "Shipper"},
	{"reason_name": "Receiver Delay", "category": "Receiver"},
	{"reason_name": "Weather", "category": "Weather"},
	{"reason_name": "Internal Error", "category": "Internal"},
	{"reason_name": "Other", "category": "Other"},
	{"reason_name": "Cleared", "category": "Cleared"},
]


def ensure_edi() -> None:
	"""X12 control number sequences and the one-message-per-control-number key (brief 0047)."""
	from vecto.services import edi

	if frappe.db.table_exists("EDI Message"):
		edi.ensure_sequences()


def create_default_ai_actions():
	"""Vecto AI's own suggested actions (brief 0051): only those missing; an edited or turned-off one stays."""
	from vecto.services.ai_actions import ensure_defaults

	ensure_defaults()


def ensure_chat_folder():
	from vecto.services.chat_files import ensure_folder

	ensure_folder()


def after_install():
	ensure_sequences()
	create_default_ai_actions()
	ensure_chat_folder()
	ensure_edi()
	set_default_agent_instructions()
	create_tms_roles()
	create_default_load_statuses()
	create_default_equipment_types()
	create_default_carrier_document_types()
	create_default_appointment_statuses()
	create_default_freight_bill_statuses()
	create_default_quote_statuses()
	create_default_claim_statuses()
	create_default_shipment_order_statuses()
	create_default_load_event_types()
	create_default_exception_vocabulary()
	create_default_compliance_regions()
	create_default_compliance_policies()
	create_default_transition_rules()
	set_default_weight_uom()
	ensure_default_layouts()
	store_setting_defaults()  # before anything saves the whole Single
	setup_billing()
	setup_intake()
	sync_ui()
	grant_finance_reads()
	set_default_app()
	frappe.db.commit()


def after_migrate():
	ensure_sequences()
	create_default_ai_actions()
	ensure_chat_folder()
	ensure_edi()
	set_default_agent_instructions()
	create_tms_roles()
	create_default_load_statuses()
	create_default_equipment_types()
	create_default_carrier_document_types()
	create_default_appointment_statuses()
	create_default_freight_bill_statuses()
	create_default_quote_statuses()
	create_default_claim_statuses()
	create_default_shipment_order_statuses()
	create_default_load_event_types()
	create_default_exception_vocabulary()
	set_default_weight_uom()
	ensure_default_layouts()
	store_setting_defaults()  # before anything saves the whole Single
	setup_billing()
	setup_intake()
	sync_ui()


def setup_intake():
	"""The Vecto Intake switch on Email Account (brief 0046): its received mail becomes Intake Items."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(
		{
			"Email Account": [
				{
					"fieldname": "vecto_intake",
					"label": "Vecto Intake",
					"fieldtype": "Check",
					"insert_after": "enable_incoming",
					"depends_on": "enable_incoming",
					"description": "Each email received here becomes an item on Vecto's Intake screen.",
				}
			]
		},
		update=True,
	)


def store_setting_defaults() -> None:
	from vecto.services.settings import store_defaults

	store_defaults()


FINANCE_READS = ("Sales Invoice", "Payment Entry")  # Receivables Aging and Days to Pay (brief 0043)


def grant_finance_reads() -> list[str]:
	"""TMS Finance may read ERPNext's Sales Invoices and Payment Entries (read only: no create, change, submit or
	cancel), so the role alone opens Receivables Aging. Once, on install and by a patch: an admin who later removes
	the rule keeps that choice. Returns the DocTypes given the rule."""
	done = []
	for doctype in FINANCE_READS:
		if not frappe.db.exists("DocType", doctype) or not frappe.db.exists("Role", "TMS Finance"):
			continue
		if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": "TMS Finance", "permlevel": 0}):
			continue
		from frappe.permissions import add_permission

		add_permission(doctype, "TMS Finance")
		done.append(doctype)
	return done


def set_default_app() -> bool:
	"""People land on Vecto after login (brief 0025). Only on install and only when no app is set: an admin's choice,
	clearing it included, is kept."""
	if frappe.db.get_single_value("System Settings", "default_app"):
		return False
	frappe.db.set_single_value("System Settings", "default_app", "vecto")
	return True


def sync_ui():
	"""ADR-0010: re-read the component manifests (validating them) and sync the standard Spaces."""
	from vecto.services import ui_registry, ui_spaces

	ui_registry.clear_cache()
	ui_registry.components()  # fails migrate on an invalid manifest, as an invalid DocType would
	for line in ui_spaces.sync_standard_spaces():
		print(line)


# --- billing (brief 0020) ---------------------------------------------------------------------------------
BILLING_ITEMS = {
	"linehaul_item": ("Freight Linehaul", "Linehaul charge for a load"),
	"fsc_item": ("Fuel Surcharge", "Fuel surcharge for a load"),
	"accessorial_item": ("Accessorial Charge", "Accessorial charge for a load (detention, lumper, ...)"),
}
# ERPNext roles that billing needs, bundled with TMS Finance; ERPNext's own permissions are not changed.
VECTO_FINANCE_ROLES = ("TMS Finance", "Accounts User", "Sales User", "Purchase Master Manager")


# The load of an open main (not supplemental) invoice, unique: two requests for one load can't both make one, even when
# each read the invoices before the other committed. Cleared when the invoice is cancelled (billing.release_main_key).
MAIN_KEY = {
	"fieldname": "vecto_main_of",
	"label": "Main Invoice Of",
	"fieldtype": "Data",
	"insert_after": "vecto_supplemental",
	"read_only": 1,
	"hidden": 1,
	"no_copy": 1,
	"unique": 1,
	"description": "Set by Vecto on a load's main invoice while it is open: one per load and kind.",
}


def setup_billing():
	"""Load Order link on ERPNext invoices, the invoice line Items, and the Vecto Finance Role Profile."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	link = {
		"fieldname": "vecto_load_order",
		"label": "Load Order",
		"fieldtype": "Link",
		"options": "Load Order",
		"insert_after": "customer",
		"read_only": 1,
		"in_standard_filter": 1,
		"no_copy": 1,
		"search_index": 1,  # billing reads a load's invoices with FOR UPDATE: indexed, it locks only that load's rows
	}
	supplemental = {
		"fieldname": "vecto_supplemental",
		"label": "Supplemental",
		"fieldtype": "Check",
		"insert_after": "vecto_load_order",
		"read_only": 1,
		"no_copy": 1,
		"description": "Charges approved after the load's invoice was submitted (Vecto).",
	}
	create_custom_fields(
		{
			"Sales Invoice": [link, supplemental, MAIN_KEY],
			"Purchase Invoice": [{**link, "insert_after": "supplier"}, supplemental, MAIN_KEY],
		},
		update=True,
	)
	settings = frappe.get_single("TMS Settings")
	changed = False
	uom = next((u for u in ("Nos", "Unit") if frappe.db.exists("UOM", u)), None)
	group = _leaf("Item Group", "Services")
	for field, (item_code, description) in BILLING_ITEMS.items():
		if settings.get(field):
			continue
		if not frappe.db.exists("Item", item_code):
			if not (uom and group):
				continue  # before ERPNext's setup wizard: no UOMs or item groups yet; a later migrate adds them
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": item_code,
					"item_name": item_code,
					"description": description,
					"item_group": group,
					"stock_uom": uom,
					"is_stock_item": 0,
					"include_item_in_manufacturing": 0,
				}
			).insert(ignore_permissions=True)  # installer runs as Administrator; config, not user data
		settings.set(field, item_code)
		changed = True
	if changed:
		settings.flags.ignore_mandatory = True
		settings.save(ignore_permissions=True)  # installer, as above
	create_default_charge_codes(uom, group)
	roles = [r for r in VECTO_FINANCE_ROLES if frappe.db.exists("Role", r)]
	if not frappe.db.exists("Role Profile", "Vecto Finance"):
		frappe.get_doc(
			{
				"doctype": "Role Profile",
				"role_profile": "Vecto Finance",
				"roles": [{"role": r} for r in roles],
			}
		).insert(ignore_permissions=True)  # installer, as above


# Charge codes (brief 0038): defaults only; users rename, add or change them (ADR-0006).
DEFAULT_CHARGE_CODES = [
	{
		"accessorial_name": "Detention",
		"charge_type": "Per Unit",
		"unit": "Hour",
		"quantity_from": "Hours at Stop",
		"free_quantity": 2,
	},
	{"accessorial_name": "Layover", "charge_type": "Flat"},
	{"accessorial_name": "Lumper", "charge_type": "Flat", "needs_receipt": 1},
	{"accessorial_name": "Truck Ordered Not Used", "charge_type": "Flat"},
	{"accessorial_name": "Driver Assist", "charge_type": "Flat"},
	{"accessorial_name": "Extra Stop", "charge_type": "Per Unit"},
	{"accessorial_name": "Redelivery", "charge_type": "Flat"},
]


def create_default_charge_codes(uom: str | None, group: str | None) -> None:
	"""Insert the default charge codes once, each on its own service Item; a site that has any keeps its own."""
	if (
		not frappe.db.exists("DocType", "Accessorial")
		or frappe.db.count("Accessorial")
		or not (uom and group)
	):
		return
	for row in DEFAULT_CHARGE_CODES:
		name = row["accessorial_name"]
		unit = row.get("unit") if row.get("unit") and frappe.db.exists("UOM", row["unit"]) else None
		if not frappe.db.exists("Item", name):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": name,
					"item_name": name,
					"description": f"{name} charge for a load",
					"item_group": group,
					"stock_uom": unit or uom,  # Hour takes 2.25 hours; Nos takes whole numbers only
					"is_stock_item": 0,
					"include_item_in_manufacturing": 0,
				}
			).insert(ignore_permissions=True)  # installer runs as Administrator; config, not user data
		frappe.get_doc(
			{
				"doctype": "Accessorial",
				**row,
				"unit": unit,
				"item": name,
				"billable_to": "Both",
				"is_active": 1,
			}
		).insert(ignore_permissions=True)  # installer, as above


def _leaf(doctype: str, preferred: str) -> str | None:
	if frappe.db.exists(doctype, {"name": preferred, "is_group": 0}):
		return preferred
	return frappe.db.get_value(doctype, {"is_group": 0}) or frappe.db.get_value(doctype, {})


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


def create_default_transition_rules():
	"""Brief 0034 decision 7: on install only (and the v0.2 patch), so a rule an admin deletes stays deleted."""
	from vecto.services.transition_rules import create_default_rules

	create_default_rules()


def create_default_equipment_types():
	"""Insert the default equipment types once; a site that has any keeps its own list."""
	if not frappe.db.exists("DocType", "Equipment Type") or frappe.db.count("Equipment Type"):
		return
	for name in DEFAULT_EQUIPMENT_TYPES:
		frappe.get_doc({"doctype": "Equipment Type", "equipment_name": name, "is_active": 1}).insert(
			ignore_permissions=True  # install/migrate hook, runs as Administrator
		)


# Carrier documents (brief 0022): defaults only; users add, rename or change what's required (ADR-0006).
DEFAULT_CARRIER_DOCUMENT_TYPES = [
	{"document_type_name": "W-9", "is_required": 1, "has_expiry": 0},
	{"document_type_name": "Carrier Agreement", "is_required": 1, "has_expiry": 0},
	{"document_type_name": "Certificate of Insurance", "is_required": 0, "has_expiry": 1},
	{"document_type_name": "Operating Authority Letter", "is_required": 0, "has_expiry": 0},
]


def create_default_carrier_document_types():
	"""Insert the default carrier document types once; a site that has any keeps its own list."""
	if not frappe.db.exists("DocType", "Carrier Document Type") or frappe.db.count("Carrier Document Type"):
		return
	for row in DEFAULT_CARRIER_DOCUMENT_TYPES:
		frappe.get_doc({"doctype": "Carrier Document Type", **row, "is_active": 1}).insert(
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


def create_default_freight_bill_statuses():
	"""One default status per category; a category that already has a status gets none."""
	if not frappe.db.exists("DocType", "Freight Bill Status"):
		return
	for row in DEFAULT_FREIGHT_BILL_STATUSES:
		if frappe.db.exists("Freight Bill Status", {"category": row["category"]}):
			continue
		if frappe.db.exists("Freight Bill Status", row["status_name"]):
			continue
		frappe.get_doc(
			{"doctype": "Freight Bill Status", **row, "is_default_for_category": 1, "is_active": 1}
		).insert(ignore_permissions=True)  # install/migrate hook, runs as Administrator


DEFAULT_SHIPMENT_ORDER_STATUSES = [
	{"status_name": "Received", "category": "Received", "sequence": 10, "color": "Gray"},
	{"status_name": "Planned", "category": "Planned", "sequence": 20, "color": "Blue"},
	{"status_name": "In Progress", "category": "In Progress", "sequence": 30, "color": "Blue"},
	{"status_name": "Delivered", "category": "Delivered", "sequence": 40, "color": "Green"},
	{"status_name": "Cancelled", "category": "Cancelled", "sequence": 50, "color": "Red"},
]


def create_default_shipment_order_statuses():
	"""One default status per category; a category that already has a status gets none (brief 0045)."""
	if not frappe.db.exists("DocType", "Shipment Order Status"):
		return
	for row in DEFAULT_SHIPMENT_ORDER_STATUSES:
		if frappe.db.exists("Shipment Order Status", {"category": row["category"]}):
			continue
		if frappe.db.exists("Shipment Order Status", row["status_name"]):
			continue
		frappe.get_doc(
			{"doctype": "Shipment Order Status", **row, "is_default_for_category": 1, "is_active": 1}
		).insert(
			ignore_permissions=True  # install/migrate hook, runs as Administrator
		)


def create_default_claim_statuses():
	"""One default status per category; a category that already has a status gets none (brief 0044)."""
	if not frappe.db.exists("DocType", "Claim Status"):
		return
	for row in DEFAULT_CLAIM_STATUSES:
		if frappe.db.exists("Claim Status", {"category": row["category"]}):
			continue
		if frappe.db.exists("Claim Status", row["status_name"]):
			continue
		frappe.get_doc(
			{"doctype": "Claim Status", **row, "is_default_for_category": 1, "is_active": 1}
		).insert(
			ignore_permissions=True  # install/migrate hook, runs as Administrator
		)


def create_default_quote_statuses():
	"""One default status per category; a category that already has a status gets none."""
	if not frappe.db.exists("DocType", "Quote Status"):
		return
	for row in DEFAULT_QUOTE_STATUSES:
		if frappe.db.exists("Quote Status", {"category": row["category"]}):
			continue
		if frappe.db.exists("Quote Status", row["status_name"]):
			continue
		frappe.get_doc(
			{"doctype": "Quote Status", **row, "is_default_for_category": 1, "is_active": 1}
		).insert(
			ignore_permissions=True  # install/migrate hook, runs as Administrator
		)


def create_default_exception_vocabulary():
	"""Default exception types and reasons (brief 0042). A rule or reason category that already has a row keeps its
	rows: a renamed default isn't added again on migrate."""
	if not frappe.db.exists("DocType", "Exception Type"):
		return
	# Manual types are added only when there are none yet: a renamed one isn't added back under its old name.
	had_manual = frappe.db.exists("Exception Type", {"rule": "manual"})
	for i, row in enumerate(DEFAULT_EXCEPTION_TYPES):
		if frappe.db.exists("Exception Type", row["exception_type_name"]):
			continue
		if row["rule"] == "manual" and had_manual:
			continue
		if row["rule"] != "manual" and frappe.db.exists("Exception Type", {"rule": row["rule"]}):
			continue
		frappe.get_doc({"doctype": "Exception Type", **row, "sequence": (i + 1) * 10, "is_active": 1}).insert(
			ignore_permissions=True  # install/migrate hook, runs as Administrator
		)
	for i, row in enumerate(DEFAULT_EXCEPTION_REASONS):
		if frappe.db.exists("Exception Reason", row["reason_name"]) or frappe.db.exists(
			"Exception Reason", {"category": row["category"]}
		):
			continue
		frappe.get_doc(
			{"doctype": "Exception Reason", **row, "sequence": (i + 1) * 10, "is_active": 1}
		).insert(
			ignore_permissions=True  # install/migrate hook, runs as Administrator
		)


def create_default_load_event_types():
	"""One event type per category; a category that already has one gets none."""
	if not frappe.db.exists("DocType", "Load Event Type"):
		return
	for row in DEFAULT_LOAD_EVENT_TYPES:
		if frappe.db.exists("Load Event Type", {"category": row["category"]}):
			continue
		if frappe.db.exists("Load Event Type", row["event_type_name"]):
			continue
		frappe.get_doc({"doctype": "Load Event Type", **row, "is_active": 1}).insert(
			ignore_permissions=True  # install/migrate hook, runs as Administrator
		)


# Registry regions (brief 0027): off until a TMS Admin enters the key. Not re-added on migrate once deleted.
DEFAULT_COMPLIANCE_REGIONS = [
	{
		"region_code": "US",
		"region_name": "United States",
		"regulator": "FMCSA",
		"provider": "FMCSA QCMobile",
		"enabled": 0,
		"freshness_hours": 24,
		"timeout_seconds": 10,
		"cant_operate_state": "Blocked",  # out of service is ineligible by law (DECISION_LOG 2026-12-19)
		"require_fresh_check": 1,
	},
]


def create_default_compliance_regions():
	"""Insert the default regions that are missing (install, and the v0.2 patch for existing sites)."""
	if not frappe.db.exists("DocType", "Compliance Region"):
		return
	for row in DEFAULT_COMPLIANCE_REGIONS:
		if frappe.db.exists("Compliance Region", row["region_code"]):
			continue
		frappe.get_doc({"doctype": "Compliance Region", **row}).insert(
			ignore_permissions=True  # install hook and patch, run as Administrator
		)


def create_default_compliance_policies():
	"""Every region gets its policy with the defaults (brief 0030), and US judges carriers with no region when
	no default is set. Install and the v0.2 patch; a policy or default someone set is kept."""
	if not frappe.db.exists("DocType", "Compliance Policy"):
		return
	from vecto.services import compliance_policy

	for region in frappe.get_all("Compliance Region", pluck="name"):
		compliance_policy.ensure_policy(region)
	if not frappe.db.get_single_value("TMS Settings", "default_compliance_region") and frappe.db.exists(
		"Compliance Region", "US"
	):
		frappe.db.set_single_value("TMS Settings", "default_compliance_region", "US")


def set_default_weight_uom():
	"""Default weight unit: Pound when ERPNext's UOM list has it and nothing is set yet."""
	if not frappe.db.exists("DocType", "TMS Settings"):
		return
	if frappe.db.get_single_value("TMS Settings", "default_weight_uom"):
		return
	if frappe.db.exists("UOM", "Pound"):
		frappe.db.set_single_value("TMS Settings", "default_weight_uom", "Pound")
