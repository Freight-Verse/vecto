# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from vecto.api.v1.loads import tender_load
from vecto.services.status import category_of
from vecto.tasks import expire_pending_tenders
from vecto.tests.test_load_lifecycle import ensure


class TestPhase2LoadDispatch(FrappeTestCase):
	def setUp(self):
		self.shipper = self._ensure("Shipper", "_Test Shipper P2", {"shipper_name": "_Test Shipper P2"})
		self.origin = self._ensure(
			"TMS Location",
			"_Test Origin P2",
			{
				"location_name": "_Test Origin P2",
				"location_type": "Warehouse",
				"city": "Chicago",
				"state": "IL",
			},
		)
		self.destination = self._ensure(
			"TMS Location",
			"_Test Dest P2",
			{"location_name": "_Test Dest P2", "location_type": "Customer", "city": "Dallas", "state": "TX"},
		)
		self.carrier = self._ensure(
			"Carrier",
			"_Test Carrier P2",
			{"carrier_name": "_Test Carrier P2", "status": "Active"},
		)
		from vecto.tests.test_tendering import make_compliant

		make_compliant(self.carrier.name)  # tendering needs a compliant carrier (brief 0022)

	def _ensure(self, doctype, title, values):
		return ensure(doctype, title, values)

	def _make_load(self, with_stop=True, **kwargs):
		payload = {
			"doctype": "Load Order",
			"shipper": self.shipper.name,
			"origin": self.origin.name,
			"destination": self.destination.name,
			"load_type": "FTL",
			"sell_rate": 1000,
			"buy_rate": 800,
			"fsc_sell": 50,
			"fsc_buy": 40,
		}
		payload.update(kwargs)
		if with_stop:
			payload["stops"] = [
				{
					"sequence": 1,
					"stop_type": "Pickup",
					"location": self.origin.name,
				}
			]
		return frappe.get_doc(payload).insert(ignore_permissions=True)

	def test_totals_and_status_log_on_create(self):
		load = self._make_load()
		self.assertEqual(category_of(load.status), "Draft")
		self.assertEqual(load.total_sell, 1050)
		self.assertEqual(load.total_buy, 840)
		self.assertEqual(load.margin, 210)
		self.assertTrue(load.status_log)
		self.assertEqual(load.status_log[0].status, load.status)

	def test_load_order_is_not_submittable(self):
		self.assertFalse(frappe.get_meta("Load Order").is_submittable)  # ADR-0009

	def test_creating_a_load_does_not_create_a_tender(self):
		load = self._make_load()
		self.assertFalse(frappe.db.exists("Tender", {"load_order": load.name}))

	def test_tender_load_then_accept(self):
		load = self._make_load()
		preview = tender_load(load.name, self.carrier.name, offered_rate=750)
		self.assertTrue(preview["ok"] and preview["dry_run"], preview["errors"])
		self.assertFalse(frappe.db.exists("Tender", {"load_order": load.name}))
		no_key = tender_load(load.name, self.carrier.name, offered_rate=750, dry_run=False)
		self.assertEqual(no_key["errors"][0]["code"], "IDEMPOTENCY_KEY_REQUIRED")

		key = frappe.generate_hash()
		result = tender_load(
			load.name, self.carrier.name, offered_rate=750, dry_run=False, idempotency_key=key
		)
		self.assertTrue(frappe.db.exists("Tender", result["tender"]))
		self.assertEqual(category_of(frappe.db.get_value("Load Order", load.name, "status")), "Tendering")

		from vecto.services import tendering

		accepted = tendering.respond(result["tender"], "accept", dry_run=False)
		self.assertTrue(accepted["ok"], accepted["errors"])

		load.reload()
		self.assertEqual(category_of(load.status), "Covered")
		self.assertEqual(load.assigned_carrier, self.carrier.name)
		self.assertTrue(any(row.status == load.status for row in load.status_log))

	def test_expire_pending_tenders(self):
		load = self._make_load()
		tender = frappe.get_doc(
			{
				"doctype": "Tender",
				"load_order": load.name,
				"carrier": self.carrier.name,
				"status": "Pending",
			}
		).insert(ignore_permissions=True)
		# Past its expiry (a plain insert can't set one in the past)
		frappe.db.set_value("Tender", tender.name, "expiry_datetime", add_to_date(now_datetime(), hours=-1))

		expire_pending_tenders()
		self.assertEqual(frappe.db.get_value("Tender", tender.name, "status"), "Expired")

	def test_trip_total_miles(self):
		driver = self._ensure(
			"TMS Driver",
			"_Test Driver P2",
			{"driver_name": "_Test Driver P2", "carrier": self.carrier.name, "status": "Active"},
		)
		vehicle = self._ensure(
			"TMS Vehicle",
			"P2-TEST-1",
			{"plate_number": "P2-TEST-1", "carrier": self.carrier.name, "status": "Active"},
		)
		load = self._make_load()
		trip = frappe.get_doc(
			{
				"doctype": "Trip",
				"driver": driver.name,
				"vehicle": vehicle.name,
				"trip_date": now_datetime().date(),
				"loads": [
					{"sequence": 1, "load_order": load.name, "miles": 10},
					{"sequence": 2, "load_order": load.name, "miles": 15},
				],
			}
		).insert(ignore_permissions=True)
		self.assertEqual(trip.total_miles, 25)
