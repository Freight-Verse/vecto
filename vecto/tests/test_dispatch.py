# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Dispatch Board (brief 0036): the day's board, truck posts and their matches, own fleet and planned trips."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, nowdate

from vecto.services import dispatch, tendering
from vecto.services import margin as margin_bands
from vecto.services.status import default_status
from vecto.tests.test_load_lifecycle import ensure, make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_tendering import carrier

# A day far ahead, so loads on the dev site don't show up on the test board.
DAY = add_days(nowdate(), 300)  # inside the test carriers' insurance year (make_compliant)


def at(hour: int, day=DAY) -> str:
	return f"{day} {hour:02d}:00:00"


class DispatchCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.equipment = ensure(
			"Equipment Type", "_Test ET Dispatch", {"equipment_name": "_Test ET Dispatch", "is_active": 1}
		).name
		self.dallas = ensure(
			"TMS Location",
			"_Test Dispatch Dallas",
			{
				"location_name": "_Test Dispatch Dallas",
				"location_type": "Warehouse",
				"city": "Dallas",
				"state": "TX",
				"time_zone": frappe.utils.get_system_timezone(),
			},
		).name
		self.houston = ensure(
			"TMS Location",
			"_Test Dispatch Houston",
			{
				"location_name": "_Test Dispatch Houston",
				"location_type": "Warehouse",
				"city": "Houston",
				"state": "TX",
				"time_zone": frappe.utils.get_system_timezone(),
			},
		).name
		self.good = carrier("_Test Carrier DB Good")
		doc = frappe.get_doc("Carrier", self.good)
		if not any(r.equipment_type == self.equipment for r in doc.equipment_types):
			doc.append("equipment_types", {"equipment_type": self.equipment})
			doc.save(ignore_permissions=True)
		self.blocked = carrier("_Test Carrier DB Blocked", "Do Not Use")
		for name in frappe.get_all("Load Order", filters={"pickup_date": DAY}, pluck="name"):
			frappe.delete_doc("Load Order", name, force=True, ignore_permissions=True)
		frappe.db.delete("Carrier Capacity", {"carrier": ["in", [self.good, self.blocked]]})

	def load(self, hour: int, category: str = "Planning", origin=None, carrier=None, **values):
		origin = origin or self.dallas
		values.setdefault("equipment_type", self.equipment)
		doc = make_load(
			origin=origin,
			pickup_date=DAY,
			sell_rate=2000,
			stops=[
				{"sequence": 1, "stop_type": "Pickup", "location": origin, "window_start": at(hour)},
				{"sequence": 2, "stop_type": "Delivery", "location": self.houston, "window_start": at(20)},
			],
			**values,
		)
		# Status and carrier as tendering leaves them; set directly, past the guards, to stage the board.
		frappe.db.set_value(
			"Load Order", doc.name, {"status": default_status(category), "assigned_carrier": carrier}
		)
		return doc.name


