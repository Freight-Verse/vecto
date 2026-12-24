# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Customers (brief 0021): search, one customer, and credit used = open loads + unpaid invoices."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import customer as customer_api
from vecto.services import billing, customer, load_edit, load_query
from vecto.services.status import default_status
from vecto.tests.test_billing import ensure_company
from vecto.tests.test_load_lifecycle import make_load, tonu
from vecto.tests.test_roles import user_with


class TestCustomer(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		from vecto.install import setup_billing

		setup_billing()
		frappe.db.set_single_value("TMS Settings", "default_company", ensure_company())
		frappe.db.set_single_value("TMS Settings", "credit_warning_percent", 90)
		frappe.clear_document_cache("TMS Settings", "TMS Settings")

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def shipper(self, name, limit=0):
		"""A customer billed in USD, whatever the site currency (CI sites default to INR)."""
		erp = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_group": billing._leaf("Customer Group", "Selling Settings", "customer_group"),
				"territory": billing._leaf("Territory", "Selling Settings", "territory"),
				"default_currency": "USD",
			}
		).insert()
		return (
			frappe.get_doc(
				{
					"doctype": "Shipper",
					"shipper_name": name,
					"customer_code": name[-6:],
					"billing_city": "Dallas",
					"credit_limit": limit,
					"erpnext_customer": erp.name,
				}
			)
			.insert()
			.name
		)

	def load(self, shipper, sell, category="Planning", currency="USD", **values):
		status = values.pop("status", None) or default_status(category)
		load = make_load(shipper=shipper, sell_rate=sell, currency=currency, **values)
		frappe.db.set_value("Load Order", load.name, "status", status)
		return load

	def test_open_loads_count_until_the_invoice_is_submitted_then_payment_lowers_credit(self):
		shipper = self.shipper("_Test Customer CR1", limit=5000)
		self.load(shipper, 1000)
		delivered = self.load(shipper, 2000, "Delivered")
		credit = customer.credit(shipper)
		self.assertEqual((credit["open_loads"], credit["unpaid_invoices"], credit["used"]), (3000, 0, 3000))
		self.assertEqual((credit["available"], credit["percent"], credit["status"]), (2000, 60, "good"))

		frappe.db.set_value(
			"Load Order", delivered.name, "pod_received", 1
		)  # invoicing needs the POD (brief 0040)
		draft = billing.sales_invoice(delivered.name, dry_run=False)
		self.assertTrue(draft["ok"], draft["errors"])
		self.assertEqual(customer.credit(shipper)["used"], 3000)  # a draft invoice changes nothing

		frappe.get_doc("Sales Invoice", draft["invoice"]).submit()
		credit = customer.credit(shipper)
		self.assertEqual(
			(credit["open_loads"], credit["unpaid_invoices"], credit["used"]), (1000, 2000, 3000)
		)

		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

		payment = get_payment_entry("Sales Invoice", draft["invoice"], party_amount=500)
		payment.reference_no, payment.reference_date = "_TCR1", payment.posting_date
		payment.insert().submit()
		credit = customer.credit(shipper)
		self.assertEqual((credit["unpaid_invoices"], credit["used"]), (1500, 2500))

	def test_status_follows_the_warning_percent_and_no_limit(self):
		shipper = self.shipper("_Test Customer CR2", limit=1000)
		self.load(shipper, 900)
		self.assertEqual(customer.credit(shipper)["status"], "near")
		frappe.db.set_single_value("TMS Settings", "credit_warning_percent", 95)
		self.assertEqual(customer.credit(shipper)["status"], "good")
		frappe.db.set_single_value("TMS Settings", "credit_warning_percent", 90)
		self.load(shipper, 200)
		self.assertEqual(customer.credit(shipper)["status"], "over")
		unlimited = self.shipper("_Test Customer CR3")
		self.load(unlimited, 700)
		credit = customer.credit(unlimited)
		self.assertEqual(
			(credit["status"], credit["limit"], credit["available"], credit["used"]),
			("none", None, None, 700),
		)

	def test_cancelled_loads_count_only_when_billable_and_other_currencies_are_counted_apart(self):
		shipper = self.shipper("_Test Customer CR4", limit=10000)
		cancelled = frappe.db.get_value("Load Status", {"category": "Cancelled", "billable_cancellation": 0})
		self.load(shipper, 400, status=cancelled)
		self.load(shipper, 300, status=tonu())
		self.load(shipper, 100, "Closed")
		self.load(shipper, 900, currency="EUR")
		credit = customer.credit(shipper)
		self.assertEqual((credit["currency"], credit["open_loads"]), ("USD", 300))
		self.assertEqual((credit["open_load_count"], credit["other_currency_loads"]), (2, 1))

	def test_search_columns_filters_and_sort(self):
		near = self.shipper("_Test Customer SR1", limit=1000)
		self.load(near, 950, pickup_date=frappe.utils.nowdate())
		good = self.shipper("_Test Customer SR2", limit=10000)
		self.load(good, 100)
		found = customer.search_customers(
			query="_Test Customer SR", sort=[{"field": "credit_used", "dir": "desc"}]
		)
		self.assertEqual([i["name"] for i in found["items"]], [near, good])
		first = found["items"][0]
		self.assertEqual(
			(first["credit_status"], first["open_loads"], first["revenue_90d"], first["currency"]),
			("near", 1, 950, "USD"),
		)
		self.assertEqual(str(first["last_pickup"]), frappe.utils.nowdate())
		by_status = customer.search_customers(
			query="_Test Customer SR", sort=[{"field": "credit_status", "dir": "desc"}]
		)
		self.assertEqual([i["credit_status"] for i in by_status["items"]], ["near", "good"])
		self.assertEqual(customer.search_customers(query="_Test Customer SR", credit_status=[])["total"], 0)
		only = customer.search_customers(query="_Test Customer SR", credit_status=["near"])
		self.assertEqual(([i["name"] for i in only["items"]], only["total"]), ([near], 1))
		page = customer.search_customers(query="_Test Customer SR", limit=1)
		self.assertTrue(page["has_more"])
		rest = customer.search_customers(query="_Test Customer SR", limit=1, cursor=page["next_cursor"])
		self.assertEqual(len(rest["items"]), 1)
		self.assertNotEqual(rest["items"][0]["name"], page["items"][0]["name"])
		with self.assertRaises(Exception):
			customer.search_customers(sort=[{"field": "credit_limit; drop", "dir": "asc"}])

	def test_history_counts_closed_loads_up_to_today(self):
		shipper = self.shipper("_Test Customer HS1")
		today = frappe.utils.nowdate()
		self.load(shipper, 500, "Closed", pickup_date=today)
		self.load(shipper, 300, pickup_date=frappe.utils.add_days(today, 30))
		got = customer.get_customer(shipper)
		self.assertEqual((got["last_90_days"]["loads"], got["last_90_days"]["revenue"]), (1, 500))
		self.assertEqual((got["revenue_90d"], str(got["last_pickup"])), (500, today))
		self.assertEqual(
			(got["credit"]["used"], got["open_loads"]), (300, 1)
		)  # the future load is still open

	def test_get_customer_and_permissions(self):
		shipper = self.shipper("_Test Customer GT1", limit=5000)
		load = self.load(shipper, 1200, pickup_date=frappe.utils.nowdate())
		doc = frappe.get_doc("Shipper", shipper)
		doc.append("contacts", {"contact_name": "Dana Ortiz", "phone": "+1-214-555-0100"})
		doc.save(ignore_version=False)  # tests skip Versions unless asked
		got = customer.get_customer(shipper)
		self.assertEqual(got["contacts"][0]["contact_name"], "Dana Ortiz")
		self.assertEqual(got["credit"]["used"], 1200)
		self.assertEqual((got["last_90_days"]["loads"], got["last_90_days"]["revenue"]), (1, 1200))
		self.assertIsNone(got["last_90_days"]["on_time_pct"])
		self.assertEqual([l["name"] for l in got["recent_loads"]], [load.name])
		self.assertTrue(got["editable"] and got["can_edit_credit"])
		self.assertTrue(any(e["kind"] == "change" for e in got["activity"]))

		frappe.set_user(user_with("Tracking Rep"))  # reads customers, edits nothing, not finance
		got = customer.get_customer(shipper)
		self.assertFalse(got["editable"] or got["can_edit_credit"])
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			customer.credit(shipper)

	def test_loads_carry_the_customer_credit(self):
		shipper = self.shipper("_Test Customer LD1", limit=1000)
		load = self.load(shipper, 950)
		self.assertEqual(load_query.get_load(load.name)["customer_credit"]["status"], "near")
		preview = load_edit.create_load(
			{"shipper": shipper, "origin": load.origin, "destination": load.destination}
		)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertEqual(preview["customer_credit"]["used"], 950)

	def test_tools_return_the_service_shapes(self):
		shipper = self.shipper("_Test Customer TL1", limit=1000)
		self.assertEqual(customer_api.credit(shipper)["status"], "good")
		self.assertEqual(customer_api.get(shipper)["name"], shipper)
		found = customer_api.search(
			query="_Test Customer TL1", credit_status="good", sort='[{"field": "shipper_name"}]'
		)
		self.assertEqual([i["name"] for i in found["items"]], [shipper])
		self.assertEqual(customer_api.search(query="_Test Customer TL1", credit_status="[]")["total"], 0)
		self.assertEqual(customer_api.search(query="_Test Customer TL1")["total"], 1)
