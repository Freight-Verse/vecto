# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Facilities (brief 0035): create and edit with hours and contacts, search and figures, stop warnings, departure."""

from datetime import datetime, timedelta

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_to_date, get_system_timezone, getdate, now_datetime

from vecto.services import facility, load_edit, load_query
from vecto.services.status import default_status
from vecto.services.time_zones import to_local
from vecto.tests.test_load_lifecycle import ensure, make_load
from vecto.tests.test_roles import user_with

WEEK = [
	{
		"day": d,
		"receiving_from": "06:00",
		"receiving_to": "18:00",
		"shipping_from": "06:00",
		"shipping_to": "20:00",
	}
	for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
]


def next_weekday(weekday: int, hour: int = 10) -> datetime:
	"""The next date with that weekday (Monday 0), at `hour`, at least a day ahead."""
	day = getdate(add_days(now_datetime(), 1))
	day += timedelta(days=(weekday - day.weekday()) % 7)
	return datetime(day.year, day.month, day.day, hour)


class TestFacility(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.zone = get_system_timezone()
		cls.customer = ensure(
			"Shipper", "_Test Facility Customer", {"shipper_name": "_Test Facility Customer"}
		)

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def create(self, name, **values):
		result = facility.create_facility(
			{"location_name": name, "location_type": "Warehouse", "time_zone": self.zone, **values},
			dry_run=False,
		)
		self.assertTrue(result["ok"], result["errors"])
		return result["facility"]

	def test_create_previews_then_saves_hours_and_contacts(self):
		values = {
			"location_name": "_Test Fac Dallas",
			"location_type": "Warehouse",
			"shipper": self.customer.name,
			"city": "Dallas",
			"state": "TX",
			"time_zone": self.zone,
			"latitude": 32.8121,
			"longitude": -96.8779,
			"delivery_appointments": "Required",
			"free_time_minutes": 90,
			"dock_notes": "Check in at the guard shack.",
			"hours": [*WEEK, {"day": "Saturday", "receiving_from": "08:00", "receiving_to": "11:30"}],
			"contacts": [{"contact_name": "Dock office", "phone": "+1-214-555-0160", "role": "Receiving"}],
		}
		preview = facility.create_facility(values)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertIsNone(preview["facility"])
		self.assertFalse(frappe.db.exists("TMS Location", {"location_name": "_Test Fac Dallas"}))

		result = facility.create_facility(values, dry_run=False)
		self.assertTrue(result["ok"], result["errors"])
		got = facility.get_facility(result["facility"])
		self.assertEqual(got["customer_title"], "_Test Facility Customer")
		self.assertEqual(got["longitude"], -96.8779)
		self.assertEqual([h["day"] for h in got["hours"]][-1], "Saturday")
		self.assertEqual(
			(got["hours"][0]["receiving_from"], got["hours"][-1]["receiving_to"]), ("06:00", "11:30")
		)
		self.assertEqual(got["contacts"][0]["contact_name"], "Dock office")
		self.assertEqual((got["free_time_minutes"], got["editable"]), (90, True))

		# The same times written another way are no change.
		same = facility.update_facility(
			got["name"],
			{"hours": [{**h, "receiving_from": f"{h['receiving_from']}:00"} for h in got["hours"]]},
		)
		self.assertEqual(same["errors"][0]["code"], "NO_CHANGE")

	def test_hours_rows_are_checked(self):
		def errors(hours):
			result = facility.create_facility({"location_name": "_Test Fac Bad", "hours": hours})
			return [e["code"] for e in result["errors"]], " ".join(e["message"] for e in result["errors"])

		codes, message = errors([WEEK[0], WEEK[0]])
		self.assertEqual(codes, ["VALIDATION"])
		self.assertIn("Monday is listed twice", message)
		codes, message = errors([{"day": "Monday", "receiving_from": "06:00"}])
		self.assertIn("needs both a from and a to", message)
		codes, message = errors([{"day": "Monday", "receiving_from": "00:00", "receiving_to": "00:00"}])
		self.assertIn("opens and closes at the same time", message)
		codes, _message = errors([{"receiving_from": "06:00", "receiving_to": "07:00"}])
		self.assertEqual(codes, ["REQUIRED"])
		bad = facility.create_facility({"location_name": "_Test Fac Bad", "latitude": 95})
		self.assertEqual(bad["errors"][0]["code"], "VALIDATION")

		name = self.create("_Test Fac Order", hours=[WEEK[3], WEEK[0]])
		self.assertEqual([h["day"] for h in facility.get_facility(name)["hours"]], ["Monday", "Thursday"])

	def test_read_only_roles_see_but_cannot_edit(self):
		name = self.create("_Test Fac Readonly")
		frappe.set_user(user_with("Carrier Manager"))
		self.assertFalse(facility.get_facility(name)["editable"])
		with self.assertRaises(frappe.PermissionError):
			facility.update_facility(name, {"city": "Austin"})
		with self.assertRaises(frappe.PermissionError):
			facility.create_facility({"location_name": "_Test Fac Nope"})
		frappe.set_user(user_with("Dispatcher"))
		self.assertTrue(facility.update_facility(name, {"city": "Austin"})["ok"])

	def test_search_filters_and_sorts(self):
		a = self.create("_Test Fac Search A", shipper=self.customer.name, city="Zebra City")
		b = self.create("_Test Fac Search B", location_type="Port")

		def names(**kw):
			return [i["name"] for i in facility.search_facilities(query="_Test Fac Search", **kw)["items"]]

		self.assertEqual(names(), [a, b])
		self.assertEqual(names(customer=self.customer.name), [a])
		self.assertEqual(names(location_type=["Port"]), [b])
		self.assertEqual(names(location_type=[]), [])
		self.assertEqual(names(sort=[{"field": "location_name", "dir": "desc"}]), [b, a])
		self.assertEqual(facility.search_facilities(query="Zebra")["items"][0]["name"], a)
		for kw, code in (
			(dict(location_type=["Moon"]), "INVALID_FILTER"),
			(dict(sort=[{"field": "x"}]), "INVALID_SORT"),
		):
			with self.assertRaises(Exception) as ctx:
				facility.search_facilities(**kw)
			self.assertEqual(getattr(ctx.exception, "code", None), code)

	def test_figures_count_wait_over_free_time_and_on_time(self):
		name = self.create("_Test Fac Figures", free_time_minutes=60)
		load = make_load(stops=[{"sequence": 1, "stop_type": "Pickup", "location": name}])
		start = add_to_date(now_datetime(), days=-3)
		actuals = []
		for i, (minutes, late) in enumerate(((30, False), (90, True), (None, False)), start=2):
			load.append(
				"stops",
				{
					"sequence": i,
					"stop_type": "Delivery",
					"location": name,
					"window_start": start,
					"window_end": add_to_date(start, hours=1),
				},
			)
			actuals.append(
				{
					"actual_datetime": add_to_date(start, hours=2 if late else 0),
					"actual_departure": add_to_date(start, minutes=(120 if late else 0) + minutes)
					if minutes
					else None,
				}
			)
		load.save(ignore_permissions=True)
		# Set directly: a save records actual times only from Dispatched on, and stops lock at Dispatched
		for row, times in zip(load.stops[1:], actuals, strict=True):
			frappe.db.set_value("Load Stop Detail", row.name, times)
		figures = facility.get_facility(name)["last_90_days"]
		self.assertEqual((figures["stops"], figures["waits"], figures["arrivals"]), (3, 2, 3))
		self.assertEqual(figures["average_wait_minutes"], 60)  # (30 + 90) / 2
		self.assertEqual(figures["over_free_time_pct"], 50)  # 90 > 60
		self.assertEqual(figures["on_time_pct"], 66.7)

		frappe.db.set_value("Load Order", load.name, "status", default_status("Cancelled"))
		self.assertEqual(facility.get_facility(name)["last_90_days"]["stops"], 0)

	def test_stop_warnings_for_closed_days_hours_and_holidays(self):
		sunday, monday = next_weekday(6), next_weekday(0)
		holiday = frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": f"_Test Fac Holidays {frappe.generate_hash(length=6)}",
				"from_date": add_days(monday, -10),
				"to_date": add_days(monday, 10),
				"holidays": [{"holiday_date": getdate(add_days(monday, 1)), "description": "Inventory Day"}],
			}
		).insert()
		overnight = {"day": "Wednesday", "receiving_from": "22:00", "receiving_to": "02:00"}
		name = self.create(
			"_Test Fac Warn",
			hours=[*WEEK[:2], overnight, *WEEK[3:]],
			holiday_list=holiday.name,
		)
		bare = self.create("_Test Fac No Hours")

		def codes(when, kind="Delivery", location=name, **extra):
			stop = {"sequence": 2, "stop_type": kind, "location": location, "window_start": when, **extra}
			return [w["code"] for w in facility.stop_warnings([stop])]

		self.assertEqual(codes(sunday), ["FACILITY_CLOSED"])
		self.assertEqual(codes(monday), [])
		self.assertEqual(codes(monday.replace(hour=5)), ["OUTSIDE_HOURS"])
		self.assertEqual(codes(monday.replace(hour=19)), ["OUTSIDE_HOURS"])
		self.assertEqual(codes(monday.replace(hour=19), kind="Pickup"), [])  # shipping runs to 20:00
		self.assertEqual(codes(datetime.combine(add_days(monday, 1), monday.time())), ["FACILITY_HOLIDAY"])
		wednesday = datetime.combine(add_days(monday, 2), monday.time())
		self.assertEqual(codes(wednesday.replace(hour=23)), [])
		self.assertEqual(codes(datetime.combine(add_days(monday, 3), monday.time()).replace(hour=1)), [])
		all_day = self.create(
			"_Test Fac All Day", hours=[{"day": "Monday", "receiving_from": "00:00", "receiving_to": "23:59"}]
		)
		self.assertEqual(codes(monday.replace(hour=12), location=all_day), [])
		self.assertEqual(codes(sunday, location=bare), [])  # unknown hours: no warning
		self.assertEqual(codes(None, day=getdate(sunday)), ["FACILITY_CLOSED"])
		(warning,) = facility.stop_warnings(
			[{"sequence": 2, "stop_type": "Delivery", "location": name, "window_start": sunday}]
		)
		self.assertEqual(warning["message"], "Stop 2: _Test Fac Warn is closed on Sunday.")

	def test_overnight_span_keeps_the_next_morning_open(self):
		# Friday 22:00 to 02:00 and no Saturday row: Saturday's early hours are open, the rest of Saturday is not.
		name = self.create(
			"_Test Fac Overnight",
			hours=[{"day": "Friday", "receiving_from": "22:00", "receiving_to": "02:00"}],
		)
		saturday = next_weekday(5)

		def codes(**stop):
			return [
				w["code"]
				for w in facility.stop_warnings(
					[{"sequence": 2, "stop_type": "Delivery", "location": name, **stop}]
				)
			]

		self.assertEqual(codes(window_start=saturday.replace(hour=1)), [])
		self.assertEqual(codes(window_start=saturday.replace(hour=3)), ["FACILITY_CLOSED"])
		self.assertEqual(codes(window_start=None, day=getdate(saturday)), [])
		self.assertEqual(codes(window_start=None, day=getdate(add_days(saturday, 1))), ["FACILITY_CLOSED"])

	def test_midnight_hours_save_again(self):
		# The database returns 00:00 as timedelta(0), which is falsy: a stored midnight span must still count as set.
		name = self.create(
			"_Test Fac Midnight",
			hours=[{"day": "Monday", "receiving_from": "00:00", "receiving_to": "06:00"}],
		)
		doc = frappe.get_doc("TMS Location", name)
		self.assertEqual(facility.hm(doc.hours[0].receiving_from), "00:00")
		doc.notes = "Gate code at the guard shack"
		doc.save()  # validation reads the stored rows
		result = facility.update_facility(name, {"notes": "Gate code changed"}, dry_run=False)
		self.assertTrue(result["ok"], result["errors"])

	def test_new_load_warns_but_is_not_refused(self):
		name = self.create("_Test Fac New Load", hours=WEEK)
		origin = self.create("_Test Fac New Load Origin")
		result = load_edit.create_load(
			{
				"shipper": self.customer.name,
				"load_type": "FTL",
				"origin": origin,
				"destination": name,
				"pickup_date": str(getdate(add_days(next_weekday(6), -1))),
				"delivery_date": str(getdate(next_weekday(6))),
			}
		)
		self.assertTrue(result["ok"], result["errors"])
		self.assertEqual([w["code"] for w in result["warnings"]], ["FACILITY_CLOSED"])

	def test_malformed_hours_rows_are_refused_not_dropped(self):
		name = self.create("_Test Fac Bad Hours", hours=WEEK)
		result = facility.update_facility(name, {"hours": ["Monday", "Tuesday"]}, dry_run=False)
		self.assertFalse(result["ok"])
		self.assertEqual({e["code"] for e in result["errors"]}, {"INVALID_ROWS"})
		self.assertEqual(len(frappe.get_doc("TMS Location", name).hours), 5)

	def test_stop_warnings_name_only_facilities_the_user_may_read(self):
		sunday = next_weekday(6)
		hidden = self.create("_Test Fac Hidden", hours=WEEK)
		seen = self.create("_Test Fac Seen", hours=WEEK)
		user = user_with("Dispatcher")
		frappe.get_doc(
			{"doctype": "User Permission", "user": user, "allow": "TMS Location", "for_value": seen}
		).insert(ignore_if_duplicate=True)
		frappe.set_user(user)
		stops = [
			{"sequence": 1, "stop_type": "Pickup", "location": hidden, "window_start": sunday},
			{"sequence": 2, "stop_type": "Delivery", "location": seen, "window_start": sunday},
		]
		warnings = facility.stop_warnings(stops)
		self.assertEqual([w["field"] for w in warnings], ["stops.2"])
		self.assertNotIn("_Test Fac Hidden", " ".join(w["message"] for w in warnings))


