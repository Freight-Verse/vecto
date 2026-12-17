# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import load as load_api
from vecto.exceptions import VectoError
from vecto.services import load_query
from vecto.services.load_lifecycle import transition
from vecto.services.status import default_status
from vecto.tests.test_load_lifecycle import make_load


class TestLoadQuery(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.prefix = f"TQ{frappe.generate_hash(length=6)}"
		self.loads = [make_load(po_number=f"{self.prefix}-{i}") for i in range(3)]

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_query_matches_po_number(self):
		result = load_query.search_loads(query=f"{self.prefix}-1")
		self.assertEqual([i["name"] for i in result["items"]], [self.loads[1].name])
		item = result["items"][0]
		self.assertEqual(item["status_category"], "Draft")
		self.assertTrue(item["url"].endswith(f"/load-order/{self.loads[1].name}"))

	def test_like_wildcards_are_literal(self):
		self.assertEqual(load_query.search_loads(query="T_" + self.prefix[2:])["items"], [])
		self.assertEqual(load_query.search_loads(query="%")["items"], [])

	def test_category_filter_uses_categories_not_names(self):
		quoting2 = frappe.get_doc(
			{
				"doctype": "Load Status",
				"status_name": "_Test Quoting 2",
				"category": "Planning",
				"sequence": 22,
			}
		).insert(ignore_permissions=True)
		moved = transition(self.loads[0].name, quoting2.name)
		self.assertTrue(moved["ok"], moved["errors"])
		names = [
			i["name"] for i in load_query.search_loads(status_category="Planning", query=self.prefix)["items"]
		]
		self.assertEqual(names, [self.loads[0].name])
		self.assertEqual(load_query.search_loads(status_category="Delivered", query=self.prefix)["items"], [])

	def test_unknown_category(self):
		with self.assertRaises(VectoError) as ctx:
			load_query.search_loads(status_category="Teleported")
		self.assertEqual(ctx.exception.code, "UNKNOWN_CATEGORY")

	def test_cursor_paging_returns_each_load_once(self):
		first = load_query.search_loads(query=self.prefix, limit=2)
		self.assertEqual(len(first["items"]), 2)
		self.assertTrue(first["has_more"])
		second = load_query.search_loads(query=self.prefix, limit=2, cursor=first["next_cursor"])
		self.assertFalse(second["has_more"])
		self.assertIsNone(second["next_cursor"])
		names = [i["name"] for i in first["items"] + second["items"]]
		self.assertEqual(sorted(names), sorted(load.name for load in self.loads))

	def test_limit_is_capped_at_50(self):
		with patch.object(load_query.frappe, "get_list", return_value=[]) as get_list:
			load_query.search_loads(limit=500)
		self.assertEqual(get_list.call_args_list[0].kwargs["limit_page_length"], 51)

	def test_invalid_cursor(self):
		with self.assertRaises(VectoError) as ctx:
			load_query.search_loads(cursor="not-a-cursor")
		self.assertEqual(ctx.exception.code, "INVALID_CURSOR")

	def test_get_summary(self):
		load = self.loads[0]
		out = load_query.get_load(load.name)
		for key in (
			"stops",
			"total_sell",
			"margin",
			"currency",
			"recent_status_log",
			"allowed_transitions",
			"url",
		):
			self.assertIn(key, out)
		self.assertEqual(out["status"], default_status("Draft"))
		self.assertEqual(out["recent_status_log"][0]["status"], out["status"])
		self.assertIn("Planning", {t["category"] for t in out["allowed_transitions"]})

	def test_permission_scoping(self):
		email = "_test_tq_norole@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": "No Role", "send_welcome_email": 0}
			).insert(ignore_permissions=True)
		frappe.set_user(email)
		self.assertRaises(frappe.PermissionError, load_query.get_load, self.loads[0].name)
		self.assertRaises(frappe.PermissionError, load_query.search_loads, query=self.prefix)
		frappe.set_user("Administrator")
		self.assertRaises(frappe.DoesNotExistError, load_query.get_load, "LOAD-NOPE")


