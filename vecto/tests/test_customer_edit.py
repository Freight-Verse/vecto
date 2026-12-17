# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Create and edit customers (brief 0021): preview, full-list contacts and addresses, finance-only credit."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import customer as customer_api
from vecto.services import customer_edit
from vecto.tests.test_roles import user_with


def codes(result):
	return [e["code"] for e in result["errors"]]


class TestCustomerEdit(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def make(self, name="_Test Customer ED1", **values):
		done = customer_edit.create_customer(
			{
				"shipper_name": name,
				"contacts": [{"contact_name": "Dana Ortiz"}, {"contact_name": "Leo Brandt"}],
				"shipping_addresses": [{"label": "Main", "address_line_1": "1 Dock Rd", "is_default": 1}],
				**values,
			},
			dry_run=False,
		)
		self.assertTrue(done["ok"], done["errors"])
		return frappe.get_doc("Shipper", done["customer"])

	def test_create_dry_run_writes_nothing_then_commit_creates(self):
		count = frappe.db.count("Shipper")
		preview = customer_edit.create_customer(
			{"shipper_name": "_Test Customer ED0", "billing_city": "Austin"}
		)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertIn(
			("billing_city", "Austin"), [(c["field"], c["to"]) for c in preview["preview"]["changes"]]
		)
		self.assertEqual(frappe.db.count("Shipper"), count)
		doc = self.make(credit_limit=5000)
		self.assertEqual(
			(len(doc.contacts), doc.shipping_addresses[0].is_default, doc.credit_limit), (2, 1, 5000)
		)
		self.assertEqual(codes(customer_edit.create_customer({"customer_code": "X"})), ["REQUIRED"])
		bad = customer_edit.create_customer({"shipper_name": "_Test Customer ED0", "phone": "not a phone"})
		self.assertEqual(codes(bad), ["VALIDATION"])

	def test_update_previews_field_by_field_and_replaces_rows(self):
		doc = self.make()
		keep, drop = doc.contacts
		changes = {
			"billing_city": "Tulsa",
			"contacts": [{"name": keep.name, "role": "Dispatch"}, {"contact_name": "Priya Nair"}],
		}
		preview = customer_edit.update_customer(doc.name, changes, modified=str(doc.modified))
		self.assertTrue(preview["ok"], preview["errors"])
		seen = {(c["field"], c["from"], c["to"]) for c in preview["preview"]["changes"]}
		self.assertTrue(
			{
				("billing_city", None, "Tulsa"),
				("role", None, "Dispatch"),
				("added", None, "Priya Nair"),
				("removed", "Leo Brandt", None),
			}
			<= seen
		)
		self.assertIsNone(frappe.db.get_value("Shipper", doc.name, "billing_city"))  # dry run

		done = customer_edit.update_customer(doc.name, changes, modified=str(doc.modified), dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		names = [c.contact_name for c in frappe.get_doc("Shipper", doc.name).contacts]
		self.assertEqual(names, ["Dana Ortiz", "Priya Nair"])
		self.assertFalse(frappe.db.exists("Shipper Contact Detail", drop.name))
		stale = customer_edit.update_customer(doc.name, {"billing_city": "Waco"}, modified=str(doc.modified))
		self.assertEqual(codes(stale), ["CUSTOMER_CHANGED"])
		self.assertEqual(
			codes(customer_edit.update_customer(doc.name, {"billing_city": "Tulsa"})), ["NO_CHANGE"]
		)

	def test_row_checks(self):
		doc = self.make()
		result = customer_edit.update_customer(
			doc.name,
			{
				"contacts": [{"name": "nope"}, {"phone": "+1-214-555-0100"}],
				"shipping_addresses": [
					{"address_line_1": "A", "is_default": 1},
					{"address_line_1": "B", "is_default": 1},
				],
				"status": "x",
			},
		)
		self.assertEqual(codes(result), ["FIELD_NOT_EDITABLE"])
		result = customer_edit.update_customer(
			doc.name,
			{
				"contacts": [{"name": "nope"}, {"phone": "+1-214-555-0100"}],
				"shipping_addresses": [
					{"address_line_1": "A", "is_default": 1},
					{"address_line_1": "B", "is_default": 1},
				],
			},
		)
		self.assertEqual(sorted(codes(result)), ["DEFAULT_ADDRESS", "REQUIRED", "ROW_NOT_FOUND"])

	def test_credit_fields_are_for_finance_only(self):
		doc = self.make(credit_limit=1000)
		frappe.set_user(user_with("Account Manager"))
		refused = customer_edit.update_customer(doc.name, {"credit_limit": 9000, "billing_city": "Plano"})
		self.assertEqual(codes(refused), ["NOT_PERMITTED_FIELD"])
		same = customer_edit.update_customer(doc.name, {"credit_limit": 1000, "billing_city": "Plano"})
		self.assertTrue(same["ok"], same["errors"])  # sending the unchanged value back is fine
		with self.assertRaisesRegex(frappe.PermissionError, "Only finance"):  # a direct save
			frappe.client.set_value("Shipper", doc.name, "credit_limit", 9000)
		with self.assertRaisesRegex(frappe.PermissionError, "Only finance"):
			frappe.get_doc(
				{"doctype": "Shipper", "shipper_name": "_Test Customer ED Direct", "credit_limit": 1}
			).insert()
		frappe.client.set_value("Shipper", doc.name, "billing_city", "Plano")
		frappe.set_user(user_with("TMS Finance"))
		allowed = customer_edit.update_customer(doc.name, {"credit_limit": 9000}, dry_run=False)
		self.assertTrue(allowed["ok"], allowed["errors"])
		self.assertEqual(
			codes(customer_edit.update_customer(doc.name, {"credit_limit": -1})), ["INVALID_NUMBER"]
		)
		frappe.set_user(user_with("Tracking Rep"))
		with self.assertRaises(frappe.PermissionError):
			customer_edit.update_customer(doc.name, {"billing_city": "Waco"})
		with self.assertRaises(frappe.PermissionError):
			customer_edit.create_customer({"shipper_name": "_Test Customer ED9"})

	def test_review_cases_unset_limit_kept_default_and_text_codes(self):
		doc = self.make(customer_code="001")
		frappe.set_user(user_with("Account Manager"))
		# get_customer returns null for no limit; sending it back with an edit is no change to finance fields.
		same = customer_edit.update_customer(doc.name, {"credit_limit": None, "billing_city": "Plano"})
		self.assertTrue(same["ok"], same["errors"])
		frappe.set_user("Administrator")
		code = customer_edit.update_customer(doc.name, {"customer_code": "1"})
		self.assertEqual(code["preview"]["changes"][0]["to"], "1")
		kept = doc.shipping_addresses[0].name  # already the default
		two = customer_edit.update_customer(
			doc.name,
			{"shipping_addresses": [{"name": kept}, {"address_line_1": "2 Dock Rd", "is_default": 1}]},
		)
		self.assertEqual(codes(two), ["DEFAULT_ADDRESS"])
		moved = customer_edit.update_customer(
			doc.name,
			{
				"shipping_addresses": [
					{"name": kept, "is_default": 0},
					{"address_line_1": "2 Dock Rd", "is_default": 1},
				]
			},
		)
		self.assertTrue(moved["ok"], moved["errors"])

	def test_tools_parse_json_and_default_to_dry_run(self):
		doc = self.make()
		result = customer_api.update(doc.name, '{"billing_city": "Reno"}')
		self.assertTrue(result["ok"] and result["dry_run"], result["errors"])
		self.assertIsNone(frappe.db.get_value("Shipper", doc.name, "billing_city"))
		created = customer_api.create('{"shipper_name": "_Test Customer ED7"}')
		self.assertTrue(created["ok"] and created["dry_run"], created["errors"])
