# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

# The tests create their own users; don't let Frappe walk User's links into apps this site lacks.
IGNORE_TEST_RECORD_DEPENDENCIES = ["User"]


def make_user(email, *roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	user.add_roles(*roles)
	return email


def audit_row(user):
	# ignore_permissions: rows are inserted by the audit job only; no role may create them.
	doc = frappe.get_doc(
		{
			"doctype": "Vecto Tool Call",
			"tool": "vecto_load_search",
			"method": "vecto.api.load.search",
			"source": "api",
			"user": user,
			"status": "Success",
			"args": "{}",
		}
	)
	return doc.insert(ignore_permissions=True).name


class TestVectoToolCall(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.alice = make_user("_test_vtc_alice@example.com", "Dispatcher")
		self.bob = make_user("_test_vtc_bob@example.com", "Dispatcher")
		self.admin = make_user("_test_vtc_admin@example.com", "TMS Admin")
		self.alice_row = audit_row(self.alice)
		self.bob_row = audit_row(self.bob)

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_users_read_only_their_own_rows(self):
		frappe.set_user(self.alice)
		visible = frappe.get_list("Vecto Tool Call", pluck="name")
		self.assertIn(self.alice_row, visible)
		self.assertNotIn(self.bob_row, visible)
		self.assertTrue(frappe.has_permission("Vecto Tool Call", "read", self.alice_row))
		self.assertFalse(frappe.has_permission("Vecto Tool Call", "read", self.bob_row))

	def test_auditors_read_all(self):
		frappe.set_user(self.admin)
		visible = frappe.get_list("Vecto Tool Call", pluck="name")
		self.assertIn(self.alice_row, visible)
		self.assertIn(self.bob_row, visible)

	def test_nobody_can_edit_or_delete(self):
		frappe.set_user(self.alice)
		for ptype in ("write", "delete", "create"):
			self.assertFalse(frappe.has_permission("Vecto Tool Call", ptype, self.alice_row))

		frappe.set_user("Administrator")
		doc = frappe.get_doc("Vecto Tool Call", self.alice_row)
		doc.status = "Error"
		self.assertRaises(frappe.PermissionError, doc.save)
		self.assertRaises(frappe.PermissionError, frappe.delete_doc, "Vecto Tool Call", self.alice_row)
