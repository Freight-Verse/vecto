# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services import idempotency

# The tests create their own users; don't let Frappe walk User's links into apps this site lacks.
IGNORE_TEST_RECORD_DEPENDENCIES = ["User"]


class TestVectoIdempotencyKey(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.key = f"k-{frappe.generate_hash(length=8)}"
		idempotency.run_once("vecto.tests.scope", self.key, {}, lambda: {"ok": True})
		self.name = frappe.db.get_value("Vecto Idempotency Key", {"idempotency_key": self.key})

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_no_role_can_create_write_or_delete(self):
		email = "_test_idem_admin@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": "Admin", "send_welcome_email": 0}
			).insert(ignore_permissions=True)
		frappe.get_doc("User", email).add_roles("TMS Admin")
		frappe.set_user(email)
		self.assertTrue(frappe.has_permission("Vecto Idempotency Key", "read", self.name))
		for ptype in ("create", "write", "delete"):
			self.assertFalse(frappe.has_permission("Vecto Idempotency Key", ptype, self.name))

	def test_direct_insert_edit_and_delete_rejected_even_for_administrator(self):
		doc = frappe.get_doc(
			{
				"doctype": "Vecto Idempotency Key",
				"user": "Administrator",
				"scope": "x",
				"idempotency_key": "y",
			}
		)
		self.assertRaises(frappe.PermissionError, doc.insert, ignore_permissions=True)
		existing = frappe.get_doc("Vecto Idempotency Key", self.name)
		existing.payload_hash = "changed"
		self.assertRaises(frappe.PermissionError, existing.save, ignore_permissions=True)
		self.assertRaises(frappe.PermissionError, frappe.delete_doc, "Vecto Idempotency Key", self.name)