class TestLoadListQuery(FrappeTestCase):
	"""Brief 0012: list filters, sort, total and the extra fields the list shows."""

	def setUp(self):
		frappe.set_user("Administrator")
		from vecto import install

		install.create_default_equipment_types()
		self.prefix = f"TL{frappe.generate_hash(length=6)}"
		self.carrier = frappe.get_doc(
			{"doctype": "Carrier", "carrier_name": f"_Test Carrier {self.prefix}"}
		).insert(ignore_permissions=True)
		self.a = make_load(po_number=f"{self.prefix}-a", load_type="FTL", equipment_type="Reefer", miles=900)
		self.b = make_load(po_number=f"{self.prefix}-b", load_type="LTL", equipment_type="Dry Van", miles=100)
		self.c = make_load(
			po_number=f"{self.prefix}-c", load_type="FTL", dispatcher="Administrator", miles=500
		)
		frappe.db.set_value("Load Order", self.c.name, "assigned_carrier", self.carrier.name)

	def names(self, **kwargs):
		return [i["name"] for i in load_query.search_loads(query=self.prefix, **kwargs)["items"]]

	def test_filters(self):
		self.assertEqual(set(self.names(load_type="FTL")), {self.a.name, self.c.name})
		self.assertEqual(self.names(equipment_type="Reefer"), [self.a.name])
		self.assertEqual(self.names(carrier_assigned=True), [self.c.name])
		self.assertEqual(set(self.names(carrier_assigned=False)), {self.a.name, self.b.name})
		self.assertEqual(
			set(self.names(status_category=["Draft", "Planning"])), {self.a.name, self.b.name, self.c.name}
		)
		self.assertEqual(self.names(status_category_not=["Draft"]), [])
		self.assertEqual(self.names(shipper_not=[self.a.shipper]), [])

	def test_sort_and_total(self):
		result = load_query.search_loads(query=self.prefix, sort=[{"field": "miles", "dir": "desc"}], limit=2)
		self.assertEqual([i["name"] for i in result["items"]], [self.a.name, self.c.name])
		self.assertEqual(result["total"], 3)
		self.assertTrue(result["has_more"])
		with self.assertRaises(VectoError) as ctx:
			load_query.search_loads(sort=[{"field": "shipper", "dir": "asc"}])
		self.assertEqual(ctx.exception.code, "INVALID_SORT")
		with self.assertRaises(VectoError):
			load_query.search_loads(sort=[{"field": "miles", "dir": "sideways"}])

	def test_group_by_keeps_groups_together(self):
		result = load_query.search_loads(
			query=self.prefix, group_by="load_type", sort=[{"field": "miles", "dir": "asc"}]
		)
		self.assertEqual([i["load_type"] for i in result["items"]], ["FTL", "FTL", "LTL"])
		self.assertEqual([i["name"] for i in result["items"]][:2], [self.c.name, self.a.name])
		with self.assertRaises(VectoError) as ctx:
			load_query.search_loads(group_by="notes")
		self.assertEqual(ctx.exception.code, "INVALID_GROUP_BY")

	def test_list_fields(self):
		item = next(
			i for i in load_query.search_loads(query=f"{self.prefix}-c")["items"] if i["name"] == self.c.name
		)
		self.assertEqual(item["dispatcher_title"], frappe.utils.get_fullname("Administrator"))
		self.assertEqual(item["assigned_carrier_title"], self.carrier.carrier_name)
		for key in ("load_type", "po_number", "total_sell", "total_buy", "margin", "margin_pct", "modified"):
			self.assertIn(key, item)

	def test_rest_arguments_arrive_as_json_strings(self):
		from vecto.api import load as load_api

		with patch.object(load_api.frappe, "enqueue"):
			result = load_api.search(
				query=self.prefix,
				status_category='["Draft"]',
				sort='[{"field": "miles", "dir": "asc"}]',
				carrier_assigned="0",
			)
		self.assertEqual([i["name"] for i in result["items"]], [self.b.name, self.a.name])