class TestBoard(DispatchCase):
	def test_states_counts_and_needs_a_carrier(self):
		open_ = self.load(8)
		pending = self.load(9)
		tendering.create_tender(pending, self.good, 1650, dry_run=False)
		covered = self.load(9, "Covered", carrier=self.good)
		dispatched = self.load(11, "Dispatched", carrier=self.good)
		self.load(10, "Cancelled")

		board = dispatch.board(DAY)
		self.assertEqual(
			board["counts"], {"pickups": 4, "needs_carrier": 2, "not_dispatched": 1, "problems": 0}
		)
		states = {c["load"]: c["state"] for row in board["timeline"] for c in row["cards"]}
		self.assertEqual(
			states,
			{open_: "no_carrier", pending: "tender_pending", covered: "covered", dispatched: "dispatched"},
		)
		# Hours from the first to the last pickup, the empty 10:00 included.
		self.assertEqual([row["hour"] for row in board["timeline"]], ["08:00", "09:00", "10:00", "11:00"])
		self.assertEqual(board["timeline"][2]["cards"], [])

		needs = board["needs_carrier"]
		self.assertEqual([n["load"] for n in needs], [open_, pending])  # soonest pickup first
		target = round(2000 * (1 - margin_bands.limits()[1] / 100), 2)
		self.assertEqual(needs[0]["target_buy"], target)
		self.assertEqual(
			(needs[0]["origin_place"], needs[0]["destination_place"]), ("Dallas, TX", "Houston, TX")
		)
		self.assertEqual(needs[0]["match"]["carrier"], self.good)
		# The carrier's last rate on the lane (the pending tender's 1650), not the target.
		self.assertEqual(needs[0]["match"]["offer"], 1650)
		self.assertEqual(needs[1]["tender"]["carrier"], self.good)
		self.assertEqual(needs[1]["tender"]["offered_rate"], 1650)

	def test_offer_is_the_target_without_a_lane_rate(self):
		self.load(8, origin=self.houston)
		(item,) = dispatch.board(DAY)["needs_carrier"]
		self.assertEqual(item["match"]["offer"], item["target_buy"])

	def test_problem_from_whats_missing_and_my_loads(self):
		mine = self.load(8, dispatcher="Administrator")
		other = self.load(9)
		real = dispatch.load_missing.missing_many

		def with_problem(names):
			out = real(names)
			out[other]["items"] = [
				{"code": "TEST", "severity": "danger", "message": "Late for pickup", "fix": {}}
			]
			return out

		with patch.object(dispatch.load_missing, "missing_many", with_problem):
			board = dispatch.board(DAY)
		cards = {c["load"]: c for row in board["timeline"] for c in row["cards"]}
		self.assertEqual((cards[other]["state"], cards[other]["problem"]), ("problem", "Late for pickup"))
		self.assertEqual(board["counts"]["problems"], 1)
		self.assertEqual([n["load"] for n in dispatch.board(DAY, mine=True)["needs_carrier"]], [mine])

	def test_no_match_without_the_loads_equipment(self):
		"""A carrier that ran the lane but lacks the load's equipment is never the match (Codex, #250)."""
		lane_only = carrier("_Test Carrier DB Lane Only")
		ran = self.load(7, "Covered", carrier=lane_only)
		frappe.db.set_value("Load Order", ran, "pickup_date", add_days(DAY, -7))  # the lane's history
		other = ensure(
			"Equipment Type",
			"_Test ET Dispatch Other",
			{"equipment_name": "_Test ET Dispatch Other", "is_active": 1},
		).name
		needs_kit = self.load(8, equipment_type=other)
		any_kit = self.load(9, equipment_type=None)
		rows = {n["load"]: n for n in dispatch.board(DAY)["needs_carrier"]}
		self.assertIsNone(rows[needs_kit]["match"])
		self.assertEqual(rows[any_kit]["match"]["carrier"], lane_only)

	def test_counts_cover_the_whole_day_when_the_cards_are_capped(self):
		self.load(8)
		self.load(9, "Covered", carrier=self.good)
		self.load(10)
		with patch.object(dispatch, "MAX_LOADS", 1):
			board = dispatch.board(DAY)
		self.assertEqual((board["counts"]["pickups"], board["counts"]["needs_carrier"]), (3, 2))
		self.assertEqual(board["counts"]["not_dispatched"], 1)
		self.assertEqual((board["shown"], board["truncated"]), (1, True))
		self.assertFalse(dispatch.board(DAY)["truncated"])

	def test_a_bad_day_is_refused_with_a_code(self):
		from vecto.exceptions import VectoError

		with self.assertRaises(VectoError) as refused:
			dispatch.board("next tuesday")
		self.assertEqual(refused.exception.code, "INVALID_DATE")

	def test_needs_load_read(self):
		frappe.set_user(user_with("Website Manager"))
		with self.assertRaises(frappe.PermissionError):
			dispatch.board(DAY)


