# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services.status import default_status


def make_status(name, category, **kwargs):
	return frappe.get_doc(
		{"doctype": "Load Status", "status_name": name, "category": category, "sequence": 99, **kwargs}
	).insert(ignore_permissions=True)


class TestLoadStatus(FrappeTestCase):
	def test_labels_default_to_name(self):
		row = make_status("_Test Labels", "Planning")
		self.assertEqual(row.customer_label, "_Test Labels")
		self.assertEqual(row.carrier_label, "_Test Labels")

	def test_one_default_per_category(self):
		self.assertRaises(
			frappe.ValidationError, make_status, "_Test Second Default", "Planning", is_default_for_category=1
		)

	def test_inactive_status_cannot_be_default(self):
		self.assertRaises(
			frappe.ValidationError,
			make_status,
			"_Test Inactive Default",
			"Closed",
			is_active=0,
			is_default_for_category=1,
		)

	def test_billable_cancellation_only_on_cancelled(self):
		self.assertRaises(
			frappe.ValidationError, make_status, "_Test Billable", "Planning", billable_cancellation=1
		)

	def test_last_active_status_in_category_cannot_be_disabled(self):
		only = frappe.get_all("Load Status", filters={"category": "Closed", "is_active": 1}, pluck="name")
		self.assertEqual(len(only), 1)
		doc = frappe.get_doc("Load Status", only[0])
		doc.is_default_for_category = 0
		doc.is_active = 0
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_every_category_has_a_default(self):
		for category in ("Draft", "Planning", "Tendering", "Covered", "Dispatched", "In Transit"):
			self.assertTrue(default_status(category))
		for category in ("Delivered", "Billing", "Closed", "Cancelled"):
			self.assertTrue(default_status(category))
