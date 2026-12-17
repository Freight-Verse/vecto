# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Home: counts per stage, today's stops and Needs Attention (brief 0025)."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_datetime

from vecto.exceptions import VectoError
from vecto.services import load_overview
from vecto.services.status import STATUS_CATEGORIES, default_status
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_tendering import carrier

NOW = "2031-03-10 12:00:00"  # far from any other data on the site


class TestLoadOverview(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		clock = patch.object(load_overview, "now_datetime", return_value=get_datetime(NOW))
		clock.start()
		self.addCleanup(clock.stop)
		self.addCleanup(frappe.set_user, "Administrator")
		self.good = carrier("_Test Carrier OV Good")
		self.settings(attention_pickup_hours=24, attention_uninvoiced_days=3)

	def settings(self, **values):
		for field, value in values.items():
			frappe.db.set_single_value("TMS Settings", field, value)

	def load(self, category="Planning", pickup=None, *, scheduled=None, assigned=None, **values):
		"""A load in `category` whose pickup starts at `pickup`. Set directly: the rules only read."""
		doc = make_load(**{k: v for k, v in values.items() if k == "pickup_date"})
		fields = {"status": default_status(category), "assigned_carrier": assigned, **values}
		frappe.db.set_value("Load Order", doc.name, fields)
		frappe.db.set_value(
			"Load Stop Detail", doc.stops[0].name, {"window_start": pickup, "scheduled_datetime": scheduled}
		)
		return doc

	def items(self, *loads) -> list[dict]:
		"""Attention items about these loads, whatever else the site holds."""
		names = {doc.name for doc in loads}
		return [i for i in self.all_items() if i["load"] in names]

	def all_items(self) -> list[dict]:
		with patch.object(load_overview, "MAX_LIMIT", 100000):
			return load_overview.attention(100000)["items"]

	def codes(self, *loads) -> list[str]:
		return [i["code"] for i in self.items(*loads)]

	# --- rules ------------------------------------------------------------------------------------------------
	def test_no_carrier_is_flagged_inside_the_hours_before_pickup(self):
		inside, outside = self.load(pickup="2031-03-11 12:00:00"), self.load(pickup="2031-03-11 12:01:00")
		(item,) = self.items(inside, outside)
		self.assertEqual(
			(item["code"], item["severity"], item["action"]), ("NO_CARRIER", "warning", "tender")
		)
		self.assertEqual(item["message"], f"{inside.load_number} has no carrier and picks up in 24 h")
		self.assertEqual(item["detail"], "_Test Origin LC → _Test Dest LC · _Test Shipper LC")
		# Fixed: a carrier is assigned.
		frappe.db.set_value("Load Order", inside.name, "assigned_carrier", self.good)
		self.assertEqual(self.items(inside), [])

	def test_no_carrier_turns_urgent_once_the_pickup_has_passed(self):
		(item,) = self.items(doc := self.load("Tendering", "2031-03-10 10:00:00"))
		self.assertEqual(item["severity"], "danger")
		self.assertEqual(item["message"], f"{doc.load_number} has no carrier and was due for pickup 2 h ago")

	def test_zero_hours_flags_only_a_passed_pickup_and_unset_uses_the_default(self):
		soon, late = self.load(pickup="2031-03-10 12:30:00"), self.load(pickup="2031-03-10 11:30:00")
		self.settings(attention_pickup_hours=0)
		self.assertEqual([i["load"] for i in self.items(soon, late)], [late.name])
		# Never saved, as on a site that migrated to these fields.
		frappe.db.delete("Singles", {"doctype": "TMS Settings", "field": ["like", "attention_%"]})
		self.assertEqual(len(self.items(soon, late)), 2)
		recent = self.load("Delivered", delivery_date="2031-03-09")
		self.assertEqual(self.items(recent), [])

	def test_covered_but_not_dispatched(self):
		late = self.load("Covered", "2031-03-10 11:20:00", assigned=self.good)
		early = self.load("Covered", "2031-03-10 12:40:00", assigned=self.good)
		dispatched = self.load("Dispatched", "2031-03-10 11:20:00", assigned=self.good)
		(item,) = self.items(late, early, dispatched)
		self.assertEqual((item["code"], item["load"]), ("NOT_DISPATCHED", late.name))
		self.assertEqual(
			item["message"], f"{late.load_number} was due for pickup 40 min ago and isn't dispatched"
		)

	def test_pickup_time_falls_back_to_the_schedule_then_the_end_of_the_day(self):
		scheduled = self.load("Covered", scheduled="2031-03-10 09:00:00", assigned=self.good)
		today = self.load("Covered", pickup_date="2031-03-10", assigned=self.good)
		yesterday = self.load("Covered", pickup_date="2031-03-09", assigned=self.good)
		undated = self.load("Covered", assigned=self.good)
		late = {i["load"] for i in self.items(scheduled, today, yesterday, undated)}
		self.assertEqual(late, {scheduled.name, yesterday.name})

	def test_a_facility_in_another_time_zone_is_compared_as_the_same_moment(self):
		# Stored in site time (brief 0018), so the facility's zone changes the label, never the rule.
		doc = self.load("Covered", "2031-03-10 11:00:00", assigned=self.good)
		frappe.db.set_value("TMS Location", doc.origin, "time_zone", "America/Los_Angeles")
		self.assertIn("1 h ago", self.items(doc)[0]["message"])

	def test_one_item_per_carrier_with_a_compliance_problem(self):
		bad = carrier("_Test Carrier OV Review", "Inactive")
		blocked = carrier("_Test Carrier OV Blocked", "Do Not Use")
		self.load("Covered", "2031-03-12 08:00:00", assigned=bad)
		self.load("In Transit", "2031-03-09 08:00:00", assigned=bad)
		self.load("Delivered", "2031-03-01 08:00:00", assigned=bad)  # done: not counted
		self.load("Dispatched", "2031-03-10 08:00:00", assigned=blocked)
		self.load("Dispatched", "2031-03-10 08:00:00", assigned=self.good)
		offered = self.load("Tendering", "2031-03-14 08:00:00")
		frappe.get_doc(
			{
				"doctype": "Tender",
				"load_order": offered.name,
				"carrier": bad,
				"offered_rate": 100,
				"status": "Pending",
				"compliance_override_reason": "Test",
			}
		).insert(ignore_permissions=True)
		found = {i["carrier"]: i for i in self.all_items() if i["code"] == "CARRIER_COMPLIANCE"}
		self.assertNotIn(self.good, found)
		self.assertEqual(
			found[bad]["message"], "_Test Carrier OV Review needs a compliance review · on 3 loads"
		)
		self.assertEqual(found[bad]["detail"], "The carrier is Inactive.")
		self.assertEqual((found[bad]["action"], found[bad]["load"]), ("carrier", None))
		self.assertEqual(found[blocked]["message"], "_Test Carrier OV Blocked is blocked · on 1 load")

	def test_delivered_and_not_invoiced(self):
		old = self.load("Delivered", delivery_date="2031-03-07")
		recent = self.load("Delivered", delivery_date="2031-03-08")
		(item,) = self.items(old, recent)
		self.assertEqual(
			(item["code"], item["severity"], item["action"]), ("NOT_INVOICED", "warning", "billing")
		)
		self.assertEqual(item["message"], f"{old.load_number} was delivered 3 days ago and isn't invoiced")
		self.settings(attention_uninvoiced_days=0)
		today = self.load("Delivered", delivery_date="2031-03-10")
		(item,) = self.items(today)
		self.assertEqual(item["message"], f"{today.load_number} was delivered today and isn't invoiced")
		real = frappe.get_all
		with patch.object(
			load_overview.frappe,
			"get_all",
			side_effect=lambda dt, *a, **k: [old.name] if dt == "Sales Invoice" else real(dt, *a, **k),
		):
			self.assertEqual(self.items(old), [])

	# --- the list ---------------------------------------------------------------------------------------------
	def test_order_limit_and_total(self):
		warning = self.load(pickup="2031-03-10 13:00:00")
		late = self.load("Covered", "2031-03-10 11:00:00", assigned=self.good)
		later = self.load("Covered", "2031-03-10 11:30:00", assigned=self.good)
		self.assertEqual(
			[i["load"] for i in self.items(warning, later, late)], [late.name, later.name, warning.name]
		)
		full = load_overview.attention(50)
		first = load_overview.attention(1)
		self.assertEqual(first["items"], full["items"][:1])
		self.assertEqual(first["total"], full["total"])
		for bad in (0, 51, "x"):
			with self.assertRaises(VectoError) as e:
				load_overview.attention(bad)
			self.assertEqual(e.exception.code, "INVALID_LIMIT")

	def test_rules_and_counts_follow_the_category_not_the_name(self):
		doc = self.load("Covered", "2031-03-10 11:00:00", assigned=self.good)
		before = self.count("Covered")
		frappe.rename_doc("Load Status", default_status("Covered"), "_Test Booked Solid", force=True)
		self.assertEqual(self.codes(doc), ["NOT_DISPATCHED"])
		self.assertEqual(self.count("Covered"), before)

	def test_the_number_of_queries_doesnt_grow_with_the_loads(self):
		def queries():
			with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
				load_overview.attention(50)
			return sql.call_count

		for _i in range(2):
			self.load("Covered", "2031-03-10 11:00:00", assigned=self.good)
		queries()  # warms caches
		before = queries()
		for _i in range(4):
			self.load("Covered", "2031-03-10 11:00:00", assigned=self.good)
		self.assertEqual(queries(), before)

	# --- overview ---------------------------------------------------------------------------------------------
	def count(self, category: str) -> int:
		return {c["category"]: c["count"] for c in load_overview.overview()["by_category"]}[category]

	def test_counts_per_category_in_lifecycle_order(self):
		self.assertEqual(
			[c["category"] for c in load_overview.overview()["by_category"]], list(STATUS_CATEGORIES)
		)
		before = self.count("In Transit")
		self.load("In Transit")
		self.assertEqual(self.count("In Transit"), before + 1)

	def test_today_counts_stops_that_start_today_and_loads_at_risk(self):
		before = load_overview.overview()["today"]
		self.assertEqual(before["date"], "2031-03-10")
		self.load("Covered", "2031-03-10 00:00:00", assigned=self.good)  # today, and late
		self.load("Covered", "2031-03-10 23:59:00", assigned=self.good)  # today
		self.load("Covered", "2031-03-11 00:00:00", assigned=self.good)  # tomorrow
		self.load("Cancelled", "2031-03-10 15:00:00")
		delivery = self.load("In Transit", "2031-03-10 14:00:00", assigned=self.good)
		frappe.db.set_value("Load Stop Detail", delivery.stops[0].name, "stop_type", "Delivery")
		after = load_overview.overview()["today"]
		self.assertEqual(after["pickups"] - before["pickups"], 2)
		self.assertEqual(after["deliveries"] - before["deliveries"], 1)
		self.assertEqual(after["at_risk"] - before["at_risk"], 1)

	# --- permissions ------------------------------------------------------------------------------------------
	def test_only_what_the_user_may_read(self):
		bad = carrier("_Test Carrier OV Review", "Inactive")
		self.load("Covered", "2031-03-10 11:00:00", assigned=bad)
		delivered = self.load("Delivered", delivery_date="2031-03-01")

		frappe.set_user(user_with("Dispatcher"))  # reads loads and carriers, doesn't invoice
		codes = {i["code"] for i in self.all_items()}
		self.assertIn("CARRIER_COMPLIANCE", codes)
		self.assertNotIn("NOT_INVOICED", codes)

		real = frappe.has_permission
		with patch.object(
			load_overview.frappe,
			"has_permission",
			side_effect=lambda dt, *a, **k: dt not in ("Carrier", "Tender") and real(dt, *a, **k),
		):
			self.assertNotIn("CARRIER_COMPLIANCE", {i["code"] for i in self.all_items()})

		frappe.set_user(user_with("Desk User"))
		self.assertRaises(frappe.PermissionError, load_overview.overview)
		self.assertRaises(frappe.PermissionError, load_overview.attention)
		frappe.set_user("Administrator")
		self.assertEqual(self.codes(delivered), ["NOT_INVOICED"])

	def test_loads_hidden_by_user_permissions_arent_counted(self):
		self.load("Covered", "2031-03-10 11:00:00", assigned=self.good)
		other = frappe.get_doc({"doctype": "Shipper", "shipper_name": "_Test Shipper OV Other"}).insert()
		user = user_with("Dispatcher")
		limit = frappe.get_doc(
			{"doctype": "User Permission", "user": user, "allow": "Shipper", "for_value": other.name}
		).insert()

		def lift():
			frappe.set_user("Administrator")
			limit.delete()
			frappe.clear_cache(user=user)

		self.addCleanup(lift)
		frappe.set_user(user)
		self.assertEqual(load_overview.attention()["total"], 0)
		overview = load_overview.overview()
		self.assertEqual({c["count"] for c in overview["by_category"]}, {0})
		self.assertEqual((overview["today"]["pickups"], overview["today"]["at_risk"]), (0, 0))
