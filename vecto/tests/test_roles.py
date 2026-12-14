# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Roles Account Manager, Tracking Rep and Vecto Agent (brief 0018 part c, G1)."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import load as load_api
from vecto.services import tendering
from vecto.services.load_edit import create_load, update_load
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_tendering import carrier


def user_with(role: str) -> str:
	email = f"_test_{role.lower().replace(' ', '_')}@example.com"
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": role,
				"send_welcome_email": 0,
				"roles": [{"role": role}],
			}
		).insert(ignore_permissions=True)
	return email


class TestRoles(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.load = make_load(po_number="_TRL-1", sell_rate=1000)
		cls.carrier = carrier("_Test Carrier RL")
		cls.users = {role: user_with(role) for role in ("Account Manager", "Tracking Rep", "Vecto Agent")}

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_account_manager_creates_and_edits_loads_but_cannot_tender(self):
		frappe.set_user(self.users["Account Manager"])
		base = {
			"shipper": self.load.shipper,
			"origin": self.load.origin,
			"destination": self.load.destination,
		}
		self.assertTrue(create_load(base)["ok"])
		self.assertTrue(update_load(self.load.name, {"po_number": "_TRL-1b"})["ok"])
		self.assertFalse(load_api.get(self.load.name)["can_tender"])
		with self.assertRaises(frappe.PermissionError):
			tendering.create_tender(self.load.name, self.carrier, 900)

	def test_account_manager_cannot_answer_a_tender(self):
		tender = tendering.create_tender(self.load.name, self.carrier, 900, dry_run=False)["tender"]
		frappe.set_user(self.users["Account Manager"])
		with self.assertRaises(frappe.PermissionError):
			tendering.respond(tender, "accept")

	def test_tracking_rep_reads_but_cannot_edit(self):
		frappe.set_user(self.users["Tracking Rep"])
		out = load_api.get(self.load.name)
		self.assertEqual(out["load_number"], self.load.load_number)
		self.assertEqual((out["editable"], out["can_tender"], out["can_dispatch"]), (False, False, False))
		with self.assertRaises(frappe.PermissionError):
			update_load(self.load.name, {"po_number": "_TRL-x"})
		with self.assertRaises(frappe.PermissionError):
			create_load({"shipper": self.load.shipper})

	def test_vecto_agent_alone_reads_nothing(self):
		frappe.set_user(self.users["Vecto Agent"])
		self.assertFalse(frappe.has_permission("Load Order", "read"))
		with self.assertRaises(frappe.PermissionError):
			load_api.get(self.load.name)
		self.assertEqual(frappe.db.get_value("Role", "Vecto Agent", "desk_access"), 0)
