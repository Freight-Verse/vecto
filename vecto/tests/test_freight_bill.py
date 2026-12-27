# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Freight bills (brief 0040 part 2): entry, the per-line audit, approve into the Purchase Invoice, dispute, resolve,
Approve Matched, the ERPNext events and permissions."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from vecto.api import freight_bill as api
from vecto.services import billing, charges, freight_bill, freight_bill_status
from vecto.services.status import default_status
from vecto.tests.test_billing import charge_code, ensure_company
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_spa_page import website_user
from vecto.tests.test_tendering import carrier

PO = "_TFB-"


def blank_pdf() -> bytes:
	"""A real one-page PDF: Frappe reads a .pdf file's content when it is saved."""
	from io import BytesIO

	from pypdf import PdfWriter

	writer, out = PdfWriter(), BytesIO()
	writer.add_blank_page(width=72, height=72)
	writer.write(out)
	return out.getvalue()


class TestFreightBill(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		from vecto.install import create_default_freight_bill_statuses, setup_billing

		setup_billing()
		create_default_freight_bill_statuses()
		frappe.db.set_single_value(
			"TMS Settings",
			{
				"default_company": ensure_company(),
				"invoice_submit": "Save as Draft",
				"bill_tolerance_amount": 25,
				"bill_tolerance_percent": 2,
			},
		)
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		cls.carrier = carrier("_Test Carrier FB")
		cls.other_carrier = carrier("_Test Carrier FB Other")
		for code in ("_Test FB Lumper", "_Test FB Stop Off", "_Test FB Detention"):
			charge_code(code, charge_type="Flat", billable_to="Both", needs_receipt=0, is_active=1)
		charge_code(
			"_Test FB Percent",
			charge_type="Percent of Linehaul",
			billable_to="Carrier",
			default_amount=5,
			is_active=1,
		)

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def load(
		self, po, *, charges_=(("_Test FB Lumper", 85), ("_Test FB Stop Off", 50)), pod=True, carrier_=None
	):
		"""A delivered load like board 206a: linehaul 1,250, fuel 200 and planned (approved) carrier charges."""
		load = make_load(po_number=PO + po, sell_rate=2000, fsc_sell=0, currency="USD")
		for code, amount in charges_:
			added = charges.add(load.name, code, carrier_rate=amount, billable_to="Carrier", dry_run=False)
			self.assertTrue(added["ok"], added["errors"])
		frappe.db.set_value(
			"Load Order",
			load.name,
			{
				"status": default_status("Delivered"),
				"pod_received": 1 if pod else 0,
				"assigned_carrier": carrier_ or self.carrier,
				"buy_rate": 1250,
				"fsc_buy": 200,
			},
		)
		doc = frappe.get_doc("Load Order", load.name)
		doc.flags.via_tender = True
		doc.save()  # recompute totals with the buy side
		return frappe.get_doc("Load Order", load.name)

	def values(self, load, invoice, lines, **extra):
		return {
			"carrier": self.carrier,
			"load": load.load_number,
			"carrier_invoice": invoice,
			"bill_date": "2026-12-12",
			"lines": [{"charge": c, "billed": b} for c, b in lines],
			**extra,
		}

	def enter(self, load, invoice, lines, **extra):
		done = freight_bill.create(self.values(load, invoice, lines, **extra), dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		return done["bill"]

	@staticmethod
	def by_charge(bill) -> dict:
		return {line["charge"]: line for line in bill["lines"]}

	def test_each_line_is_checked_against_the_load_with_the_tolerance_per_line(self):
		load = self.load("1")
		lines = [("Linehaul", 1250), ("Fuel Surcharge", 240), ("_Test FB Lumper", 92)]
		dry = freight_bill.create(self.values(load, "RF-1", lines), dry_run=True)
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertIsNone(dry["bill"]["name"])  # a preview inserts nothing and uses no number (ADR-0008)
		self.assertFalse(frappe.db.exists("Freight Bill", {"load_order": load.name}))
		bill = self.enter(load, "RF-1", lines)
		self.assertRegex(bill["bill_number"], r"^FB-\d{4,}$")
		rows = self.by_charge(bill)
		self.assertEqual(
			{c: (r["check"], r["agreed"], r["approved"]) for c, r in rows.items()},
			{
				"Linehaul": ("Matches", 1250, 1250),
				"Fuel Surcharge": ("Over Agreed", 200, 200),  # +40: more than 25 or 2%
				"_Test FB Lumper": ("Within Tolerance", 85, 85),  # +7
				"_Test FB Stop Off": ("Missing From Bill", 50, 0),  # agreed, not billed: nothing to pay
			},
		)
		self.assertEqual((bill["billed"], bill["agreed"], bill["approved"]), (1582, 1585, 1535))  # board 206a
		self.assertEqual(bill["audit"], "Over Agreed")
		self.assertEqual(bill["status_category"], "Received")
		self.assertEqual(
			{c["key"]: c["ok"] for c in bill["checks"]},
			{"pod_received": True, "duplicate_invoice": True, "within_tolerance": False},
		)

	def test_the_same_invoice_number_from_a_carrier_is_refused_also_in_desk(self):
		load = self.load("2")
		self.enter(load, "RF-2", [("Linehaul", 1250)])
		again = freight_bill.create(self.values(load, "RF-2", [("Linehaul", 1250)]), dry_run=True)
		self.assertEqual(again["errors"][0]["code"], "DUPLICATE_INVOICE")  # board 205a
		doc = frappe.get_doc(
			{
				"doctype": "Freight Bill",
				"carrier": self.carrier,
				"load_order": load.name,
				"currency": load.currency,  # so the duplicate, not the site's default currency, is what's refused
				"carrier_invoice": "RF-2",
				"bill_date": "2026-12-12",
				"lines": [{"line_type": "Linehaul", "billed": 1250}],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			doc.insert()  # a plain save, as Desk and the generic tools do
		second = freight_bill.create(self.values(load, "RF-2b", [("Linehaul", 1250)]), dry_run=True)
		self.assertTrue(second["ok"], second["errors"])
		self.assertEqual(len(second["other_bills"]), 1)  # warned, not refused (205b)

	def test_entry_refuses_the_wrong_carrier_and_unknown_charges(self):
		load = self.load("3")
		wrong = freight_bill.create(
			{**self.values(load, "RF-3", [("Linehaul", 1)]), "carrier": self.other_carrier}, dry_run=True
		)
		self.assertEqual(wrong["errors"][0]["code"], "WRONG_CARRIER")
		unknown = freight_bill.create(self.values(load, "RF-3", [("Nope", 1)]), dry_run=True)
		self.assertEqual(unknown["errors"][0]["code"], "UNKNOWN_CHARGE")
		empty = freight_bill.create(self.values(load, "RF-3", []), dry_run=True)
		self.assertEqual(empty["errors"][0]["code"], "NO_LINES")

	def test_a_not_agreed_line_is_accepted_into_an_approved_carrier_charge(self):
		load = self.load("4", charges_=(("_Test FB Lumper", 85),))
		lines = [
			("Linehaul", 1250),
			("Fuel Surcharge", 200),
			("_Test FB Lumper", 85),
			("_Test FB Detention", 150),
		]
		bill = self.enter(load, "RF-4", lines)
		detention = self.by_charge(bill)["_Test FB Detention"]
		self.assertEqual(
			(detention["check"], detention["agreed"], detention["approved"]), ("Not Agreed", None, 0)
		)
		self.assertFalse(bill["can_approve"])  # board 206b: accept or cut first
		refused = freight_bill.approve(bill["name"], dry_run=True)
		self.assertEqual(refused["errors"][0]["code"], "NOT_DECIDED")
		accept = [{"line": detention["name"], "decision": "Accepted"}]
		dry = freight_bill.approve(bill["name"], accept, dry_run=True)
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertFalse(
			frappe.db.get_value("Freight Bill", bill["name"], "purchase_invoice")
		)  # nothing stays
		self.assertEqual(len(frappe.get_doc("Load Order", load.name).accessorials), 1)
		done = api.approve(bill["name"], accept, dry_run=False, idempotency_key="fb-approve-4")
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(done["bill"]["status_category"], "Approved")
		invoice = frappe.get_doc("Purchase Invoice", done["bill"]["purchase_invoice"])
		self.assertEqual((invoice.docstatus, invoice.bill_no, invoice.net_total), (0, "RF-4", 1685))
		after = frappe.get_doc("Load Order", load.name)
		added = next(r for r in after.accessorials if r.accessorial == "_Test FB Detention")
		self.assertEqual(
			(added.approval, added.billable_to, charges.side_amount(added, "purchase")),
			("Approved", "Carrier", 150),
		)
		self.assertEqual(added.purchase_invoice, invoice.name)  # on the invoice, as the bill's other lines
		again = api.approve(bill["name"], accept, dry_run=False, idempotency_key="fb-approve-4")
		self.assertTrue(again["replayed"])  # the same approval is answered, not repeated
		self.assertEqual(frappe.db.count("Purchase Invoice", {"bill_no": "RF-4", "docstatus": ["<", 2]}), 1)

	def test_a_cut_line_pays_nothing_and_more_than_agreed_needs_a_reason(self):
		load = self.load("5", charges_=(("_Test FB Lumper", 85),))
		bill = self.enter(
			load,
			"RF-5",
			[
				("Linehaul", 1250),
				("Fuel Surcharge", 240),
				("_Test FB Lumper", 85),
				("_Test FB Detention", 150),
			],
		)
		rows = self.by_charge(bill)
		cut = [{"line": rows["_Test FB Detention"]["name"], "decision": "Cut"}]
		more = [*cut, {"line": rows["Fuel Surcharge"]["name"], "approved": 240}]
		self.assertEqual(freight_bill.approve(bill["name"], more)["errors"][0]["code"], "REASON_REQUIRED")
		over = [*cut, {"line": rows["Fuel Surcharge"]["name"], "approved": 300}]
		self.assertEqual(freight_bill.approve(bill["name"], over)["errors"][0]["code"], "INVALID_VALUE")
		reasoned = [
			*cut,
			{"line": rows["Fuel Surcharge"]["name"], "approved": 240, "reason": "Fuel index rose"},
		]
		done = freight_bill.approve(bill["name"], reasoned, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(done["bill"]["approved"], 1575)  # 1250 + 240 + 85, detention cut
		self.assertEqual(
			frappe.db.get_value("Purchase Invoice", done["bill"]["purchase_invoice"], "net_total"), 1575
		)

	def test_approved_only_through_approve_also_in_desk(self):
		load = self.load("12", charges_=())
		bill = self.enter(load, "RF-12", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.status = freight_bill.default_status("Approved")
		with self.assertRaises(frappe.ValidationError):
			doc.save()  # no Purchase Invoice: a plain save can't approve it
		self.assertEqual(freight_bill.get(bill["name"])["status_category"], "Received")

	def test_a_cut_line_is_never_paid_also_when_saved_in_desk(self):
		load = self.load("13", charges_=())
		bill = self.enter(
			load, "RF-13", [("Linehaul", 1250), ("Fuel Surcharge", 200), ("_Test FB Detention", 150)]
		)
		doc = frappe.get_doc("Freight Bill", bill["name"])
		row = next(r for r in doc.lines if r.accessorial == "_Test FB Detention")
		row.decision, row.approved = "Cut", 150
		with self.assertRaises(freight_bill.FreightBillError):
			doc.save()  # a plain save, as Desk and the generic tools do: decisions are Approve's
		cut = [{"line": row.name, "decision": "Cut", "approved": 150}]
		done = freight_bill.approve(bill["name"], cut, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(frappe.db.get_value("Freight Bill Line", row.name, "approved"), 0)
		self.assertEqual(
			frappe.db.get_value("Purchase Invoice", done["bill"]["purchase_invoice"], "net_total"), 1450
		)

	def test_an_invoice_submitted_on_approve_makes_the_bill_posted(self):
		load = self.load("14", charges_=())
		bill = self.enter(load, "RF-14", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		frappe.db.set_single_value("TMS Settings", "invoice_submit", "Submit")
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		try:
			done = freight_bill.approve(bill["name"], dry_run=False)
		finally:
			frappe.db.set_single_value("TMS Settings", "invoice_submit", "Save as Draft")
			frappe.clear_document_cache("TMS Settings", "TMS Settings")
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(
			frappe.db.get_value("Purchase Invoice", done["bill"]["purchase_invoice"], "docstatus"), 1
		)
		self.assertEqual(freight_bill.get(bill["name"])["status_category"], "Posted")

	def test_an_approved_bill_keeps_its_load(self):
		load = self.load("15", charges_=())
		other = self.load("16", charges_=())
		bill = self.enter(load, "RF-15", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		self.assertTrue(freight_bill.approve(bill["name"], dry_run=False)["ok"])
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.load_order = other.name
		with self.assertRaises(frappe.ValidationError):
			doc.save()  # its Purchase Invoice is for the first load
		for field, value in (("due_date", "2027-02-28"), ("bill_date", "2026-12-01")):
			doc = frappe.get_doc("Freight Bill", bill["name"])
			doc.set(field, value)
			with self.assertRaises(frappe.ValidationError, msg=field):
				doc.save()  # on the Purchase Invoice already
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.approved_total = 1
		doc.save()  # a total is Vecto's: kept as saved
		self.assertEqual(flt(frappe.db.get_value("Freight Bill", bill["name"], "approved_total")), 1450)
		self.assertEqual(frappe.db.get_value("Freight Bill", bill["name"], "load_order"), load.name)

	def test_an_accepted_percent_charge_keeps_the_billed_amount(self):
		load = self.load("17", charges_=())
		bill = self.enter(
			load, "RF-17", [("Linehaul", 1250), ("Fuel Surcharge", 200), ("_Test FB Percent", 150)]
		)
		line = self.by_charge(bill)["_Test FB Percent"]
		done = freight_bill.approve(
			bill["name"], [{"line": line["name"], "decision": "Accepted"}], dry_run=False
		)
		self.assertTrue(done["ok"], done["errors"])
		added = next(
			r
			for r in frappe.get_doc("Load Order", load.name).accessorials
			if r.accessorial == "_Test FB Percent"
		)
		self.assertEqual(charges.side_amount(added, "purchase"), 150)  # not 5% of 1,250
		self.assertEqual(
			frappe.db.get_value("Purchase Invoice", done["bill"]["purchase_invoice"], "net_total"), 1600
		)

	def test_an_invoiced_bill_is_reopened_only_by_cancelling_the_invoice(self):
		load = self.load("18", charges_=())
		bill = self.enter(load, "RF-18", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		self.assertTrue(freight_bill.approve(bill["name"], dry_run=False)["ok"])
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.status = freight_bill.default_status("Received")
		with self.assertRaises(frappe.ValidationError):
			doc.save()  # its Purchase Invoice is still there
		self.assertEqual(freight_bill.get(bill["name"])["status_category"], "Approved")

	def test_the_bill_is_in_the_loads_currency(self):
		load = self.load("19", charges_=())
		other = "EUR" if load.currency != "EUR" else "USD"
		before = frappe.defaults.get_user_default("currency")
		frappe.defaults.set_user_default("currency", other)  # a site whose default isn't the load's, as on CI
		try:
			bill = self.enter(load, "RF-19", [("Linehaul", 1250)])
		finally:
			frappe.defaults.set_user_default("currency", before)
		self.assertEqual(bill["currency"], load.currency)
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.currency = other
		with self.assertRaises(frappe.ValidationError):
			doc.save()  # no conversion: it stays in the load's currency
		given = frappe.get_doc(
			{
				"doctype": "Freight Bill",
				"carrier": self.carrier,
				"load_order": load.name,
				"carrier_invoice": "RF-19b",
				"bill_date": "2026-12-12",
				"currency": other,
				"lines": [{"line_type": "Linehaul", "billed": 1250}],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			given.insert()  # a currency given that isn't the load's is refused, not converted

	def test_the_purchase_invoice_is_due_when_the_bill_is(self):
		load = self.load("20", charges_=())
		bill = self.enter(load, "RF-20", [("Linehaul", 1250), ("Fuel Surcharge", 200)], due_date="2027-02-15")
		done = freight_bill.approve(bill["name"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		invoice = frappe.get_doc("Purchase Invoice", done["bill"]["purchase_invoice"])
		self.assertEqual(str(invoice.due_date), "2027-02-15")
		self.assertEqual([str(r.due_date) for r in invoice.payment_schedule], ["2027-02-15"])

	def test_a_hand_entered_total_marks_its_charges_invoiced(self):
		load = self.load("21", charges_=(("_Test FB Lumper", 85),))
		frappe.db.set_value(
			"Load Order", load.name, {"rate_override": 1, "total_buy": 1535, "total_sell": 2100}
		)
		lumper = frappe.get_doc("Load Order", load.name).accessorials[0].name
		bill = self.enter(load, "RF-21", [("Linehaul", 1535)])
		self.assertEqual([(r["line_type"], r["agreed"]) for r in bill["lines"]], [("Linehaul", 1535)])
		done = freight_bill.approve(bill["name"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(
			frappe.db.get_value("Load Accessorial Detail", lumper, "purchase_invoice"),
			done["bill"]["purchase_invoice"],
		)  # on the invoice, so no supplemental one bills it again

	def test_an_agreed_charge_approved_at_zero_is_not_billed_again(self):
		load = self.load("22", charges_=(("_Test FB Lumper", 85),))
		lumper = frappe.get_doc("Load Order", load.name).accessorials[0].name
		bill = self.enter(
			load, "RF-22", [("Linehaul", 1250), ("Fuel Surcharge", 200), ("_Test FB Lumper", 85)]
		)
		line = self.by_charge(bill)["_Test FB Lumper"]
		done = freight_bill.approve(bill["name"], [{"line": line["name"], "approved": 0}], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(
			frappe.db.get_value("Load Accessorial Detail", lumper, "purchase_invoice"),
			done["bill"]["purchase_invoice"],
		)
		self.assertEqual(billing.uninvoiced_charges(frappe.get_doc("Load Order", load.name), "purchase"), [])

	def test_accept_as_billed_sees_a_charge_agreed_during_the_dispute(self):
		load = self.load("23", charges_=())
		bill = self.enter(
			load, "RF-23", [("Linehaul", 1250), ("Fuel Surcharge", 200), ("_Test FB Detention", 150)]
		)
		self.assertTrue(freight_bill.dispute(bill["name"], "Detention wasn't agreed.", dry_run=False)["ok"])
		added = charges.add(
			load.name, "_Test FB Detention", carrier_rate=150, billable_to="Carrier", dry_run=False
		)
		self.assertTrue(added["ok"], added["errors"])
		if added["approval"] != "Approved":
			self.assertTrue(charges.approve(load.name, added["charge"], dry_run=False)["ok"])
		done = freight_bill.resolve(bill["name"], "accept_as_billed", dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(self.by_charge(done["bill"])["_Test FB Detention"]["check"], "Matches")
		self.assertEqual(
			frappe.db.get_value("Purchase Invoice", done["bill"]["purchase_invoice"], "net_total"), 1600
		)

	def test_a_plain_save_cant_link_another_loads_charge(self):
		other = self.load("24", charges_=(("_Test FB Detention", 150),))
		theirs = frappe.get_doc("Load Order", other.name).accessorials[0].name
		load = self.load("25", charges_=())
		bill = self.enter(
			load, "RF-25", [("Linehaul", 1250), ("Fuel Surcharge", 200), ("_Test FB Detention", 150)]
		)
		doc = frappe.get_doc("Freight Bill", bill["name"])
		row = next(r for r in doc.lines if r.accessorial == "_Test FB Detention")
		row.decision, row.load_charge = "Accepted", theirs
		with self.assertRaises(freight_bill.FreightBillError):
			doc.save()  # the generic API doesn't enforce read_only: a decision is refused outright
		doc = frappe.get_doc("Freight Bill", bill["name"])
		row = next(r for r in doc.lines if r.accessorial == "_Test FB Detention")
		row.load_charge = theirs
		doc.save()  # the link alone is service-owned: kept as saved, not refused
		self.assertIsNone(frappe.db.get_value("Freight Bill Line", row.name, "load_charge"))
		accept = [{"line": row.name, "decision": "Accepted"}]
		done = freight_bill.approve(bill["name"], accept, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertIsNone(frappe.db.get_value("Load Accessorial Detail", theirs, "purchase_invoice"))

	def test_a_plain_save_keeps_the_purchase_invoice_link(self):
		load = self.load("26", charges_=())
		bill = self.enter(load, "RF-26", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		self.assertTrue(freight_bill.approve(bill["name"], dry_run=False)["ok"])
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.purchase_invoice = None
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_one_code_twice_is_matched_by_amount_not_order(self):
		load = self.load("27", charges_=(("_Test FB Detention", 120), ("_Test FB Detention", 180)))
		bill = self.enter(
			load,
			"RF-27",
			[
				("Linehaul", 1250),
				("Fuel Surcharge", 200),
				("_Test FB Detention", 180),
				("_Test FB Detention", 120),
			],
		)
		detention = [r for r in bill["lines"] if r["charge"] == "_Test FB Detention"]
		self.assertEqual(
			[(r["billed"], r["agreed"], r["check"]) for r in detention],
			[(180, 180, "Matches"), (120, 120, "Matches")],
		)
		self.assertEqual((bill["audit"], bill["approved"]), ("Matches", 1750))
		again = freight_bill.get(bill["name"])  # audited again: each line keeps its charge
		self.assertEqual(
			[r["load_charge"] for r in again["lines"]], [r["load_charge"] for r in bill["lines"]]
		)

	def test_a_charge_approved_later_doesnt_join_the_bills_invoice(self):
		load = self.load("28", charges_=())
		bill = self.enter(load, "RF-28", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		done = freight_bill.approve(bill["name"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		added = charges.add(
			load.name, "_Test FB Detention", carrier_rate=150, billable_to="Carrier", dry_run=False
		)
		self.assertTrue(added["ok"], added["errors"])
		if added["approval"] != "Approved":
			self.assertTrue(charges.approve(load.name, added["charge"], dry_run=False)["ok"])
		invoice = done["bill"]["purchase_invoice"]
		self.assertEqual(frappe.db.get_value("Purchase Invoice", invoice, "net_total"), 1450)
		row = next(
			r for r in frappe.get_doc("Load Order", load.name).accessorials if r.name == added["charge"]
		)
		self.assertFalse(row.purchase_invoice)  # open for the carrier's next bill

	def test_a_later_bill_goes_on_a_supplemental_invoice_for_what_is_left(self):
		load = self.load("29", charges_=())
		first = self.enter(load, "RF-29", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		approved = freight_bill.approve(first["name"], dry_run=False)
		self.assertTrue(approved["ok"], approved["errors"])
		added = charges.add(
			load.name, "_Test FB Detention", carrier_rate=150, billable_to="Carrier", dry_run=False
		)
		if added["approval"] != "Approved":
			self.assertTrue(charges.approve(load.name, added["charge"], dry_run=False)["ok"])
		later = self.enter(load, "RF-29b", [("_Test FB Detention", 150), ("Linehaul", 1250)])
		rows = self.by_charge(later)
		self.assertEqual(rows["_Test FB Detention"]["check"], "Matches")
		self.assertEqual(
			(rows["Linehaul"]["check"], rows["Linehaul"]["approved"]), ("Not Agreed", 0)
		)  # paid already
		self.assertNotIn("Fuel Surcharge", rows)  # nothing left to bill
		cut = [{"line": rows["Linehaul"]["name"], "decision": "Cut"}]
		draft = freight_bill.approve(later["name"], cut, dry_run=True)
		self.assertEqual(draft["errors"][0]["code"], "FIRST_INVOICE_DRAFT")
		frappe.get_doc("Purchase Invoice", approved["bill"]["purchase_invoice"]).submit()
		done = freight_bill.approve(later["name"], cut, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		invoice = frappe.get_doc("Purchase Invoice", done["bill"]["purchase_invoice"])
		self.assertEqual((invoice.vecto_supplemental, invoice.bill_no, invoice.net_total), (1, "RF-29b", 150))

	def test_a_cut_line_isnt_in_the_saved_total(self):
		load = self.load("30", charges_=())
		bill = self.enter(
			load, "RF-30", [("Linehaul", 1250), ("Fuel Surcharge", 200), ("_Test FB Detention", 150)]
		)
		row = next(r for r in bill["lines"] if r["charge"] == "_Test FB Detention")
		cut = [{"line": row["name"], "decision": "Cut", "approved": 150}]
		done = freight_bill.approve(bill["name"], cut, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(frappe.db.get_value("Freight Bill", bill["name"], "approved_total"), 1450)

	def test_a_load_invoiced_without_a_bill_has_only_its_new_charges_agreed(self):
		load = self.load("31", charges_=())
		made = billing.purchase_invoice(load.name, dry_run=False)
		self.assertTrue(made["ok"], made["errors"])
		bill = self.enter(load, "RF-31", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		self.assertEqual(
			{r["charge"]: r["check"] for r in bill["lines"]},
			{"Linehaul": "Not Agreed", "Fuel Surcharge": "Not Agreed"},
		)
		self.assertEqual(bill["agreed"], 0)  # already on that invoice: not paid twice

	def test_approve_reads_the_balance_with_locking_reads(self):
		"""Two approvals of bills for one load: each locks the load first, and reads the other bills and invoices
		with FOR UPDATE, which sees the latest committed rows rather than the transaction's snapshot."""
		from unittest.mock import patch

		load = self.load("32", charges_=())
		bill = self.enter(load, "RF-32", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		locked, queries = [], []
		real_get_doc, real_sql, real_audit = frappe.get_doc, frappe.db.sql, freight_bill.audit

		def get_doc(*args, **kwargs):
			if args[:1] == ("Load Order",) and kwargs.get("for_update"):
				locked.append(args[1])
			return real_get_doc(*args, **kwargs)

		def sql(query, *args, **kwargs):
			queries.append(str(query))
			return real_sql(query, *args, **kwargs)

		def audit(doc, load=None):
			self.assertIn(doc.load_order, locked, "audited before the load was locked")
			return real_audit(doc, load)

		with (
			patch.object(frappe, "get_doc", get_doc),
			patch.object(frappe.db, "sql", sql),
			patch.object(freight_bill, "audit", audit),
		):
			self.assertTrue(freight_bill.approve(bill["name"], dry_run=True)["ok"])
		balance = [q for q in queries if "`tabFreight Bill Line`" in q and "JOIN" in q.upper()]
		invoices = [q for q in queries if "`tabPurchase Invoice`" in q and "vecto_supplemental" in q]
		self.assertTrue(balance and all("FOR UPDATE" in q.upper() for q in balance), "other bills")
		self.assertTrue(invoices and any("FOR UPDATE" in q.upper() for q in invoices), "open invoices")

	def test_a_corrected_bill_date_moves_a_due_date_from_the_terms(self):
		terms_carrier = carrier("_Test Carrier FB Net 30")
		load = self.load("35", charges_=(), carrier_=terms_carrier)
		self.net_30(load, terms_carrier)
		bill = freight_bill.create(
			{
				**self.values(load, "RF-35", [("Linehaul", 1250), ("Fuel Surcharge", 200)]),
				"carrier": terms_carrier,
			},
			dry_run=False,
		)["bill"]
		self.assertEqual(bill["due_date"], "2027-01-11")
		freight_bill.dispute(bill["name"], "Wrong date", dry_run=False)
		done = freight_bill.resolve(
			bill["name"],
			"corrected",
			lines=[{"charge": "Linehaul", "billed": 1250}, {"charge": "Fuel Surcharge", "billed": 200}],
			bill_date="2026-12-20",
			dry_run=False,
		)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(done["bill"]["due_date"], "2027-01-19")  # 20 Dec + 30 days

	def test_approve_matched_skips_a_bill_missing_an_agreed_line(self):
		bill = self.enter(
			self.load("33"), "RF-33", [("Linehaul", 1250), ("Fuel Surcharge", 200), ("_Test FB Lumper", 85)]
		)
		run = freight_bill.approve_matched([bill["name"]])
		self.assertEqual(
			[s["code"] for s in run["preview"]["skip"]], ["NOT_MATCHED"]
		)  # the Stop Off isn't billed

	def test_an_invoiced_bills_audit_record_is_locked(self):
		load = self.load("34", charges_=())
		bill = self.enter(load, "RF-34", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		self.assertTrue(freight_bill.approve(bill["name"], dry_run=False)["ok"])
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.lines[0].reason = "edited"
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		for field, value in (("agreed", 9999), ("check", "Over Agreed")):
			doc = frappe.get_doc("Freight Bill", bill["name"])
			saved = doc.lines[0].get(field)
			doc.lines[0].set(field, value)
			doc.save()  # the audit's results are Vecto's: kept as saved
			self.assertEqual(frappe.db.get_value("Freight Bill Line", doc.lines[0].name, field), saved, field)

	def test_an_accepted_charge_is_on_one_invoice_only(self):
		load = self.load("36", charges_=())
		main = billing.purchase_invoice(load.name, dry_run=False)
		self.assertTrue(main["ok"], main["errors"])
		frappe.get_doc("Purchase Invoice", main["invoice"]).submit()
		lumper = charges.add(
			load.name, "_Test FB Lumper", carrier_rate=85, billable_to="Carrier", dry_run=False
		)
		if lumper["approval"] != "Approved":
			charges.approve(load.name, lumper["charge"], dry_run=False)
		extra = billing.supplemental_invoice(load.name, "purchase", dry_run=False)  # a draft, not from a bill
		self.assertTrue(extra["ok"], extra["errors"])
		bill = self.enter(load, "RF-36", [("_Test FB Detention", 150)])
		line = self.by_charge(bill)["_Test FB Detention"]
		done = freight_bill.approve(
			bill["name"], [{"line": line["name"], "decision": "Accepted"}], dry_run=False
		)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(
			frappe.db.get_value("Purchase Invoice", extra["invoice"], "net_total"), 85
		)  # unchanged
		self.assertEqual(
			frappe.db.get_value("Purchase Invoice", done["bill"]["purchase_invoice"], "net_total"), 150
		)

	def test_an_invoice_edited_in_erpnext_isnt_posted(self):
		load = self.load("37", charges_=())
		bill = self.enter(load, "RF-37", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		done = freight_bill.approve(bill["name"], dry_run=False)
		invoice = frappe.get_doc("Purchase Invoice", done["bill"]["purchase_invoice"])
		invoice.items[0].rate = 2000
		invoice.save()
		with self.assertRaises(frappe.ValidationError):
			invoice.submit()
		self.assertEqual(freight_bill.get(bill["name"])["status_category"], "Approved")

	def test_approve_refuses_a_bill_changed_since_its_preview(self):
		load = self.load("RC1")
		bill = self.enter(load, "RC-1", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		seen = bill["modified"]
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.due_date = "2027-03-01"
		doc.save()
		got = freight_bill.approve(bill["name"], modified=seen, dry_run=False)
		self.assertEqual([e["code"] for e in got["errors"]], ["RECORD_CHANGED"])
		self.assertFalse(frappe.db.get_value("Freight Bill", bill["name"], "purchase_invoice"))

	def test_accept_as_billed_and_approve_matched_refuse_a_changed_bill(self):
		load = self.load("RC2")
		bill = self.enter(load, "RC-2", [("Linehaul", 1300), ("Fuel Surcharge", 200)])
		self.assertTrue(freight_bill.dispute(bill["name"], "Linehaul over", dry_run=False)["ok"])
		seen = frappe.db.get_value("Freight Bill", bill["name"], "modified")
		frappe.db.set_value(
			"Freight Bill", bill["name"], "due_date", "2027-03-02"
		)  # someone else, after the preview
		got = freight_bill.resolve(bill["name"], "accept_as_billed", modified=str(seen), dry_run=False)
		self.assertEqual([e["code"] for e in got["errors"]], ["RECORD_CHANGED"])
		other = self.load("RC3")
		matched = self.enter(
			other,
			"RC-3",
			[("Linehaul", 1250), ("Fuel Surcharge", 200), ("_Test FB Lumper", 85), ("_Test FB Stop Off", 50)],
		)
		run = freight_bill.approve_matched([matched["name"]], dry_run=True)
		self.assertTrue(run["preview"]["approve"], run["preview"]["skip"])
		version = run["preview"]["approve"][0]["modified"]
		frappe.db.set_value("Freight Bill", matched["name"], "due_date", "2027-03-03")
		done = freight_bill.approve_matched(
			[matched["name"]], versions={matched["name"]: version}, dry_run=False
		)
		self.assertEqual(done["results"][0]["errors"][0]["code"], "RECORD_CHANGED")
		self.assertFalse(frappe.db.get_value("Freight Bill", matched["name"], "purchase_invoice"))
		# A bill left out of the version map (skipped at preview, matching since) isn't approved either.
		unseen = freight_bill.approve_matched([matched["name"]], versions={}, dry_run=False)
		self.assertEqual(unseen["results"][0]["errors"][0]["code"], "RECORD_CHANGED")

	def test_approve_refuses_an_amount_other_than_the_previewed_one(self):
		# A charge approved on the load since the preview changes what the bill pays without touching the bill.
		load = self.load("EX1")
		lines = [
			("Linehaul", 1250),
			("Fuel Surcharge", 200),
			("_Test FB Lumper", 85),
			("_Test FB Stop Off", 50),
		]
		bill = self.enter(load, "EX-1", lines)
		got = freight_bill.approve(bill["name"], expected=bill["approved"] - 85, dry_run=False)
		self.assertEqual([e["code"] for e in got["errors"]], ["RECORD_CHANGED"])
		self.assertFalse(frappe.db.get_value("Freight Bill", bill["name"], "purchase_invoice"))
		run = freight_bill.approve_matched([bill["name"]], amounts={bill["name"]: 1}, dry_run=False)
		self.assertEqual(run["results"][0]["errors"][0]["code"], "RECORD_CHANGED")
		self.assertTrue(freight_bill.approve(bill["name"], expected=bill["approved"], dry_run=True)["ok"])

	def test_payment_reads_against_the_rounded_total(self):
		row = frappe._dict(
			status="Unpaid",
			docstatus=1,
			outstanding_amount=100,
			grand_total=100.4,
			rounded_total=100,
			currency="USD",
		)
		got = freight_bill._payment(row)
		self.assertEqual((got["outstanding"], got["total"]), (100, 100))  # unpaid, not "0.40 paid"

	def test_the_attachment_is_the_users_own_upload_and_moves_onto_the_bill(self):
		load = self.load("AT1")
		bill = frappe.get_doc("Freight Bill", self.enter(load, "AT-1", [("Linehaul", 1250)])["name"])
		bill.attachment = "https://example.com/invoice.pdf"
		self.assertRaises(freight_bill.FreightBillError, bill.save)

		def upload(name, **attached):
			return frappe.get_doc(
				{"doctype": "File", "file_name": name, "content": blank_pdf(), "is_private": 1, **attached}
			).insert()

		on_load = upload("inv-load.pdf", attached_to_doctype="Load Order", attached_to_name=load.name)
		bill.reload()
		bill.attachment = on_load.file_url
		self.assertRaises(freight_bill.FreightBillError, bill.save)  # load readers aren't bill readers
		not_an_invoice = frappe.get_doc(
			{"doctype": "File", "file_name": "inv-mine.txt", "content": b"invoice", "is_private": 1}
		).insert()
		bill.reload()
		bill.attachment = not_an_invoice.file_url
		self.assertRaises(freight_bill.FreightBillError, bill.save)  # a PDF or an image, nothing else
		mine = upload("inv-mine.pdf")
		bill.reload()
		bill.attachment = mine.file_url
		bill.save()
		self.assertEqual(
			frappe.db.get_value("File", mine.name, ["attached_to_doctype", "attached_to_name"]),
			("Freight Bill", bill.name),
		)
		bill.reload()
		bill.save()  # saved again with the same file: still fine

	def test_a_bill_without_a_date_is_dated_today_on_the_site(self):
		load = self.load("BD1")
		values = self.values(load, "BD-1", [("Linehaul", 1250)])
		values.pop("bill_date")
		got = freight_bill.create(values, dry_run=True)
		self.assertTrue(got["ok"], got["errors"])
		self.assertEqual(got["bill"]["bill_date"], frappe.utils.today())

	def test_payment_is_in_the_invoices_currency(self):
		# ERPNext keeps outstanding in the payable account's currency: a EUR invoice on a USD account is read back in EUR.
		row = frappe._dict(
			status="Partly Paid",
			docstatus=1,
			outstanding_amount=550,
			grand_total=1000,
			currency="EUR",
			party_account_currency="USD",
			conversion_rate=1.1,
		)
		got = freight_bill._payment(row)
		self.assertEqual((got["outstanding"], got["total"], got["currency"]), (500, 1000, "EUR"))
		same = freight_bill._payment(frappe._dict(row, party_account_currency="EUR"))
		self.assertEqual(same["outstanding"], 550)

	def test_payment_details_follow_purchase_invoice_permission(self):
		load = self.load("38", charges_=())
		bill = self.enter(load, "RF-38", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		self.assertTrue(freight_bill.approve(bill["name"], dry_run=False)["ok"])
		frappe.set_user(user_with("Dispatcher"))
		self.assertFalse(frappe.has_permission("Purchase Invoice", "read"))
		self.assertIsNone(freight_bill.get(bill["name"])["payment"])
		found = [i for i in freight_bill.search(query="RF-38", view="all")["items"]]
		self.assertEqual([i["payment"] for i in found], [None])

	def test_a_status_in_use_keeps_its_category(self):
		if not frappe.db.exists("Freight Bill Status", "_Test FB Checked"):
			frappe.get_doc(
				{"doctype": "Freight Bill Status", "status_name": "_Test FB Checked", "category": "Received"}
			).insert()
		load = self.load("39", charges_=())
		bill = self.enter(load, "RF-39", [("Linehaul", 1250)])
		frappe.db.set_value("Freight Bill", bill["name"], "status", "_Test FB Checked")
		status = frappe.get_doc("Freight Bill Status", "_Test FB Checked")
		status.category = "Approved"
		with self.assertRaises(frappe.ValidationError):
			status.save()

	def test_a_bill_on_a_live_invoice_cant_be_deleted(self):
		load = self.load("40", charges_=())
		bill = self.enter(load, "RF-40", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		self.assertTrue(freight_bill.approve(bill["name"], dry_run=False)["ok"])
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("Freight Bill", bill["name"])
		self.assertTrue(frappe.db.exists("Freight Bill", bill["name"]))

	def test_an_invoice_moved_to_another_supplier_isnt_posted(self):
		load = self.load("41", charges_=())
		bill = self.enter(load, "RF-41", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		done = freight_bill.approve(bill["name"], dry_run=False)
		other, _created = billing.ensure_supplier(load, self.other_carrier)
		invoice = frappe.get_doc("Purchase Invoice", done["bill"]["purchase_invoice"])
		invoice.supplier = other
		invoice.save()
		with self.assertRaises(frappe.ValidationError):
			invoice.submit()

	def test_approve_uses_the_load_the_locked_bill_names(self):
		from unittest.mock import patch

		first, second = self.load("42", charges_=()), self.load("43", charges_=())
		bill = self.enter(first, "RF-42", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		stale = frappe.get_doc("Freight Bill", bill["name"])  # read before someone moved the bill
		frappe.db.set_value("Freight Bill", bill["name"], "load_order", second.name)
		with patch.object(freight_bill, "_doc", lambda *args, **kwargs: stale):
			done = freight_bill.approve(bill["name"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(
			frappe.db.get_value("Purchase Invoice", done["bill"]["purchase_invoice"], "vecto_load_order"),
			second.name,
		)

	def test_an_exact_amount_is_matched_before_the_closest(self):
		load = self.load("44", charges_=(("_Test FB Detention", 100), ("_Test FB Detention", 200)))
		bill = self.enter(
			load,
			"RF-44",
			[
				("Linehaul", 1250),
				("Fuel Surcharge", 200),
				("_Test FB Detention", 160),
				("_Test FB Detention", 200),
			],
		)
		detention = [r for r in bill["lines"] if r["charge"] == "_Test FB Detention"]
		self.assertEqual([(r["billed"], r["agreed"]) for r in detention], [(160, 100), (200, 200)])
		self.assertEqual(bill["approved"], 1750)  # 1,250 + 200 + 100 + 200, whatever the row order

	def test_a_charge_agreed_after_entry_is_paid_by_approve_matched(self):
		load = self.load("45", charges_=())
		bill = self.enter(
			load, "RF-45", [("Linehaul", 1250), ("Fuel Surcharge", 200), ("_Test FB Detention", 150)]
		)
		self.assertEqual(self.by_charge(bill)["_Test FB Detention"]["approved"], 0)  # not agreed yet
		added = charges.add(
			load.name, "_Test FB Detention", carrier_rate=150, billable_to="Carrier", dry_run=False
		)
		if added["approval"] != "Approved":
			self.assertTrue(charges.approve(load.name, added["charge"], dry_run=False)["ok"])
		run = freight_bill.approve_matched([bill["name"]], dry_run=False)
		self.assertEqual([r["ok"] for r in run["results"]], [True], run)
		invoice = freight_bill.get(bill["name"])["purchase_invoice"]
		self.assertEqual(frappe.db.get_value("Purchase Invoice", invoice, "net_total"), 1600)

	def test_a_bill_needs_its_loads_read_permission(self):
		from unittest.mock import patch

		load = self.load("46", charges_=())
		bill = self.enter(load, "RF-46", [("Linehaul", 1250)])
		real = frappe.has_permission

		def has_permission(doctype=None, ptype="read", doc=None, *args, **kwargs):
			if doctype == "Load Order":
				return False  # say, a User Permission on another load
			return real(doctype, ptype, doc, *args, **kwargs)

		with patch.object(frappe, "has_permission", has_permission):
			with self.assertRaises(frappe.PermissionError):
				freight_bill.get(bill["name"])

	def test_amounts_that_arent_numbers_are_refused(self):
		load = self.load("47", charges_=())
		bad = freight_bill.create(self.values(load, "RF-47", [("Linehaul", "invalid")]), dry_run=True)
		self.assertEqual(bad["errors"][0]["code"], "INVALID_VALUE")
		bill = self.enter(load, "RF-47", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		line = self.by_charge(bill)["Linehaul"]
		edit = freight_bill.approve(bill["name"], [{"line": line["name"], "approved": "abc"}])
		self.assertEqual(edit["errors"][0]["code"], "INVALID_VALUE")
		self.assertEqual(
			freight_bill.dispute(bill["name"], "Why", "lots")["errors"][0]["code"], "INVALID_VALUE"
		)

	def test_a_charge_paid_elsewhere_isnt_accepted_again(self):
		load = self.load("48", charges_=())
		first = self.enter(
			load, "RF-48", [("Linehaul", 1250), ("Fuel Surcharge", 200), ("_Test FB Detention", 150)]
		)
		line = self.by_charge(first)["_Test FB Detention"]
		done = freight_bill.approve(
			first["name"], [{"line": line["name"], "decision": "Accepted"}], dry_run=False
		)
		self.assertTrue(done["ok"], done["errors"])
		charge = frappe.db.get_value("Freight Bill Line", line["name"], "load_charge")
		frappe.delete_doc("Purchase Invoice", done["bill"]["purchase_invoice"])  # the bill is Received again
		frappe.db.set_value("Load Accessorial Detail", charge, "purchase_invoice", "ACC-PINV-ELSEWHERE")
		again = freight_bill.get(first["name"])
		row = self.by_charge(again)["_Test FB Detention"]
		self.assertEqual((row["check"], row["load_charge"], row["decision"]), ("Not Agreed", None, None))

	def test_an_invoice_moved_to_another_load_isnt_posted(self):
		load, other = self.load("49", charges_=()), self.load("50", charges_=())
		bill = self.enter(load, "RF-49", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		done = freight_bill.approve(bill["name"], dry_run=False)
		invoice = frappe.get_doc("Purchase Invoice", done["bill"]["purchase_invoice"])
		invoice.vecto_load_order = other.name
		invoice.save()
		with self.assertRaises(frappe.ValidationError):
			invoice.submit()

	def test_approve_matched_doesnt_audit_a_load_the_user_cant_read(self):
		from unittest.mock import patch

		bill = self.enter(
			self.load("51", charges_=()), "RF-51", [("Linehaul", 1250), ("Fuel Surcharge", 300)]
		)
		real = frappe.has_permission

		def has_permission(doctype=None, ptype="read", doc=None, *args, **kwargs):
			return False if doctype == "Load Order" else real(doctype, ptype, doc, *args, **kwargs)

		with patch.object(frappe, "has_permission", has_permission):
			run = freight_bill.approve_matched([bill["name"]])
		self.assertEqual([s["code"] for s in run["preview"]["skip"]], ["NOT_FOUND"])  # not NOT_MATCHED

	def test_a_later_bill_on_a_hand_entered_total_matches_its_new_charge(self):
		load = self.load("52", charges_=())
		frappe.db.set_value(
			"Load Order", load.name, {"rate_override": 1, "total_buy": 1535, "total_sell": 2100}
		)
		first = self.enter(load, "RF-52", [("Linehaul", 1535)])
		done = freight_bill.approve(first["name"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		frappe.get_doc("Purchase Invoice", done["bill"]["purchase_invoice"]).submit()
		added = charges.add(
			load.name, "_Test FB Detention", carrier_rate=150, billable_to="Carrier", dry_run=False
		)
		if added["approval"] != "Approved":
			self.assertTrue(charges.approve(load.name, added["charge"], dry_run=False)["ok"])
		total_buy = frappe.db.get_value("Load Order", load.name, "total_buy")
		later = self.enter(load, "RF-52b", [("_Test FB Detention", 150)])
		rows = {(r["line_type"], r["check"]) for r in later["lines"]}
		self.assertIn(("Charge", "Matches"), rows, later["lines"])
		if flt(total_buy) <= 1685:  # nothing else left of the typed total
			self.assertNotIn("Linehaul", {r["line_type"] for r in later["lines"]})

	def test_search_shows_every_load_and_payment_past_twenty(self):
		bills = []
		for i in range(21):
			load = self.load(f"PG{i}", charges_=())
			bills.append(self.enter(load, f"RF-PG-{i:02d}", [("Linehaul", 1250), ("Fuel Surcharge", 200)]))
		found = freight_bill.search(query="RF-PG-", view="all", limit=50)["items"]
		self.assertEqual(len(found), 21)
		self.assertTrue(
			all(i["load_number"] for i in found), [i["bill_number"] for i in found if not i["load_number"]]
		)

	def test_the_bill_follows_its_purchase_invoice(self):
		load = self.load("6", charges_=())
		# Due in the future, so ERPNext reads Unpaid (not Overdue) on any site and day.
		bill = self.enter(load, "RF-6", [("Linehaul", 1250), ("Fuel Surcharge", 200)], due_date="2099-12-31")
		done = freight_bill.approve(bill["name"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		invoice = frappe.get_doc("Purchase Invoice", done["bill"]["purchase_invoice"])
		with self.assertRaises(frappe.ValidationError):  # approved: the lines are on the invoice
			doc = frappe.get_doc("Freight Bill", bill["name"])
			doc.lines[0].billed = 1
			doc.save()
		invoice.submit()
		self.assertEqual(freight_bill.get(bill["name"])["status_category"], "Posted")
		self.assertEqual(freight_bill.get(bill["name"])["payment"]["status"], "Unpaid")
		invoice.reload()
		invoice.cancel()
		again = freight_bill.get(bill["name"])
		self.assertEqual((again["status_category"], again["purchase_invoice"]), ("Received", None))

	def test_a_dispute_refuses_a_bill_changed_since_its_preview(self):
		load = self.load("DV1")
		bill = self.enter(load, "DV-1", [("Linehaul", 1300), ("Fuel Surcharge", 200)])
		seen = bill["modified"]
		frappe.db.set_value("Freight Bill", bill["name"], "due_date", "2027-01-30")  # someone else saves it
		got = freight_bill.dispute(bill["name"], "Linehaul over the rate con.", modified=seen, dry_run=False)
		self.assertEqual(got["errors"][0]["code"], "RECORD_CHANGED")
		self.assertEqual(
			freight_bill.category_of(frappe.db.get_value("Freight Bill", bill["name"], "status")), "Received"
		)
		fresh = frappe.db.get_value("Freight Bill", bill["name"], "modified")
		ok = freight_bill.dispute(
			bill["name"], "Linehaul over the rate con.", modified=str(fresh), dry_run=False
		)
		self.assertTrue(ok["ok"], ok["errors"])

	def test_a_dispute_sends_nothing_then_a_corrected_bill_or_accept_as_billed(self):
		load = self.load("7", charges_=())
		bill = self.enter(load, "RF-7", [("Linehaul", 1250), ("Fuel Surcharge", 240)])
		self.assertEqual(freight_bill.dispute(bill["name"], "  ")["errors"][0]["code"], "REASON_REQUIRED")
		dry = freight_bill.dispute(bill["name"], "Fuel is agreed at 200.")
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertIn("Vecto sends nothing", " ".join(dry["preview"]["notifications"]))
		done = freight_bill.dispute(bill["name"], "Fuel is agreed at 200.", dry_run=False)
		self.assertEqual((done["bill"]["status_category"], done["bill"]["pay_amount"]), ("Disputed", 1450))
		self.assertIn("RF-7", done["message"])
		self.assertEqual(
			freight_bill.approve(bill["name"], dry_run=True)["ok"], True
		)  # a disputed bill can be approved
		corrected = freight_bill.resolve(
			bill["name"],
			"corrected",
			lines=[{"charge": "Linehaul", "billed": 1250}, {"charge": "Fuel Surcharge", "billed": 200}],
			carrier_invoice="RF-7-C",
			dry_run=False,
		)
		self.assertTrue(corrected["ok"], corrected["errors"])
		self.assertEqual(
			(
				corrected["bill"]["status_category"],
				corrected["bill"]["audit"],
				corrected["bill"]["carrier_invoice"],
			),
			("Received", "Matches", "RF-7-C"),
		)
		freight_bill.dispute(bill["name"], "Second look.", dry_run=False)
		accepted = freight_bill.resolve(bill["name"], "accept_as_billed", dry_run=False)
		self.assertTrue(accepted["ok"], accepted["errors"])
		self.assertEqual(
			(accepted["bill"]["status_category"], accepted["bill"]["approved"]), ("Approved", 1450)
		)

	def test_approve_matched_approves_only_the_matched_bills(self):
		good = self.enter(self.load("8", charges_=()), "RF-8", [("Linehaul", 1250), ("Fuel Surcharge", 210)])
		bad = self.enter(self.load("9", charges_=()), "RF-9", [("Linehaul", 1250), ("Fuel Surcharge", 300)])
		run = api.approve_matched([good["bill_number"], bad["name"], "FB-NOPE"])
		self.assertTrue(run["ok"], run["errors"])
		self.assertEqual([r["bill"] for r in run["preview"]["approve"]], [good["name"]])
		self.assertEqual(
			{s["bill_number"]: s["code"] for s in run["preview"]["skip"]},
			{bad["bill_number"]: "NOT_MATCHED", "FB-NOPE": "NOT_FOUND"},
		)
		done = api.approve_matched([good["name"], bad["name"]], dry_run=False, idempotency_key="fb-run-1")
		self.assertEqual([(r["bill"], r["ok"]) for r in done["results"]], [(good["name"], True)])
		self.assertEqual(freight_bill.get(bad["name"])["status_category"], "Received")
		self.assertEqual(api.approve_matched([], dry_run=True)["errors"][0]["code"], "NO_BILLS")

	def test_the_to_review_view_and_who_may_do_what(self):
		load = self.load("10", charges_=())
		bill = self.enter(load, "RF-10", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		numbers = [i["bill_number"] for i in freight_bill.search(query="RF-10")["items"]]
		self.assertEqual(numbers, [bill["bill_number"]])
		freight_bill.approve(bill["name"], dry_run=False)
		self.assertEqual(freight_bill.search(query="RF-10")["items"], [])  # approved: out of To Review
		self.assertEqual(len(freight_bill.search(query="RF-10", view="all")["items"]), 1)
		with self.assertRaises(frappe.ValidationError):
			freight_bill.search(sort=[{"field": "secret"}])
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(len(freight_bill.search(query="RF-10", view="all")["items"]), 1)  # Dispatcher reads
		denied = freight_bill.create(self.values(load, "RF-10b", [("Linehaul", 1)]), dry_run=True)
		self.assertEqual(denied["errors"][0]["code"], "NOT_PERMITTED")
		frappe.set_user("Administrator")
		portal = "_test_fb_portal@example.com"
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
			freight_bill.search()
		with self.assertRaises(frappe.PermissionError):
			freight_bill.get(bill["name"])

	@staticmethod
	def net_30(load, terms_carrier):
		"""Net 30 payment terms on the carrier's Supplier."""
		if not frappe.db.exists("Payment Term", "_Test Net 30"):
			frappe.get_doc(
				{
					"doctype": "Payment Term",
					"payment_term_name": "_Test Net 30",
					"invoice_portion": 100,
					"due_date_based_on": "Day(s) after invoice date",
					"credit_days": 30,
				}
			).insert()
		if not frappe.db.exists("Payment Terms Template", "_Test Net 30"):
			frappe.get_doc(
				{
					"doctype": "Payment Terms Template",
					"template_name": "_Test Net 30",
					"terms": [{"payment_term": "_Test Net 30", "invoice_portion": 100, "credit_days": 30}],
				}
			).insert()
		supplier, _created = billing.ensure_supplier(load, terms_carrier)
		frappe.db.set_value("Carrier", terms_carrier, "erpnext_supplier", supplier)
		frappe.db.set_value("Supplier", supplier, "payment_terms", "_Test Net 30")

	def test_the_due_date_comes_from_the_carriers_payment_terms(self):
		terms_carrier = carrier("_Test Carrier FB Terms")
		load = self.load("11", charges_=(), carrier_=terms_carrier)

		def values(invoice):
			return {
				**self.values(load, invoice, [("Linehaul", 1250)]),
				"carrier": terms_carrier,
			}

		first = freight_bill.create(values("RF-11"), dry_run=False)
		self.assertIsNone(first["bill"]["due_date"])  # no terms: left empty
		self.net_30(load, terms_carrier)
		second = freight_bill.create(values("RF-11b"), dry_run=False)
		self.assertEqual(second["bill"]["due_date"], "2027-01-11")  # 12 Dec + 30 days

	# --- plain saves (Desk, REST, the generic tools) ----------------------------------------------------------------
	def test_a_plain_save_corrects_only_what_the_carriers_invoice_says(self):
		load = self.load("PE1", charges_=())
		bill = self.enter(load, "RF-PE1", [("Linehaul", 1300), ("Fuel Surcharge", 200)])
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.carrier_invoice, doc.due_date = "RF-PE1A", "2027-01-31"
		next(
			r for r in doc.lines if r.line_type == "Linehaul"
		).billed = 1250  # a typo in the carrier's figures
		doc.save()
		doc.reload()
		self.assertEqual(
			(doc.carrier_invoice, doc.audit, flt(doc.billed_total)), ("RF-PE1A", "Matches", 1450)
		)

		def refused(change):
			fresh = frappe.get_doc("Freight Bill", bill["name"])
			change(fresh)
			with self.assertRaises(freight_bill.FreightBillError):
				fresh.save()

		refused(lambda d: setattr(d, "pay_amount", 10))
		refused(lambda d: setattr(d, "dispute_reason", "Typed in Desk"))
		refused(
			lambda d: setattr(d, "status", freight_bill.default_status("Disputed"))
		)  # Dispute records why
		refused(
			lambda d: d.append(
				"lines", {"line_type": "Charge", "accessorial": "_Test FB Lumper", "billed": 5}
			)
		)
		refused(lambda d: setattr(d.lines[0], "approved", 1))
		refused(lambda d: setattr(d.lines[0], "line_type", "Fuel Surcharge"))
		refused(lambda d: setattr(d.lines[0], "approved", 1))  # still refused with nothing else changed
		other = self.load("PE2", charges_=())
		refused(lambda d: setattr(d, "load_order", other.name))  # another load: enter a new bill

	def test_a_plain_save_keeps_vectos_results_and_corrects_below_the_approved_amount(self):
		load = self.load("PE5", charges_=())
		bill = self.enter(
			load, "RF-PE5", [("Linehaul", 1250), ("Fuel Surcharge", 200), ("_Test FB Detention", 150)]
		)
		doc = frappe.get_doc("Freight Bill", bill["name"])
		detention = next(r for r in doc.lines if r.accessorial == "_Test FB Detention")
		detention.billed, detention.check = (
			0,
			"Missing From Bill",
		)  # an unagreed charge "removed" by its check
		doc.audit = "Matches"
		doc.save()
		doc.reload()
		self.assertTrue(any(r.accessorial == "_Test FB Detention" for r in doc.lines))  # the line stays
		self.assertEqual(doc.audit, "Not Agreed")
		linehaul = next(r for r in doc.lines if r.line_type == "Linehaul")
		self.assertEqual(flt(linehaul.approved), 1250)
		linehaul.billed = (
			1200  # below what Approve started at: Approve starts again from the corrected amount
		)
		doc.save()
		self.assertEqual(flt(frappe.db.get_value("Freight Bill Line", linehaul.name, "approved")), 1200)
		approved = freight_bill.approve(
			bill["name"], [{"line": detention.name, "decision": "Cut"}], dry_run=False
		)
		self.assertTrue(approved["ok"], approved["errors"])
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.audit = "Matches"
		doc.lines[0].currency = "EUR"
		doc.save()  # an approved bill keeps its audit and line currency
		doc.reload()
		self.assertEqual((doc.audit, doc.lines[0].currency), (approved["bill"]["audit"], "USD"))

	def test_a_plain_save_moves_an_approved_bill_between_approved_statuses(self):
		self._drop_statuses("_Test FB Approved Two")
		self.addCleanup(self._drop_statuses, "_Test FB Approved Two")
		added = freight_bill_status.save(
			None, {"status_name": "_Test FB Approved Two", "category": "Approved"}, dry_run=False
		)
		self.assertTrue(added["ok"], added["errors"])
		bill = self.enter(
			self.load("PE6", charges_=()), "RF-PE6", [("Linehaul", 1250), ("Fuel Surcharge", 200)]
		)
		self.assertTrue(freight_bill.approve(bill["name"], dry_run=False)["ok"])
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.status = "_Test FB Approved Two"
		doc.save()  # the same category: a rename of its state, not a new one
		doc.status = freight_bill.default_status("Received")
		with self.assertRaises(freight_bill.FreightBillError):
			doc.save()  # back to Received only by cancelling its invoice in ERPNext

	def test_a_plain_save_cancels_an_open_bill_and_reopens_it(self):
		load = self.load("PE3", charges_=())
		bill = self.enter(load, "RF-PE3", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.status = freight_bill.default_status("Cancelled")
		doc.save()
		doc.carrier_invoice = "RF-PE3X"
		with self.assertRaises(freight_bill.FreightBillError):
			doc.save()  # a cancelled bill is only reopened
		frappe.db.set_value("Load Order", load.name, "buy_rate", 1300)  # the load changes after cancelling
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.save()  # e.g. a new PDF: a cancelled bill keeps its audit
		self.assertEqual(frappe.db.get_value("Freight Bill", bill["name"], "audit"), "Matches")
		doc = frappe.get_doc("Freight Bill", bill["name"])
		doc.status = freight_bill.default_status("Received")
		doc.save()
		self.assertEqual(freight_bill.category_of(doc.status), "Received")

	def test_dispute_and_resolve_still_change_what_a_plain_save_cant(self):
		load = self.load("PE4", charges_=())
		bill = self.enter(load, "RF-PE4", [("Linehaul", 1300), ("Fuel Surcharge", 200)])
		disputed = freight_bill.dispute(bill["name"], "Linehaul over the rate con.", 1450, dry_run=False)
		self.assertTrue(disputed["ok"], disputed["errors"])
		doc = frappe.get_doc("Freight Bill", bill["name"])
		next(
			r for r in doc.lines if r.line_type == "Linehaul"
		).billed = 1000  # below the 1,450 we said we'd pay
		with self.assertRaises(freight_bill.FreightBillError):
			doc.save()  # a disputed bill's figures change through Record Corrected Bill
		lines = [{"charge": "Linehaul", "billed": 1250}, {"charge": "Fuel Surcharge", "billed": 200}]
		fixed = freight_bill.resolve(bill["name"], "corrected", lines=lines, dry_run=False)
		self.assertTrue(fixed["ok"], fixed["errors"])
		self.assertEqual(fixed["bill"]["audit"], "Matches")

	# --- Settings: Freight Bill Statuses ---------------------------------------------------------------------------
	def _drop_statuses(self, *names):
		for name in names:
			if frappe.db.exists("Freight Bill Status", name):
				frappe.db.delete("Freight Bill Status", name)

	def test_freight_bill_statuses_list_by_category_with_their_bills(self):
		load = self.load("ST1")
		bill = self.enter(load, "RF-ST1", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		data = freight_bill_status.statuses()
		cats = [r["category"] for r in data["statuses"]]
		self.assertEqual(cats, sorted(cats, key=data["categories"].index))
		self.assertEqual(data["categories"], list(freight_bill.CATEGORIES))
		row = next(r for r in data["statuses"] if r["name"] == bill["status"])
		self.assertGreaterEqual(row["bills"], 1)
		self.assertTrue(row["in_use"] and data["can_edit"])

	def test_a_renamed_freight_bill_status_moves_its_bills_and_keeps_its_category_in_use(self):
		self._drop_statuses("_Test FB Held", "_Test FB On Hold")
		self.addCleanup(self._drop_statuses, "_Test FB Held", "_Test FB On Hold")
		dry = freight_bill_status.save(
			None, {"status_name": "_Test FB Held", "category": "Received", "color": "Orange"}
		)
		shown = {c["field"]: c["to"] for c in dry["preview"]["changes"]}
		self.assertEqual(
			(shown["added"], shown["category"], shown["color"]), ("_Test FB Held", "Received", "Orange")
		)
		added = freight_bill_status.save(
			None, {"status_name": "_Test FB Held", "category": "Received", "color": "Orange"}, dry_run=False
		)
		self.assertTrue(added["ok"], added["errors"])
		load = self.load("ST2")
		bill = self.enter(load, "RF-ST2", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		frappe.db.set_value("Freight Bill", bill["name"], "status", "_Test FB Held")
		moved = freight_bill_status.save("_Test FB Held", {"category": "Approved"})
		self.assertEqual(moved["errors"][0]["code"], "CATEGORY_IN_USE")
		dry = freight_bill_status.save("_Test FB Held", {"status_name": "_Test FB On Hold"})
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertEqual(dry["preview"]["notifications"], ["1 freight bills move to the new name."])
		self.assertTrue(frappe.db.exists("Freight Bill Status", "_Test FB Held"))  # a dry run renames nothing
		done = freight_bill_status.save("_Test FB Held", {"status_name": "_Test FB On Hold"}, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(frappe.db.get_value("Freight Bill", bill["name"], "status"), "_Test FB On Hold")

	def test_statuses_are_renamed_never_merged(self):
		# A second active Received status, so the category keeps one: only the merge rule can refuse this.
		self._drop_statuses("_Test FB Merge")
		self.addCleanup(self._drop_statuses, "_Test FB Merge")
		added = freight_bill_status.save(
			None, {"status_name": "_Test FB Merge", "category": "Received"}, dry_run=False
		)
		self.assertTrue(added["ok"], added["errors"])
		bill = self.enter(self.load("MG1"), "RF-MG1", [("Linehaul", 1250), ("Fuel Surcharge", 200)])
		frappe.db.set_value("Freight Bill", bill["name"], "status", "_Test FB Merge")
		approved = freight_bill.default_status("Approved")
		with self.assertRaises(frappe.ValidationError):
			frappe.rename_doc("Freight Bill Status", "_Test FB Merge", approved, merge=True)
		self.assertEqual(frappe.db.get_value("Freight Bill", bill["name"], "status"), "_Test FB Merge")
		self._drop_load_status("_Test LS Merge")
		self.addCleanup(self._drop_load_status, "_Test LS Merge")
		frappe.get_doc(
			{"doctype": "Load Status", "status_name": "_Test LS Merge", "category": "Draft", "sequence": 999}
		).insert()
		other = frappe.get_all(
			"Load Status", filters={"category": "Delivered", "is_active": 1}, pluck="name"
		)[0]
		with self.assertRaises(frappe.ValidationError):
			frappe.rename_doc("Load Status", "_Test LS Merge", other, merge=True)
		self.assertTrue(frappe.db.exists("Load Status", "_Test LS Merge"))

	@staticmethod
	def _drop_load_status(name):
		if frappe.db.exists("Load Status", name):
			frappe.db.delete("Load Status", name)

	def test_a_categorys_last_active_freight_bill_status_stays_on_in_desk_too(self):
		names = frappe.get_all("Freight Bill Status", filters={"category": "Disputed"}, pluck="name")
		active = dict(
			frappe.get_all(
				"Freight Bill Status",
				filters={"name": ["in", names]},
				fields=["name", "is_active"],
				as_list=True,
			)
		)
		self.addCleanup(
			lambda: [frappe.db.set_value("Freight Bill Status", n, "is_active", a) for n, a in active.items()]
		)
		for n in names[1:]:
			frappe.db.set_value(
				"Freight Bill Status", n, "is_active", 0
			)  # names[0] is the category's only active one
		frappe.db.set_value("Freight Bill Status", names[0], "is_active", 1)
		doc = frappe.get_doc("Freight Bill Status", names[0])
		doc.is_active = 0
		doc.is_default_for_category = 0
		with self.assertRaises(frappe.ValidationError):
			doc.save()  # a plain save, as Desk and REST do
		off = freight_bill_status.save(names[0], {"is_active": 0, "is_default_for_category": 0})
		self.assertEqual(off["errors"][0]["code"], "VALIDATION")

	def test_freight_bill_statuses_reorder_within_a_category_and_only_settings_managers_change_them(self):
		rows = freight_bill_status.statuses()["statuses"]
		names = [r["name"] for r in rows]
		self.assertEqual(freight_bill_status.reorder(names)["errors"][0]["code"], "NO_CHANGE")
		self.assertEqual(freight_bill_status.reorder(names[1:])["errors"][0]["code"], "INVALID_ORDER")
		frappe.set_user(user_with("TMS Finance"))
		readonly = freight_bill_status.statuses()
		self.assertFalse(readonly["can_edit"])
		# Site-wide counts go only to those who change statuses: nothing about bills this user may not see.
		self.assertTrue(all(r["bills"] is None and not r["in_use"] for r in readonly["statuses"]))
		self.assertEqual(freight_bill_status.reorder(names)["errors"][0]["code"], "NOT_PERMITTED")
		self.assertEqual(
			freight_bill_status.save(None, {"status_name": "_Test FB X", "category": "Received"})["errors"][
				0
			]["code"],
			"NOT_PERMITTED",
		)
		frappe.set_user(website_user())
		with self.assertRaises(frappe.PermissionError):
			freight_bill_status.statuses()

	def tax_template(self, rates=(9, 9)) -> str:
		company = ensure_company()
		parent = frappe.db.get_value(
			"Account", {"company": company, "account_name": "Duties and Taxes", "is_group": 1}
		)
		heads = []
		for i, _rate in enumerate(rates):
			name = f"_Test FB Tax {i}"
			account = frappe.db.get_value("Account", {"company": company, "account_name": name})
			if not account:
				account = (
					frappe.get_doc(
						{
							"doctype": "Account",
							"account_name": name,
							"company": company,
							"parent_account": parent,
							"account_type": "Tax",
						}
					)
					.insert(ignore_permissions=True)
					.name
				)
			heads.append(account)
		title = "_Test FB Purchase Tax"
		existing = frappe.db.get_value(
			"Purchase Taxes and Charges Template", {"title": title, "company": company}
		)
		if existing:
			frappe.delete_doc("Purchase Taxes and Charges Template", existing, force=True)
		return (
			frappe.get_doc(
				{
					"doctype": "Purchase Taxes and Charges Template",
					"title": title,
					"company": company,
					"is_default": 1,
					"taxes": [
						{
							"charge_type": "On Net Total",
							"account_head": head,
							"description": head,
							"rate": rate,
							"category": "Total",
							"add_deduct_tax": "Add",
						}
						for head, rate in zip(heads, rates, strict=True)
					],
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def test_a_plain_insert_cant_set_what_approve_pays_or_its_number(self):
		load = self.load("R1", charges_=())
		doc = frappe.get_doc(
			{
				"doctype": "Freight Bill",
				"bill_number": "FB-9999",
				"carrier": self.carrier,
				"load_order": load.name,
				"currency": load.currency,  # the site default may be another
				"carrier_invoice": "RF-R1",
				"bill_date": "2026-12-12",
				"lines": [
					{
						"line_type": "Linehaul",
						"billed": 1250,
						"check": "Matches",
						"approved": 1,
						"decision": "Cut",
					}
				],
			}
		).insert()
		row = next(r for r in doc.lines if r.line_type == "Linehaul")
		self.assertEqual((row.check, flt(row.approved), row.decision), ("Matches", 1250, None))
		self.assertNotEqual(doc.bill_number, "FB-9999")
		disputed = frappe.get_doc(
			{
				"doctype": "Freight Bill",
				"carrier": self.carrier,
				"load_order": load.name,
				"currency": load.currency,  # the site default may be another
				"carrier_invoice": "RF-R1b",
				"bill_date": "2026-12-12",
				"status": freight_bill.default_status("Disputed"),
				"lines": [{"line_type": "Linehaul", "billed": 1250}],
			}
		)
		self.assertRaisesRegex(frappe.ValidationError, "starts Received", disputed.insert)

	def test_a_default_approved_amount_follows_a_new_agreed_amount(self):
		load = self.load("R2", charges_=())
		bill = self.enter(load, "RF-R2", [("Linehaul", 1300), ("Fuel Surcharge", 200)])
		line = self.by_charge(bill)["Linehaul"]
		self.assertEqual((line["check"], line["approved"]), ("Over Agreed", 1250))
		frappe.db.set_value("Load Order", load.name, "buy_rate", 1300)
		doc = frappe.get_doc("Load Order", load.name)
		doc.flags.via_tender = True
		doc.save()
		frappe.get_doc("Freight Bill", bill["name"]).save()  # audited again
		line = self.by_charge(freight_bill.get(bill["name"]))["Linehaul"]
		self.assertEqual((line["check"], line["approved"]), ("Matches", 1300))

	def test_the_bills_tax_goes_on_its_purchase_invoice_and_holds_at_submit(self):
		template = self.tax_template()
		self.addCleanup(
			frappe.db.set_value, "Purchase Taxes and Charges Template", template, "is_default", 0
		)  # other tests' load invoices stay untaxed
		load = self.load("R3", charges_=())
		bad = freight_bill.create(self.values(load, "RF-R3", [("Linehaul", 1250)], tax="-1"), dry_run=True)
		self.assertEqual(bad["errors"][0]["code"], "INVALID_VALUE")
		bill = self.enter(load, "RF-R3", [("Linehaul", 1250), ("Fuel Surcharge", 200)], tax=90)
		self.assertEqual((bill["tax"], bill["payable"]), (90, 1540))
		preview = api.approve(bill["name"])
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertEqual(preview["bill"]["payable"], 1540)
		stale = api.approve(bill["name"], expected=1450)  # the amount before tax isn't what the invoice pays
		self.assertEqual(stale["errors"][0]["code"], "RECORD_CHANGED")
		done = api.approve(
			bill["name"],
			modified=freight_bill.get(bill["name"])["modified"],  # the bill as stored, as the page sends it
			expected=preview["bill"]["payable"],
			dry_run=False,
			idempotency_key="fb-tax-r3",
		)
		self.assertTrue(done["ok"], done["errors"])
		invoice = frappe.get_doc("Purchase Invoice", done["bill"]["purchase_invoice"])
		self.assertEqual(invoice.taxes_and_charges, template)
		self.assertEqual(
			[flt(t.tax_amount) for t in invoice.taxes], [45, 45]
		)  # split by the template's rates
		self.assertEqual((flt(invoice.net_total), flt(invoice.grand_total)), (1450, 1540))
		self.assertTrue(invoice.disable_rounded_total)  # pays 1,540 to the cent
		invoice.taxes[0].tax_amount = 60
		invoice.save()
		self.assertRaisesRegex(frappe.ValidationError, "with 90", invoice.submit)
		invoice.reload()
		invoice.taxes[0].tax_amount = 45
		invoice.append(
			"taxes",
			{
				"charge_type": "Actual",
				"category": "Total",
				"add_deduct_tax": "Deduct",
				"account_head": invoice.taxes[0].account_head,
				"description": "Less",
				"tax_amount": 100,
			},
		)
		invoice.save()
		self.assertRaisesRegex(frappe.ValidationError, "deduction", invoice.submit)
		# A withholding row ERPNext cleared when TDS was turned off deducts nothing: it isn't a typed deduction.
		cleared = frappe._dict(add_deduct_tax="Deduct", tax_amount=0, tax_amount_after_discount_amount=0)
		self.assertFalse(billing.posted_tax(cleared))
		# Withholding: a deduction to the withholding category's account, on an invoice that applies it, isn't typed in.
		category = "_Test FB TDS"
		if not frappe.db.exists("Tax Withholding Category", category):
			frappe.get_doc(
				{
					"doctype": "Tax Withholding Category",
					"name": category,
					"category_name": category,
					"accounts": [{"company": invoice.company, "account": invoice.taxes[0].account_head}],
					"rates": [
						{"tax_withholding_rate": 1, "from_date": "2026-01-01", "to_date": "2027-12-31"}
					],
				}
			).insert(ignore_permissions=True)
		invoice.reload()
		invoice.apply_tds = 1
		invoice.items[0].tax_withholding_category = category
		self.assertEqual(freight_bill._withholding_accounts(invoice), {invoice.taxes[0].account_head})
		invoice.override_tax_withholding_entries = 1  # amounts typed over ERPNext's
		self.assertEqual(freight_bill._withholding_accounts(invoice), set())
		doc = frappe.get_doc("Freight Bill", bill["name"])
		self.assertIn("plus", freight_bill.dispute_message(doc, frappe.get_doc("Load Order", load.name)))

	def test_tax_follows_the_templates_own_amounts(self):
		"""10% on the net total, then 10% on that row: ERPNext charges 10 and 1 on 100, so 11 tax posts 10 and 1."""
		template = self.tax_template()
		self.addCleanup(frappe.db.set_value, "Purchase Taxes and Charges Template", template, "is_default", 0)
		doc = frappe.get_doc("Purchase Taxes and Charges Template", template)
		doc.taxes[0].rate = 10
		doc.taxes[1].update({"rate": 10, "charge_type": "On Previous Row Amount", "row_id": "1"})
		doc.save()
		load = self.load("R7", charges_=())
		bill = self.enter(load, "RF-R7", [("Linehaul", 1250), ("Fuel Surcharge", 200)], tax=159.5)
		done = freight_bill.approve(bill["name"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		invoice = frappe.get_doc("Purchase Invoice", done["bill"]["purchase_invoice"])
		self.assertEqual([flt(t.tax_amount) for t in invoice.taxes], [145, 14.5])

	def test_an_invoice_must_pay_the_approved_amount_and_old_bills_get_their_tax(self):
		from vecto.patches.v0_2 import freight_bill_payable

		template = self.tax_template()
		self.addCleanup(frappe.db.set_value, "Purchase Taxes and Charges Template", template, "is_default", 0)
		load = self.load("R6", charges_=())
		bill = self.enter(load, "RF-R6", [("Linehaul", 1250), ("Fuel Surcharge", 200)], tax=10.3)
		done = freight_bill.approve(bill["name"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		invoice = frappe.get_doc("Purchase Invoice", done["bill"]["purchase_invoice"])
		invoice.disable_rounded_total = 0
		invoice.rounded_total = 1460  # rounded to the unit, as a currency such as INR rounds
		self.assertRaisesRegex(
			frappe.ValidationError, "to pay 1460.3", freight_bill.check_purchase_invoice, invoice
		)
		invoice.rounded_total = invoice.grand_total
		invoice.write_off_amount = 100  # less paid than approved
		self.assertRaisesRegex(
			frappe.ValidationError, "write-off", freight_bill.check_purchase_invoice, invoice
		)
		frappe.db.set_value("Freight Bill", bill["name"], {"tax": 0, "payable_total": 0})
		frappe.db.set_value(
			"Purchase Invoice", invoice.name, "disable_rounded_total", 0
		)  # made before this change
		freight_bill_payable.execute()  # a bill from before the tax field: its invoice's taxes
		self.assertEqual(frappe.db.get_value("Purchase Invoice", invoice.name, "disable_rounded_total"), 1)
		self.assertEqual(
			[flt(v) for v in frappe.db.get_value("Freight Bill", bill["name"], ["tax", "payable_total"])],
			[10.3, 1460.3],
		)

	def test_a_tax_counts_as_posted_after_an_invoice_discount(self):
		row = frappe._dict(tax_amount=90, tax_amount_after_discount_amount=81)
		self.assertEqual(billing.posted_tax(row), 81)
		row.tax_amount_after_discount_amount = 0  # the discount took it to 0: not the amount before it
		self.assertEqual(billing.posted_tax(row), 0)
		row.tax_amount_after_discount_amount = None  # a row from before ERPNext kept it
		self.assertEqual(billing.posted_tax(row), 90)

	def test_the_template_erpnext_picked_without_a_date_isnt_used(self):
		from unittest.mock import patch

		template = self.tax_template()
		frappe.db.set_value("Purchase Taxes and Charges Template", template, "is_default", 0)
		self.addCleanup(frappe.db.set_value, "Purchase Taxes and Charges Template", template, "is_default", 0)
		doc = frappe._dict(
			supplier=frappe.db.get_value("Supplier", {}, "name"),
			company=ensure_company(),
			posting_date="2026-12-27",
			taxes_and_charges=template,  # set up from an expired or future Tax Rule
		)
		with patch(
			"erpnext.accounts.party.set_taxes", return_value=None
		):  # none applies on the invoice's date
			self.assertIsNone(billing.purchase_tax_template(doc))

	def test_tax_without_a_purchase_tax_template_is_refused(self):
		from unittest.mock import patch

		load = self.load("R4", charges_=())
		bill = self.enter(load, "RF-R4", [("Linehaul", 1250), ("Fuel Surcharge", 200)], tax=10)
		with patch.object(billing, "purchase_tax_template", return_value=None):
			refused = freight_bill.approve(bill["name"], dry_run=True)
		self.assertEqual(refused["errors"][0]["code"], "TAX_SETUP")

	def test_search_doesnt_find_a_bill_by_a_load_number_the_user_cant_read(self):
		from unittest.mock import patch

		load = self.load("R5", charges_=())
		self.enter(load, "RF-R5", [("Linehaul", 1250)])
		self.assertEqual(len(freight_bill.search(query=load.load_number, view="all")["items"]), 1)
		real = frappe.get_list

		def get_list(doctype, *args, **kwargs):
			if doctype == "Load Order" and not kwargs.get("ignore_permissions"):
				return []  # say, a User Permission on other loads (frappe.get_all reads past it)
			return real(doctype, *args, **kwargs)

		with patch.object(frappe, "get_list", get_list):
			self.assertEqual(freight_bill.search(query=load.load_number, view="all")["items"], [])
