# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0014: equipment type, miles, weight unit, stop appointment windows and statuses."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto import install
from vecto.services import load_query
from vecto.tests.test_load_lifecycle import make_load


def ensure_uom(name="Pound"):
	if not frappe.db.exists("UOM", name):
		frappe.get_doc({"doctype": "UOM", "uom_name": name}).insert(ignore_permissions=True)
	return name


class TestLoadData(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		install.create_default_equipment_types()
		install.create_default_appointment_statuses()

	def test_defaults_are_seeded_once_with_categories(self):
		self.assertTrue(frappe.db.exists("Equipment Type", "Dry Van"))
		install.create_default_equipment_types()
		self.assertEqual(frappe.db.count("Equipment Type", {"name": "Dry Van"}), 1)
		categories = set(frappe.get_all("Appointment Status", pluck="category"))
		self.assertEqual(categories, {"Not Needed", "Needed", "Requested", "Confirmed"})

	def test_renamed_appointment_status_keeps_its_category(self):
		confirmed = frappe.get_value("Appointment Status", {"category": "Confirmed"})
		renamed = frappe.rename_doc("Appointment Status", confirmed, "Booked In", force=True)
		self.assertEqual(frappe.db.get_value("Appointment Status", renamed, "category"), "Confirmed")

	def test_weight_gets_the_default_unit(self):
		uom = ensure_uom()
		frappe.db.set_single_value("TMS Settings", "default_weight_uom", uom)
		load = make_load(weight=40000)
		self.assertEqual(load.weight_uom, uom)
		other = make_load(weight=1000, weight_uom=ensure_uom("Kg"))
		self.assertEqual(other.weight_uom, "Kg")
		self.assertFalse(make_load().weight_uom)  # no weight, no unit

	def test_window_must_not_end_before_it_starts(self):
		load = make_load()
		load.stops[0].window_start = "2026-12-16 08:00:00"
		load.stops[0].window_end = "2026-12-16 07:00:00"
		self.assertRaises(frappe.ValidationError, load.save)

	def test_window_start_fills_the_planned_time(self):
		load = make_load()
		load.stops[0].window_start = "2026-12-16 08:00:00"
		load.stops[0].window_end = "2026-12-16 12:00:00"
		load.save()
		self.assertEqual(str(load.stops[0].scheduled_datetime), "2026-12-16 08:00:00")

	def test_search_and_get_return_the_new_fields(self):
		requested = frappe.get_value("Appointment Status", {"category": "Requested"})
		load = make_load(equipment_type="Reefer", miles=812.5, weight=40000, weight_uom=ensure_uom())
		load.stops[0].window_start = "2026-12-16 08:00:00"
		load.stops[0].window_end = "2026-12-16 12:00:00"
		load.stops[0].appointment_status = requested
		load.save()

		item = next(
			i for i in load_query.search_loads(query=load.load_number)["items"] if i["name"] == load.name
		)
		self.assertEqual(
			(item["equipment_type"], item["miles"], item["weight"], item["weight_uom"]),
			("Reefer", 812.5, 40000, "Pound"),
		)
		stop = load_query.get_load(load.name)["stops"][0]
		self.assertEqual(str(stop["window_end"]), "2026-12-16 12:00:00")
		self.assertEqual((stop["appointment_status"], stop["appointment_category"]), (requested, "Requested"))

	def test_carrier_equipment_uses_the_master(self):
		meta = frappe.get_meta("Carrier Equipment Type Detail")
		field = meta.get_field("equipment_type")
		self.assertEqual((field.fieldtype, field.options), ("Link", "Equipment Type"))