class TestStopDeparture(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.doc = make_load()
		frappe.db.set_value("Load Order", self.doc.name, "status", default_status("In Transit"))
		self.stop = self.doc.stops[0].name
		self.zone = get_system_timezone()

	def local(self, **delta):
		return to_local(add_to_date(now_datetime(), **delta), self.zone).strftime("%Y-%m-%d %H:%M:00")

	def test_arrival_then_departure(self):
		record = load_edit.record_stop_time
		arrival, departure = self.local(hours=-3), self.local(hours=-1)
		self.assertTrue(record(self.doc.name, stop=self.stop, actual=arrival, dry_run=False)["ok"])
		result = record(self.doc.name, stop=self.stop, departure=departure)
		self.assertTrue(result["ok"], result["errors"])
		(change,) = result["preview"]["changes"]
		self.assertEqual((change["field"], change["to"]), ("actual_departure", departure))
		self.assertEqual(
			record(self.doc.name, stop=self.stop, departure=self.local(hours=-4))["errors"][0]["code"],
			"DEPARTURE_BEFORE_ARRIVAL",
		)
		self.assertEqual(record(self.doc.name, stop=self.stop)["errors"][0]["code"], "REQUIRED")
		self.assertEqual(
			record(self.doc.name, stop=self.stop, departure=self.local(hours=2))["errors"][0]["code"],
			"TIME_IN_FUTURE",
		)
		both = record(
			self.doc.name, stop=self.stop, actual=self.local(hours=-5), departure=departure, dry_run=False
		)
		self.assertTrue(both["ok"], both["errors"])
		self.assertEqual(len(both["preview"]["changes"]), 2)

	def test_load_offers_record_time_from_in_transit_on(self):
		# The page shows Record Actual Time on every stop by this flag, so a departure can follow the arrival.
		self.assertTrue(load_query.get_load(self.doc.name)["can_record_stop_time"])
		frappe.db.set_value("Load Order", self.doc.name, "status", default_status("Planning"))
		self.assertFalse(load_query.get_load(self.doc.name)["can_record_stop_time"])


class TestFacilityPatch(FrappeTestCase):
	def test_single_contact_and_operating_hours_move(self):
		if not frappe.db.has_column("TMS Location", "contact_name"):
			self.skipTest("a new site never had the old columns")
		from vecto.patches.v0_2 import facility_contacts_and_hours

		doc = ensure("TMS Location", "_Test Fac Patch", {"location_name": "_Test Fac Patch"})
		frappe.db.delete("TMS Location Contact Detail", {"parent": doc.name})
		frappe.db.sql(
			"update `tabTMS Location` set contact_name=%s, phone=%s, operating_hours=%s, notes=null where name=%s",
			("Front Desk", "+1-555-0100", "Mon-Fri 06-18", doc.name),
		)
		facility_contacts_and_hours.execute()
		facility_contacts_and_hours.execute()  # runs once per row
		contacts = frappe.get_all(
			"TMS Location Contact Detail", filters={"parent": doc.name}, fields=["contact_name", "phone"]
		)
		self.assertEqual([(c.contact_name, c.phone) for c in contacts], [("Front Desk", "+1-555-0100")])
		self.assertEqual(
			frappe.db.get_value("TMS Location", doc.name, "notes"), "Operating hours: Mon-Fri 06-18"
		)
