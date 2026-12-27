# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""What's missing on each load (brief 0032)."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_to_date, get_system_timezone, now_datetime, nowdate

from vecto.exceptions import VectoError
from vecto.services import load_missing
from vecto.services.load import resolve_loads
from vecto.services.status import default_status
from vecto.services.time_zones import to_local, to_system
from vecto.tests.test_load_lifecycle import ensure, make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_tendering import carrier


def stops(*specs):
	"""Stops from (type, location, extra) tuples, in order."""
	return [
		{"sequence": i + 1, "stop_type": t, "location": loc, **extra}
		for i, (t, loc, extra) in enumerate(specs)
	]


class TestLoadMissing(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		self.origin = make_load().origin  # makes the test locations
		self.dest = frappe.db.get_value("TMS Location", {"location_name": "_Test Dest LC"}, "name")
		self.soon = add_to_date(now_datetime(), days=1)

	def load(self, category: str, stop_specs=None, **values):
		"""A load in `category`, with its fields set directly: the checks only read."""
		specs = stop_specs or [("Pickup", self.origin, {"scheduled_datetime": self.soon})]
		# Actual times are set directly too: a save records them only from Dispatched on, never in the future.
		actual = ("actual_datetime", "actual_departure")
		plain = [
			(kind, where, {k: v for k, v in extra.items() if k not in actual}) for kind, where, extra in specs
		]
		doc = make_load(stops=stops(*plain), equipment_type=None)
		fields = {"status": default_status(category), "sell_rate": 2000, **values}
		frappe.db.set_value("Load Order", doc.name, fields)
		for row, (_kind, _where, extra) in zip(doc.stops, specs, strict=True):
			times = {k: v for k, v in extra.items() if k in actual}
			if times:
				frappe.db.set_value("Load Stop Detail", row.name, times)
		return doc

	def codes(self, doc) -> list[str]:
		return [i["code"] for i in load_missing.missing(doc.name)["items"]]

	def test_planning_lists_what_tendering_needs_danger_first(self):
		equipment = ensure("Equipment Type", "_Test Van LM", {"equipment_name": "_Test Van LM"}).name
		doc = self.load("Planning", [("Pickup", self.origin, {})], shipper=None, sell_rate=0)
		result = load_missing.missing(doc.name)
		self.assertEqual((result["category"], result["next_category"]), ("Planning", "Tendering"))
		self.assertEqual(
			[i["code"] for i in result["items"]],
			["NO_SHIPPER", "NO_DELIVERY", "STOP_NOT_TIMED", "NO_EQUIPMENT", "NO_SELL_RATE"],
		)
		self.assertEqual(
			result["items"][0]["fix"], {"tab": "details", "action": None, "carrier": None, "stop": None}
		)
		self.assertEqual(result["items"][0]["detail"], "Needed for Tendering")
		self.assertIn("Stop 1 (Pickup) has no time or window", [i["message"] for i in result["items"]])
		# Fixed one by one, the items go away
		frappe.db.set_value("Load Order", doc.name, "equipment_type", equipment)
		self.assertNotIn("NO_EQUIPMENT", self.codes(doc))

	def test_tendering_without_a_carrier_or_an_open_tender(self):
		doc = self.load("Tendering")
		self.assertEqual(self.codes(doc), ["NO_CARRIER", "NO_OPEN_TENDER"])
		self.assertEqual(load_missing.missing(doc.name)["items"][0]["fix"]["action"], "tender")

	def test_covered_insurance_that_ends_before_delivery(self):
		name = carrier("_Test Carrier LM Ins")
		frappe.db.set_value("Carrier", name, "cargo_insurance_expiry", add_days(nowdate(), 5))
		delivery = add_to_date(now_datetime(), days=10)
		doc = self.load(
			"Covered",
			[
				("Pickup", self.origin, {"scheduled_datetime": self.soon}),
				("Delivery", self.dest, {"scheduled_datetime": delivery}),
			],
			assigned_carrier=name,
			buy_rate=1500,
		)
		(item,) = load_missing.missing(doc.name)["items"]
		self.assertEqual((item["code"], item["severity"]), ("INSURANCE_ENDS_BEFORE_DELIVERY", "danger"))
		self.assertEqual(item["fix"], {"tab": "tender", "action": "carrier", "carrier": name, "stop": None})
		self.assertTrue(item["detail"].startswith("_Test Carrier LM Ins · delivery "))
		self.assertIn("_Test Carrier LM Ins's cargo insurance ends on", item["message"])
		# Ending after delivery is fine
		frappe.db.set_value("Carrier", name, "cargo_insurance_expiry", add_days(nowdate(), 20))
		self.assertEqual(self.codes(doc), [])

	def test_a_covered_load_past_pickup_is_not_dispatched_even_when_all_else_is_there(self):
		name = carrier("_Test Carrier LM Late")
		past = add_to_date(now_datetime(), hours=-2)
		doc = self.load(
			"Covered",
			[("Pickup", self.origin, {"window_start": past})],
			assigned_carrier=name,
			buy_rate=1500,
		)
		self.assertEqual(self.codes(doc), ["NOT_DISPATCHED"])
		self.assertTrue(
			load_missing.pickup_overdue(frappe._dict(category="Covered", pickup_at=past), now_datetime())
		)

	def test_a_carrier_needing_review_is_not_eligible_and_appointments_to_book(self):
		name = carrier("_Test Carrier LM Review")
		frappe.db.set_value("Carrier", name, "authority_status", "Inactive")  # Review in the default policy
		needed = frappe.db.get_value("Appointment Status", {"category": "Needed"}, "name")
		doc = self.load(
			"Covered",
			[("Pickup", self.origin, {"scheduled_datetime": self.soon, "appointment_status": needed})],
			assigned_carrier=name,
			buy_rate=0,
		)
		self.assertEqual(
			self.codes(doc), ["CARRIER_NOT_ELIGIBLE", "NO_BUY_RATE", "APPOINTMENT_NOT_CONFIRMED"]
		)
		self.assertIn("needs a compliance review", load_missing.missing(doc.name)["items"][0]["message"])

	def test_delivered_needs_times_proof_and_both_invoices(self):
		doc = self.load(
			"Delivered",
			[
				("Pickup", self.origin, {"actual_datetime": self.soon}),
				("Delivery", self.dest, {"actual_datetime": self.soon}),
			],
			pod_received=1,
		)
		lacks = {"Sales Invoice": set(), "Purchase Invoice": {doc.name}}
		with patch.object(
			load_missing, "_lacks", side_effect=lambda dt, names, enforce=False: lacks[dt] & set(names)
		):
			self.assertEqual(self.codes(doc), ["NO_CARRIER_BILL"])
			lacks["Purchase Invoice"] = set()
			self.assertEqual(self.codes(doc), [])
		frappe.db.set_value("Load Order", doc.name, "pod_received", 0)
		frappe.db.set_value(
			"Load Stop Detail", {"parent": doc.name, "stop_type": "Delivery"}, "actual_datetime", None
		)
		codes = self.codes(doc)
		self.assertEqual(codes[0], "NO_POD")
		self.assertEqual(load_missing.missing(doc.name)["items"][0]["fix"]["action"], "pod")
		# The load page reads it with the load
		from vecto.services.load_query import get_load

		self.assertEqual(get_load(doc.name)["missing"]["items"][0]["code"], "NO_POD")
		self.assertIn("NO_DELIVERY_TIME", codes)

	def test_closed_and_cancelled_loads_lack_nothing(self):
		for category in ("Closed", "Cancelled"):
			doc = self.load(category, [("Pickup", self.origin, {})], shipper=None)
			result = load_missing.missing(doc.name)
			self.assertEqual((result["items"], result["next_category"]), ([], None))

	def test_a_renamed_status_gives_the_same_result(self):
		alt = ensure(
			"Load Status",
			"_Test Planning LM",
			{"status_name": "_Test Planning LM", "category": "Planning", "is_active": 1, "sequence": 99},
		).name
		a = self.load("Planning", [("Pickup", self.origin, {})])
		b = self.load("Planning", [("Pickup", self.origin, {})])
		frappe.db.set_value("Load Order", b.name, "status", alt)
		self.assertEqual(self.codes(a), self.codes(b))

	def test_a_user_who_cant_read_the_load(self):
		doc = self.load("Planning")
		frappe.set_user(user_with("Sales User"))
		with self.assertRaises(VectoError) as e:
			load_missing.missing(doc.name)
		self.assertEqual(e.exception.code, "LOAD_NOT_FOUND")
		self.assertEqual(load_missing.missing_many([doc.name]), {})

	def test_no_invoice_items_for_users_who_cant_read_invoices(self):
		doc = self.load(
			"Delivered", [("Delivery", self.dest, {"actual_datetime": self.soon})], pod_received=1
		)
		frappe.set_user(user_with("Dispatcher"))  # no Sales or Purchase Invoice access
		self.assertEqual(self.codes(doc), [])

	def test_many_loads_in_a_fixed_number_of_queries(self):
		docs = [
			self.load("Covered", assigned_carrier=carrier("_Test Carrier LM Q"), buy_rate=1) for _ in range(5)
		]
		count = {"n": 0}
		sql = frappe.db.sql

		def counted(*args, **kwargs):
			count["n"] += 1
			return sql(*args, **kwargs)

		def run(names):
			count["n"] = 0
			with patch.object(frappe.db, "sql", side_effect=counted):
				load_missing.missing_many(names)
			return count["n"]

		run([docs[0].name])  # warm caches
		self.assertEqual(run([docs[0].name]), run([d.name for d in docs]))

	def test_load_numbers_and_ids_resolve_in_one_query(self):
		a, b = self.load("Planning"), self.load("Planning")
		with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
			found = resolve_loads([a.load_number, b.name, "_nope"])
		self.assertEqual(found, [a.name, b.name, "_nope"])
		self.assertEqual(sql.call_count, 1)


class TestMarkPodReceived(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		self.doc = make_load()
		frappe.db.set_value("Load Order", self.doc.name, "status", default_status("Delivered"))

	def test_preview_then_mark_and_the_missing_item_goes(self):
		from vecto.services.load_edit import mark_pod_received

		self.assertIn("NO_POD", [i["code"] for i in load_missing.missing(self.doc.name)["items"]])
		result = mark_pod_received(self.doc.name)
		self.assertTrue(result["ok"])
		(change,) = result["preview"]["changes"]
		self.assertEqual((change["field"], change["from"], change["to"]), ("pod_received", 0, 1))
		self.assertEqual(frappe.db.get_value("Load Order", self.doc.name, "pod_received"), 0)
		self.assertTrue(mark_pod_received(self.doc.name, dry_run=False)["ok"])
		self.assertEqual(frappe.db.get_value("Load Order", self.doc.name, "pod_received"), 1)
		self.assertNotIn("NO_POD", [i["code"] for i in load_missing.missing(self.doc.name)["items"]])
		self.assertEqual(mark_pod_received(self.doc.name)["errors"][0]["code"], "NO_CHANGE")
		# Cleared again by mistake fixes
		self.assertTrue(mark_pod_received(self.doc.name, received=False, dry_run=False)["ok"])
		self.assertEqual(frappe.db.get_value("Load Order", self.doc.name, "pod_received"), 0)

	def test_only_once_delivered_and_only_with_write_permission(self):
		from vecto.services.load_edit import mark_pod_received

		frappe.db.set_value("Load Order", self.doc.name, "status", default_status("In Transit"))
		self.assertEqual(mark_pod_received(self.doc.name)["errors"][0]["code"], "POD_NOT_DELIVERED")
		frappe.db.set_value("Load Order", self.doc.name, "status", default_status("Billing"))
		self.assertTrue(mark_pod_received(self.doc.name)["ok"])
		frappe.set_user(user_with("Tracking Rep"))  # reads loads, can't edit them
		with self.assertRaises(frappe.PermissionError):
			mark_pod_received(self.doc.name)

	def test_a_stale_load_is_refused(self):
		from vecto.services.load_edit import mark_pod_received

		result = mark_pod_received(self.doc.name, modified="2020-01-01 00:00:00")
		self.assertEqual(result["errors"][0]["code"], "LOAD_CHANGED")


class TestRecordStopTime(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		self.doc = make_load()
		self.stop = self.doc.stops[0]
		frappe.db.set_value("Load Order", self.doc.name, "status", default_status("In Transit"))
		self.zone = (
			frappe.db.get_value("TMS Location", self.stop.location, "time_zone") or get_system_timezone()
		)

	def test_the_missing_item_names_its_stop_and_recording_fixes_it(self):
		from vecto.services.load_edit import record_stop_time

		(item,) = [i for i in load_missing.missing(self.doc.name)["items"] if i["code"] == "NO_PICKUP_TIME"]
		self.assertEqual(
			item["fix"], {"tab": "details", "action": "stop_time", "carrier": None, "stop": self.stop.name}
		)
		local = to_local(add_to_date(now_datetime(), hours=-1), self.zone).strftime("%Y-%m-%d %H:%M:00")
		result = record_stop_time(self.doc.name, stop=self.stop.name, actual=local)
		self.assertTrue(result["ok"], result["errors"])
		(change,) = result["preview"]["changes"]
		self.assertEqual((change["field"], change["from"], change["to"]), ("actual_datetime", None, local))
		self.assertIsNone(frappe.db.get_value("Load Stop Detail", self.stop.name, "actual_datetime"))
		self.assertTrue(
			record_stop_time(self.doc.name, stop=self.stop.name, actual=local, dry_run=False)["ok"]
		)
		self.assertEqual(
			str(frappe.db.get_value("Load Stop Detail", self.stop.name, "actual_datetime")),
			str(to_system(local, self.zone)),
		)
		self.assertNotIn("NO_PICKUP_TIME", [i["code"] for i in load_missing.missing(self.doc.name)["items"]])
		self.assertEqual(
			record_stop_time(self.doc.name, stop=self.stop.name, actual=local)["errors"][0]["code"],
			"NO_CHANGE",
		)

	def test_refusals(self):
		from vecto.services.load_edit import record_stop_time

		def code(**kw):
			args = {"stop": self.stop.name, "actual": "2026-01-05 08:00:00", **kw}
			return record_stop_time(self.doc.name, **args)["errors"][0]["code"]

		self.assertEqual(code(actual=str(add_days(now_datetime(), 2))), "TIME_IN_FUTURE")
		self.assertEqual(code(actual="soon"), "INVALID_TIME")
		self.assertEqual(code(stop="_nope"), "STOP_NOT_FOUND")
		self.assertEqual(code(modified="2020-01-01 00:00:00"), "LOAD_CHANGED")
		frappe.db.set_value("Load Order", self.doc.name, "status", default_status("Dispatched"))
		self.assertEqual(code(), "STOP_TIME_NOT_YET")
		frappe.set_user(user_with("Tracking Rep"))
		with self.assertRaises(frappe.PermissionError):
			code()
