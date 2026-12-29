# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Shipment Orders (brief 0045): the stop rules, both ways to split, pricing, the plan the commit creates, the order
following its loads, every door and permissions."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services import shipment_order as so
from vecto.services.status import default_status as load_status
from vecto.tests.test_load_lifecycle import ensure
from vecto.tests.test_rating import clean_rating, line, make_sheet
from vecto.tests.test_roles import user_with
from vecto.tests.test_spa_page import website_user

EQUIPMENT = "_Test Reefer 53 SO"


def codes(result: dict) -> list[str]:
	return [e["code"] for e in result["errors"]]


def place(name, state, zip_code):
	return ensure(
		"TMS Location",
		name,
		{
			"location_name": name,
			"location_type": "Customer",
			"state": state,
			"zip_code": zip_code,
			"city": name,
		},
	).name


class ShipmentCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("shipment_test")
		clean_rating()
		# The order's weight unit falls back to this setting; a new site may have none.
		frappe.db.set_single_value("TMS Settings", "default_weight_uom", "Pound")
		self.shipper = ensure("Shipper", "_Test Shipper SO", {"shipper_name": "_Test Shipper SO"}).name
		eq = ensure("Equipment Type", EQUIPMENT, {"equipment_name": EQUIPMENT})
		frappe.db.set_value("Equipment Type", eq.name, {"max_payload": 44000, "payload_uom": "Pound"})
		self.dc = place("_Test DC SO", "IL", "60609")
		self.memphis = place("_Test Memphis SO", "TN", "38118")
		self.nashville = place("_Test Nashville SO", "TN", "37211")
		self.birmingham = place("_Test Birmingham SO", "AL", "35203")
		self.carrier = frappe.get_doc(
			{"doctype": "Carrier", "carrier_name": "_Test Carrier SO", "status": "Active"}
		).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="shipment_test")
		for role in ("Dispatcher", "Tracking Rep", "TMS Finance"):
			frappe.clear_cache(user=user_with(role))

	def stops(self, weights=(40000, 36000, 44000)):
		places = (self.memphis, self.nashville, self.birmingham)
		return [
			{
				"stop_type": "Pickup",
				"location": self.dc,
				"window_start": "2026-12-21 06:00:00",
				"window_end": "2026-12-21 14:00:00",
			},
			*(
				{
					"stop_type": "Delivery",
					"location": places[i % 3],
					"window_start": f"2026-12-{22 + i // 2} 08:00:00",
					"window_end": f"2026-12-{22 + i // 2} 12:00:00",
					"weight": w,
					"pieces": 20 + i,
					"reference": f"PO-7712{i}",
				}
				for i, w in enumerate(weights)
			),
		]

	def make(self, weights=(40000, 36000, 44000), **values):
		out = so.save(
			None,
			{
				"shipper": self.shipper,
				"customer_po": "NG-77120",
				"equipment_type": EQUIPMENT,
				"currency": "USD",
				"weight_uom": None,
				"stops": self.stops(weights),
				**values,
			},
			dry_run=False,
		)
		self.assertTrue(out["ok"], out["errors"])
		return out["order"]

	def split(self, order, mode="per_delivery"):
		dry = so.split(order["name"], mode=mode, dry_run=True)
		self.assertTrue(dry["ok"], dry["errors"])
		out = so.split(order["name"], mode=mode, confirm=dry["confirm"], dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		return dry, out


class TestShipmentOrder(ShipmentCase):
	# --- stops -----------------------------------------------------------------------------------------------
	def test_the_pickup_carries_what_is_delivered_and_totals_follow(self):
		order = self.make()
		self.assertEqual(order["stops"][0]["weight"], 120000)
		self.assertEqual(order["stops"][0]["pieces"], 20 + 21 + 22)
		self.assertEqual((order["total_weight"], order["deliveries"]), (120000, 3))
		self.assertEqual(order["pickup_date"], "2026-12-21")
		self.assertEqual(order["status_category"], "Received")
		self.assertTrue(order["shipment_number"].startswith("SO-"))
		self.assertEqual(order["source"], "Manual")

	def test_one_pickup_first_and_windows_that_end_after_they_start(self):
		stops = self.stops()
		bad = [stops[1], stops[0], *stops[2:]]
		out = so.save(None, {"shipper": self.shipper, "stops": bad}, dry_run=True)
		self.assertEqual(codes(out), ["VALIDATION"])
		stops = self.stops()
		stops[1]["window_end"] = "2026-12-21 07:00:00"
		out = so.save(None, {"shipper": self.shipper, "stops": stops}, dry_run=True)
		self.assertEqual(codes(out), ["VALIDATION"])

	def test_weights_need_a_unit(self):
		frappe.db.set_single_value("TMS Settings", "default_weight_uom", None)
		out = so.save(None, {"shipper": self.shipper, "stops": self.stops()}, dry_run=True)
		self.assertEqual(codes(out), ["VALIDATION"])
		self.assertTrue(
			so.save(None, {"shipper": self.shipper, "stops": self.stops((0,))}, dry_run=True)["ok"]
		)

	def test_came_from_is_manual_for_orders_made_here_and_never_changes(self):
		out = so.save(None, {"shipper": self.shipper, "source": "EDI 204"}, dry_run=True)
		self.assertEqual(codes(out), ["UNKNOWN_FIELD"])
		doc = frappe.get_doc(
			{"doctype": "Shipment Order", "shipper": self.shipper, "source": "Portal"}
		).insert()
		self.assertEqual(doc.source, "Manual")
		doc.source = "Email"
		doc.save()
		self.assertEqual(frappe.db.get_value("Shipment Order", doc.name, "source"), "Manual")

	def test_a_changed_payload_is_a_changed_plan(self):
		order = self.make(weights=(20000,))
		dry = so.split(order["name"], mode="fill_payload", dry_run=True)
		frappe.db.set_value("Equipment Type", EQUIPMENT, "max_payload", 44100)
		out = so.split(order["name"], mode="fill_payload", confirm=dry["confirm"], dry_run=False)
		self.assertEqual(codes(out), ["PLAN_CHANGED"])

	def test_a_pickup_needs_a_delivery(self):
		out = so.save(None, {"shipper": self.shipper, "stops": self.stops(())}, dry_run=True)
		self.assertEqual(codes(out), ["VALIDATION"])

	def test_dates_are_the_facilitys_own_day(self):
		from vecto.services.time_zones import to_system

		frappe.db.set_value("TMS Location", self.dc, "time_zone", "Asia/Tokyo")
		order = self.make()
		row = frappe.get_doc("Shipment Order", order["name"]).stops[0]
		self.assertEqual(str(row.window_start), str(to_system("2026-12-21 06:00:00", "Asia/Tokyo")))
		self.assertEqual(order["pickup_date"], "2026-12-21")
		load = frappe.get_doc("Load Order", self.split(order)[1]["loads"][0]["name"])
		self.assertEqual(str(load.pickup_date), "2026-12-21")

	def test_references_too_long_for_the_po_number_fall_back_to_the_orders_po(self):
		stops = self.stops((10000, 10000))
		for stop in stops[1:]:
			stop["reference"] = "R" * 80
		order = so.save(
			None,
			{"shipper": self.shipper, "customer_po": "NG-1", "equipment_type": EQUIPMENT, "stops": stops},
			dry_run=False,
		)["order"]
		dry = so.split(order["name"], mode="fill_payload", dry_run=True)
		self.assertTrue(any("PO Number" in w for w in dry["warnings"]))
		out = so.split(order["name"], mode="fill_payload", confirm=dry["confirm"], dry_run=False)
		load = frappe.get_doc("Load Order", out["loads"][0]["name"])
		self.assertEqual(load.po_number, "NG-1")
		self.assertIn("R" * 80, load.stops[1].instructions or "")

	def test_a_split_load_links_back_to_its_order(self):
		from vecto.services.load_query import get_load

		order = self.make()
		_, out = self.split(order)
		detail = get_load(out["loads"][0]["name"])
		self.assertEqual(detail["shipment_number"], order["shipment_number"])

	def test_a_preview_doesnt_use_a_number(self):
		from vecto.services.numbering import peek

		before = peek("Shipment Order")
		out = so.save(None, {"shipper": self.shipper}, dry_run=True)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(peek("Shipment Order"), before)

	def test_a_max_payload_needs_its_unit(self):
		doc = frappe.get_doc("Equipment Type", EQUIPMENT)
		doc.payload_uom = None
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_a_split_order_takes_a_note_from_desk_with_weights_sent_as_whole_numbers(self):
		order = self.make()
		self.split(order)
		doc = frappe.get_doc("Shipment Order", order["name"])
		for stop in doc.stops:
			stop.weight = int(stop.weight)
		doc.notes = "Dock 4"
		doc.save()
		self.assertEqual(frappe.db.get_value("Shipment Order", order["name"], "notes"), "Dock 4")

	def test_cancel_reads_the_locked_orders_load_count(self):
		order = self.make()
		frappe.db.set_value(
			"Shipment Order", order["name"], "loads_count", 1
		)  # a split that committed meanwhile
		self.assertEqual(codes(so.cancel(order["name"], reason="x", dry_run=True)), ["HAS_LOADS"])

	def test_a_recount_job_changes_nothing_when_counts_are_current(self):
		order = self.make()
		self.split(order)
		modified = frappe.db.get_value("Shipment Order", order["name"], "modified")
		so.refresh(order["name"])
		self.assertEqual(frappe.db.get_value("Shipment Order", order["name"], "modified"), modified)

	def test_pallets_are_whole(self):
		stops = self.stops((1000,))
		stops[1]["pieces"] = 2.5
		self.assertEqual(
			codes(so.save(None, {"shipper": self.shipper, "stops": stops}, dry_run=True)), ["INVALID"]
		)

	def test_loads_moving_the_order_use_a_status_still_in_its_category(self):
		order = self.make()
		_, out = self.split(order)
		planned = frappe.db.get_value("Shipment Order", order["name"], "status")
		target = so.default_status("In Progress")
		frappe.db.set_value("Shipment Order Status", target, "category", "Received")  # moved meanwhile
		frappe.db.set_value("Load Order", out["loads"][0]["name"], "status", load_status("In Transit"))
		so.refresh(order["name"])
		self.assertEqual(frappe.db.get_value("Shipment Order", order["name"], "status"), planned)

	def test_each_load_shows_its_own_weight_unit(self):
		order = self.make()
		_, out = self.split(order)
		frappe.db.set_value("Load Order", out["loads"][0]["name"], "weight_uom", "Kg")
		self.assertEqual(so.get(order["name"])["loads"][0]["weight_uom"], "Kg")

	def test_a_window_in_another_format_is_refused(self):
		stops = self.stops((1000,))
		stops[1]["window_start"] = "22/12/2026 08:00"
		self.assertEqual(
			codes(so.save(None, {"shipper": self.shipper, "stops": stops}, dry_run=True)), ["INVALID"]
		)

	def test_the_preview_names_the_sites_planned_status_and_the_activity_no_load_numbers(self):
		order = self.make()
		frappe.db.set_value(
			"Shipment Order Status", so.default_status("Planned"), "is_default_for_category", 0
		)
		other = frappe.get_doc(
			{
				"doctype": "Shipment Order Status",
				"status_name": "_Test Booked SO",
				"category": "Planned",
				"is_active": 1,
				"is_default_for_category": 1,
			}
		).insert()
		dry = so.split(order["name"], mode="per_delivery", dry_run=True)
		status = next(c for c in dry["preview"]["changes"] if c["field"] == "status")
		self.assertEqual(status["to"], other.name)
		out = so.split(order["name"], mode="per_delivery", confirm=dry["confirm"], dry_run=False)
		self.assertEqual(out["order"]["status"], other.name)
		texts = " ".join(a.get("text") or "" for a in so.get(order["name"])["activity"])
		self.assertNotIn(out["loads"][0]["load_number"], texts)

	def test_rows_are_stored_in_the_validated_order_whatever_idx_was_sent(self):
		order = self.make()
		doc = frappe.get_doc("Shipment Order", order["name"])
		doc.stops[0].idx, doc.stops[1].idx = 9, 1
		doc.save()
		doc.reload()
		self.assertEqual(doc.stops[0].stop_type, "Pickup")
		self.assertEqual([s.idx for s in doc.stops], [1, 2, 3, 4])

	def test_a_window_with_only_its_end_gives_the_date(self):
		stops = self.stops((1000,))
		stops[0]["window_start"] = None
		order = so.save(None, {"shipper": self.shipper, "stops": stops}, dry_run=False)["order"]
		self.assertEqual(order["pickup_date"], "2026-12-21")

	def test_a_new_order_is_received_whatever_the_users_default_status(self):
		frappe.defaults.set_user_default("shipment_order_status", so.default_status("Delivered"))
		try:
			order = so.save(None, {"shipper": self.shipper}, dry_run=False)["order"]
		finally:
			frappe.defaults.clear_user_default("shipment_order_status")
		self.assertEqual(order["status_category"], "Received")

	def test_a_cancelled_order_takes_no_plain_edits(self):
		order = self.make()
		so.cancel(order["name"], reason="x", dry_run=False)
		doc = frappe.get_doc("Shipment Order", order["name"])
		doc.notes = "late note"
		self.assertRaises(so.ShipmentOrderError, doc.save)

	def test_loads_moving_the_order_tell_open_lists(self):
		order = self.make()
		_, out = self.split(order)
		frappe.db.set_value("Load Order", out["loads"][0]["name"], "status", load_status("In Transit"))
		mark = len(getattr(frappe.local, "_realtime_log", None) or [])
		so.refresh(order["name"])
		log = (getattr(frappe.local, "_realtime_log", None) or [])[mark:]
		events = [e for e in log if e[0] in ("list_update", "doc_update")]
		self.assertTrue(any((e[1] or {}).get("doctype") == "Shipment Order" for e in events), events)

	def test_fill_trucks_needs_every_deliverys_weight(self):
		order = self.make(weights=(10000, 0))
		self.assertEqual(codes(so.split(order["name"], mode="fill_payload", dry_run=True)), ["NO_WEIGHT"])
		self.assertTrue(so.split(order["name"], mode="per_delivery", dry_run=True)["ok"])

	def test_null_stops_are_refused_not_cleared(self):
		order = self.make()
		out = so.save(order["name"], {"stops": None}, dry_run=True)
		self.assertEqual(codes(out), ["INVALID"])

	def test_a_billed_cancellation_is_not_a_delivery(self):
		order = self.make(weights=(10000,))
		_, out = self.split(order)
		load = out["loads"][0]["name"]
		self.move(load, "Cancelled")
		self.move(load, "Billing")
		got = so.get(order["name"])
		self.assertEqual((got["loads_count"], got["loads_delivered"]), (0, 0))
		self.assertNotEqual(got["status_category"], "Delivered")

	def test_a_new_order_takes_the_companys_currency_not_the_sites(self):
		from unittest.mock import patch

		site = frappe.db.get_default("currency")
		frappe.db.set_default("currency", "EUR")
		try:
			# The company bills in CAD; the site's default is EUR (CI has no default company of its own).
			with patch("vecto.services.rate_sheet.company_currency", return_value="CAD"):
				out = so.save(None, {"shipper": self.shipper}, dry_run=False)
		finally:
			frappe.db.set_default("currency", site)
		self.assertEqual(out["order"]["currency"], "CAD")

	def test_desk_refuses_part_pallets(self):
		order = self.make()
		doc = frappe.get_doc("Shipment Order", order["name"])
		doc.stops[1].pieces = 1.5
		self.assertRaises(so.ShipmentOrderError, doc.save)

	def test_a_dry_run_writes_nothing(self):
		before = frappe.db.count("Shipment Order")
		out = so.save(None, {"shipper": self.shipper, "stops": self.stops()}, dry_run=True)
		self.assertTrue(out["ok"], out["errors"])
		self.assertIsNone(out["order"]["shipment_number"])
		self.assertEqual(frappe.db.count("Shipment Order"), before)

	# --- split -----------------------------------------------------------------------------------------------
	def test_per_delivery_makes_one_priced_load_per_delivery_exactly_as_previewed(self):
		make_sheet(
			[line("State", "IL", "State", "TN", rate=2000, equipment_type=EQUIPMENT)], party=self.shipper
		)
		order = self.make()
		dry, out = self.split(order)
		trucks = dry["plan"]["trucks"]
		self.assertEqual(len(trucks), 3)
		self.assertEqual([t["weight"] for t in trucks], [40000, 36000, 44000])
		self.assertEqual([t["percent"] for t in trucks], [91, 82, 100])
		self.assertEqual([t["sell_rate"] for t in trucks], [2000, 2000, None])  # no IL → AL line
		self.assertTrue(trucks[2]["price_reason"])
		self.assertTrue(any("Truck 3 has no price" in w for w in dry["warnings"]))
		loads = [frappe.get_doc("Load Order", x["name"]) for x in out["loads"]]
		self.assertEqual(len(loads), 3)
		for truck, load in zip(trucks, loads, strict=True):
			self.assertEqual(load.shipment_order, order["name"])
			self.assertEqual(flt_(load.weight), truck["weight"])
			self.assertEqual([s.location for s in load.stops], [s["location"] for s in truck["stops"]])
			self.assertEqual(load.origin, self.dc)
		self.assertEqual(flt_(loads[0].sell_rate), 2000)
		self.assertEqual(out["order"]["status_category"], "Planned")
		self.assertEqual(out["order"]["loads_count"], 3)
		self.assertEqual([s["load"] for s in out["order"]["stops"][1:]], [x.name for x in loads])

	def test_a_dry_run_split_makes_no_loads_and_uses_no_numbers(self):
		order = self.make()
		before = frappe.db.count("Load Order")
		dry = so.split(order["name"], mode="per_delivery", dry_run=True)
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertEqual(frappe.db.count("Load Order"), before)
		self.assertEqual(frappe.get_doc("Shipment Order", order["name"]).status, order["status"])

	def test_fill_trucks_keeps_stop_order_and_never_splits_a_delivery(self):
		order = self.make(weights=(20000, 20000, 10000, 30000))
		dry = so.split(order["name"], mode="fill_payload", dry_run=True)
		self.assertEqual([t["weight"] for t in dry["plan"]["trucks"]], [40000, 40000])
		self.assertEqual(
			[len(t["stops"]) for t in dry["plan"]["trucks"]], [3, 3]
		)  # the pickup and two deliveries
		self.assertEqual(dry["plan"]["payload"], 44000)

	def test_an_exact_fit_shares_a_truck_and_an_oversize_delivery_gets_its_own_with_a_warning(self):
		order = self.make(weights=(24000, 20000, 50000, 1000))
		dry = so.split(order["name"], mode="fill_payload", dry_run=True)
		trucks = dry["plan"]["trucks"]
		self.assertEqual([t["weight"] for t in trucks], [44000, 50000, 1000])
		self.assertEqual([t["over"] for t in trucks], [False, True, False])
		self.assertTrue(any("Truck 2" in w and "over" in w for w in dry["warnings"]))

	def test_fill_trucks_without_a_payload_is_refused_with_a_hint(self):
		frappe.db.set_value("Equipment Type", EQUIPMENT, "max_payload", 0)
		order = self.make()
		out = so.split(order["name"], mode="fill_payload", dry_run=True)
		self.assertEqual(codes(out), ["NO_PAYLOAD"])
		self.assertTrue(out["errors"][0]["hint"])
		self.assertTrue(so.split(order["name"], mode="per_delivery", dry_run=True)["ok"])

	def test_a_payload_without_its_unit_is_not_used(self):
		frappe.db.set_value(
			"Equipment Type", EQUIPMENT, "payload_uom", None
		)  # saved before the unit was required
		order = self.make()
		self.assertIsNone(order["max_payload"])
		self.assertEqual(codes(so.split(order["name"], mode="fill_payload", dry_run=True)), ["NO_PAYLOAD"])

	def test_each_trucks_pickup_carries_that_trucks_load_and_windows_show_both_ends(self):
		order = self.make()
		dry = so.split(order["name"], mode="per_delivery", dry_run=True)
		pickups = [t["stops"][0] for t in dry["plan"]["trucks"]]
		self.assertEqual([p["weight"] for p in pickups], [40000, 36000, 44000])
		self.assertEqual([p["pieces"] for p in pickups], [20, 21, 22])
		self.assertEqual(dry["plan"]["trucks"][0]["stops"][1]["window_end"], "2026-12-22 12:00:00")

	def test_windows_are_typed_and_shown_in_the_facilitys_time_zone(self):
		from vecto.services.time_zones import to_system

		zone = "Asia/Tokyo"
		frappe.db.set_value("TMS Location", self.memphis, "time_zone", zone)
		order = self.make()
		row = frappe.get_doc("Shipment Order", order["name"]).stops[1]
		self.assertEqual(str(row.window_start), str(to_system("2026-12-22 08:00:00", zone)))
		self.assertEqual(order["stops"][1]["window_start"], "2026-12-22 08:00:00")
		self.assertEqual(order["stops"][1]["time_zone_abbr"], "JST")
		load = frappe.get_doc("Load Order", self.split(order)[1]["loads"][0]["name"])
		self.assertEqual(str(load.stops[1].window_start), str(row.window_start))  # the load keeps the moment

	def test_a_load_in_another_currency_is_left_out_of_the_orders_sell(self):
		order = self.make()
		_, out = self.split(order)
		a, b, _c = (x["name"] for x in out["loads"])
		frappe.db.set_value("Load Order", a, "total_sell", 1000)
		frappe.db.set_value("Load Order", b, {"total_sell": 500, "currency": "CAD"})
		so.refresh(order["name"])
		self.assertEqual(so.get(order["name"])["total_sell"], 1000)

	def test_a_payload_in_kilograms_is_compared_in_the_orders_unit(self):
		if not (frappe.db.exists("UOM", "Kg") and frappe.db.exists("UOM", "Pound")):
			self.skipTest("needs the Kg and Pound UOMs")
		frappe.db.set_value("Equipment Type", EQUIPMENT, {"max_payload": 20000, "payload_uom": "Kg"})
		self.assertAlmostEqual(so.payload(EQUIPMENT, "Pound"), 44092.45, places=0)

	def test_a_changed_plan_is_refused_and_a_split_order_is_not_split_again(self):
		order = self.make()
		dry = so.split(order["name"], mode="per_delivery", dry_run=True)
		other = so.split(order["name"], mode="fill_payload", dry_run=True)
		out = so.split(order["name"], mode="fill_payload", confirm=dry["confirm"], dry_run=False)
		self.assertEqual(codes(out), ["PLAN_CHANGED"])
		self.assertNotEqual(dry["confirm"], other["confirm"])
		self.split(order)
		again = so.split(order["name"], mode="per_delivery", dry_run=True)
		self.assertEqual(codes(again), ["NOT_RECEIVED"])

	def test_split_needs_equipment_and_deliveries(self):
		order = self.make(equipment_type=None)
		self.assertEqual(codes(so.split(order["name"], mode="per_delivery", dry_run=True)), ["NO_EQUIPMENT"])
		empty = so.save(None, {"shipper": self.shipper}, dry_run=False)["order"]
		self.assertEqual(codes(so.split(empty["name"], mode="per_delivery", dry_run=True)), ["NO_STOPS"])
		self.assertEqual(codes(so.split(empty["name"], mode="best", dry_run=True)), ["INVALID_MODE"])

	# --- following the loads ---------------------------------------------------------------------------------
	def move(self, name, category, **values):
		load = frappe.get_doc("Load Order", name)
		load.flags.via_lifecycle = True
		load.status = load_status(category)
		load.update(values)
		load.save(ignore_permissions=True)

	def test_the_order_follows_its_loads_and_cancelled_loads_are_left_out(self):
		order = self.make()
		_, out = self.split(order)
		a, b, c = (x["name"] for x in out["loads"])
		frappe.db.set_value("Load Order", a, "assigned_carrier", self.carrier.name)
		self.move(a, "In Transit")
		got = so.get(order["name"])
		self.assertEqual(got["status_category"], "In Progress")
		self.assertEqual(got["loads_covered"], 1)
		self.move(a, "Delivered")
		self.move(b, "Delivered")
		self.assertEqual(so.get(order["name"])["status_category"], "In Progress")
		self.move(c, "Cancelled")
		got = so.get(order["name"])
		self.assertEqual((got["loads_count"], got["loads_delivered"]), (2, 2))
		self.assertEqual(got["status_category"], "Delivered")
		self.assertTrue(any("Delivered" in a["text"] for a in got["activity"]))

	def test_cancel_is_refused_while_loads_are_open(self):
		order = self.make()
		_, out = self.split(order)
		self.assertEqual(codes(so.cancel(order["name"], dry_run=True)), ["HAS_LOADS"])
		for x in out["loads"]:
			self.move(x["name"], "Cancelled")
		done = so.cancel(order["name"], reason="Customer called off", dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(done["order"]["status_category"], "Cancelled")

	# --- every door ------------------------------------------------------------------------------------------
	def test_stops_and_status_do_not_change_after_splitting_through_a_plain_save(self):
		order = self.make()
		self.split(order)
		doc = frappe.get_doc("Shipment Order", order["name"])
		doc.stops[1].weight = 1
		self.assertRaises(so.ShipmentOrderError, doc.save)
		doc = frappe.get_doc("Shipment Order", order["name"])
		doc.status = so.default_status("Delivered")
		self.assertRaises(so.ShipmentOrderError, doc.save)
		doc = frappe.get_doc("Shipment Order", order["name"])
		doc.notes = "Dock 4"
		doc.save()

	def test_a_plain_insert_starts_received_without_loads(self):
		doc = frappe.get_doc(
			{
				"doctype": "Shipment Order",
				"shipper": self.shipper,
				"loads_count": 5,
				"stops": [{**s, "load": None} for s in self.stops()],
			}
		).insert()
		self.assertEqual(so.category_of(doc.status), "Received")
		self.assertEqual(doc.loads_count, 0)
		bad = frappe.get_doc(
			{"doctype": "Shipment Order", "shipper": self.shipper, "status": so.default_status("Planned")}
		)
		self.assertRaises(so.ShipmentOrderError, bad.insert)

	def test_a_load_cant_be_linked_to_an_order_by_hand(self):
		order = self.make()
		load = frappe.get_doc(
			{
				"doctype": "Load Order",
				"shipper": self.shipper,
				"origin": self.dc,
				"destination": self.memphis,
				"load_type": "FTL",
				"shipment_order": order["name"],
				"stops": [{"sequence": 1, "stop_type": "Pickup", "location": self.dc}],
			}
		).insert(ignore_permissions=True)
		self.assertFalse(load.shipment_order)
		_, out = self.split(order)
		made = frappe.get_doc("Load Order", out["loads"][0]["name"])
		made.shipment_order = None
		made.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Load Order", made.name, "shipment_order"), order["name"])

	# --- permissions -----------------------------------------------------------------------------------------
	def test_a_dispatcher_splits_a_tracking_rep_reads_and_a_website_user_is_refused(self):
		order = self.make()
		frappe.set_user(user_with("Tracking Rep"))
		self.assertEqual(so.get(order["name"])["actions"], [])
		self.assertEqual(codes(so.split(order["name"], mode="per_delivery", dry_run=True)), ["NOT_PERMITTED"])
		frappe.set_user(user_with("Dispatcher"))
		self.assertIn("split", so.get(order["name"])["actions"])
		self.assertTrue(so.split(order["name"], mode="per_delivery", dry_run=True)["ok"])
		frappe.set_user(website_user())
		self.assertRaises(frappe.PermissionError, so.get, order["name"])
		self.assertRaises(frappe.PermissionError, so.search)

	def test_search_by_category_view_and_text(self):
		order = self.make()
		other = self.make(customer_po="ZZ-1")
		self.split(other)
		found = so.search(category="Received", query="NG-77120")
		self.assertEqual([i["name"] for i in found["items"]], [order["name"]])
		self.assertEqual(found["items"][0]["pickup_place"], "_Test DC SO, IL")
		self.assertIn(other["name"], [i["name"] for i in so.search(view="open")["items"]])
		self.assertRaises(frappe.ValidationError, so.search, sort=[{"field": "shipper"}])


def flt_(value):
	return float(value or 0)
