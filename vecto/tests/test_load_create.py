# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""vecto.api.load.create (brief 0016): allow-list, checks, stops, Draft status, dry run, permissions."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import load as load_api
from vecto.services.load_edit import create_load
from vecto.services.status import category_of
from vecto.tests.test_load_lifecycle import ensure


class TestLoadCreate(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.shipper = ensure("Shipper", "_Test Shipper LC", {"shipper_name": "_Test Shipper LC"}).name
		cls.origin = ensure(
			"TMS Location",
			"_Test Origin LC",
			{"location_name": "_Test Origin LC", "location_type": "Warehouse"},
		).name
		cls.dest = ensure(
			"TMS Location", "_Test Dest LC", {"location_name": "_Test Dest LC", "location_type": "Customer"}
		).name

	def tearDown(self):
		frappe.set_user("Administrator")

	def base(self, **over):
		return {"shipper": self.shipper, "origin": self.origin, "destination": self.dest, **over}

	def test_dry_run_previews_without_using_a_number(self):
		before = frappe.db.count("Load Order")
		result = create_load(self.base(po_number="_TLCR-1"))
		self.assertTrue(result["ok"] and result["dry_run"], result["errors"])
		self.assertIn(("po_number", "_TLCR-1"), [(c["field"], c["to"]) for c in result["preview"]["changes"]])
		self.assertEqual(frappe.db.count("Load Order"), before)
		self.assertIsNone(result["load_number"])

	def test_creates_a_draft_with_pickup_and_delivery_stops(self):
		result = create_load(
			self.base(
				load_type="LTL",
				pickup_date="2026-12-20",
				delivery_date="2026-12-22",
				weight="40000",
				sell_rate=1950,
			),
			dry_run=False,
		)
		self.assertTrue(result["ok"], result["errors"])
		doc = frappe.get_doc("Load Order", result["load"])
		self.assertEqual(doc.load_number, result["load_number"])
		self.assertEqual(category_of(doc.status), "Draft")
		self.assertEqual(
			[(s.stop_type, s.location) for s in doc.stops], [("Pickup", self.origin), ("Delivery", self.dest)]
		)
		self.assertEqual((doc.origin, doc.destination, doc.load_type), (self.origin, self.dest, "LTL"))
		self.assertEqual(float(doc.weight), 40000)
		self.assertEqual(float(doc.sell_rate), 1950)

	def test_field_errors(self):
		result = create_load(
			{
				"shipper": "",
				"origin": "_no such location",
				"load_type": "Boat",
				"weight": "40k",
				"pickup_date": "2026-12-18",
				"delivery_date": "2026-12-17",
				"status": "Delivered",
			}
		)
		self.assertEqual(
			{(e["code"], e["field"]) for e in result["errors"]},
			{
				("FIELD_NOT_EDITABLE", "status"),
				("REQUIRED", "shipper"),
				("LINK_NOT_FOUND", "origin"),
				("REQUIRED", "destination"),
				("INVALID_OPTION", "load_type"),
				("INVALID_NUMBER", "weight"),
				("DELIVERY_BEFORE_PICKUP", "delivery_date"),
			},
		)

	def test_messages_call_the_shipper_customer(self):
		errors = {e["field"]: e["message"] for e in create_load({})["errors"]}
		self.assertEqual(errors["shipper"], "Customer is required.")

	def test_permission_denied(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			create_load(self.base())

	def test_api_commit_needs_a_key_and_replays(self):
		args = {**self.base(po_number="_TLCR-K"), "dry_run": False}
		self.assertEqual(load_api.create(**args)["errors"][0]["code"], "IDEMPOTENCY_KEY_REQUIRED")
		first = load_api.create(**args, idempotency_key="tlcr-k")
		again = load_api.create(**args, idempotency_key="tlcr-k")
		self.assertTrue(first["ok"], first["errors"])
		self.assertTrue(again["replayed"])
		self.assertEqual(again["load"], first["load"])
		self.assertEqual(frappe.db.count("Load Order", {"po_number": "_TLCR-K"}), 1)
