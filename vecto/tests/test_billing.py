# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Invoices from loads (brief 0020): draft ERPNext invoices whose totals equal the load's."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import invoice as invoice_api
from vecto.api import load as load_api
from vecto.services import billing
from vecto.services.status import category_of, default_status
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_tendering import carrier

COMPANY = "_Test Vecto Freight US"


def ensure_company() -> str:
	if not frappe.db.exists("Company", COMPANY):
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": COMPANY,
				"abbr": "_TVF",
				"default_currency": "USD",
				"country": "United States",
				"create_chart_of_accounts_based_on": "Standard Template",
				"chart_of_accounts": "Standard",
			}
		).insert(ignore_permissions=True)
	# Company setup commits part of its work, so a rolled-back run can leave it without default accounts.
	billing.complete_company_defaults(COMPANY)
	return COMPANY


def charge_code(name: str, **values) -> str:
	"""A charge code for tests (brief 0038); the defaults from install where they exist."""
	if not frappe.db.exists("Accessorial", name):
		frappe.get_doc(
			{
				"doctype": "Accessorial",
				"accessorial_name": name,
				"charge_type": "Flat",
				"billable_to": "Both",
				**values,
			}
		).insert(ignore_permissions=True)
	elif values:
		frappe.db.set_value("Accessorial", name, values)
	return name


