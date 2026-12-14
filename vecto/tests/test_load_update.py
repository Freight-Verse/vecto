# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""vecto.api.load.update (brief 0013): allow-list, dry-run diff, stops, conflict check, lock, permissions."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import load as load_api
from vecto.services.load_edit import update_load
from vecto.tests.test_guards import walk_to
from vecto.tests.test_load_lifecycle import ensure, make_load


def codes(result):
	return [e["code"] for e in result["errors"]]


class TestLoadUpdate(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.load = make_load(po_number="_TLU-1", weight=1000)
		self.stop = self.load.stops[0].name
		self.dest = ensure(
			"TMS Location", "_Test Dest LC", {"location_name": "_Test Dest LC", "location_type": "Customer"}
		)

	def tearDown(self):
		frappe.set_user("Administrator")

	def fresh(self):
		return frappe.get_doc("Load Order", self.load.name)

	def test_dry_run_returns_the_diff_and_writes_nothing(self):
		result = update_load(self.load.name, {"po_number": "_TLU-2", "miles": 420})
		self.assertTrue(result["ok"], result["errors"])
		self.assertTrue(result["dry_run"])
		self.assertEqual(
			{(c["field"], c["from"], c["to"]) for c in result["preview"]["changes"]},
			{("po_number", "_TLU-1", "_TLU-2"), ("miles", 0, 420)},
		)
		self.assertEqual(self.fresh().po_number, "_TLU-1")

	def test_commit_applies_and_returns_the_new_modified(self):
		before = str(self.load.modified)
		result = update_load(self.load.name, {"po_number": "_TLU-3"}, modified=before, dry_run=False)
		self.assertTrue(result["ok"], result["errors"])
		self.assertEqual(self.fresh().po_number, "_TLU-3")
		self.assertNotEqual(result["modified"], before)

	def test_stale_modified_returns_load_changed(self):
		stale = str(self.load.modified)
		update_load(self.load.name, {"po_number": "_TLU-4"}, dry_run=False)
		result = update_load(self.load.name, {"miles": 10}, modified=stale, dry_run=False)
		self.assertEqual(codes(result), ["LOAD_CHANGED"])
		self.assertFalse(self.fresh().miles)

	def test_fields_outside_the_allow_list_keep_their_guard_codes(self):
		result = update_load(
			self.load.name, {"status": "Anything", "load_number": "X-1", "sell_rate": 9, "notes": "n"}
		)
		self.assertEqual(
			sorted(codes(result)),
			["FIELD_NOT_EDITABLE", "FIELD_NOT_EDITABLE", "NUMBER_FIXED", "USE_LIFECYCLE"],
		)
		self.assertEqual(
			{e["field"] for e in result["errors"]}, {"status", "load_number", "sell_rate", "notes"}
		)

	def test_values_are_checked_per_field(self):
		result = update_load(
			self.load.name, {"shipper": "", "commodity": "_no such commodity", "load_type": "Boat"}
		)
		self.assertEqual(
			{(e["code"], e["field"]) for e in result["errors"]},
			{("REQUIRED", "shipper"), ("LINK_NOT_FOUND", "commodity"), ("INVALID_OPTION", "load_type")},
		)

	def test_unchanged_values_are_no_change(self):
		result = update_load(self.load.name, {"po_number": "_TLU-1", "weight": "1000"})
		self.assertEqual(codes(result), ["NO_CHANGE"])

	def test_stops_add_update_reorder_and_remove(self):
		added = {"stop_type": "Delivery", "location": self.dest.name}
		kept = {"name": self.stop, "stop_type": "Pickup", "contact_name": "Dock 4"}
		result = update_load(self.load.name, {"stops": [added, kept]}, dry_run=False)
		self.assertTrue(result["ok"], result["errors"])
		stops = sorted(self.fresh().stops, key=lambda s: s.sequence)
		self.assertEqual([s.location for s in stops], [self.dest.name, self.load.origin])
		self.assertEqual(stops[1].name, self.stop)
		self.assertEqual(stops[1].contact_name, "Dock 4")
		fields = {c["field"] for c in result["preview"]["changes"]}
		self.assertTrue({"added", "contact_name"} <= fields, fields)

		result = update_load(self.load.name, {"stops": [{"name": stops[0].name}]}, dry_run=False)
		self.assertTrue(result["ok"], result["errors"])
		self.assertEqual([s.name for s in self.fresh().stops], [stops[0].name])
		self.assertIn("removed", {c["field"] for c in result["preview"]["changes"]})

	def test_stop_checks(self):
		result = update_load(
			self.load.name,
			{
				"stops": [
					{"name": "not-on-this-load"},
					{"location": self.dest.name, "actual_datetime": "2026-12-14 10:00:00"},
					{
						"location": self.dest.name,
						"window_start": "2026-12-14 10:00:00",
						"window_end": "2026-12-14 09:00:00",
					},
				]
			},
		)
		self.assertEqual(
			[(e["code"], e["field"]) for e in result["errors"]],
			[
				("STOP_NOT_FOUND", "stops.1"),
				("FIELD_NOT_EDITABLE", "stops.2"),
				("INVALID_WINDOW", "stops.3.window_end"),
			],
		)

	def test_editable_until_covered_then_locked(self):
		covered = make_load(po_number="_TLU-C")
		walk_to(covered, "Covered")
		self.assertTrue(update_load(covered.name, {"po_number": "_TLU-C2"})["ok"])
		walk_to_next = make_load(po_number="_TLU-D")
		walk_to(walk_to_next, "Dispatched")
		result = update_load(walk_to_next.name, {"po_number": "_TLU-D2"})
		self.assertEqual(codes(result), ["LOAD_NOT_EDITABLE"])

	def test_permission_denied(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			update_load(self.load.name, {"po_number": "_TLU-G"})

	def test_api_accepts_json_changes_and_load_number(self):
		result = load_api.update(self.load.load_number, '{"po_number": "_TLU-5"}')
		self.assertTrue(result["ok"], result["errors"])
		self.assertEqual(result["preview"]["changes"][0]["to"], "_TLU-5")

	def test_get_returns_what_update_needs(self):
		out = load_api.get(self.load.name)
		self.assertEqual(out["modified"], str(self.load.modified))
		self.assertEqual(out["stops"][0]["name"], self.stop)
		self.assertIn("contact_name", out["stops"][0])

	def test_origin_and_destination_follow_the_stops(self):
		other = ensure(
			"TMS Location",
			"_Test Other LC",
			{"location_name": "_Test Other LC", "location_type": "Warehouse"},
		)
		stops = [
			{"stop_type": "Pickup", "location": other.name},
			{"name": self.stop, "stop_type": "Pickup"},
			{"stop_type": "Delivery", "location": self.load.origin},
			{"stop_type": "Delivery", "location": self.dest.name},
		]
		result = update_load(self.load.name, {"stops": stops}, dry_run=False)
		self.assertTrue(result["ok"], result["errors"])
		doc = self.fresh()
		self.assertEqual((doc.origin, doc.destination), (other.name, self.dest.name))

	def test_lane_kept_without_pickup_or_delivery_stops(self):
		before = (self.load.origin, self.load.destination)
		update_load(self.load.name, {"stops": [{"name": self.stop, "stop_type": "Stop"}]}, dry_run=False)
		doc = self.fresh()
		self.assertEqual((doc.origin, doc.destination), before)
