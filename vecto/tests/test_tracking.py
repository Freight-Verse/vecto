# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Tracking: load events, progress, ETA and check call cadence (brief 0042 part 1)."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, get_datetime, now_datetime

from vecto.services import tracking
from vecto.services.status import default_status
from vecto.services.time_zones import iso, to_local
from vecto.tests.test_load_lifecycle import ensure, make_load
from vecto.tests.test_roles import user_with

ZONE = "America/Chicago"


class TestTracking(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.dest = ensure(
			"TMS Location",
			"_Test Dest TR",
			{"location_name": "_Test Dest TR", "location_type": "Customer", "city": "Atlanta", "state": "GA"},
		)
		frappe.db.set_value("TMS Location", self.dest.name, "time_zone", ZONE)
		self.window_end = add_to_date(now_datetime(), hours=6)
		self.load = make_load()
		self.load.append(
			"stops",
			{
				"sequence": 2,
				"stop_type": "Delivery",
				"location": self.dest.name,
				"window_start": add_to_date(now_datetime(), hours=4),
				"window_end": self.window_end,
			},
		)
		self.load.save(ignore_permissions=True)
		self.pickup, self.delivery = sorted(self.load.stops, key=lambda s: s.sequence)
		frappe.db.set_value("Load Order", self.load.name, "status", default_status("In Transit"))
		self.left = add_to_date(now_datetime(), hours=-3)
		frappe.db.set_value(
			"Load Stop Detail",
			self.pickup.name,
			{"actual_datetime": add_to_date(self.left, hours=-1), "actual_departure": self.left},
		)

	def tearDown(self):
		frappe.set_user("Administrator")

	@staticmethod
	def due(got):
		return get_datetime(got["next_due"]).replace(tzinfo=None, microsecond=0)

	def log(self, dry_run=False, **values):
		return tracking.log_check_call(
			self.load.name, {"location": "Meridian, MS", **values}, dry_run=dry_run
		)

	def test_a_check_call_is_previewed_then_logged_and_moves_next_due_and_the_eta(self):
		before = tracking.get(self.load.load_number)
		self.assertEqual(before["events"], [])
		# no check call yet: the cadence counts from leaving the pickup
		self.assertEqual(self.due(before), add_to_date(self.left, hours=2).replace(microsecond=0))
		self.assertIsNone(before["eta"])
		eta_local = iso(to_local(add_to_date(self.window_end, minutes=45), ZONE))
		dry = self.log(dry_run=True, notes="Moving 62 mph", eta=eta_local)
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertEqual(frappe.db.count("Load Event", {"load_order": self.load.name}), 0)
		fields = {c["field"]: c["to"] for c in dry["preview"]["changes"]}
		self.assertEqual(fields["event_type"], "Check Call")
		self.assertEqual(fields["eta"], eta_local)
		self.assertEqual(fields["eta_stop"], "Stop 2 · Delivery · Atlanta, GA")
		done = self.log(notes="Moving 62 mph", eta=eta_local)
		self.assertTrue(done["ok"], done["errors"])
		after = done["tracking"]
		self.assertEqual(len(after["events"]), 1)
		event = after["events"][0]
		self.assertEqual(
			(event["category"], event["source"], event["location"]),
			("Check Call", "Driver Call", "Meridian, MS"),
		)
		self.assertEqual(after["eta"]["at"], eta_local)
		self.assertEqual(after["eta"]["zone"], ZONE)
		self.assertEqual(after["eta"]["minutes_late"], 45)
		logged = get_datetime(frappe.db.get_value("Load Event", done["event"], "event_time"))
		self.assertEqual(self.due(after), add_to_date(logged, hours=2).replace(microsecond=0))

	def test_next_due_follows_the_setting_and_counts_from_leaving_the_pickup(self):
		with patch("vecto.services.tracking.every_hours", return_value=4):
			got = tracking.get(self.load.name)
		self.assertEqual(got["every_hours"], 4)
		self.assertEqual(self.due(got), add_to_date(self.left, hours=4).replace(microsecond=0))
		frappe.db.set_value("Load Order", self.load.name, "status", default_status("Dispatched"))
		self.assertIsNone(tracking.get(self.load.name)["next_due"])  # only while in transit

	def test_the_stops_read_local_at_their_facility(self):
		got = tracking.get(self.load.name)
		pickup, delivery = got["stops"]
		self.assertEqual((pickup["state"], delivery["state"]), ("done", "next"))
		self.assertEqual(delivery["zone"], ZONE)
		self.assertEqual(delivery["window_end"], iso(to_local(self.window_end, ZONE)))
		self.assertEqual(delivery["place"], "Atlanta, GA")

	def test_refusals(self):
		def code(dry_run=True, **values):
			return tracking.log_check_call(self.load.name, values, dry_run=dry_run)["errors"][0]["code"]

		self.assertEqual(code(), "REQUIRED")
		self.assertEqual(code(location="x", at=str(add_to_date(now_datetime(), hours=2))), "TIME_IN_FUTURE")
		self.assertEqual(code(location="x", at="soon"), "INVALID_TIME")
		self.assertEqual(code(location="x", event_type="_nope"), "INVALID_TYPE")
		self.assertEqual(code(location="x", source="Pigeon"), "INVALID_VALUE")
		self.assertEqual(code(location="x", eta="2027-01-01 10:00", eta_stop="_nope"), "STOP_NOT_FOUND")
		self.assertEqual(
			code(location="x", eta="2027-01-01 10:00", eta_stop=self.pickup.name), "STOP_REACHED"
		)
		self.assertEqual(code(location="x", eta="later"), "INVALID_TIME")
		self.assertEqual(code(location="x", eta_stop=self.delivery.name), "REQUIRED")
		self.assertEqual(
			tracking.log_check_call("_nope", {"location": "x"})["errors"][0]["code"], "NOT_FOUND"
		)
		frappe.db.set_value("Load Order", self.load.name, "status", default_status("Planning"))
		self.assertEqual(code(location="x"), "NOT_TRACKING")

	def test_who_may_log_and_read(self):
		frappe.set_user(user_with("Tracking Rep"))  # reads loads, logs events, doesn't edit loads
		self.assertTrue(self.log()["ok"])
		self.assertTrue(tracking.get(self.load.name)["can_log"])
		frappe.set_user(user_with("TMS Finance"))  # reads only
		self.assertEqual(self.log(dry_run=True)["errors"][0]["code"], "NOT_PERMITTED")
		self.assertFalse(tracking.get(self.load.name)["can_log"])
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			tracking.get(self.load.name)

	def test_a_website_user_reads_nothing(self):
		email = "_test_tracking_web@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "Web",
					"user_type": "Website User",
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		frappe.set_user(email)
		with self.assertRaises(frappe.PermissionError):
			tracking.get(self.load.name)

	def test_a_logged_event_isnt_changed_by_a_plain_save(self):
		name = self.log(notes="On schedule")["event"]
		doc = frappe.get_doc("Load Event", name)
		doc.notes = "Something else"
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_a_plain_insert_keeps_the_rules(self):
		def insert(**kw):
			values = {"notes": "x", **kw}
			return frappe.get_doc(
				{"doctype": "Load Event", "load_order": self.load.name, "event_type": "Check Call", **values}
			).insert()

		doc = insert(category="Note", event_time=now_datetime())
		self.assertEqual(doc.category, "Check Call")  # from the type, not what was sent
		other = make_load()
		with self.assertRaises(frappe.ValidationError):
			insert(stop=other.stops[0].name)  # another load's stop
		with self.assertRaises(frappe.ValidationError):
			insert(eta=add_to_date(now_datetime(), hours=3))  # an ETA without its stop
		with self.assertRaises(frappe.ValidationError):
			insert(event_time=add_to_date(now_datetime(), hours=1))
		with self.assertRaises(frappe.ValidationError):  # nothing about the truck: no contact to count
			insert(notes="  ")
		frappe.db.set_value("Load Event Type", "Delay", "is_active", 0)
		with self.assertRaises(frappe.ValidationError):
			insert(event_type="Delay")
		frappe.db.set_value("Load Order", self.load.name, "status", default_status("Planning"))
		with self.assertRaises(frappe.ValidationError):  # not tracked yet, by any door
			insert(event_time=now_datetime())

	def test_the_latest_eta_for_a_stop_not_reached_wins(self):
		first = iso(to_local(add_to_date(self.window_end, hours=-1), ZONE))
		self.log(eta=first, at=str(add_to_date(now_datetime(), minutes=-30)))
		self.log(notes="no eta")  # a later check call without an ETA keeps the last ETA
		got = tracking.get(self.load.name)
		self.assertEqual(got["eta"]["at"], first)
		self.assertEqual(got["eta"]["minutes_late"], -60)
		frappe.db.set_value("Load Stop Detail", self.delivery.name, "actual_datetime", now_datetime())
		self.assertIsNone(tracking.get(self.load.name)["eta"])  # arrived: no ETA

	def test_the_eta_and_last_contact_hold_past_the_events_shown(self):
		eta = iso(to_local(add_to_date(self.window_end, minutes=10), ZONE))
		self.log(eta=eta, at=str(add_to_date(now_datetime(), minutes=-40)))
		called = get_datetime(add_to_date(now_datetime(), minutes=-30)).replace(microsecond=0)
		frappe.get_doc(
			{
				"doctype": "Load Event",
				"load_order": self.load.name,
				"event_type": "Check Call",
				"event_time": called,
				"location_text": "x",
			}
		).insert()
		for minutes in (-20, -10):
			self.log(event_type="Note", notes="a note", at=str(add_to_date(now_datetime(), minutes=minutes)))
		with patch("vecto.services.tracking.MAX_EVENTS", 1):  # only the newest note is shown
			got = tracking.get(self.load.name)
		self.assertEqual(len(got["events"]), 1)
		self.assertEqual(got["eta"]["at"], eta)
		self.assertEqual(get_datetime(got["last_contact"]).replace(tzinfo=None), called)

	def test_the_cadence_counts_elapsed_hours_across_a_clock_change(self):
		with patch("vecto.services.tracking.get_system_timezone", return_value="America/New_York"):
			# 01:30 EST on the spring-forward day: two hours later is 04:30 EDT, not 03:30
			self.assertEqual(tracking._after("2027-03-14 01:30:00", 2), "2027-03-14T04:30:00-04:00")

	def test_the_eta_is_for_the_next_stop_not_the_last_reported(self):
		third = ensure(
			"TMS Location", "_Test Final TR", {"location_name": "_Test Final TR", "location_type": "Customer"}
		)
		frappe.db.set_value("Load Order", self.load.name, "status", default_status("Planning"))
		self.load.reload()
		self.load.append("stops", {"sequence": 3, "stop_type": "Delivery", "location": third.name})
		self.load.save(ignore_permissions=True)
		frappe.db.set_value("Load Order", self.load.name, "status", default_status("In Transit"))
		final = next(s for s in self.load.stops if s.sequence == 3)
		eta = iso(to_local(add_to_date(self.window_end, minutes=-15), ZONE))
		self.log(eta=eta, eta_stop=self.delivery.name, at=str(add_to_date(now_datetime(), minutes=-20)))
		self.log(eta="2027-06-01 10:00", eta_stop=final.name)  # later, for the stop after it
		got = tracking.get(self.load.name)
		self.assertEqual((got["eta"]["stop"], got["eta"]["at"]), (self.delivery.name, eta))

	def test_minutes_late_count_elapsed_time_across_a_clock_change(self):
		row = frappe._dict(eta="2027-03-14 03:30:00", eta_stop="s", name="e")
		stop = frappe._dict(location=None, window_end="2027-03-14 01:30:00", actual_datetime=None, name="s")
		with patch("vecto.services.tracking.get_system_timezone", return_value="America/New_York"):
			self.assertEqual(tracking._eta([row], {"s": stop}, {})["minutes_late"], 60)

	def test_only_check_calls_set_the_eta_and_next_due(self):
		bad = self.log(dry_run=True, event_type="Note", notes="x", eta="2027-01-01 10:00")["errors"][0]
		self.assertEqual(bad["field"], "eta")

		def insert(**kw):
			return frappe.get_doc(
				{"doctype": "Load Event", "load_order": self.load.name, "notes": "x", **kw}
			).insert()

		later = add_to_date(now_datetime(), hours=3)
		with self.assertRaises(frappe.ValidationError):  # by every door
			insert(event_type="Delay", eta=later, eta_stop=self.delivery.name)
		with self.assertRaises(frappe.ValidationError):  # a reached stop gets no ETA, by every door
			insert(event_type="Check Call", eta=later, eta_stop=self.pickup.name)
		call = add_to_date(now_datetime(), minutes=-60)
		self.log(at=str(call))
		self.log(event_type="Arrival", at=str(add_to_date(now_datetime(), minutes=-5)))
		got = tracking.get(self.load.name)
		self.assertEqual(
			self.due(got), add_to_date(call, hours=2).replace(microsecond=0)
		)  # not from the arrival
