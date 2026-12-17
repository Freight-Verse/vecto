# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto import install
from vecto.mcp.instructions import DEFAULT_AGENT_INSTRUCTIONS, set_default_agent_instructions


class TestAgentInstructions(FrappeTestCase):
	def setUp(self):
		self.was = frappe.db.get_single_value("System Settings", "agent_instructions")

	def tearDown(self):
		frappe.db.set_single_value("System Settings", "agent_instructions", self.was)

	def test_set_when_empty(self):
		frappe.db.set_single_value("System Settings", "agent_instructions", "")
		self.assertTrue(set_default_agent_instructions())
		self.assertEqual(
			frappe.db.get_single_value("System Settings", "agent_instructions"), DEFAULT_AGENT_INSTRUCTIONS
		)

	def test_admin_text_is_kept(self):
		frappe.db.set_single_value("System Settings", "agent_instructions", "Our own rules.")
		self.assertFalse(set_default_agent_instructions())
		self.assertEqual(
			frappe.db.get_single_value("System Settings", "agent_instructions"), "Our own rules."
		)


class TestDefaultApp(FrappeTestCase):
	def setUp(self):
		self.was = frappe.db.get_single_value("System Settings", "default_app")

	def tearDown(self):
		frappe.db.set_single_value("System Settings", "default_app", self.was)

	def default_app(self):
		return frappe.db.get_single_value("System Settings", "default_app")

	def test_set_when_empty_and_an_admins_choice_is_kept(self):
		frappe.db.set_single_value("System Settings", "default_app", "")
		self.assertTrue(install.set_default_app())
		self.assertEqual(self.default_app(), "vecto")
		frappe.db.set_single_value("System Settings", "default_app", "erpnext")
		self.assertFalse(install.set_default_app())
		self.assertEqual(self.default_app(), "erpnext")

	def test_migrate_never_sets_it(self):
		frappe.db.set_single_value("System Settings", "default_app", "")
		install.after_migrate()
		self.assertFalse(self.default_app())
