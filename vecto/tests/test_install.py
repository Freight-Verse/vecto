# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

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