class TestCapacity(DispatchCase):
	def post(self, **values):
		result = dispatch.create_capacity(
			{
				"carrier": self.good,
				"empty_city": "Dallas",
				"empty_state": "tx",
				"free_from": f"{DAY}T06:00",  # as a browser's date-time field sends it
				"equipment_type": self.equipment,
				**values,
			},
			dry_run=False,
		)
		self.assertTrue(result["ok"], result["errors"])
		return result["capacity"]

	def test_post_matches_loads_by_place_equipment_and_time(self):
		dallas = self.load(8)
		houston = self.load(9, origin=self.houston)
		early = self.load(5)  # picks up before the truck is free
		other_kit = self.load(10, equipment_type=None)
		post = self.post()
		self.assertEqual(frappe.db.get_value("Carrier Capacity", post, "empty_state"), "TX")

		(item,) = dispatch.search_capacity(DAY)["items"]
		self.assertEqual(item["compliance"], "compliant")
		self.assertEqual(
			{f["load"] for f in item["fits"]}, {dallas, other_kit}
		)  # no equipment named: any truck
		self.assertEqual([n["load"] for n in item["near"]], [houston])
		self.assertNotIn(early, {f["load"] for f in item["fits"] + item["near"]})

	def test_blocked_carrier_has_no_matches_and_closed_posts_hide(self):
		self.load(8)
		blocked = self.post(carrier=self.blocked)
		(item,) = dispatch.search_capacity(DAY)["items"]
		self.assertEqual((item["capacity"], item["compliance"], item["fits"]), (blocked, "blocked", []))

		preview = dispatch.close_capacity(blocked)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertEqual(
			dispatch.search_capacity(DAY)["items"][0]["capacity"], blocked
		)  # dry run changes nothing
		self.assertTrue(dispatch.close_capacity(blocked, dry_run=False)["ok"])
		self.assertEqual(dispatch.search_capacity(DAY)["items"], [])

	def test_only_the_day_and_writers(self):
		self.post(free_from=at(6, add_days(DAY, 1)))
		self.assertEqual(dispatch.search_capacity(DAY)["items"], [])
		frappe.set_user(user_with("Tracking Rep"))
		self.assertFalse(dispatch.search_capacity(DAY)["can_post"])
		with self.assertRaises(frappe.PermissionError):
			dispatch.create_capacity({"carrier": self.good, "empty_state": "TX", "free_from": at(6)})


