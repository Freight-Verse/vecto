# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Guards through Desk-style saves and REST (`frappe.client.set_value`). MCP path: test_mcp_guards.py."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services import guards
from vecto.services.load_lifecycle import transition
from vecto.services.status import STATUS_CATEGORIES, default_status
from vecto.tests.test_load_lifecycle import make_load


def walk_to(load, category):
	for step in STATUS_CATEGORIES[1 : STATUS_CATEGORIES.index(category) + 1]:
		result = transition(load.name, default_status(step))
		assert result["ok"], result["errors"]


class TestStatusLogAppendOnly(FrappeTestCase):
	def test_edit_remove_or_add_rows_rejected(self):
		load = make_load()
		load.status_log[0].notes = "rewritten"
		self.assertRaises(guards.StatusLogAppendOnly, load.save)

		load.reload()
		load.status_log = []
		self.assertRaises(guards.StatusLogAppendOnly, load.save)

		load.reload()
		load.append("status_log", {"status": load.status, "notes": "forged"})
		self.assertRaises(guards.StatusLogAppendOnly, load.save)

	def test_new_load_cannot_bring_its_own_log(self):
		self.assertRaises(
			guards.StatusLogAppendOnly,
			make_load,
			status_log=[{"status": default_status("Draft"), "notes": "x"}],
		)

	def test_normal_saves_and_lifecycle_still_work(self):
		load = make_load()
		load.po_number = "edited"
		load.save()
		self.assertTrue(transition(load.name, default_status("Planning"))["ok"])
		load.reload()
		self.assertEqual(len(load.status_log), 2)


class TestNumbersFixed(FrappeTestCase):
	def test_load_number_cannot_change(self):
		load = make_load()
		load.load_number = "L-HACKED"
		self.assertRaises(frappe.ValidationError, load.save)
		self.assertRaises(
			frappe.ValidationError,
			frappe.client.set_value,
			"Load Order",
			load.name,
			"load_number",
			"L-HACKED",
		)


class TestMoneyLock(FrappeTestCase):
	def test_money_locks_at_billing(self):
		load = make_load(sell_rate=1000, buy_rate=800)
		walk_to(load, "Billing")
		self.assertRaises(guards.MoneyLocked, frappe.client.set_value, "Load Order", load.name, "buy_rate", 1)
		self.assertEqual(frappe.db.get_value("Load Order", load.name, "buy_rate"), 800)

	def test_draft_billing_load_locks_all_money_fields(self):
		load = make_load(sell_rate=1000)
		walk_to(load, "Billing")
		load.reload()
		load.sell_rate = 1
		self.assertRaises(guards.MoneyLocked, load.save)
		load.reload()
		load.append(
			"accessorials", {"description": "Lumper", "quantity": 1, "rate": 50, "billable_to": "Customer"}
		)
		self.assertRaises(guards.MoneyLocked, load.save)

	def test_overridden_totals_lock_at_billing(self):
		load = make_load(sell_rate=1000, buy_rate=800, rate_override=1, total_sell=1500, total_buy=900)
		walk_to(load, "Delivered")
		frappe.client.set_value("Load Order", load.name, "total_sell", 1600)  # still editable
		walk = transition(load.name, default_status("Billing"))
		self.assertTrue(walk["ok"], walk["errors"])
		for field in guards.OVERRIDE_FIELDS:
			self.assertRaises(guards.MoneyLocked, frappe.client.set_value, "Load Order", load.name, field, 1)
		self.assertEqual(frappe.db.get_value("Load Order", load.name, "total_sell"), 1600)

	def test_money_editable_before_billing(self):
		load = make_load(buy_rate=800)
		walk_to(load, "Delivered")
		frappe.client.set_value("Load Order", load.name, "buy_rate", 750)
		self.assertEqual(frappe.db.get_value("Load Order", load.name, "buy_rate"), 750)


