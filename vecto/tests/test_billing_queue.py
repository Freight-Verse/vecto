# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""The Billing Queue (brief 0040 part 1): delivered loads to invoice, their invoice state from ERPNext, and Create
Invoices for several loads at once."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import billing as billing_api
from vecto.services import billing, billing_queue
from vecto.services.status import category_of, default_status
from vecto.tests.test_billing import ensure_company
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_tendering import carrier

PO = "_TBQ-"


class TestBillingQueue(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		from vecto.install import setup_billing

		setup_billing()
		frappe.db.set_single_value("TMS Settings", "default_company", ensure_company())
		frappe.db.set_single_value("TMS Settings", "invoice_submit", "Save as Draft")
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		cls.carrier = carrier("_Test Carrier BQ")

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def load(self, po, *, category="Delivered", pod=True, sell=1000, buy=800):
		load = make_load(po_number=PO + po, sell_rate=sell, fsc_sell=0, currency="USD")
		frappe.db.set_value(
			"Load Order",
			load.name,
			{
				"status": default_status(category),
				"pod_received": 1 if pod else 0,
				"assigned_carrier": self.carrier,
				"buy_rate": buy,
				"fsc_buy": 0,
			},
		)
		doc = frappe.get_doc("Load Order", load.name)
		doc.flags.via_tender = True
		doc.save()  # recompute totals with the buy side
		return frappe.get_doc("Load Order", load.name)

	def rows(self, **args):
		out, cursor = {}, None
		while True:  # every page: the class's tests add loads under the same PO prefix
			got = billing_queue.queue(query=PO, limit=50, cursor=cursor, **args)
			out.update({r["load_number"]: r for r in got["items"]})
			cursor = got["next_cursor"]
			if not cursor:
				return out

	def test_the_queue_shows_each_invoice_state_from_the_load_and_erpnext(self):
		waiting = self.load("1", pod=False)
		ready = self.load("2", sell=1200, buy=900)
		no_rate = self.load("3", sell=0)
		drafted = self.load("4")
		billing.sales_invoice(drafted.name, dry_run=False)
		moving = self.load("5", category="In Transit")
		rows = self.rows(invoice_status="all")
		self.assertNotIn(moving.load_number, rows)  # only Delivered and Billing
		self.assertEqual(rows[waiting.load_number]["invoice_status"], "waiting_for_pod")
		self.assertEqual(rows[no_rate.load_number]["invoice_status"], "no_customer_rate")
		self.assertIsNone(rows[no_rate.load_number]["margin_percent"])  # no sell, no percent
		self.assertEqual(rows[drafted.load_number]["invoice_status"], "draft")
		self.assertTrue(rows[drafted.load_number]["invoice"])
		r = rows[ready.load_number]
		self.assertEqual(
			(r["invoice_status"], r["customer_rate"], r["carrier_cost"], r["margin"], r["margin_percent"]),
			("ready", 1200, 900, 300, 25.0),
		)
		self.assertEqual(r["carrier_bill"], "waiting")
		only_ready = self.rows(invoice_status="ready")
		self.assertIn(ready.load_number, only_ready)
		self.assertNotIn(waiting.load_number, only_ready)
		frappe.get_doc("Sales Invoice", rows[drafted.load_number]["invoice"]).submit()
		self.assertEqual(self.rows(invoice_status="all")[drafted.load_number]["invoice_status"], "submitted")
		# Ready to Invoice, the default view (brief 0040): only loads with no open customer invoice.
		default = self.rows()
		self.assertEqual(
			{
				default[n]["invoice_status"]
				for n in (waiting.load_number, ready.load_number, no_rate.load_number)
			},
			{"waiting_for_pod", "ready", "no_customer_rate"},
		)
		self.assertNotIn(drafted.load_number, default)
		self.assertEqual(self.rows(invoice_status="to_invoice").keys(), default.keys())
		with self.assertRaises(frappe.ValidationError):
			billing_queue.queue(invoice_status="sent")

	def test_delivered_is_the_last_delivery_time_with_the_facility_offset(self):
		load = self.load("6")
		pickup = load.stops[0]
		for idx, sequence, at in (
			(2, 3, "2026-12-17 15:30:00"),
			(3, 2, "2026-12-16 09:00:00"),
		):  # two drops: the last in route order counts, not the last row
			frappe.get_doc(
				{
					"doctype": "Load Stop Detail",
					"parent": load.name,
					"parenttype": "Load Order",
					"parentfield": "stops",
					"idx": idx,
					"sequence": sequence,
					"stop_type": "Delivery",
					"location": pickup.location,
					"actual_datetime": at,
				}
			).db_insert()
		delivered = self.rows()[load.load_number]["delivered"]
		self.assertRegex(delivered, r"^2026-12-1[78]T\d\d:\d\d:00[+-]\d\d:\d\d$")

	def test_sorting_keeps_ties_and_refuses_unknown_fields(self):
		names = [r["customer_title"] for r in billing_queue.queue(limit=50)["items"] if r["customer_title"]]
		self.assertEqual(names, sorted(names, key=str.lower))  # by customer when no sort is chosen (board 28)
		a, b = self.load("7", sell=1000, buy=800), self.load("8", sell=1500, buy=1300)
		rows = billing_queue.queue(query=PO, sort=[{"field": "margin", "dir": "desc"}], limit=50)["items"]
		ours = [r["load_number"] for r in rows if r["load_number"] in (a.load_number, b.load_number)]
		self.assertEqual(ours, sorted(ours))  # equal margins keep the load-number order
		with self.assertRaises(frappe.ValidationError):
			billing_queue.queue(sort=[{"field": "secret"}])

	def test_a_customer_invoice_needs_the_pod_and_a_customer_rate(self):
		no_pod = self.load("9", pod=False)
		codes = [e["code"] for e in billing.sales_invoice(no_pod.name)["errors"]]
		self.assertIn("NO_POD", codes)
		no_rate = self.load("10", sell=0)
		codes = [e["code"] for e in billing.sales_invoice(no_rate.name)["errors"]]
		self.assertIn("NO_CUSTOMER_RATE", codes)

	def test_the_pod_can_be_marked_through_the_rest_api(self):
		load = self.load("22", pod=False)
		from frappe.client import set_value

		set_value("Load Order", load.name, "pod_received", 1)  # PUT /api/resource/Load Order/<name>
		self.assertEqual(frappe.db.get_value("Load Order", load.name, "pod_received"), 1)
		self.assertEqual(self.rows()[load.load_number]["invoice_status"], "ready")

	def test_no_pod_also_holds_for_an_invoice_made_in_desk(self):
		load = self.load("21", pod=False)
		doc = frappe.get_doc("Load Order", load.name)
		party, _created = billing.ensure_customer(doc, doc.shipper)
		lines = billing.invoice_lines(doc, "sales")
		invoice = billing._build("Sales Invoice", doc, party, lines)
		with self.assertRaises(frappe.ValidationError):
			invoice.insert()  # a plain save, as Desk and the generic tools do
		frappe.db.set_value("Load Order", load.name, "pod_received", 1)
		invoice = billing._build("Sales Invoice", frappe.get_doc("Load Order", load.name), party, lines)
		invoice.insert()
		self.assertTrue(frappe.db.exists("Sales Invoice", invoice.name))

	def test_create_invoices_previews_then_makes_the_ones_it_can(self):
		ready, other = self.load("11"), self.load("12")
		no_pod = self.load("13", pod=False)
		done_before = self.load("14")
		existing = billing.sales_invoice(done_before.name, dry_run=False)["invoice"]
		loads = [ready.load_number, other.name, no_pod.name, done_before.name, "L-NOPE"]
		queued = list(getattr(frappe.local, "_realtime_log", None) or [])
		preview = billing_api.create_invoices(loads)
		# A preview tells no open list that a load changed: the rolled-back saves' live updates are dropped.
		self.assertEqual(list(getattr(frappe.local, "_realtime_log", None) or []), queued)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertEqual([c["load"] for c in preview["preview"]["create"]], [ready.name, other.name])
		skipped = {s["load_number"]: s["code"] for s in preview["preview"]["skip"]}
		self.assertEqual(skipped[no_pod.load_number], "NO_POD")
		self.assertEqual(skipped[done_before.load_number], "ALREADY_INVOICED")
		already = next(s for s in preview["preview"]["skip"] if s["load"] == done_before.name)
		self.assertEqual(already["invoice"], existing)  # "Already invoiced · SINV-…" (board 210b)
		self.assertEqual(skipped["L-NOPE"], "NOT_FOUND")
		self.assertFalse(billing.open_invoices("Sales Invoice", ready.name))  # a preview writes nothing
		self.assertIn(existing, [s for s in billing.open_invoices("Sales Invoice", done_before.name)])
		done = billing_api.create_invoices(loads, dry_run=False, idempotency_key="bq-run-1")
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual([r["ok"] for r in done["results"]], [True, True])
		self.assertEqual(category_of(frappe.db.get_value("Load Order", ready.name, "status")), "Billing")
		self.assertFalse(billing.open_invoices("Sales Invoice", no_pod.name))
		again = billing_api.create_invoices(loads, dry_run=False, idempotency_key="bq-run-1")
		self.assertTrue(again["replayed"])  # the same run is answered, not repeated
		self.assertEqual(len(billing.open_invoices("Sales Invoice", ready.name)), 1)

	def test_one_load_failing_doesnt_stop_the_others(self):
		first, second = self.load("15"), self.load("16")
		real = billing.sales_invoice

		def flaky(name, **kwargs):
			if name == first.name and not kwargs.get("dry_run", True):
				raise frappe.ValidationError("ERPNext refused the invoice")
			return real(name, **kwargs)

		with patch.object(billing, "sales_invoice", side_effect=flaky):
			done = billing_queue.create_invoices([first.name, second.name], dry_run=False)
		by_load = {r["load"]: r for r in done["results"]}
		self.assertFalse(by_load[first.name]["ok"])
		self.assertEqual(by_load[first.name]["errors"][0]["code"], "VALIDATION")
		self.assertTrue(by_load[second.name]["ok"])
		self.assertFalse(billing.open_invoices("Sales Invoice", first.name))
		self.assertTrue(billing.open_invoices("Sales Invoice", second.name))

	def test_a_load_failing_in_the_preview_is_skipped_alone(self):
		ok, refused = self.load("31"), self.load("32")
		real = billing.sales_invoice

		def sales_invoice(name, **kwargs):  # as ensure_customer does without Customer create permission
			if name == refused.name:
				raise frappe.PermissionError("Not permitted to create a Customer")
			return real(name, **kwargs)

		with patch.object(billing, "sales_invoice", sales_invoice):
			run = billing_queue.create_invoices([ok.name, refused.name], dry_run=True)
			self.assertTrue(run["ok"], run["errors"])
			self.assertEqual([c["load"] for c in run["preview"]["create"]], [ok.name])
			self.assertEqual(
				[(s["load"], s["code"]) for s in run["preview"]["skip"]], [(refused.name, "NOT_PERMITTED")]
			)
			done = billing_queue.create_invoices([ok.name, refused.name], dry_run=False)
		self.assertEqual([(r["load"], r["ok"]) for r in done["results"]], [(ok.name, True)])
		self.assertEqual(len(billing.open_invoices("Sales Invoice", ok.name)), 1)

	def test_create_invoices_makes_only_what_the_preview_showed(self):
		same, changed = self.load("R1"), self.load("R2")
		preview = billing_api.create_invoices([same.name, changed.name])
		expected = {
			r["load"]: {
				k: r[k] for k in ("amount", "currency", "customer", "customer_title", "party", "submit")
			}
			for r in preview["preview"]["create"]
		}
		frappe.db.set_value(
			"Load Order", changed.name, {"sell_rate": 1300, "total_sell": 1300}
		)  # since the preview
		done = billing_api.create_invoices(
			[same.name, changed.name], expected=expected, dry_run=False, idempotency_key="bq-run-r1"
		)
		results = {r["load"]: r for r in done["results"]}
		self.assertTrue(results[same.name]["ok"])
		self.assertEqual(results[changed.name]["errors"][0]["code"], "CHANGED_SINCE_PREVIEW")
		self.assertFalse(billing.open_invoices("Sales Invoice", changed.name))

	def test_create_invoices_checks_the_currency_and_an_empty_expected(self):
		load = self.load("R3")
		preview = billing_api.create_invoices([load.name])
		row = preview["preview"]["create"][0]
		other = {load.name: {"amount": row["amount"], "currency": "EUR", "submit": row["submit"]}}
		base = {k: row[k] for k in ("amount", "currency", "customer", "customer_title", "party")}
		text = {load.name: {**base, "submit": "yes"}}
		someone = {load.name: {**base, "party": "_Another Customer", "submit": row["submit"]}}
		shipper = {load.name: {**base, "customer": "_Another Shipper", "submit": row["submit"]}}
		empty = {load.name: None}
		no_party = {load.name: {k: v for k, v in {**base, "submit": row["submit"]}.items() if k != "party"}}
		cases = (
			(other, "r3a"),
			("{}", "r3b"),
			(text, "r3c"),
			(someone, "r3d"),
			(shipper, "r3e"),
			(empty, "r3f"),
			(no_party, "r3h"),
		)
		for expected, key in cases:
			done = billing_api.create_invoices(
				[load.name], expected=expected, dry_run=False, idempotency_key=f"bq-run-{key}"
			)
			self.assertEqual(done["results"][0]["errors"][0]["code"], "CHANGED_SINCE_PREVIEW", expected)
			self.assertEqual(done["errors"][0]["code"], "CHANGED_SINCE_PREVIEW")  # said at the top too
		self.assertFalse(billing.open_invoices("Sales Invoice", load.name))
		for bad in ("[]", "null"):
			with self.assertRaises(frappe.ValidationError):
				billing_api.create_invoices(
					[load.name], expected=bad, dry_run=False, idempotency_key=f"bq-run-{bad}"
				)

	def test_a_preview_that_creates_the_customer_refuses_one_linked_since(self):
		load = self.load("R4")
		billing.ensure_customer(load, load.shipper)  # linked since the preview, which would have created one
		# A new request (the test process keeps flags between tests), where another shipper of the same name made
		# that customer: it isn't this shipper's.
		frappe.flags.vecto_parties_created = {
			"_Another Shipper": billing.ensure_customer(load, load.shipper)[0]
		}
		expect = {
			"shipper": load.shipper,
			"amount": 1000,
			"currency": "USD",
			"party": None,  # as the preview returns it when it made the ERPNext Customer
			"submit": False,
		}
		done = billing.sales_invoice(load.name, expect=expect, dry_run=False)
		self.assertEqual(
			done["errors"][0]["code"], "CHANGED_SINCE_PREVIEW"
		)  # it exists already: linked since

	def test_a_run_locks_its_loads_first_in_one_order(self):
		first, second = self.load("R5"), self.load("R6")
		with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
			billing_api.create_invoices([second.name, first.name])
		locks = [str(c.args[0]) for c in sql.call_args_list if "FOR UPDATE" in str(c.args[0]).upper()]
		self.assertGreaterEqual(len(locks), 2)
		self.assertIn("ORDER BY", locks[0].upper())  # all the run's loads, in one order, before any invoice
		self.assertIn("tabShipper", locks[1])  # then their shippers, in one order

	def test_a_run_locks_all_its_loads_past_twenty(self):
		loads = [self.load(f"R7-{i}").name for i in range(21)]
		with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
			billing_api.create_invoices(loads)
		lock = next(c for c in sql.call_args_list if "FOR UPDATE" in str(c.args[0]).upper())
		values = lock.args[1] if len(lock.args) > 1 else lock.kwargs.get("values")
		self.assertEqual(sorted(values.values()), sorted(loads))  # the 21st too

	def test_a_run_needs_loads_and_has_a_cap(self):
		self.assertEqual(billing_queue.create_invoices([])["errors"][0]["code"], "NO_LOADS")
		many = [f"L-{i}" for i in range(billing_queue.MAX_RUN + 1)]
		self.assertEqual(billing_queue.create_invoices(many)["errors"][0]["code"], "TOO_MANY_LOADS")
		no_pod = self.load("17", pod=False)
		nothing = billing_queue.create_invoices([no_pod.name])
		self.assertEqual(nothing["errors"][0]["code"], "NOTHING_TO_INVOICE")
		self.assertEqual(nothing["preview"]["skip"][0]["code"], "NO_POD")

	def test_a_load_left_in_billing_by_a_cancel_is_invoiced_again(self):
		load = self.load("RI")
		first = billing.sales_invoice(load.name, dry_run=False)
		self.assertTrue(first["ok"], first["errors"])
		self.cancel_without_load_write(first["invoice"])
		self.assertEqual(category_of(frappe.db.get_value("Load Order", load.name, "status")), "Billing")
		row = self.rows()[load.load_number]  # back in the default view, to invoice
		self.assertTrue(row["invoice_cancelled"])
		self.assertEqual(row["invoice_status"], "ready")
		again = billing.sales_invoice(load.name, dry_run=False)
		self.assertTrue(again["ok"], again["errors"])
		self.assertNotEqual(again["invoice"], first["invoice"])
		self.assertEqual(category_of(frappe.db.get_value("Load Order", load.name, "status")), "Billing")
		self.assertFalse(self.rows(invoice_status="all")[load.load_number]["invoice_cancelled"])

	def cancel_without_load_write(self, invoice_name):
		invoice = frappe.get_doc("Sales Invoice", invoice_name)
		invoice.submit()
		real = frappe.has_permission

		def no_load_write(doctype=None, ptype="read", doc=None, *args, **kwargs):
			if doctype == "Load Order" and ptype == "write":
				return False  # the person cancelling may not change loads
			return real(doctype, ptype, doc, *args, **kwargs)

		with patch("frappe.has_permission", side_effect=no_load_write):
			invoice.cancel()

	def test_a_billable_cancellation_left_in_billing_still_needs_no_pod(self):
		from vecto.services.load_lifecycle import transition
		from vecto.tests.test_load_lifecycle import tonu

		load = self.load("TN", category="Planning", pod=False)
		moved = transition(load.name, tonu(), reason="carrier turned away")
		self.assertTrue(moved["ok"], moved["errors"])
		first = billing.sales_invoice(load.name, dry_run=False)
		self.assertTrue(first["ok"], first["errors"])
		self.cancel_without_load_write(first["invoice"])
		self.assertEqual(category_of(frappe.db.get_value("Load Order", load.name, "status")), "Billing")
		row = self.rows()[load.load_number]
		self.assertEqual(row["invoice_status"], "ready")  # not waiting for a POD it will never have
		again = billing.sales_invoice(load.name, dry_run=False)
		self.assertTrue(again["ok"], again["errors"])

	def test_moves_between_billing_statuses_lead_back_to_where_the_load_came_from(self):
		statuses = {
			"TONU": frappe._dict(category="Cancelled", billable_cancellation=1),
			"Billing A": frappe._dict(category="Billing", billable_cancellation=0),
			"Billing B": frappe._dict(category="Billing", billable_cancellation=0),
		}
		log = [
			frappe._dict(status="TONU", timestamp="2026-01-01 10:00:00", idx=1),
			frappe._dict(status="Billing A", timestamp="2026-01-01 11:00:00", idx=2),
			frappe._dict(status="Billing B", timestamp="2026-01-01 12:00:00", idx=3),
		]
		self.assertEqual(billing.status_before_billing(log, statuses), "TONU")
		self.assertFalse(billing.needs_pod(statuses["Billing B"], log, statuses))

	def test_the_billing_tab_offers_the_invoice_again_too(self):
		load = self.load("BT", category="Billing")
		status = frappe.db.get_value(
			"Load Status", load.status, ["category", "billable_cancellation"], as_dict=True
		)
		self.assertTrue(billing.may_sales_invoice(status))
		from vecto.services.load_query import _can_bill

		self.assertTrue(_can_bill(load, "Sales Invoice"))

	def test_a_load_moved_to_billing_by_hand_isnt_marked_cancelled(self):
		load = self.load("BH", category="Billing")
		row = self.rows()[load.load_number]
		self.assertFalse(row["invoice_cancelled"])  # no invoice was ever cancelled
		self.assertEqual(row["invoice_status"], "ready")

	def test_invoicing_a_load_left_in_billing_still_needs_load_write(self):
		load = self.load("NW", category="Billing")
		real = frappe.has_permission

		def no_load_write(doctype=None, ptype="read", doc=None, *args, **kwargs):
			if doctype == "Load Order" and ptype == "write":
				return False
			return real(doctype, ptype, doc, *args, **kwargs)

		with patch("frappe.has_permission", side_effect=no_load_write):
			got = billing.sales_invoice(load.name, dry_run=False)
		self.assertIn("NOT_PERMITTED", [e["code"] for e in got["errors"]])
		self.assertFalse(billing.open_invoices("Sales Invoice", load.name))

	def test_the_billing_tab_offers_it_only_to_someone_who_can_edit_the_load(self):
		from vecto.services.load_query import _can_bill

		load = self.load("TW", category="Billing")
		real = frappe.has_permission

		def no_load_write(doctype=None, ptype="read", doc=None, *args, **kwargs):
			if doctype == "Load Order" and ptype == "write":
				return False
			return real(doctype, ptype, doc, *args, **kwargs)

		with patch("frappe.has_permission", side_effect=no_load_write):
			self.assertFalse(_can_bill(load, "Sales Invoice"))

	def test_an_unknown_history_needs_the_pod_without_a_delivered_default(self):
		statuses = {"Billing A": frappe._dict(category="Billing", billable_cancellation=0)}
		log = [frappe._dict(status="Billing A", timestamp="2026-01-01 11:00:00", idx=1)]
		with patch("vecto.services.billing.default_status", side_effect=AssertionError("not configured")):
			self.assertTrue(billing.needs_pod(statuses["Billing A"], log, statuses))

	def test_a_load_left_in_billing_still_needs_its_pod(self):
		load = self.load("RP", category="Billing", pod=False)
		got = billing.sales_invoice(load.name, dry_run=True)
		self.assertIn("NO_POD", [e["code"] for e in got["errors"]])

	def test_tms_finance_reads_invoices_and_payments_but_cant_change_them(self):
		from vecto.install import FINANCE_READS, grant_finance_reads

		for doctype in FINANCE_READS:
			frappe.db.delete("Custom DocPerm", {"parent": doctype, "role": "TMS Finance"})
		frappe.clear_cache()
		self.assertEqual(grant_finance_reads(), list(FINANCE_READS))
		self.assertEqual(grant_finance_reads(), [])  # once: a rule already there is left alone
		user = user_with("TMS Finance")
		frappe.set_user(user)
		for doctype in FINANCE_READS:
			self.assertTrue(frappe.has_permission(doctype, "read"), doctype)
			for ptype in ("create", "write", "submit", "cancel", "delete"):
				self.assertFalse(frappe.has_permission(doctype, ptype), (doctype, ptype))

	def test_who_may_read_the_queue_and_invoice_from_it(self):
		self.load("18")
		frappe.set_user(user_with("Dispatcher"))
		seen = billing_queue.queue(query=PO)
		self.assertIn("can_invoice", seen)
		frappe.set_user("Administrator")
		portal = "_test_bq_portal@example.com"
		if not frappe.db.exists("User", portal):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": portal,
					"first_name": "Portal",
					"user_type": "Website User",
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		frappe.set_user(portal)
		with self.assertRaises(frappe.PermissionError):
			billing_queue.queue()
		with self.assertRaises(frappe.PermissionError):
			billing_queue.create_invoices(["L-1"])