class TestBilling(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		from vecto.install import setup_billing

		setup_billing()  # a fresh site (CI) gets the line Items once ERPNext's setup has made UOMs
		frappe.db.set_single_value("TMS Settings", "default_company", ensure_company())
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		cls.carrier = carrier("_Test Carrier BIL")
		for name in ("Detention", "Lumper", "Tolls"):
			charge_code(name)

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def delivered(self, po, **values):
		load = make_load(po_number=po, sell_rate=1000, fsc_sell=100, currency="USD", **values)
		load.append(
			"accessorials", {"accessorial": "Detention", "quantity": 2, "rate": 75, "billable_to": "Customer"}
		)
		load.append(
			"accessorials", {"accessorial": "Lumper", "quantity": 1, "rate": 50, "billable_to": "Carrier"}
		)
		load.append(
			"accessorials", {"accessorial": "Tolls", "quantity": 1, "rate": 20, "billable_to": "Both"}
		)
		load.save()
		frappe.db.set_value(
			"Load Order",
			load.name,
			{
				"status": default_status("Delivered"),
				"pod_received": 1,  # a customer invoice needs the POD (brief 0040)
				"assigned_carrier": self.carrier,
				"buy_rate": 800,
				"fsc_buy": 50,
			},
		)
		doc = frappe.get_doc("Load Order", load.name)
		doc.flags.via_tender = True
		doc.save()  # recompute totals with the buy side
		return frappe.get_doc("Load Order", load.name)

	def cat(self, load):
		return category_of(frappe.db.get_value("Load Order", load.name, "status"))

	def test_sales_preview_then_draft_moves_load_to_billing(self):
		load = self.delivered("_TBIL-1")
		self.assertEqual(float(load.total_sell), 1270)  # 1000 + 100 + 2x75 + 20
		preview = billing.sales_invoice(load.name)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertEqual(preview["net_total"], 1270)
		self.assertEqual(len(preview["lines"]), 4)
		self.assertFalse(billing.open_invoices("Sales Invoice", load.name))
		self.assertEqual(self.cat(load), "Delivered")
		done = billing.sales_invoice(load.name, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		si = frappe.get_doc("Sales Invoice", done["invoice"])
		self.assertEqual(
			(si.docstatus, si.vecto_load_order, si.currency, si.company), (0, load.name, "USD", COMPANY)
		)
		self.assertEqual(self.cat(load), "Billing")
		customer = frappe.db.get_value("Shipper", load.shipper, "erpnext_customer")
		self.assertEqual(si.customer, customer)
		again = billing.sales_invoice(load.name)
		self.assertIn("ALREADY_INVOICED", [e["code"] for e in again["errors"]])

	def test_deleting_the_draft_returns_the_load_to_delivered(self):
		load = self.delivered("_TBIL-2")
		si = billing.sales_invoice(load.name, dry_run=False)["invoice"]
		frappe.delete_doc("Sales Invoice", si)
		self.assertEqual(self.cat(load), "Delivered")
		self.assertTrue(billing.sales_invoice(load.name)["ok"])

	def test_purchase_needs_a_carrier_and_matches_total_buy(self):
		load = self.delivered("_TBIL-3")
		self.assertEqual(float(load.total_buy), 920)  # 800 + 50 + 50 + 20
		done = billing.purchase_invoice(load.name, bill_no="HX-881", bill_date="2026-12-14", dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		pi = frappe.get_doc("Purchase Invoice", done["invoice"])
		self.assertEqual((pi.net_total, pi.bill_no, pi.docstatus), (920, "HX-881", 0))
		self.assertEqual(self.cat(load), "Delivered")  # the carrier bill changes no status
		self.assertEqual(billing.purchase_invoice(load.name)["errors"][0]["code"], "ALREADY_BILLED")
		bare = make_load(po_number="_TBIL-3b")
		frappe.db.set_value("Load Order", bare.name, "status", default_status("Delivered"))
		self.assertEqual(billing.purchase_invoice(bare.name)["errors"][0]["code"], "NO_CARRIER")

	def test_carrier_bill_merges_same_items_when_buying_settings_refuse_them(self):
		load = self.delivered("_TBIL-9")
		item = frappe.db.get_value("Accessorial", "Lumper", "item")
		frappe.db.set_value("Accessorial", "Lumper", "item", None)  # Lumper and Tolls share the fallback Item
		self.addCleanup(frappe.db.set_value, "Accessorial", "Lumper", "item", item)
		with patch.object(frappe.db, "get_single_value", wraps=frappe.db.get_single_value) as spy:
			spy.side_effect = lambda dt, f, *a, **k: (
				0
				if (dt, f) == ("Buying Settings", "allow_multiple_items")
				else frappe.db.get_value(dt, dt, f)
			)
			done = billing.purchase_invoice(load.name)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(done["net_total"], 920)
		# Linehaul, FSC and one accessorial line for Lumper and Tolls (50 + 20).
		accessorials = [line for line in done["lines"] if line["item_code"] == "Accessorial Charge"]
		self.assertEqual((len(done["lines"]), len(accessorials), accessorials[0]["amount"]), (3, 1, 70))

	def test_submit_when_saving_posts_and_preview_rolls_back(self):
		load = self.delivered("_TBIL-10")
		ledger = frappe.db.count("GL Entry")
		preview = billing.sales_invoice(load.name, submit=True)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertFalse(
			billing.open_invoices("Sales Invoice", load.name)
		)  # the dry run's submit was rolled back
		self.assertEqual(frappe.db.count("GL Entry"), ledger)
		done = billing.sales_invoice(load.name, submit=True, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(frappe.db.get_value("Sales Invoice", done["invoice"], "docstatus"), 1)
		self.assertEqual(self.cat(load), "Billing")
		self.assertGreater(frappe.db.count("GL Entry"), ledger)  # the commit did post
		# Cancelling the submitted invoice moves the load back out of Billing.
		frappe.get_doc("Sales Invoice", done["invoice"]).cancel()
		self.assertEqual(self.cat(load), "Delivered")

	def test_submit_needs_submit_permission(self):
		load = self.delivered("_TBIL-11")
		with patch.object(
			billing.frappe, "has_permission", side_effect=lambda dt, ptype="read", *a, **k: ptype != "submit"
		):
			with self.assertRaises(frappe.PermissionError):
				billing.purchase_invoice(load.name, submit=True)

	def test_not_billable_before_delivery(self):
		load = make_load(po_number="_TBIL-4", sell_rate=500)
		self.assertEqual(billing.sales_invoice(load.name)["errors"][0]["code"], "NOT_BILLABLE")

	def test_rate_override_is_one_line(self):
		load = self.delivered("_TBIL-5")
		frappe.db.set_value("Load Order", load.name, {"rate_override": 1, "total_sell": 1500})
		preview = billing.sales_invoice(load.name)
		self.assertEqual((len(preview["lines"]), preview["net_total"]), (1, 1500))

	def test_totals_mismatch_saves_nothing(self):
		load = self.delivered("_TBIL-6")
		with patch.object(
			billing, "invoice_lines", return_value=[billing._line("Freight Linehaul", "x", 1, 1)]
		):
			result = billing.sales_invoice(load.name, dry_run=False)
		self.assertEqual(result["errors"][0]["code"], "TOTALS_MISMATCH")
		self.assertFalse(billing.open_invoices("Sales Invoice", load.name))
		self.assertEqual(self.cat(load), "Delivered")

	def test_vecto_finance_profile_can_bill_and_dispatcher_cannot(self):
		# A fresh carrier and customer with no ERPNext links: finance creates and links both.
		self.carrier = carrier("_Test Carrier BIL Fresh")
		load = self.delivered("_TBIL-7")
		self.assertFalse(frappe.db.get_value("Carrier", self.carrier, "erpnext_supplier"))
		finance = "_test_vecto_finance@example.com"
		if not frappe.db.exists("User", finance):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": finance,
					"first_name": "Finance",
					"send_welcome_email": 0,
					"role_profiles": [{"role_profile": "Vecto Finance"}],
				}
			).insert(ignore_permissions=True)
		frappe.set_user(user_with("Dispatcher"))
		with self.assertRaises(frappe.PermissionError):
			billing.sales_invoice(load.name)
		self.assertFalse(load_api.get(load.name)["can_invoice"])
		frappe.set_user(finance)
		self.assertTrue(load_api.get(load.name)["can_invoice"])
		self.assertTrue(billing.sales_invoice(load.name, dry_run=False)["ok"])
		self.assertTrue(billing.purchase_invoice(load.name, dry_run=False)["ok"])
		self.assertTrue(frappe.db.get_value("Carrier", self.carrier, "erpnext_supplier"))
		# A Dispatcher sees the load's invoices as a summary: no party, no link.
		frappe.set_user(user_with("Dispatcher"))
		seen = load_api.get(load.name)
		self.assertFalse(seen["can_open_invoices"])
		self.assertEqual({r["doctype"] for r in seen["invoices"]}, {"Sales Invoice", "Purchase Invoice"})
		self.assertTrue(
			all(r["summary_only"] and r["party"] is None and r["url"] is None for r in seen["invoices"])
		)

	def test_api_commit_replays_and_lists(self):
		load = self.delivered("_TBIL-8")
		first = invoice_api.create_sales(load.load_number, dry_run=False, idempotency_key="bil-8")
		again = invoice_api.create_sales(load.load_number, dry_run=False, idempotency_key="bil-8")
		self.assertTrue(first["ok"], first["errors"])
		self.assertTrue(again["replayed"])
		listed = invoice_api.for_load(load.load_number)
		self.assertEqual([r["name"] for r in listed], [first["invoice"]])