class TestLoadSummary(FrappeTestCase):
	"""vecto.api.load.summary (brief 0015): groups and sums over every filtered load, with permissions."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		# Once per class: Frappe rolls test data back per class, so per-test loads would add up.
		make_load(po_number="_TLS-1", sell_rate=1000, buy_rate=800)
		make_load(po_number="_TLS-2", sell_rate=500, buy_rate=0)
		make_load(po_number="_TLS-3", sell_rate=300, buy_rate=200, load_type="LTL")

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_groups_and_totals_cover_every_match(self):
		out = load_api.summary(group_by="load_type", query="_TLS-")
		by = {g["key"]: g for g in out["groups"]}
		self.assertEqual(
			(by["FTL"]["count"], by["FTL"]["total_sell"], by["FTL"]["total_buy"]), (2, 1500, 800)
		)
		self.assertEqual(by["LTL"]["margin"], 100)
		self.assertEqual(out["total"]["count"], 3)
		self.assertEqual(out["total"]["margin"], 1800 - 1000)
		self.assertEqual([g["key"] for g in out["groups"]], ["FTL", "LTL"])  # largest sell first

	def test_costed_filter_and_shipper_titles(self):
		out = load_api.summary(query="_TLS-", costed=True)
		self.assertEqual(out["total"]["count"], 2)
		self.assertEqual(out["groups"][0]["title"], "_Test Shipper LC")
		self.assertAlmostEqual(out["total"]["margin_pct"], round(300 / 1300 * 100, 2))
		self.assertEqual(load_api.search(query="_TLS-", costed="false")["total"], 1)

	def test_bad_group_and_permission(self):
		with self.assertRaises(
			frappe.ValidationError
		):  # the registry raises INVALID_GROUP_BY as a ValidationError
			load_api.summary(group_by="po_number")
		frappe.set_user("Guest")  # no read permission on Load Order at all
		with self.assertRaises(frappe.PermissionError):
			load_api.summary(query="_TLS-")


class TestStatusFilter(FrappeTestCase):
	def test_search_and_summary_filter_by_status_name(self):
		frappe.set_user("Administrator")
		draft = make_load(po_number="_TSF-1")
		moved = make_load(po_number="_TSF-2")
		transition(moved.name, default_status("Planning"))
		planning = default_status("Planning")
		found = load_api.search(query="_TSF-", status=[planning])
		self.assertEqual([i["name"] for i in found["items"]], [moved.name])
		self.assertEqual(
			load_api.search(query="_TSF-", status=draft.status)["total"], 1
		)  # REST sends a string
		groups = {g["key"]: g["count"] for g in load_api.summary(group_by="status", query="_TSF-")["groups"]}
		self.assertEqual(groups, {draft.status: 1, planning: 1})


class TestStopEvents(FrappeTestCase):
	"""vecto.api.load.stop_events (brief 0015, Calendar): stops in a range, by date field, with permissions."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.load = make_load(po_number="_TSE-1")
		doc = frappe.get_doc("Load Order", cls.load.name)
		doc.stops[0].window_start = "2026-12-14 08:00:00"
		doc.stops[0].window_end = "2026-12-14 10:00:00"
		doc.append(
			"stops",
			{
				"sequence": 2,
				"stop_type": "Delivery",
				"location": doc.destination,
				"scheduled_datetime": "2026-12-16 13:00:00",
			},
		)
		doc.save()

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_both_stops_in_range_with_window_or_scheduled_hour(self):
		out = load_api.stop_events(start="2026-12-14", end="2026-12-20", query="_TSE-")
		events = [(e["stop_type"], e["start"], e["end"]) for e in out["events"]]
		self.assertEqual(
			events,
			[
				("Pickup", "2026-12-14 08:00:00", "2026-12-14 10:00:00"),
				("Delivery", "2026-12-16 13:00:00", "2026-12-16 14:00:00"),
			],
		)
		self.assertEqual(out["events"][0]["load_number"], self.load.load_number)
		self.assertFalse(out["truncated"])

	def test_date_field_and_range_limits(self):
		self.assertEqual(
			[
				e["stop_type"]
				for e in load_api.stop_events(
					start="2026-12-14", end="2026-12-20", date_field="delivery", query="_TSE-"
				)["events"]
			],
			["Delivery"],
		)
		self.assertEqual(
			load_api.stop_events(start="2026-12-15", end="2026-12-15", query="_TSE-")["events"], []
		)
		self.assertEqual(
			len(load_api.stop_events(start="2026-12-16", end="2026-12-16", query="_TSE-")["events"]), 1
		)

	def test_window_overlapping_the_range_start_is_included(self):
		late = make_load(po_number="_TSE-2")
		doc = frappe.get_doc("Load Order", late.name)
		doc.stops[0].window_start = "2026-12-21 22:00:00"
		doc.stops[0].window_end = "2026-12-22 02:00:00"
		doc.save()
		next_day = load_api.stop_events(start="2026-12-22", end="2026-12-22", query="_TSE-2")["events"]
		self.assertEqual(
			[(e["start"], e["end"]) for e in next_day], [("2026-12-21 22:00:00", "2026-12-22 02:00:00")]
		)
		# A scheduled-only stop (one hour) ending exactly as the range starts doesn't overlap it.
		self.assertEqual(
			load_api.stop_events(start="2026-12-17", end="2026-12-17", query="_TSE-1")["events"], []
		)

	def test_pickup_date_filter_is_shared_with_search(self):
		args = {"start": "2026-12-14", "end": "2026-12-20", "query": "_TSE-1"}
		pickup = frappe.db.get_value("Load Order", self.load.name, "pickup_date")
		self.assertTrue(load_api.stop_events(**args)["events"])
		if pickup:
			self.assertEqual(
				load_api.stop_events(**args, pickup_from=str(pickup), pickup_to=str(pickup))["events"][0][
					"load"
				],
				self.load.name,
			)
		self.assertEqual(load_api.stop_events(**args, pickup_from="2030-01-01")["events"], [])

	def test_bad_input_and_permission(self):
		with self.assertRaises(frappe.ValidationError):
			load_api.stop_events(start="2026-12-14", end="2026-12-20", date_field="arrival")
		with self.assertRaises(frappe.ValidationError):
			load_api.stop_events(start="2026-12-20", end="2026-12-14")
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			load_api.stop_events(start="2026-12-14", end="2026-12-20")