class TestFleet(DispatchCase):
	def setUp(self):
		super().setUp()
		self.own = ensure(
			"TMS Driver", "_Test Driver DB Own", {"driver_name": "_Test Driver DB Own", "status": "Active"}
		).name
		self.theirs = ensure(
			"TMS Driver",
			"_Test Driver DB Theirs",
			{"driver_name": "_Test Driver DB Theirs", "status": "Active", "carrier": self.good},
		).name
		self.truck = ensure(
			"TMS Vehicle",
			"_TDB-214",
			{"plate_number": "_TDB-214", "status": "Active", "vehicle_type": "Truck"},
		).name
		for trip in frappe.get_all(
			"Trip", or_filters={"driver": self.own, "vehicle": self.truck}, pluck="name"
		):
			frappe.delete_doc("Trip", trip, force=True, ignore_permissions=True)

	def test_own_drivers_and_plan_trip(self):
		load = self.load(8)
		fleet = dispatch.fleet(DAY)
		drivers = {d["driver"]: d for d in fleet["drivers"]}
		self.assertIn(self.own, drivers)
		self.assertNotIn(self.theirs, drivers)
		self.assertEqual((drivers[self.own]["state"], drivers[self.own]["trip"]), ("available", None))
		self.assertIn(self.truck, {v["vehicle"] for v in fleet["vehicles"]})

		preview = dispatch.plan_trip(load, self.own, self.truck)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertFalse(frappe.db.exists("Trip", {"trip_date": DAY}))
		self.assertEqual(dispatch.plan_trip(load, self.theirs)["errors"][0]["code"], "NOT_OWN_DRIVER")
		self.assertEqual(
			dispatch.plan_trip(load, self.own)["errors"][0]["code"], "REQUIRED"
		)  # a trip needs a vehicle
		self.assertIsNone({v["vehicle"]: v for v in dispatch.fleet(DAY)["vehicles"]}[self.truck]["busy_on"])
		result = dispatch.plan_trip(load, self.own, self.truck, dry_run=False)
		self.assertTrue(result["ok"], result["errors"])
		trip = frappe.get_doc("Trip", result["trip"])
		self.assertEqual((trip.status, str(trip.trip_date), trip.loads[0].load_order), ("Planned", DAY, load))
		status = frappe.db.get_value("Load Order", load, "status")
		self.assertEqual(status, default_status("Planning"))  # the load doesn't move

		# The truck and the driver are now committed that day: another trip with either is refused (Codex, #250).
		self.assertEqual(
			{v["vehicle"]: v for v in dispatch.fleet(DAY)["vehicles"]}[self.truck]["busy_on"],
			trip.trip_number,
		)
		second = ensure(
			"TMS Driver",
			"_Test Driver DB Second",
			{"driver_name": "_Test Driver DB Second", "status": "Active"},
		).name
		self.assertEqual(dispatch.plan_trip(load, second, self.truck)["errors"][0]["code"], "VEHICLE_BUSY")
		spare = ensure(
			"TMS Vehicle",
			"_TDB-215",
			{"plate_number": "_TDB-215", "status": "Active", "vehicle_type": "Truck"},
		).name
		self.assertEqual(dispatch.plan_trip(load, self.own, spare)["errors"][0]["code"], "DRIVER_BUSY")
		self.assertTrue(dispatch.plan_trip(load, second, spare)["ok"])
		mine = {d["driver"]: d for d in dispatch.fleet(DAY)["drivers"]}[self.own]
		self.assertEqual(mine["trip"]["trip"], trip.name)
		self.assertEqual(mine["trip"]["vehicle"], self.truck)
		frappe.db.set_value("Trip", trip.name, "status", "In Progress")
		self.assertEqual(
			{d["driver"]: d for d in dispatch.fleet(DAY)["drivers"]}[self.own]["state"], "on_trip"
		)
		# Still on the road the next day: the driver isn't free to plan (Codex, #250).
		tomorrow = {d["driver"]: d for d in dispatch.fleet(add_days(DAY, 1))["drivers"]}[self.own]
		self.assertEqual((tomorrow["state"], tomorrow["trip"]["trip"]), ("on_trip", trip.name))
		frappe.db.set_value("Trip", trip.name, "status", "Completed")
		done = {d["driver"]: d for d in dispatch.fleet(DAY)["drivers"]}[self.own]  # free again the same day
		self.assertEqual((done["state"], done["trip"]), ("available", None))
		self.assertIsNone(
			{d["driver"]: d for d in dispatch.fleet(add_days(DAY, 1))["drivers"]}[self.own]["trip"]
		)


