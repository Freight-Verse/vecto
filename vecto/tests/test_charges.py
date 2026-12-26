# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Charges beyond linehaul and fuel (brief 0038): charge codes, planned and unplanned charges, approval, supplemental
invoices and the carrier bill tolerance."""

from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_datetime, get_system_timezone, now_datetime

from vecto.services import billing, charges
from vecto.services.status import category_of, default_status
from vecto.tests.test_billing import charge_code, ensure_company
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_tendering import carrier


class TestCharges(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		from vecto.install import setup_billing

		setup_billing()
		frappe.db.set_single_value("TMS Settings", "default_company", ensure_company())
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		cls.carrier = carrier("_Test Carrier CHG")
		# Every value the tests rely on, so a site's own Lumper (another default amount) can't change them.
		charge_code(
			"Lumper",
			charge_type="Flat",
			billable_to="Both",
			default_amount=0,
			default_carrier_amount=0,
			needs_receipt=1,
			auto_approve_limit=100,
			is_active=1,
		)
		charge_code(
			"_Test Hourly",
			charge_type="Per Unit",
			quantity_from="Hours at Stop",
			free_quantity=2,
			default_amount=60,
			auto_approve_limit=0,
		)
		charge_code(
			"_Test Fuel Pct", charge_type="Percent of Linehaul", billable_to="Customer", default_amount=10
		)

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		for field in ("invoice_submit", "bill_tolerance_amount", "bill_tolerance_percent"):
			frappe.db.set_single_value("TMS Settings", field, None)
		frappe.clear_document_cache("TMS Settings", "TMS Settings")

	def delivered(self, po: str):
		load = make_load(po_number=po, sell_rate=1000, fsc_sell=100, currency="USD")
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
		doc.save()
		return frappe.get_doc("Load Order", load.name)

	def reload(self, load):
		return frappe.get_doc("Load Order", load.name)

	def test_a_charge_before_delivery_is_planned_and_counts(self):
		load = make_load(po_number="_TCHG-1", sell_rate=1000, currency="USD")
		done = charges.add(load.name, "Lumper", rate=40, billable_to="Customer", dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(done["approval"], "Approved")
		row = self.reload(load).accessorials[0]
		self.assertEqual((row.planned, row.approval), (1, "Approved"))
		self.assertEqual(float(self.reload(load).total_sell), 1040)

	def test_unplanned_waits_then_approval_counts(self):
		load = self.delivered("_TCHG-2")
		dry = charges.add(load.name, "_Test Hourly", quantity=3)
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertEqual(dry["approval"], "Pending")
		self.assertFalse(self.reload(load).accessorials)  # the dry run wrote nothing
		done = charges.add(load.name, "_Test Hourly", quantity=3, dry_run=False)
		load = self.reload(load)
		self.assertEqual((load.accessorials[0].planned, load.accessorials[0].approval), (0, "Pending"))
		self.assertEqual(float(load.total_sell), 1100)  # pending counts nowhere
		approved = charges.approve(load.name, done["charge"], dry_run=False)
		self.assertTrue(approved["ok"], approved["errors"])
		self.assertIn("total_sell", [c["field"] for c in approved["preview"]["changes"]])
		load = self.reload(load)
		self.assertEqual((float(load.total_sell), float(load.total_buy)), (1280, 1030))
		self.assertEqual(charges.approve(load.name, done["charge"])["errors"][0]["code"], "NOT_PENDING")

	def test_automatic_approval_needs_the_receipt(self):
		load = self.delivered("_TCHG-3")
		self.assertEqual(charges.add(load.name, "Lumper", rate=80)["approval"], "Pending")  # no receipt
		receipt = frappe.get_doc(
			{"doctype": "File", "file_name": "_tchg3.txt", "content": "receipt", "is_private": 1}
		).insert(ignore_permissions=True)
		self.assertEqual(
			charges.add(load.name, "Lumper", rate=80, receipt=receipt.file_url)["approval"], "Approved"
		)
		self.assertEqual(
			charges.add(load.name, "Lumper", rate=120, receipt=receipt.file_url)["approval"], "Pending"
		)
		self.assertEqual(
			charges.add(load.name, "Lumper", rate=10, receipt="/files/nope.txt")["errors"][0]["code"],
			"INVALID_VALUE",
		)

	def test_reject_needs_a_reason_and_counts_nowhere(self):
		load = self.delivered("_TCHG-4")
		charge = charges.add(load.name, "_Test Hourly", quantity=2, dry_run=False)["charge"]
		self.assertEqual(
			charges.reject(load.name, charge, reason=" ")["errors"][0]["code"], "REASON_REQUIRED"
		)
		done = charges.reject(load.name, charge, reason="No timestamps", dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		row = self.reload(load).accessorials[0]
		self.assertEqual((row.approval, row.approval_note), ("Rejected", "No timestamps"))
		self.assertEqual(float(self.reload(load).total_sell), 1100)

	def test_only_finance_approves_and_adds_in_billing(self):
		load = self.delivered("_TCHG-5")
		charge = charges.add(load.name, "_Test Hourly", quantity=1, dry_run=False)["charge"]
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(charges.approve(load.name, charge)["errors"][0]["code"], "NOT_PERMITTED")
		frappe.set_user("Administrator")
		billing.sales_invoice(load.name, dry_run=False)
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(charges.add(load.name, "Lumper", rate=10)["errors"][0]["code"], "NOT_PERMITTED")
		frappe.set_user(user_with("TMS Finance"))
		self.assertTrue(charges.add(load.name, "Lumper", rate=10)["ok"])

	# --- whole-app review fixes ------------------------------------------------------------------------------------
	def test_invoice_summaries_need_a_load(self):
		load = self.delivered("_TCHG-R1")
		invoice = billing.sales_invoice(load.name, dry_run=False)["invoice"]
		frappe.db.set_value(
			"Sales Invoice", invoice, "vecto_load_order", None
		)  # an invoice not made from a load
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(billing.load_invoices(""), [])  # not every invoice without a load

	def test_invoicing_reads_the_load_with_the_lock(self):
		"""Read with the lock, the load is as committed while this request waited: a first customer invoice moved it to
		Billing, so a second request is refused. Invoice tables aren't read with locks (gap locks could deadlock)."""
		load = self.delivered("_TCHG-R2")
		real_get_doc = frappe.get_doc
		with patch.object(frappe, "get_doc", side_effect=real_get_doc) as get_doc:
			self.assertTrue(billing.sales_invoice(load.name, dry_run=False)["ok"])
		self.assertTrue(
			any(
				c.args[:2] == ("Load Order", load.name) and c.kwargs.get("for_update")
				for c in get_doc.call_args_list
			)
		)

	def test_a_desk_charge_with_quantity_0_is_refused_and_empty_is_one(self):
		load = self.delivered("_TCHG-R3")
		load.append(
			"accessorials", {"accessorial": "_Test Hourly", "quantity": 0, "rate": 60, "billable_to": "Both"}
		)
		with self.assertRaises(frappe.ValidationError):
			load.save()  # not billed as one unit
		load = self.reload(load)
		load.append("accessorials", {"accessorial": "_Test Hourly", "rate": 60, "billable_to": "Both"})
		load.save()
		self.assertEqual(float(self.reload(load).accessorials[0].quantity), 1)

	def test_a_rejected_charge_with_a_new_receipt_goes_back_to_finance(self):
		load = self.delivered("_TCHG-R4")
		added = charges.add(load.name, "Lumper", rate=80, billable_to="Both", dry_run=False)
		self.assertTrue(charges.reject(load.name, added["charge"], reason="No receipt", dry_run=False)["ok"])
		receipt = frappe.get_doc(
			{"doctype": "File", "file_name": "_tchgr4.txt", "content": "receipt", "is_private": 1}
		).insert(ignore_permissions=True)
		load = self.reload(load)
		load.accessorials[0].receipt = receipt.file_url  # within Lumper's automatic approval, with a receipt
		load.save()
		row = self.reload(load).accessorials[0]
		self.assertEqual(
			(row.approval, row.approval_note), ("Pending", "No receipt")
		)  # who rejected it and why stay
		load = self.reload(load)
		load.accessorials[0].rate = 70  # a second edit: still finance's to decide
		load.save()
		self.assertEqual(self.reload(load).accessorials[0].approval, "Pending")

	def test_a_planned_charge_in_typed_totals_cant_change_after_delivery(self):
		load = make_load(po_number="_TCHG-R5", sell_rate=1000, currency="USD")
		charges.add(load.name, "_Test Hourly", quantity=1, rate=40, billable_to="Both", dry_run=False)
		frappe.db.set_value(
			"Load Order",
			load.name,
			{"rate_override": 1, "total_sell": 1200, "total_buy": 900, "status": default_status("Delivered")},
		)
		load = self.reload(load)
		load.accessorials[0].rate = 60
		with self.assertRaises(frappe.ValidationError):
			load.save()  # its 40 is in the 1,200 typed: changed, it would count again
		self.assertEqual(float(self.reload(load).total_sell), 1200)
		load = self.reload(load)
		load.accessorials = []
		with self.assertRaises(frappe.ValidationError):
			load.save()  # removed, its 40 would stay in the totals and a new charge count again

	def test_rate_override_sent_as_text_0_is_off_and_locked_in_billing(self):
		load = self.delivered("_TCHG-R6")
		frappe.db.set_value(
			"Load Order",
			load.name,
			{"rate_override": 1, "total_sell": 1500, "status": default_status("Billing")},
		)
		load = self.reload(load)
		load.rate_override = "0"  # as a hand-made API call sends it
		with self.assertRaises(frappe.ValidationError):
			load.save()  # turning the override off in Billing would recompute the totals
		self.assertEqual(float(self.reload(load).total_sell), 1500)

	def test_desk_rows_are_classified_and_approval_is_protected(self):
		load = self.delivered("_TCHG-6")
		load.append(
			"accessorials", {"accessorial": "_Test Hourly", "quantity": 1, "rate": 60, "billable_to": "Both"}
		)
		load.save()
		row = self.reload(load).accessorials[0]
		self.assertEqual((row.planned, row.approval), (0, "Pending"))
		load = self.reload(load)
		load.accessorials[0].approval = "Approved"  # read-only: the saved value stays
		load.save()
		self.assertEqual(self.reload(load).accessorials[0].approval, "Pending")
		self.assertEqual(float(self.reload(load).total_sell), 1100)

	def test_changing_an_approved_charge_after_delivery_needs_approval_again(self):
		load = self.delivered("_TCHG-16")
		receipt = frappe.get_doc(
			{"doctype": "File", "file_name": "_tchg16.txt", "content": "receipt", "is_private": 1}
		).insert(ignore_permissions=True)
		charges.add(load.name, "Lumper", rate=80, receipt=receipt.file_url, billable_to="Both", dry_run=False)
		load = self.reload(load)
		self.assertEqual(load.accessorials[0].approval, "Approved")  # within Lumper's automatic approval
		load.accessorials[0].rate = 500  # through Desk or the generic update API
		load.save()
		row = self.reload(load).accessorials[0]
		self.assertEqual((row.approval, row.planned, row.approved_by), ("Pending", 0, None))
		self.assertEqual(float(self.reload(load).total_sell), 1100)
		charges.approve(load.name, row.name, dry_run=False)
		billing.sales_invoice(load.name, dry_run=False)  # the charge is now on the draft
		load = self.reload(load)
		load.accessorials[0].quantity = 2
		with self.assertRaises(frappe.ValidationError):
			load.save()

	def test_an_approved_charge_merges_into_a_purchase_draft_with_the_same_item(self):
		load = self.delivered("_TCHG-17")
		with patch.object(frappe.db, "get_single_value", wraps=frappe.db.get_single_value) as spy:
			spy.side_effect = lambda dt, f, *a, **k: (
				0
				if (dt, f) == ("Buying Settings", "allow_multiple_items")
				else frappe.db.get_value(dt, dt, f)
			)
			first = charges.add(load.name, "_Test Hourly", quantity=1, billable_to="Carrier", dry_run=False)
			charges.approve(load.name, first["charge"], dry_run=False)
			draft = billing.purchase_invoice(load.name, dry_run=False)["invoice"]
			second = charges.add(load.name, "_Test Hourly", quantity=2, billable_to="Carrier", dry_run=False)
			done = charges.approve(load.name, second["charge"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		pi = frappe.get_doc("Purchase Invoice", draft)
		item = frappe.db.get_value("Accessorial", "_Test Hourly", "item") or "Accessorial Charge"
		lines = [i for i in pi.items if i.item_code == item]
		self.assertEqual((len(lines), float(pi.net_total)), (1, 1030))  # 850 + 60 + 120, one line

	def test_backfill_links_old_charges_to_their_invoice(self):
		from vecto.patches.v0_2 import charge_invoice_links

		load = self.delivered("_TCHG-18")
		charges.add(load.name, "_Test Hourly", quantity=1, dry_run=False)
		charges.approve(load.name, self.reload(load).accessorials[0].name, dry_run=False)
		invoice = billing.sales_invoice(load.name, dry_run=False)["invoice"]
		frappe.get_doc("Sales Invoice", invoice).submit()
		row = self.reload(load).accessorials[0].name
		# As before the upgrade: no link, and an empty Billable To, which was the customer's.
		frappe.db.set_value("Load Accessorial Detail", row, {"sales_invoice": None, "billable_to": ""})
		charge_invoice_links.execute()
		self.assertEqual(frappe.db.get_value("Load Accessorial Detail", row, "sales_invoice"), invoice)
		self.assertEqual(
			billing.supplemental_invoice(load.name, "sales")["errors"][0]["code"], "NOTHING_TO_BILL"
		)

	def test_desk_needs_a_real_receipt_and_joins_a_draft(self):
		frappe.db.set_value("Accessorial", "_Test Hourly", "auto_approve_limit", 200)
		self.addCleanup(frappe.db.set_value, "Accessorial", "_Test Hourly", "auto_approve_limit", 0)
		load = self.delivered("_TCHG-19")
		draft = billing.purchase_invoice(load.name, dry_run=False)["invoice"]
		load.append(
			"accessorials",
			{
				"accessorial": "Lumper",
				"quantity": 1,
				"rate": 50,
				"billable_to": "Carrier",
				"receipt": "/files/none.pdf",
			},
		)
		load.append(
			"accessorials",
			{"accessorial": "_Test Hourly", "quantity": 1, "rate": 60, "billable_to": "Carrier"},
		)
		load.save()
		rows = {r.accessorial: r for r in self.reload(load).accessorials}
		self.assertEqual(rows["Lumper"].approval, "Pending")  # a receipt URL that isn't an uploaded file
		self.assertEqual(rows["_Test Hourly"].approval, "Approved")  # within the automatic approval
		self.assertEqual(rows["_Test Hourly"].purchase_invoice, draft)
		self.assertEqual(float(frappe.db.get_value("Purchase Invoice", draft, "net_total")), 910)

	def test_a_direct_save_refuses_negative_or_inactive_charges(self):
		frappe.db.set_value("Accessorial", "_Test Hourly", "auto_approve_limit", 100)
		self.addCleanup(frappe.db.set_value, "Accessorial", "_Test Hourly", "auto_approve_limit", 0)
		load = self.delivered("_TCHG-20")
		load.append(
			"accessorials",
			{"accessorial": "_Test Hourly", "quantity": 1, "rate": -50000, "billable_to": "Both"},
		)
		with self.assertRaises(frappe.ValidationError):
			load.save()
		charge_code("_Test Off", is_active=0)
		load = self.reload(load)
		load.append(
			"accessorials", {"accessorial": "_Test Off", "quantity": 1, "rate": 5, "billable_to": "Both"}
		)
		with self.assertRaises(frappe.ValidationError):
			load.save()
		self.assertEqual(float(self.reload(load).total_sell), 1100)

	def test_a_charge_item_keeps_its_own_income_account(self):
		company = ensure_company()
		income = frappe.get_all(
			"Account",
			filters={"company": company, "root_type": "Income", "is_group": 0},
			pluck="name",
			limit=2,
		)
		self.assertEqual(len(income), 2)
		before = frappe.db.get_single_value("TMS Settings", "default_freight_income_account")
		frappe.db.set_single_value("TMS Settings", "default_freight_income_account", income[0])
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		self.addCleanup(frappe.db.set_single_value, "TMS Settings", "default_freight_income_account", before)
		from vecto.install import _leaf

		item = "_Test Charge Own Account"
		if not frappe.db.exists("Item", item):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": item,
					"item_group": _leaf("Item Group", "Services"),
					"stock_uom": next(u for u in ("Nos", "Unit") if frappe.db.exists("UOM", u)),
					"is_stock_item": 0,
				}
			).insert(ignore_permissions=True)
		charge_code("_Test Own Account", item=item, billable_to="Customer")
		doc = frappe.get_doc("Item", item)
		doc.set("item_defaults", [d for d in doc.item_defaults if d.company != company])
		doc.append("item_defaults", {"company": company, "income_account": income[1]})
		doc.save()
		load = self.delivered("_TCHG-21")
		charges.add(load.name, "_Test Own Account", rate=40, dry_run=False)
		charges.approve(load.name, self.reload(load).accessorials[0].name, dry_run=False)
		si = frappe.get_doc("Sales Invoice", billing.sales_invoice(load.name, dry_run=False)["invoice"])
		accounts = {i.item_code: i.income_account for i in si.items}
		self.assertEqual(accounts[item], income[1])
		self.assertEqual(accounts[frappe.db.get_single_value("TMS Settings", "linehaul_item")], income[0])

	def test_an_invoiced_charge_cant_be_removed_before_billing(self):
		load = self.delivered("_TCHG-22")
		charge = charges.add(load.name, "_Test Hourly", quantity=1, billable_to="Carrier", dry_run=False)[
			"charge"
		]
		charges.approve(load.name, charge, dry_run=False)
		billing.purchase_invoice(load.name, dry_run=False)  # the load stays Delivered
		load = self.reload(load)
		self.assertEqual(category_of(load.status), "Delivered")
		load.set("accessorials", [])  # removing it through Desk or the generic update API
		with self.assertRaises(frappe.ValidationError):
			load.save()
		self.assertEqual(float(self.reload(load).total_buy), 910)

	def test_a_late_charge_moves_an_overridden_total(self):
		load = self.delivered("_TCHG-23")
		frappe.db.set_value(
			"Load Order", load.name, {"rate_override": 1, "total_sell": 1500, "total_buy": 1000}
		)
		draft = billing.purchase_invoice(load.name, dry_run=False)["invoice"]
		self.assertEqual(float(frappe.db.get_value("Purchase Invoice", draft, "net_total")), 1000)
		charge = charges.add(
			load.name, "_Test Hourly", quantity=1, rate=100, billable_to="Carrier", dry_run=False
		)
		self.assertEqual(float(self.reload(load).total_buy), 1000)  # pending: not yet
		charges.approve(load.name, charge["charge"], dry_run=False)
		load = self.reload(load)
		self.assertEqual(
			(float(load.total_buy), float(load.total_sell), float(load.margin)), (1100, 1500, 400)
		)
		self.assertEqual(float(frappe.db.get_value("Purchase Invoice", draft, "net_total")), 1100)

	def test_a_replacement_overridden_invoice_leaves_out_supplemental_charges(self):
		load = self.delivered("_TCHG-24")
		frappe.db.set_value(
			"Load Order", load.name, {"rate_override": 1, "total_sell": 1500, "total_buy": 1000}
		)
		main = frappe.get_doc(
			"Purchase Invoice", billing.purchase_invoice(load.name, dry_run=False)["invoice"]
		)
		main.submit()
		charge = charges.add(
			load.name, "_Test Hourly", quantity=1, rate=100, billable_to="Carrier", dry_run=False
		)
		charges.approve(load.name, charge["charge"], dry_run=False)
		self.assertTrue(billing.supplemental_invoice(load.name, "purchase", dry_run=False)["ok"])
		main.cancel()
		again = billing.purchase_invoice(load.name)
		self.assertTrue(again["ok"], again["errors"])
		self.assertEqual(again["net_total"], 1000)  # 1,100 less the 100 on the supplemental invoice

	def test_charge_writes_take_the_load_lock(self):
		load = self.delivered("_TCHG-25")
		real_get_doc = frappe.get_doc
		with patch.object(frappe, "get_doc", side_effect=real_get_doc) as spy:
			charges.add(load.name, "_Test Hourly", quantity=1)
		self.assertTrue(  # read with the lock: the charges' invoice links committed while this request waited
			any(
				c.args[:2] == ("Load Order", load.name) and c.kwargs.get("for_update")
				for c in spy.call_args_list
			)
		)

	def test_a_draft_the_user_cant_edit_holds_the_automatic_approval(self):
		frappe.db.set_value("Accessorial", "_Test Hourly", "auto_approve_limit", 200)
		self.addCleanup(frappe.db.set_value, "Accessorial", "_Test Hourly", "auto_approve_limit", 0)
		load = self.delivered("_TCHG-26")
		draft = billing.purchase_invoice(load.name, dry_run=False)["invoice"]
		frappe.set_user(user_with("Dispatcher"))  # no ERPNext invoice permissions
		added = charges.add(load.name, "_Test Hourly", quantity=1, billable_to="Carrier", dry_run=False)
		self.assertTrue(added["ok"], added["errors"])
		self.assertEqual(added["approval"], "Pending")
		self.assertIn(draft, " ".join(added["preview"]["notifications"]))
		doc = frappe.get_doc("Load Order", load.name)
		doc.append(
			"accessorials",
			{"accessorial": "_Test Hourly", "quantity": 1, "rate": 60, "billable_to": "Carrier"},
		)
		doc.save()  # Desk or the generic update API
		self.assertEqual([r.approval for r in self.reload(load).accessorials], ["Pending", "Pending"])
		frappe.set_user("Administrator")
		self.assertTrue(charges.approve(load.name, added["charge"], dry_run=False)["ok"])
		self.assertEqual(float(frappe.db.get_value("Purchase Invoice", draft, "net_total")), 910)

	def test_fractional_hours_invoice_on_a_whole_number_item(self):
		load = self.delivered("_TCHG-27")
		item = frappe.db.get_single_value(
			"TMS Settings", "accessorial_item"
		)  # _Test Hourly has no Item of its own
		self.assertTrue(
			frappe.db.get_value("UOM", frappe.db.get_value("Item", item, "stock_uom"), "must_be_whole_number")
		)
		charge = charges.add(load.name, "_Test Hourly", quantity=2.25, billable_to="Customer", dry_run=False)
		charges.approve(load.name, charge["charge"], dry_run=False)
		done = billing.sales_invoice(load.name, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		line = next(i for i in frappe.get_doc("Sales Invoice", done["invoice"]).items if i.item_code == item)
		self.assertEqual((float(line.qty), float(line.amount)), (1, 135))
		self.assertIn("2.25", line.description)

	def test_a_charge_bills_and_pays_its_own_rates(self):
		charge_code("_Test Two Rates", charge_type="Per Unit", default_amount=60, default_carrier_amount=50)
		load = self.delivered("_TCHG-30")
		done = charges.add(load.name, "_Test Two Rates", quantity=2.25, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		charges.approve(load.name, done["charge"], dry_run=False)
		load = self.reload(load)
		row = load.accessorials[0]
		self.assertEqual((float(row.rate), float(row.carrier_rate)), (60, 50))
		self.assertEqual((float(row.total), float(row.carrier_total)), (135, 112.5))
		self.assertEqual((float(load.total_sell), float(load.total_buy)), (1235, 962.5))
		pi = billing.purchase_invoice(load.name)
		self.assertTrue(pi["ok"], pi["errors"])
		self.assertEqual(pi["net_total"], 962.5)
		si = billing.sales_invoice(load.name)
		self.assertEqual(si["net_total"], 1235)
		# A carrier charge given one rate pays it; a customer one pays the carrier nothing.
		charges.add(load.name, "_Test Two Rates", rate=200, billable_to="Carrier", dry_run=False)
		charges.add(
			load.name, "_Test Two Rates", rate=30, carrier_rate=99, billable_to="Customer", dry_run=False
		)
		rows = self.reload(load).accessorials
		self.assertEqual((float(rows[1].rate), float(rows[1].carrier_rate)), (0, 200))
		self.assertEqual((float(rows[2].rate), float(rows[2].carrier_rate)), (30, 0))

	def test_the_automatic_limit_checks_the_larger_side(self):
		charge_code("_Test Limit", default_amount=50, default_carrier_amount=120, auto_approve_limit=100)
		load = self.delivered("_TCHG-31")
		self.assertEqual(charges.add(load.name, "_Test Limit")["approval"], "Pending")  # carrier 120 > 100
		self.assertEqual(charges.add(load.name, "_Test Limit", carrier_rate=90)["approval"], "Approved")

	def test_a_direct_save_takes_one_rate_for_both_sides(self):
		load = self.delivered("_TCHG-32")
		doc = self.reload(load)
		doc.append(
			"accessorials", {"accessorial": "_Test Hourly", "quantity": 1, "rate": 40, "billable_to": "Both"}
		)
		doc.append(
			"accessorials",
			{"accessorial": "_Test Hourly", "quantity": 1, "rate": 25, "billable_to": "Carrier"},
		)
		doc.save()  # Desk or the generic update API, without carrier_rate
		rows = self.reload(load).accessorials
		self.assertEqual([(float(r.rate), float(r.carrier_rate)) for r in rows], [(40, 40), (0, 25)])
		doc = self.reload(load)
		doc.accessorials[0].carrier_rate = -1
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_a_charge_keeps_who_added_it_and_when(self):
		# Frappe gives child rows the load's creation and owner: a charge needs its own, through every door.
		load = self.delivered("_TCHG-38")
		frappe.db.set_value("Load Order", load.name, "creation", "2026-01-01 08:00:00")
		doc = self.reload(load)
		doc.append(
			"accessorials",
			{
				"accessorial": "_Test Hourly",
				"quantity": 1,
				"rate": 40,
				"added_by": "Guest",
				"added_on": "2020-01-01",
			},
		)
		doc.save()
		finance = user_with("TMS Finance")
		frappe.set_user(finance)
		added = charges.add(load.name, "_Test Hourly", quantity=1, rate=30, dry_run=False)
		self.assertTrue(added["ok"], added["errors"])
		frappe.set_user("Administrator")
		rows = self.reload(load).accessorials
		self.assertEqual([r.added_by for r in rows], ["Administrator", finance])
		self.assertTrue(all(get_datetime(r.added_on).date() == now_datetime().date() for r in rows))
		first = (rows[0].added_by, str(rows[0].added_on))
		doc = self.reload(load)
		doc.accessorials[0].description = "Dock 4"
		doc.accessorials[0].added_by, doc.accessorials[0].added_on = finance, "2020-01-01"
		doc.save()
		row = self.reload(load).accessorials[0]
		self.assertEqual((row.added_by, str(row.added_on)), first)
		listed = charges.pending_list(search=load.load_number)["items"]
		self.assertEqual(sorted(r["added"][:10] for r in listed), [str(now_datetime().date())] * 2)
		# With its offset: a browser in another zone reads the same moment.
		for r in listed:
			added = datetime.fromisoformat(r["added"])
			self.assertIsNotNone(added.tzinfo)
			self.assertEqual(
				added.utcoffset(), ZoneInfo(get_system_timezone()).utcoffset(added.replace(tzinfo=None))
			)

	def test_billing_tab_charges(self):
		load = self.delivered("_TCHG-33")
		charge_code("_Test Two Rates", charge_type="Per Unit", default_amount=60, default_carrier_amount=50)
		pending = charges.add(load.name, "_Test Hourly", quantity=1, dry_run=False)["charge"]
		approved = charges.add(
			load.name, "_Test Two Rates", quantity=1, billable_to="Customer", dry_run=False
		)
		charges.approve(load.name, approved["charge"], dry_run=False)
		main = frappe.get_doc("Sales Invoice", billing.sales_invoice(load.name, dry_run=False)["invoice"])
		main.submit()
		late = charges.add(load.name, "_Test Two Rates", quantity=2, billable_to="Customer", dry_run=False)
		charges.approve(load.name, late["charge"], dry_run=False)
		out = charges.load_charges(self.reload(load))
		rows = {r["name"]: r for r in out["rows"]}
		self.assertEqual(rows[pending]["why_pending"], "always")
		self.assertEqual((rows[pending]["sell"], rows[pending]["buy"]), (60, 60))
		self.assertEqual(rows[approved["charge"]]["sales_invoice"], main.name)
		self.assertEqual(out["pending"], {"count": 1, "sell": 60, "buy": 60})
		self.assertEqual(
			out["uninvoiced"]["sales"],
			{"count": 1, "amount": 120, "invoice": main.name, "submitted": True, "can_supplement": True},
		)
		self.assertTrue(out["can_approve"] and out["can_add"])
		frappe.set_user(user_with("Dispatcher"))
		out = charges.load_charges(self.reload(load))
		self.assertFalse(out["can_approve"])

	def test_charges_to_approve(self):
		load = self.delivered("_TCHG-34")
		receipt_code = charge_code(
			"_Test Receipt", needs_receipt=1, auto_approve_limit=500, default_amount=20
		)
		charges.add(load.name, "_Test Hourly", quantity=1, description="_tchg34 wait", dry_run=False)
		charges.add(load.name, receipt_code, dry_run=False)
		self.assertEqual(charges.pending_list(search="_TCHG-34")["total"], 0)  # the load number, not the PO
		mine = charges.pending_list(search=load.load_number)
		self.assertEqual(mine["total"], 2)
		self.assertEqual({r["why_pending"] for r in mine["items"]}, {"always", "receipt"})
		row = mine["items"][0]
		self.assertEqual(
			(row["load"], row["carrier"], row["carrier_title"]),
			(load.name, self.carrier, "_Test Carrier CHG"),
		)
		only = charges.pending_list(search=load.load_number, reason="receipt")
		self.assertEqual([r["accessorial"] for r in only["items"]], [receipt_code])
		self.assertEqual(charges.pending_list(search="_tchg34 wait")["total"], 1)
		first = charges.pending_list(search=load.load_number, limit=1)
		self.assertEqual((len(first["items"]), first["has_more"], first["next_cursor"]), (1, True, "1"))
		second = charges.pending_list(search=load.load_number, limit=1, cursor=first["next_cursor"])
		self.assertNotEqual(second["items"][0]["name"], first["items"][0]["name"])
		by_amount = charges.pending_list(search=load.load_number, sort=[{"field": "amount", "dir": "desc"}])
		self.assertEqual([r["amount"] for r in by_amount["items"]], [60, 20])
		with self.assertRaises(frappe.ValidationError):
			charges.pending_list(sort=[{"field": "owner"}])
		frappe.set_user(self.portal_user())
		with self.assertRaises(frappe.PermissionError):
			charges.pending_list()

	def test_charge_code_options_come_from_the_doctype(self):
		options = charges.codes()["options"]
		self.assertEqual(options["charge_type"], ["Flat", "Per Unit", "Percent of Linehaul"])
		self.assertEqual(options["billable_to"], ["Customer", "Carrier", "Both"])
		self.assertIn("Hours at Stop", options["quantity_from"])

	def test_saving_charge_codes(self):
		dry = charges.save_code(
			None,
			{
				"accessorial_name": "_Test New Code",
				"charge_type": "Flat",
				"default_amount": 40,
				"billable_to": "Both",
			},
		)
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertFalse(frappe.db.exists("Accessorial", "_Test New Code"))
		done = charges.save_code(
			None,
			{
				"accessorial_name": "_Test New Code",
				"charge_type": "Flat",
				"default_amount": 40,
				"billable_to": "Both",
			},
			dry_run=False,
		)
		self.assertTrue(done["ok"], done["errors"])
		code = next(c for c in charges.codes()["codes"] if c["name"] == "_Test New Code")
		changed = charges.save_code(
			"_Test New Code", {"default_carrier_amount": 30}, modified=code["modified"], dry_run=False
		)
		self.assertTrue(changed["ok"], changed["errors"])
		self.assertEqual(
			float(frappe.db.get_value("Accessorial", "_Test New Code", "default_carrier_amount")), 30
		)
		stale = charges.save_code("_Test New Code", {"default_amount": 1}, modified=code["modified"])
		self.assertEqual(stale["errors"][0]["code"], "RECORD_CHANGED")
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(
			charges.save_code("_Test New Code", {"default_amount": 1})["errors"][0]["code"], "NOT_PERMITTED"
		)

	def test_carrier_rate_patch(self):
		from vecto.patches.v0_2 import charge_carrier_rate

		load = self.delivered("_TCHG-35")
		doc = self.reload(load)
		for side, rate in (("Both", 40), ("Carrier", 25), ("Customer", 10)):
			doc.append(
				"accessorials",
				{"accessorial": "_Test Hourly", "quantity": 2, "rate": rate, "billable_to": side},
			)
		doc.save()
		# As before part 2: one rate for both sides.
		for r in doc.accessorials:
			frappe.db.set_value(
				"Load Accessorial Detail",
				r.name,
				{"carrier_rate": 0, "rate": {"Carrier": 25}.get(r.billable_to, r.rate)},
			)
		charge_carrier_rate.execute()
		rows = self.reload(load).accessorials
		self.assertEqual(
			[(float(r.rate), float(r.carrier_rate), float(r.total), float(r.carrier_total)) for r in rows],
			[(40, 40, 80, 80), (0, 25, 0, 50), (10, 0, 20, 0)],
		)

	def test_each_charge_is_a_line_on_its_own_item(self):
		load = self.delivered("_TCHG-7")
		charges.add(load.name, "Lumper", rate=40, billable_to="Customer", receipt=None, dry_run=False)
		charge = self.reload(load).accessorials[0].name
		charges.approve(load.name, charge, dry_run=False)
		preview = billing.sales_invoice(load.name)
		self.assertTrue(preview["ok"], preview["errors"])
		lumper_item = frappe.db.get_value("Accessorial", "Lumper", "item") or "Accessorial Charge"
		self.assertIn(lumper_item, [line["item_code"] for line in preview["lines"]])
		self.assertEqual(preview["net_total"], 1140)

	def test_approved_after_a_draft_joins_it_and_after_submit_goes_supplemental(self):
		load = self.delivered("_TCHG-8")
		draft = billing.sales_invoice(load.name, dry_run=False)["invoice"]
		first = charges.add(load.name, "_Test Hourly", quantity=1, billable_to="Customer", dry_run=False)[
			"charge"
		]
		joined = charges.approve(load.name, first, dry_run=False)
		self.assertTrue(joined["ok"], joined["errors"])
		self.assertEqual(float(frappe.db.get_value("Sales Invoice", draft, "net_total")), 1160)
		self.assertEqual(frappe.db.get_value("Load Accessorial Detail", first, "sales_invoice"), draft)
		frappe.get_doc("Sales Invoice", draft).submit()
		second = charges.add(load.name, "_Test Hourly", quantity=2, billable_to="Customer", dry_run=False)[
			"charge"
		]
		late = charges.approve(load.name, second, dry_run=False)
		self.assertTrue(any("supplemental" in n for n in late["preview"]["notifications"]))
		supplemental = billing.supplemental_invoice(load.name, "sales", dry_run=False)
		self.assertTrue(supplemental["ok"], supplemental["errors"])
		si = frappe.get_doc("Sales Invoice", supplemental["invoice"])
		self.assertEqual((si.vecto_supplemental, float(si.net_total), len(si.items)), (1, 120, 1))
		self.assertEqual(category_of(frappe.db.get_value("Load Order", load.name, "status")), "Billing")
		self.assertEqual(
			billing.supplemental_invoice(load.name, "sales")["errors"][0]["code"], "NOTHING_TO_BILL"
		)
		si.submit()
		si.cancel()  # its charge is open to invoice again; the load stays in Billing
		self.assertFalse(frappe.db.get_value("Load Accessorial Detail", second, "sales_invoice"))
		self.assertEqual(category_of(frappe.db.get_value("Load Order", load.name, "status")), "Billing")

	def test_supplemental_needs_a_submitted_invoice(self):
		load = self.delivered("_TCHG-9")
		self.assertEqual(
			billing.supplemental_invoice(load.name, "purchase")["errors"][0]["code"], "NOT_SUBMITTED"
		)

	def test_carrier_bill_tolerance(self):
		load = self.delivered("_TCHG-10")  # total buy 850
		self.assertEqual(
			billing.purchase_invoice(load.name, bill_amount=860)["errors"][0]["code"], "BILL_MISMATCH"
		)
		frappe.db.set_single_value("TMS Settings", "bill_tolerance_amount", 5)
		frappe.db.set_single_value("TMS Settings", "bill_tolerance_percent", 2)  # 17.00
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		within = billing.purchase_invoice(load.name, bill_amount=860)
		self.assertTrue(within["ok"], within["errors"])
		self.assertEqual(within["net_total"], 850)
		self.assertTrue(within["preview"]["notifications"])
		self.assertEqual(
			billing.purchase_invoice(load.name, bill_amount=870)["errors"][0]["code"], "BILL_MISMATCH"
		)

	def test_new_invoices_setting_submits(self):
		load = self.delivered("_TCHG-11")
		frappe.db.set_single_value("TMS Settings", "invoice_submit", "Submit")
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		done = billing.purchase_invoice(load.name, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(frappe.db.get_value("Purchase Invoice", done["invoice"], "docstatus"), 1)

	def test_hours_at_stop_suggestion(self):
		load = self.delivered("_TCHG-12")
		stop = load.stops[0]
		self.assertEqual(
			charges.suggest_quantity(load.name, "_Test Hourly", 1)["errors"][0]["code"], "NO_TIMES"
		)
		frappe.db.set_value(
			"Load Stop Detail",
			stop.name,
			{
				"actual_datetime": "2026-12-20 08:00:00",
				"window_start": "2026-12-20 09:00:00",
				"actual_departure": "2026-12-20 13:10:00",
			},
		)
		got = charges.suggest_quantity(load.name, "_Test Hourly", 1)
		self.assertEqual(
			(got["quantity"], got["free"]), (2.25, 2)
		)  # 09:00 to 13:10 is 4h10, less 2h, up to 2.25
		added = charges.add(load.name, "_Test Hourly", stop=1)
		self.assertTrue(added["ok"], added["errors"])
		frappe.db.set_value("Load Stop Detail", stop.name, "actual_departure", "2026-12-20 10:30:00")
		self.assertEqual(
			charges.add(load.name, "_Test Hourly", stop=1)["errors"][0]["code"], "NO_BILLABLE_TIME"
		)
		self.assertEqual(charges.suggest_quantity(load.name, "Lumper", 1)["errors"][0]["code"], "NOT_HOURLY")

	def test_percent_of_linehaul(self):
		load = self.delivered("_TCHG-13")
		done = charges.add(load.name, "_Test Fuel Pct", dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		row = self.reload(load).accessorials[0]
		self.assertEqual((float(row.quantity), float(row.rate)), (1, 100))
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Accessorial",
					"accessorial_name": "_Test Pct Both",
					"charge_type": "Percent of Linehaul",
					"billable_to": "Both",
				}
			).insert()

	def test_unknown_or_inactive_code_is_refused(self):
		load = self.delivered("_TCHG-14")
		self.assertEqual(charges.add(load.name, "_No Such Charge")["errors"][0]["code"], "UNKNOWN_CHARGE")

	def portal_user(self) -> str:
		email = "_test_charges_portal@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "Portal",
					"user_type": "Website User",
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		return email

	def test_a_website_user_cant_read_charge_codes(self):
		frappe.set_user(self.portal_user())
		with self.assertRaises(frappe.PermissionError):
			charges.codes()

	def test_patch_makes_codes_for_old_names(self):
		from vecto.patches.v0_2 import charge_codes

		load = self.delivered("_TCHG-15")
		frappe.db.sql(
			"""insert into `tabLoad Accessorial Detail` (name, parent, parenttype, parentfield, idx, accessorial,
			quantity, rate, billable_to) values (%s, %s, 'Load Order', 'accessorials', 1, %s, 1, 5, 'Both')""",
			("_tchg15-row", load.name, "_Test Old Name"),
		)
		charge_codes.execute()
		self.assertTrue(frappe.db.exists("Accessorial", "_Test Old Name"))
		self.assertEqual(
			frappe.db.get_value("Load Accessorial Detail", "_tchg15-row", "approval"), "Approved"
		)
