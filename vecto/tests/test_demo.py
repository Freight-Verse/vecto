# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Demo data (brief 0019): load a tagged set, refuse a second load, clear exactly, keep linked records."""

from datetime import date
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services import demo
from vecto.services.status import STATUS_CATEGORIES, category_of
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with

TODAY = date(2026, 12, 15)


def demo_loads():
	names = frappe.get_all(
		"Vecto Demo Record", filters={"reference_doctype": "Load Order"}, pluck="reference_name"
	)
	return frappe.get_all(
		"Load Order", filters={"name": ["in", names]}, fields=["name", "status", "pickup_date", "currency"]
	)


def demo_records(doctype: str) -> list[str]:
	return frappe.get_all("Vecto Demo Record", filters={"reference_doctype": doctype}, pluck="reference_name")


class TestDemoData(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		# A site may already hold demo data; clear it inside this test's transaction (tearDown rolls it back).
		if frappe.db.count("Vecto Demo Record"):
			demo.clear_demo()
		self.assertEqual(frappe.db.count("Vecto Demo Record"), 0)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()  # each test starts clean; nothing here is committed

	def load(self):
		result = demo.load_demo(today=TODAY)
		self.assertTrue(result["ok"], result["errors"])
		return result

	def test_load_tags_every_record_and_covers_every_category(self):
		result = self.load()
		self.assertEqual(result["counts"]["Load Order"], demo.LOADS)
		self.assertEqual(result["counts"]["TMS Location"], len(demo.FACILITIES))
		self.assertEqual(frappe.db.count("Vecto Demo Record"), sum(result["counts"].values()))
		loads = demo_loads()
		self.assertEqual({category_of(r.status) for r in loads}, set(STATUS_CATEGORIES))
		self.assertEqual({r.currency for r in loads}, {"USD"})
		self.assertEqual(min(r.pickup_date for r in loads), date(2026, 12, 1))  # today - 14
		# Registry checks without FMCSA (brief 0027): Heartland passes, Shortcut is out of service.
		self.assertEqual(result["counts"]["Compliance Snapshot"], 4)
		checked = {
			c.carrier_name: c
			for c in frappe.get_all(
				"Carrier",
				filters={"name": ["in", demo_records("Carrier")]},
				fields=["carrier_name", "out_of_service", "allowed_to_operate", "last_compliance_check"],
			)
		}
		self.assertEqual(checked["Heartland Express Lines"].allowed_to_operate, "Yes")
		self.assertEqual(checked["Shortcut Logistics"].out_of_service, 1)
		self.assertIsNone(checked["Coastline Carriers"].last_compliance_check)
		cleared = demo.clear_demo()
		self.assertEqual(cleared["deleted"]["Compliance Snapshot"], 4)
		self.assertEqual(cleared["deleted"]["Carrier"], len(demo.CARRIERS))

	def test_billing_loads_get_draft_invoices_when_the_company_bills_in_usd(self):
		result = self.load()
		if (
			frappe.db.get_value(
				"Company", frappe.db.get_single_value("TMS Settings", "default_company"), "default_currency"
			)
			!= "USD"
		):
			self.skipTest("this site's TMS Settings company doesn't bill in USD")
		self.assertGreater(result["counts"].get("Sales Invoice", 0), 0)
		for load in demo_loads():
			if category_of(load.status) in ("Billing", "Closed"):
				self.assertTrue(
					frappe.db.exists("Sales Invoice", {"vecto_load_order": load.name, "docstatus": 0})
				)
		cleared = demo.clear_demo()
		self.assertEqual(cleared["deleted"]["Sales Invoice"], result["counts"]["Sales Invoice"])
		self.assertEqual([k for k in cleared["kept"] if k["reason"] != "COMPANY"], [])

	def test_second_load_refused(self):
		self.load()
		again = demo.load_demo(today=TODAY)
		self.assertEqual(again["errors"][0]["code"], "DEMO_EXISTS")
		self.assertEqual(len(demo_loads()), demo.LOADS)

	def test_clear_removes_exactly_and_keeps_linked(self):
		mine = make_load(po_number="_TDEMO-REAL")
		self.load()
		customer = frappe.get_all(
			"Vecto Demo Record", filters={"reference_doctype": "Shipper"}, pluck="reference_name", limit=1
		)[0]
		real = make_load(po_number="_TDEMO-USES", shipper=customer)
		result = demo.clear_demo()
		self.assertEqual(result["deleted"]["Load Order"], demo.LOADS)
		linked = [k for k in result["kept"] if k["reason"] != "COMPANY"]  # the demo company is always kept
		self.assertIn({"doctype": "Shipper", "name": customer, "reason": "LINKED"}, linked)
		# Only that customer stays, with the ERPNext Customer it links to (when billing made one).
		erpnext_customer = frappe.db.get_value("Shipper", customer, "erpnext_customer")
		self.assertEqual(
			{(k["doctype"], k["name"]) for k in linked},
			{("Shipper", customer)} | ({("Customer", erpnext_customer)} if erpnext_customer else set()),
		)
		self.assertTrue(frappe.db.exists("Load Order", mine.name))
		self.assertTrue(frappe.db.exists("Load Order", real.name))
		self.assertEqual(frappe.db.count("Vecto Demo Record"), len(linked))  # kept records stay logged

	def test_refused_before_the_setup_wizard(self):
		frappe.db.delete("Warehouse Type", {"name": "Transit"})  # rolled back in tearDown
		with patch.object(demo.frappe, "is_setup_complete", return_value=False):
			result = demo.load_demo(today=TODAY)
		self.assertEqual(result["errors"][0]["code"], "SETUP_INCOMPLETE")
		self.assertFalse(frappe.db.exists("Vecto Demo Record"))

	def test_failure_halfway_keeps_nothing(self):
		with patch.object(demo.tendering, "create_tender", side_effect=RuntimeError("boom")):
			result = demo.load_demo(today=TODAY)
		self.assertEqual(result["errors"][0]["code"], "DEMO_FAILED")
		self.assertFalse(frappe.db.exists("Vecto Demo Record"))
		self.assertFalse(frappe.db.exists("Shipper", {"shipper_name": demo.CUSTOMERS[0][0]}))

	def test_tms_admin_user_can_load_and_clear(self):
		# Administrator skips permission checks; a real TMS Admin must work too (the TMS Settings buttons).
		frappe.set_user(user_with("TMS Admin"))
		self.load()
		result = demo.clear_demo()
		self.assertEqual(result["deleted"]["Load Order"], demo.LOADS)
		self.assertEqual([k for k in result["kept"] if k["reason"] != "COMPANY"], [])
		self.assertEqual(frappe.db.count("Vecto Demo Record"), 0)

	def test_dispatcher_cannot_load_or_clear(self):
		frappe.set_user(user_with("Dispatcher"))
		with self.assertRaises(frappe.PermissionError):
			demo.load_demo(today=TODAY)
		with self.assertRaises(frappe.PermissionError):
			demo.clear_demo()