class TestTripReviewFixes(TestFleet):
	"""Whole-app review: double-booking on every save, readable trip numbers, the suggested offer, truck posts."""

	def test_own_drivers_and_plan_trip(self):
		pass  # TestFleet's own test runs once, there

	def test_a_trip_saved_directly_cant_double_book_a_driver_or_vehicle(self):
		load = self.load(8)
		self.assertTrue(dispatch.plan_trip(load, self.own, self.truck, dry_run=False)["ok"])
		spare = ensure(
			"TMS Vehicle",
			"_TDB-216",
			{"plate_number": "_TDB-216", "status": "Active", "vehicle_type": "Truck"},
		).name
		trip = frappe.get_doc(
			{
				"doctype": "Trip",
				"status": "Planned",
				"trip_date": DAY,
				"driver": self.own,
				"vehicle": spare,
				"loads": [{"sequence": 1, "load_order": load}],
			}
		)
		self.assertRaisesRegex(frappe.ValidationError, "already on", trip.insert)

	def test_a_plan_that_missed_the_other_trip_is_refused_when_saved(self):
		"""Two plans at once: the preview check read before the other trip committed; the save's locked read sees it."""
		load = self.load(8)
		self.assertTrue(dispatch.plan_trip(load, self.own, self.truck, dry_run=False)["ok"])

		def stale(field, values, day, **kwargs):
			return {}  # the other plan's trip isn't visible to this request yet

		spare = ensure(
			"TMS Vehicle",
			"_TDB-217",
			{"plate_number": "_TDB-217", "status": "Active", "vehicle_type": "Truck"},
		).name
		with (
			patch.object(dispatch, "_committed", side_effect=stale),
			patch.object(dispatch, "_key_holder", return_value=None),
		):
			result = dispatch.plan_trip(load, self.own, spare, dry_run=False)
		self.assertFalse(result["ok"])
		self.assertEqual(result["errors"][0]["code"], "DRIVER_BUSY")  # the database's day key refused it
		self.assertEqual(frappe.db.count("Trip", {"driver": self.own, "trip_date": DAY}), 1)

	def test_different_drivers_plan_the_same_day_and_completing_frees_the_key(self):
		load = self.load(8)
		first = dispatch.plan_trip(load, self.own, self.truck, dry_run=False)
		self.assertTrue(first["ok"], first["errors"])
		other = ensure(
			"TMS Driver",
			"_Test Driver DB Other",
			{"driver_name": "_Test Driver DB Other", "status": "Active"},
		).name
		spare = ensure(
			"TMS Vehicle",
			"_TDB-219",
			{"plate_number": "_TDB-219", "status": "Active", "vehicle_type": "Truck"},
		).name
		for trip in frappe.get_all("Trip", or_filters={"driver": other, "vehicle": spare}, pluck="name"):
			frappe.delete_doc("Trip", trip, force=True, ignore_permissions=True)
		self.assertTrue(dispatch.plan_trip(load, other, spare, dry_run=False)["ok"])
		trip = frappe.get_doc("Trip", first["trip"])
		self.assertEqual(trip.driver_day_key, f"{self.own}|{DAY}")
		trip.status = "Completed"
		trip.save()
		self.assertIsNone(trip.driver_day_key)
		self.assertTrue(dispatch.plan_trip(load, self.own, self.truck, dry_run=False)["ok"])

	def test_the_backfill_leaves_a_later_overlapping_trip_unkeyed(self):
		"""Two open trips for one driver that day, saved before the keys existed: the patch keys the older one and
		leaves the later one unkeyed instead of failing the migrate."""
		from vecto.patches.v0_2 import trip_day_keys

		load = self.load(8)
		first = dispatch.plan_trip(load, self.own, self.truck, dry_run=False)
		self.assertTrue(first["ok"], first["errors"])
		spare = ensure(
			"TMS Vehicle",
			"_TDB-221",
			{"plate_number": "_TDB-221", "status": "Active", "vehicle_type": "Truck"},
		).name
		later = frappe.get_doc(
			{
				"doctype": "Trip",
				"status": "Planned",
				"trip_date": DAY,
				"driver": self.own,
				"vehicle": spare,
				"loads": [{"sequence": 1, "load_order": load}],
			}
		)
		later.flags.ignore_validate = True  # saved before the check and the keys existed
		later.insert()
		keys = [f for _field, f, _code in dispatch.DAY_KEYS + dispatch.RUNNING_KEYS]
		for name in (first["trip"], later.name):
			frappe.db.set_value("Trip", name, dict.fromkeys(keys), update_modified=False)
		trip_day_keys.execute()
		self.assertEqual(frappe.db.get_value("Trip", first["trip"], "driver_day_key"), f"{self.own}|{DAY}")
		self.assertIsNone(frappe.db.get_value("Trip", later.name, "driver_day_key"))
		self.assertEqual(frappe.db.get_value("Trip", later.name, "vehicle_day_key"), f"{spare}|{DAY}")

	def test_renaming_a_driver_moves_its_trip_keys(self):
		"""Frappe renames the trip's link; the keys built from it follow, so the old ID is free again."""
		driver = ensure(
			"TMS Driver",
			"_Test Driver DB Rename",
			{"driver_name": "_Test Driver DB Rename", "status": "Active"},
		).name
		spare = ensure(
			"TMS Vehicle",
			"_TDB-222",
			{"plate_number": "_TDB-222", "status": "Active", "vehicle_type": "Truck"},
		).name
		for trip in frappe.get_all("Trip", or_filters={"driver": driver, "vehicle": spare}, pluck="name"):
			frappe.delete_doc("Trip", trip, force=True, ignore_permissions=True)
		planned = dispatch.plan_trip(self.load(8), driver, spare, dry_run=False)
		self.assertTrue(planned["ok"], planned["errors"])
		new = frappe.rename_doc("TMS Driver", driver, f"{driver}-" + "r" * (139 - len(driver)), force=True)
		self.assertEqual(len(new), 140)  # the longest ID, plus "|YYYY-MM-DD", still fits the key
		self.assertEqual(frappe.db.get_value("Trip", planned["trip"], "driver_day_key"), f"{new}|{DAY}")
		self.assertFalse(frappe.db.exists("Trip", {"driver_day_key": f"{driver}|{DAY}"}))

	def test_renaming_a_driver_keeps_a_legacy_trip_unkeyed(self):
		"""A trip without a driver key (saved before the keys existed) stays without one after a rename."""
		driver = ensure(
			"TMS Driver",
			"_Test Driver DB Legacy",
			{"driver_name": "_Test Driver DB Legacy", "status": "Active"},
		).name
		spare = ensure(
			"TMS Vehicle",
			"_TDB-225",
			{"plate_number": "_TDB-225", "status": "Active", "vehicle_type": "Truck"},
		).name
		for trip in frappe.get_all("Trip", or_filters={"driver": driver, "vehicle": spare}, pluck="name"):
			frappe.delete_doc("Trip", trip, force=True, ignore_permissions=True)
		planned = dispatch.plan_trip(self.load(8), driver, spare, dry_run=False)
		self.assertTrue(planned["ok"], planned["errors"])
		frappe.db.set_value("Trip", planned["trip"], "driver_day_key", None, update_modified=False)
		new = frappe.rename_doc("TMS Driver", driver, f"{driver}-renamed", force=True)
		self.assertIsNone(frappe.db.get_value("Trip", planned["trip"], "driver_day_key"))
		self.assertEqual(frappe.db.get_value("Trip", planned["trip"], "driver"), new)

	def test_merging_an_idle_driver_keeps_the_others_trip_keys(self):
		one = ensure(
			"TMS Driver", "_Test Driver DB M3", {"driver_name": "_Test Driver DB M3", "status": "Active"}
		).name
		idle = ensure(
			"TMS Driver", "_Test Driver DB M4", {"driver_name": "_Test Driver DB M4", "status": "Active"}
		).name
		spare = ensure(
			"TMS Vehicle",
			"_TDB-226",
			{"plate_number": "_TDB-226", "status": "Active", "vehicle_type": "Truck"},
		).name
		for trip in frappe.get_all("Trip", or_filters={"driver": one, "vehicle": spare}, pluck="name"):
			frappe.delete_doc("Trip", trip, force=True, ignore_permissions=True)
		planned = dispatch.plan_trip(self.load(8), one, spare, dry_run=False)
		self.assertTrue(planned["ok"], planned["errors"])
		frappe.rename_doc("TMS Driver", idle, one, merge=True, force=True)
		self.assertEqual(frappe.db.get_value("Trip", planned["trip"], "driver_day_key"), f"{one}|{DAY}")

	def test_a_merge_that_double_books_a_driver_is_refused(self):
		one = ensure(
			"TMS Driver", "_Test Driver DB M1", {"driver_name": "_Test Driver DB M1", "status": "Active"}
		).name
		two = ensure(
			"TMS Driver", "_Test Driver DB M2", {"driver_name": "_Test Driver DB M2", "status": "Active"}
		).name
		trucks = [
			ensure("TMS Vehicle", p, {"plate_number": p, "status": "Active", "vehicle_type": "Truck"}).name
			for p in ("_TDB-223", "_TDB-224")
		]
		for trip in frappe.get_all(
			"Trip", or_filters={"driver": ["in", [one, two]], "vehicle": ["in", trucks]}, pluck="name"
		):
			frappe.delete_doc("Trip", trip, force=True, ignore_permissions=True)
		for driver, truck in zip((one, two), trucks, strict=True):
			self.assertTrue(dispatch.plan_trip(self.load(8), driver, truck, dry_run=False)["ok"])
		self.assertRaisesRegex(
			frappe.ValidationError,
			"Both have open trips",
			frappe.rename_doc,
			"TMS Driver",
			two,
			one,
			merge=True,
			force=True,
		)

	def test_a_busy_trip_is_named_only_to_people_who_may_read_it(self):
		load = self.load(8)
		self.assertTrue(dispatch.plan_trip(load, self.own, self.truck, dry_run=False)["ok"])
		user = user_with("Dispatcher")
		with patch.object(
			dispatch.frappe,
			"has_permission",
			side_effect=lambda doctype, *a, **k: doctype != "Trip" or a[:1] != ("read",) or len(a) < 2,
		):
			busy = {v["vehicle"]: v for v in dispatch.fleet(DAY)["vehicles"]}[self.truck]["busy_on"]
		self.assertEqual(busy, "another trip")
		frappe.set_user(user_with("Tracking Rep"))
		if not frappe.has_permission("Trip", "create"):
			with self.assertRaises(frappe.PermissionError):
				dispatch.plan_trip(load, self.own, self.truck)
		frappe.set_user(user)

	def test_an_earlier_trip_put_on_the_road_cant_join_one_already_running(self):
		load = self.load(8)
		running = dispatch.plan_trip(load, self.own, self.truck, dry_run=False)
		self.assertTrue(running["ok"], running["errors"])
		frappe.db.set_value("Trip", running["trip"], "status", "In Progress")
		spare = ensure(
			"TMS Vehicle",
			"_TDB-218",
			{"plate_number": "_TDB-218", "status": "Active", "vehicle_type": "Truck"},
		).name
		earlier = frappe.get_doc(
			{
				"doctype": "Trip",
				"status": "In Progress",
				"trip_date": add_days(DAY, -1),
				"driver": self.own,
				"vehicle": spare,
				"loads": [{"sequence": 1, "load_order": load}],
			}
		)
		self.assertRaisesRegex(frappe.ValidationError, "already on", earlier.insert)

	def test_two_trips_started_at_once_on_different_days_cant_both_run(self):
		load = self.load(8)
		running = dispatch.plan_trip(load, self.own, self.truck, dry_run=False)
		self.assertTrue(running["ok"], running["errors"])
		trip = frappe.get_doc("Trip", running["trip"])
		trip.status = "In Progress"
		trip.save()
		self.assertEqual(trip.driver_running_key, self.own)
		spare = ensure(
			"TMS Vehicle",
			"_TDB-220",
			{"plate_number": "_TDB-220", "status": "Active", "vehicle_type": "Truck"},
		).name
		later = frappe.get_doc(
			{
				"doctype": "Trip",
				"status": "In Progress",
				"trip_date": add_days(DAY, 1),
				"driver": self.own,
				"vehicle": spare,
				"loads": [{"sequence": 1, "load_order": load}],
			}
		)
		# The other request couldn't see the first trip on the road: only the running key refuses it.
		with (
			patch.object(dispatch, "_committed", return_value={}),
			patch.object(dispatch, "_key_holder", return_value=None),
		):
			self.assertRaises(frappe.UniqueValidationError, later.insert)

	def test_a_driver_id_in_other_letter_case_is_still_busy(self):
		"""Frappe stores a link as the record's own name before validate runs; this keeps it that way."""
		load = self.load(8)
		self.assertTrue(dispatch.plan_trip(load, self.own, self.truck, dry_run=False)["ok"])
		spare = ensure(
			"TMS Vehicle",
			"_TDB-221",
			{"plate_number": "_TDB-221", "status": "Active", "vehicle_type": "Truck"},
		).name
		trip = frappe.get_doc(
			{
				"doctype": "Trip",
				"status": "Planned",
				"trip_date": DAY,
				"driver": self.own.upper(),
				"vehicle": spare,
				"loads": [{"sequence": 1, "load_order": load}],
			}
		)
		self.assertRaisesRegex(frappe.ValidationError, "already on", trip.insert)

	def test_a_trip_the_snapshot_cant_load_is_named_another_trip(self):
		with patch.object(dispatch.frappe, "has_permission", side_effect=frappe.DoesNotExistError):
			self.assertEqual(dispatch._trip_title(frappe._dict(name="x", trip_number="T-1")), "another trip")

	def test_the_suggested_offer_leaves_room_for_fuel_and_charges(self):
		good = margin_bands.limits()[1]
		row = frappe._dict(total_sell=1000, total_buy=100, buy_rate=0, rate_override=0)
		self.assertEqual(dispatch.target_offer(row), flt(1000 * (1 - good / 100) - 100, 2))
		typed = frappe._dict(total_sell=1000, total_buy=100, buy_rate=0, rate_override=1)
		self.assertEqual(dispatch.target_offer(typed), dispatch.target_buy(1000))

	def test_truck_posts_show_compliance_only_for_carriers_the_user_may_read(self):
		self.load(8)
		dispatch.create_capacity(
			{"carrier": self.good, "empty_city": "Dallas", "empty_state": "TX", "free_from": f"{DAY}T06:00"},
			dry_run=False,
		)
		get_list = frappe.get_list

		def hide_carrier(doctype, *args, **kwargs):
			# The user may read no carrier: only the readable-carrier check, not compliance's own reads.
			if doctype == "Carrier" and kwargs.get("pluck") == "name":
				return []
			return get_list(doctype, *args, **kwargs)

		with patch.object(dispatch.frappe, "get_list", side_effect=hide_carrier):
			(item,) = dispatch.search_capacity(DAY)["items"]
		self.assertEqual((item["compliance"], item["compliance_reasons"]), (None, []))
		self.assertEqual((item["fits"], item["near"]), ([], []))
		(shown,) = dispatch.search_capacity(DAY)["items"]
		self.assertEqual(shown["compliance"], "compliant")


class TestCarrierOptionsMany(DispatchCase):
	def test_the_board_sees_every_carrier_past_the_option_limit(self):
		"""The load screen lists 50 options; the board's match comes from all of them (Codex, #250)."""
		load = frappe.get_doc("Load Order", self.load(8))
		self.assertEqual(len(tendering.carrier_options_many([load], limit=1)[load.name]), 1)
		self.assertGreater(len(tendering.carrier_options_many([load], limit=None)[load.name]), 1)

	def test_same_as_one_load_at_a_time(self):
		a, b = self.load(8), self.load(9, origin=self.houston)
		tendering.create_tender(a, self.good, 1700, dry_run=False)
		many = tendering.carrier_options_many([frappe.get_doc("Load Order", n) for n in (a, b)])
		for name in (a, b):
			self.assertEqual(many[name], tendering.carrier_options(name))