class TestDetailsLock(FrappeTestCase):
	"""ADR-0009: details and stops change until Covered; from Dispatched on they're fixed."""

	def test_details_editable_while_covered(self):
		load = make_load(po_number="_TDL-1")
		walk_to(load, "Covered")
		frappe.client.set_value("Load Order", load.name, "po_number", "_TDL-2")
		self.assertEqual(frappe.db.get_value("Load Order", load.name, "po_number"), "_TDL-2")

	def test_details_and_stops_lock_at_dispatched(self):
		load = make_load(po_number="_TDL-3", weight=1000)
		walk_to(load, "Dispatched")
		self.assertRaises(
			guards.DetailsLocked, frappe.client.set_value, "Load Order", load.name, "po_number", "_TDL-4"
		)
		load.reload()
		load.stops[0].contact_name = "Dock 9"
		self.assertRaises(guards.DetailsLocked, load.save)
		load.reload()
		load.append("stops", {"sequence": 2, "stop_type": "Delivery", "location": load.destination})
		self.assertRaises(guards.DetailsLocked, load.save)

	def test_locked_load_still_records_actual_times_and_moves_on(self):
		load = make_load(weight=1000)
		walk_to(load, "Dispatched")
		load.reload()
		load.stops[0].actual_datetime = "2026-12-14 10:00:00"
		load.save()
		walk_to_next = transition(load.name, default_status("In Transit"))
		self.assertTrue(walk_to_next["ok"], walk_to_next["errors"])


class TestStopTimesOnEverySave(FrappeTestCase):
	"""Whole-app review: actual times, the planned time and the dates follow the same rules on a plain save."""

	def test_actual_times_record_from_dispatched_on_and_never_backwards(self):
		load = make_load(weight=1000)
		load.stops[0].actual_datetime = "2026-12-14 10:00:00"
		self.assertRaisesRegex(frappe.ValidationError, "once the load is in transit", load.save)
		load = make_load(weight=1000)
		walk_to(load, "Dispatched")
		load.reload()
		load.stops[0].actual_datetime = "2026-12-14 14:00:00"
		load.stops[0].actual_departure = "2026-12-14 13:00:00"
		self.assertRaisesRegex(frappe.ValidationError, "departure can't be before arrival", load.save)
		load.reload()
		load.stops[0].actual_datetime = frappe.utils.add_days(frappe.utils.now_datetime(), 2)
		self.assertRaisesRegex(frappe.ValidationError, "in the future", load.save)

	def test_a_closed_loads_actual_times_cant_be_cleared(self):
		load = make_load(weight=1000)
		frappe.db.set_value("Load Stop Detail", load.stops[0].name, "actual_datetime", "2026-12-14 10:00:00")
		frappe.db.set_value("Load Order", load.name, "status", default_status("Closed"))
		load.reload()
		load.stops[0].actual_datetime = None
		self.assertRaisesRegex(frappe.ValidationError, "once the load is in transit", load.save)

	def test_the_planned_time_follows_a_moved_window(self):
		load = make_load(weight=1000)
		stop = load.stops[0]
		stop.window_start = "2026-12-28 08:00:00"
		load.save()
		self.assertEqual(str(load.stops[0].scheduled_datetime), "2026-12-28 08:00:00")
		load.stops[0].window_start = "2027-01-03 08:00:00"
		load.stops[0].window_end = "2027-01-03 10:00:00"
		load.save()
		self.assertEqual(str(load.stops[0].scheduled_datetime), "2027-01-03 08:00:00")

	def test_a_planned_time_set_with_the_window_move_stays(self):
		load = make_load(weight=1000)
		load.stops[0].window_start = "2026-12-28 09:00:00"
		load.save()
		load.stops[0].window_start = "2026-12-28 10:00:00"
		load.stops[0].window_end = "2026-12-28 12:00:00"
		load.stops[0].scheduled_datetime = "2026-12-28 10:30:00"
		load.save()
		self.assertEqual(str(load.stops[0].scheduled_datetime), "2026-12-28 10:30:00")

	def test_the_load_editor_doesnt_take_a_planned_time(self):
		self.assertNotIn("scheduled_datetime", guards.STOP_FIELDS)
		self.assertIn("scheduled_datetime", guards.STOP_LOCKED_FIELDS)
		self.assertNotIn("pickup_date", guards.DETAIL_FIELDS)
		self.assertIn("pickup_date", guards.DETAIL_LOCKED_FIELDS)

	def test_dates_and_planned_times_lock_at_dispatch(self):
		load = make_load(weight=1000)
		walk_to(load, "Dispatched")
		for change in (
			lambda d: setattr(d, "pickup_date", frappe.utils.add_days(frappe.utils.nowdate(), 9)),
			lambda d: setattr(d.stops[0], "scheduled_datetime", "2027-02-01 08:00:00"),
		):
			load.reload()
			change(load)
			self.assertRaisesRegex(frappe.ValidationError, "locked", load.save)
