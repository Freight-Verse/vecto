# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Exceptions: the rules job, opening by hand, assign, snooze, resolve and the vocabulary (brief 0042 part 2)."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, get_datetime, now_datetime

from vecto.services import exceptions
from vecto.services.status import default_status
from vecto.tests.test_load_lifecycle import ensure, make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_tendering import carrier


class TestExceptions(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.dest = ensure(
			"TMS Location",
			"_Test Dest EX",
			{"location_name": "_Test Dest EX", "location_type": "Customer", "city": "Atlanta", "state": "GA"},
		)
		self.load = make_load()
		self.load.append(
			"stops",
			{
				"sequence": 2,
				"stop_type": "Delivery",
				"location": self.dest.name,
				"window_start": add_to_date(now_datetime(), hours=4),
				"window_end": add_to_date(now_datetime(), hours=6),
			},
		)
		self.load.save(ignore_permissions=True)
		self.pickup, self.delivery = sorted(self.load.stops, key=lambda s: s.sequence)
		self.status("Covered")
		self.commit = patch("frappe.db.commit")  # the job commits per load; keep the test's rollback
		self.commit.start()
		frappe.db.savepoint(
			"exceptions_test"
		)  # each test undoes its own changes (types switched off, renames)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="exceptions_test")
		self.commit.stop()

	def status(self, category):
		frappe.db.set_value("Load Order", self.load.name, "status", default_status(category))

	def stop(self, row, **values):
		frappe.db.set_value("Load Stop Detail", row.name, values)

	def mine(self, rule=None, status=("Open", "Snoozed")):
		filters = {"load_order": self.load.name, "status": ["in", status]}
		if rule:
			filters["rule"] = rule
		return frappe.get_all(
			"Load Exception", filters=filters, fields=["name", "rule", "stop", "status", "reason", "title"]
		)

	def late_pickup(self):
		self.stop(self.pickup, window_end=add_to_date(now_datetime(), hours=-1))
		exceptions.run_rules()
		return self.mine("late_pickup")[0]

	# --- the rules job ---
	def test_a_late_pickup_opens_once_and_clears_when_the_truck_arrives(self):
		self.stop(self.pickup, window_end=add_to_date(now_datetime(), hours=-1))
		exceptions.run_rules()
		opened = self.mine("late_pickup")
		self.assertEqual(len(opened), 1)
		self.assertEqual(opened[0].stop, self.pickup.name)
		row = frappe.get_doc("Load Exception", opened[0].name)
		self.assertTrue(row.exception_number.startswith("X-"))
		self.assertEqual((row.exception_type, row.severity), ("Late for Pickup", "Critical"))
		self.assertEqual(
			get_datetime(row.act_by), add_to_date(get_datetime(row.opened_at), minutes=30)
		)  # the type's act-within
		exceptions.run_rules()  # idempotent
		self.assertEqual(len(self.mine("late_pickup")), 1)
		self.stop(self.pickup, actual_datetime=now_datetime())
		exceptions.run_rules()
		self.assertEqual(self.mine("late_pickup"), [])
		closed = frappe.get_doc("Load Exception", opened[0].name)
		self.assertEqual((closed.status, closed.reason, closed.open_key), ("Resolved", "Cleared", None))

	def test_the_database_refuses_a_second_open_exception_for_one_cause(self):
		spec = {"load": self.load.name, "rule": "late_pickup", "stop": self.pickup.name, "title": "x"}
		kind = exceptions._active_types()["late_pickup"]
		self.assertEqual(exceptions._open_from_rule(spec, kind, now_datetime()), 1)
		self.assertEqual(
			exceptions._open_from_rule(spec, kind, now_datetime()), 0
		)  # another run got there first
		self.assertEqual(len(self.mine("late_pickup")), 1)

	def test_a_confirmed_appointment_is_a_missed_appointment_not_a_late_pickup(self):
		confirmed = frappe.db.get_value("Appointment Status", {"category": "Confirmed"}, "name")
		self.stop(self.pickup, window_end=add_to_date(now_datetime(), hours=-1), appointment_status=confirmed)
		exceptions.run_rules()
		self.assertEqual([r.rule for r in self.mine()], ["missed_appointment"])

	def test_a_rule_whose_type_is_off_opens_nothing_but_still_clears(self):
		row = self.late_pickup()
		frappe.db.set_value("Exception Type", "Late for Pickup", "is_active", 0)
		self.stop(self.pickup, actual_datetime=now_datetime())
		exceptions.run_rules()
		self.assertEqual(frappe.db.get_value("Load Exception", row.name, "status"), "Resolved")
		self.stop(
			self.delivery, window_end=add_to_date(now_datetime(), hours=-1)
		)  # not a pickup: still nothing
		other = make_load()
		frappe.db.set_value("Load Order", other.name, "status", default_status("Covered"))
		frappe.db.set_value(
			"Load Stop Detail", other.stops[0].name, "window_end", add_to_date(now_datetime(), hours=-1)
		)
		exceptions.run_rules()
		self.assertFalse(
			frappe.db.exists("Load Exception", {"load_order": other.name, "rule": "late_pickup"})
		)

	def test_an_overdue_check_call_opens_and_a_check_call_clears_it(self):
		self.status("In Transit")
		self.stop(self.pickup, actual_datetime=add_to_date(now_datetime(), hours=-4))
		self.stop(self.pickup, actual_departure=add_to_date(now_datetime(), hours=-3))
		exceptions.run_rules()
		self.assertEqual(len(self.mine("check_call_overdue")), 1)
		frappe.get_doc(
			{
				"doctype": "Load Event",
				"load_order": self.load.name,
				"event_type": "Check Call",
				"location_text": "Meridian, MS",
			}
		).insert()
		exceptions.run_rules()
		self.assertEqual(self.mine("check_call_overdue"), [])

	def test_an_eta_past_the_delivery_window_is_late_delivery(self):
		self.status("In Transit")
		self.stop(self.pickup, actual_datetime=add_to_date(now_datetime(), hours=-1))
		frappe.get_doc(
			{
				"doctype": "Load Event",
				"load_order": self.load.name,
				"event_type": "Check Call",
				"location_text": "Meridian, MS",
				"eta": add_to_date(now_datetime(), hours=7),
				"eta_stop": self.delivery.name,
			}
		).insert()
		exceptions.run_rules()
		late = self.mine("late_delivery")
		self.assertEqual((len(late), late[0].stop), (1, self.delivery.name))

	def test_a_carrier_that_fell_off_opens_until_a_tender_is_accepted_again(self):
		self.status("Planning")
		name = carrier("_Test Carrier EX")
		tender = frappe.get_doc(
			{"doctype": "Tender", "load_order": self.load.name, "carrier": name, "status": "Pending"}
		).insert()
		frappe.db.set_value("Tender", tender.name, "status", "Accepted")
		exceptions.run_rules()
		fell = self.mine("carrier_fell_off")
		self.assertEqual(len(fell), 1)
		self.assertIn("_Test Carrier EX", fell[0].title)
		self.status("Covered")
		exceptions.run_rules()
		self.assertEqual(self.mine("carrier_fell_off"), [])

	def test_detention_counts_the_facilitys_free_time(self):
		self.status("In Transit")
		frappe.db.set_value("TMS Location", self.dest.name, "free_time_minutes", 60)
		self.stop(
			self.pickup,
			actual_datetime=add_to_date(now_datetime(), hours=-3),
			actual_departure=now_datetime(),
		)
		self.stop(self.delivery, actual_datetime=add_to_date(now_datetime(), minutes=-50))
		exceptions.run_rules()
		self.assertEqual(self.mine("detention"), [])  # 50 of 60 minutes
		self.stop(self.delivery, actual_datetime=add_to_date(now_datetime(), minutes=-70))
		exceptions.run_rules()
		self.assertEqual(len(self.mine("detention")), 1)

	def test_a_missing_pod_follows_the_setting_and_clears_when_received(self):
		self.status("Delivered")
		self.stop(self.delivery, actual_datetime=add_to_date(now_datetime(), hours=-30))
		with patch("vecto.services.exceptions.pod_due_hours", return_value=48):
			exceptions.run_rules()
		self.assertEqual(self.mine("pod_missing"), [])
		exceptions.run_rules()  # the default 24 hours
		self.assertEqual(len(self.mine("pod_missing")), 1)
		frappe.db.set_value("Load Order", self.load.name, "pod_received", 1)
		exceptions.run_rules()
		self.assertEqual(self.mine("pod_missing"), [])

	def test_a_cancelled_load_clears_its_exceptions(self):
		self.late_pickup()
		self.status("Cancelled")
		exceptions.run_rules()
		self.assertEqual(self.mine(), [])

	def test_a_snoozed_exception_comes_back_when_its_time_passes(self):
		row = self.late_pickup()
		self.assertTrue(exceptions.snooze(row.name, 30, dry_run=False)["ok"])
		self.assertEqual(frappe.db.get_value("Load Exception", row.name, "status"), "Snoozed")
		exceptions.run_rules(now=add_to_date(now_datetime(), minutes=31))
		self.assertEqual(frappe.db.get_value("Load Exception", row.name, "status"), "Open")

	# --- by hand ---
	def test_open_by_hand_takes_a_manual_type_and_previews_first(self):
		values = {
			"load": self.load.load_number,
			"exception_type": "Document Problem",
			"title": "BOL unreadable",
		}
		dry = exceptions.open_exception(values)
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertEqual(self.mine(), [])
		done = exceptions.open_exception(values, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(done["item"]["title"], "BOL unreadable")
		refused = exceptions.open_exception({**values, "exception_type": "Late for Pickup"})
		self.assertEqual(refused["errors"][0]["code"], "INVALID_TYPE")
		self.assertEqual(exceptions.open_exception({**values, "title": " "})["errors"][0]["code"], "REQUIRED")
		self.status("Cancelled")
		self.assertEqual(exceptions.open_exception(values)["errors"][0]["code"], "LOAD_CLOSED")

	def test_assign_snooze_and_resolve_preview_then_commit(self):
		row = self.late_pickup()
		dispatcher = user_with("Dispatcher")
		frappe.set_user(dispatcher)
		dry = exceptions.assign(row.name)
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertIsNone(frappe.db.get_value("Load Exception", row.name, "assigned_to"))
		self.assertTrue(exceptions.assign(row.name, dry_run=False)["ok"])
		self.assertEqual(frappe.db.get_value("Load Exception", row.name, "assigned_to"), dispatcher)
		self.assertEqual(exceptions.assign(row.name)["errors"][0]["code"], "NO_CHANGE")
		self.assertEqual(exceptions.snooze(row.name, 2)["errors"][0]["code"], "INVALID_VALUE")
		self.assertEqual(exceptions.resolve_exception(row.name, "")["errors"][0]["code"], "REQUIRED")
		self.assertEqual(
			exceptions.resolve_exception(row.name, "Cleared")["errors"][0]["code"], "INVALID_REASON"
		)
		done = exceptions.resolve_exception(row.name, "Carrier Delay", note="Truck broke down", dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		saved = frappe.get_doc("Load Exception", row.name)
		self.assertEqual(
			(saved.status, saved.reason, saved.resolved_by), ("Resolved", "Carrier Delay", dispatcher)
		)
		self.assertEqual(exceptions.snooze(row.name, 60)["errors"][0]["code"], "RESOLVED")
		# Covered is before tracking: the note is a comment on the load's Activity
		self.assertTrue(
			frappe.db.exists(
				"Comment",
				{
					"reference_doctype": "Load Order",
					"reference_name": self.load.name,
					"content": ["like", "%Truck broke down%"],
				},
			)
		)

	def test_a_tracked_loads_resolve_note_is_a_load_event(self):
		self.status("In Transit")
		row = frappe.get_doc(
			{
				"doctype": "Load Exception",
				"load_order": self.load.name,
				"exception_type": "Other",
				"title": "x",
			}
		).insert()
		self.assertTrue(exceptions.resolve_exception(row.name, "Other", note="Sorted", dry_run=False)["ok"])
		event = frappe.get_all(
			"Load Event", filters={"load_order": self.load.name}, fields=["category", "notes"]
		)
		self.assertEqual(event[0].category, "Note")
		self.assertIn("Sorted", event[0].notes)

	def test_a_stale_modified_is_refused(self):
		row = self.late_pickup()
		got = exceptions.assign(row.name, modified="2000-01-01 00:00:00")
		self.assertEqual(got["errors"][0]["code"], "RECORD_CHANGED")

	def test_resolve_emails_the_customer_only_when_chosen_and_as_previewed(self):
		row = self.late_pickup()
		shipper = frappe.get_doc("Shipper", self.load.shipper)
		shipper.set("contacts", [{"contact_name": "Dana Ruiz", "email": "dana@example.com"}])
		shipper.save(ignore_permissions=True)
		with patch("vecto.services.exceptions._outgoing_account", return_value=False):
			got = exceptions.resolve_exception(row.name, "Carrier Delay", email_customer=True)
		self.assertEqual(got["errors"][0]["code"], "NO_EMAIL_ACCOUNT")
		with (
			patch("vecto.services.exceptions._outgoing_account", return_value=True),
			patch("frappe.core.doctype.communication.email.make", return_value={"name": "C1"}) as make,
		):
			dry = exceptions.resolve_exception(
				row.name, "Carrier Delay", note="New ETA 11:00", email_customer=True
			)
			self.assertTrue(dry["ok"], dry["errors"])
			self.assertEqual(dry["email"]["to"], "dana@example.com")
			make.assert_not_called()
			stale = exceptions.resolve_exception(
				row.name,
				"Carrier Delay",
				note="New ETA 12:00",
				email_customer=True,
				confirm=dry["confirm"],
				dry_run=False,
			)
			self.assertEqual(stale["errors"][0]["code"], "PREVIEW_CHANGED")
			done = exceptions.resolve_exception(
				row.name,
				"Carrier Delay",
				note="New ETA 11:00",
				email_customer=True,
				confirm=dry["confirm"],
				dry_run=False,
			)
			self.assertTrue(done["ok"], done["errors"])
			self.assertEqual(make.call_args.kwargs["recipients"], "dana@example.com")
			self.assertEqual(make.call_args.kwargs["doctype"], "Load Order")
		other = exceptions.open_exception(
			{"load": self.load.name, "exception_type": "Other", "title": "x"}, dry_run=False
		)["exception"]
		with patch("frappe.core.doctype.communication.email.make") as make:
			exceptions.resolve_exception(other, "Carrier Delay", dry_run=False)
			make.assert_not_called()  # no email unless chosen

	# --- every door ---
	def test_a_plain_save_changes_only_the_note(self):
		row = frappe.get_doc("Load Exception", self.late_pickup().name)
		row.note = "Called the carrier"
		row.save()
		for field, value in (("status", "Resolved"), ("assigned_to", "Administrator"), ("title", "x")):
			row.reload()
			row.set(field, value)
			with self.assertRaises(exceptions.ExceptionError):
				row.save()

	def test_a_plain_insert_opens_only_a_manual_type_as_new(self):
		with self.assertRaises(exceptions.ExceptionError):
			frappe.get_doc(
				{
					"doctype": "Load Exception",
					"load_order": self.load.name,
					"exception_type": "Late for Pickup",
					"title": "x",
				}
			).insert()
		doc = frappe.get_doc(
			{
				"doctype": "Load Exception",
				"load_order": self.load.name,
				"exception_type": "Other",
				"title": "x",
				"status": "Resolved",
				"assigned_to": "Administrator",
				"open_key": "planted",
			}
		).insert()
		self.assertEqual(
			(doc.status, doc.assigned_to, doc.open_key, doc.rule), ("Open", None, None, "manual")
		)

	# --- reads and permissions ---
	def test_search_is_by_act_by_with_counts_and_needs_read(self):
		first = self.late_pickup()
		hand = exceptions.open_exception(
			{"load": self.load.name, "exception_type": "Document Problem", "title": "BOL"}, dry_run=False
		)["exception"]
		got = exceptions.search(load=self.load.name)
		self.assertEqual([i["name"] for i in got["items"]], [first.name, hand])  # 30 min before 1440
		self.assertEqual(got["items"][0]["load_number"], self.load.load_number)
		counts = {c["exception_type"]: c["count"] for c in got["counts"]}
		self.assertEqual(counts, {"Late for Pickup": 1, "Document Problem": 1})
		self.assertEqual(exceptions.search(load=self.load.name, owner="me")["total"], 0)
		number = frappe.db.get_value("Load Exception", first.name, "exception_number")
		detail = exceptions.get(number)  # by its number, as people quote it
		self.assertIn("resolve", detail["actions"])
		self.assertTrue(any("Exception opened" in t["text"] for t in detail["timeline"]))
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			exceptions.search()

	def test_a_read_only_role_cant_work_an_exception(self):
		row = self.late_pickup()
		frappe.set_user(user_with("TMS Finance"))
		self.assertTrue(exceptions.search(load=self.load.name)["total"])
		self.assertEqual(exceptions.assign(row.name)["errors"][0]["code"], "NOT_PERMITTED")
		self.assertEqual(exceptions.get(row.name)["actions"], [])

	def test_a_website_user_reads_nothing(self):
		frappe.set_user(user_with("Customer"))
		with self.assertRaises(frappe.PermissionError):
			exceptions.search()

	# --- vocabulary ---
	def test_a_tms_admin_renames_a_type_and_the_rule_keeps_working(self):
		got = exceptions.save_vocab(
			"Exception Type",
			"Late for Pickup",
			{"exception_type_name": "Truck Late at Pickup"},
			dry_run=False,
		)
		self.assertTrue(got["ok"], got["errors"])
		self.assertEqual(frappe.db.get_value("Exception Type", "Truck Late at Pickup", "rule"), "late_pickup")
		self.stop(self.pickup, window_end=add_to_date(now_datetime(), hours=-1))
		exceptions.run_rules()
		self.assertEqual(
			frappe.db.get_value("Load Exception", self.mine("late_pickup")[0].name, "exception_type"),
			"Truck Late at Pickup",
		)
		bad = exceptions.save_vocab(
			"Exception Type", None, {"exception_type_name": "X", "rule": "teleport", "severity": "Info"}
		)
		self.assertEqual(bad["errors"][0]["code"], "INVALID_VALUE")
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(
			exceptions.save_vocab("Exception Reason", None, {"reason_name": "Y", "category": "Other"})[
				"errors"
			][0]["code"],
			"NOT_PERMITTED",
		)

	def test_an_open_exception_follows_a_new_eta(self):
		self.status("In Transit")
		self.stop(self.pickup, actual_datetime=add_to_date(now_datetime(), hours=-1))

		def call(hours):
			frappe.get_doc(
				{
					"doctype": "Load Event",
					"load_order": self.load.name,
					"event_type": "Check Call",
					"location_text": "Meridian, MS",
					"eta": add_to_date(now_datetime(), hours=hours),
					"eta_stop": self.delivery.name,
				}
			).insert()
			exceptions.run_rules()
			return frappe.get_doc("Load Exception", self.mine("late_delivery")[0].name)

		first = call(7)
		exceptions.assign(first.name, dry_run=False)
		later = call(9)
		self.assertEqual(later.name, first.name)
		self.assertNotEqual(later.title, first.title)  # the new ETA
		self.assertEqual(later.assigned_to, "Administrator")  # kept
		self.assertEqual(get_datetime(later.opened_at), get_datetime(first.opened_at))

	def test_the_only_cleared_reason_keeps_its_category(self):
		got = exceptions.save_vocab("Exception Reason", "Cleared", {"category": "Other"})
		self.assertEqual(got["errors"][0]["code"], "LAST_CLEARED")
		renamed = exceptions.save_vocab("Exception Reason", "Cleared", {"reason_name": "Cause Gone"})
		self.assertTrue(renamed["ok"], renamed["errors"])  # renaming is fine

	def test_migrate_doesnt_add_back_a_renamed_manual_type(self):
		from vecto.install import create_default_exception_vocabulary

		frappe.rename_doc("Exception Type", "Document Problem", "Paperwork", force=True)
		create_default_exception_vocabulary()
		self.assertFalse(frappe.db.exists("Exception Type", "Document Problem"))

	def test_a_resolved_exception_stays_resolved_while_its_cause_lasts(self):
		row = self.late_pickup()
		exceptions.resolve_exception(row.name, "Carrier Delay", note="Called", dry_run=False)
		exceptions.run_rules()
		self.assertEqual(self.mine("late_pickup"), [])  # not opened again for the same cause
		self.stop(self.pickup, actual_datetime=now_datetime())
		exceptions.run_rules()  # the cause is gone: the key is released
		self.assertIsNone(frappe.db.get_value("Load Exception", row.name, "open_key"))
		self.stop(self.pickup, actual_datetime=None, window_end=add_to_date(now_datetime(), hours=-2))
		exceptions.run_rules()  # a new occurrence opens a new one
		self.assertEqual(len(self.mine("late_pickup")), 1)

	def test_one_open_exception_per_load_and_rule_naming_the_earliest_stop(self):
		frappe.db.set_value("Load Order", self.load.name, "status", default_status("Planning"))
		self.load.reload()
		self.load.append(
			"stops",
			{
				"sequence": 3,
				"stop_type": "Pickup",
				"location": self.dest.name,
				"window_end": add_to_date(now_datetime(), hours=-1),
			},
		)
		self.load.save(ignore_permissions=True)
		self.status("Covered")
		row = self.late_pickup()
		self.assertEqual(len(self.mine("late_pickup")), 1)
		self.assertEqual(row.stop, self.pickup.name)
		self.stop(
			self.pickup, actual_datetime=now_datetime()
		)  # the first is reached: it names the next late pickup
		exceptions.run_rules()
		after = self.mine("late_pickup")
		self.assertEqual((len(after), after[0].name), (1, row.name))
		self.assertNotEqual(after[0].stop, self.pickup.name)

	def test_the_only_cleared_reason_is_kept_by_every_door(self):
		doc = frappe.get_doc("Exception Reason", "Cleared")
		doc.category = "Other"
		with self.assertRaises(exceptions.ExceptionError):
			doc.save()
		with self.assertRaises(exceptions.ExceptionError):
			frappe.delete_doc("Exception Reason", "Cleared")

	def test_a_new_late_stop_opens_after_the_last_one_was_resolved(self):
		confirmed = frappe.db.get_value("Appointment Status", {"category": "Confirmed"}, "name")
		self.status("In Transit")
		self.stop(self.pickup, window_end=add_to_date(now_datetime(), hours=-3), appointment_status=confirmed)
		self.stop(
			self.delivery, window_end=add_to_date(now_datetime(), hours=-1), appointment_status=confirmed
		)
		exceptions.run_rules()
		first = self.mine("missed_appointment")[0]
		self.assertEqual(first.stop, self.pickup.name)
		exceptions.resolve_exception(first.name, "Carrier Delay", dry_run=False)
		self.stop(
			self.pickup, actual_datetime=now_datetime()
		)  # reached; the delivery's appointment is missed too
		exceptions.run_rules()
		now_open = self.mine("missed_appointment")
		self.assertEqual((len(now_open), now_open[0].stop), (1, self.delivery.name))

	def test_a_second_pickup_on_the_way_can_be_late(self):
		self.status("In Transit")
		self.stop(self.pickup, actual_datetime=add_to_date(now_datetime(), hours=-5))
		frappe.db.set_value(
			"Load Stop Detail",
			self.delivery.name,
			{"stop_type": "Pickup", "window_end": add_to_date(now_datetime(), hours=-1)},
		)
		exceptions.run_rules()
		self.assertEqual(self.mine("late_pickup")[0].stop, self.delivery.name)

	def test_the_job_counts_only_what_it_kept(self):
		confirmed = frappe.db.get_value("Appointment Status", {"category": "Confirmed"}, "name")
		self.stop(self.pickup, window_end=add_to_date(now_datetime(), hours=-1))
		self.stop(
			self.delivery, window_end=add_to_date(now_datetime(), hours=-1), appointment_status=confirmed
		)
		real = exceptions._open_from_rule
		mine, others = [], []

		def flaky(spec, kind, now):
			if spec["load"] != self.load.name:
				others.append(real(spec, kind, now))
				return others[-1]
			mine.append(spec["rule"])
			if len(mine) == 2:
				raise frappe.ValidationError("boom")  # the load's second change fails
			return real(spec, kind, now)

		with patch("vecto.services.exceptions._open_from_rule", side_effect=flaky), patch("frappe.log_error"):
			counts = exceptions.run_rules()
		self.assertEqual(len(mine), 2)
		self.assertEqual(self.mine(), [])  # both of this load's changes were rolled back
		self.assertEqual(counts["opened"], sum(others))  # and neither is counted

	def test_an_in_transit_load_with_no_times_is_overdue_and_stays_put(self):
		self.status("In Transit")
		exceptions.run_rules()
		self.assertEqual(len(self.mine("check_call_overdue")), 1)
		self.assertEqual(exceptions.run_rules()["refreshed"], 0)

	def test_a_later_overdue_check_call_opens_after_a_resolve(self):
		self.status("In Transit")
		self.stop(self.pickup, actual_datetime=add_to_date(now_datetime(), hours=-6))
		exceptions.run_rules()
		row = self.mine("check_call_overdue")[0]
		exceptions.resolve_exception(row.name, "Carrier Delay", dry_run=False)
		frappe.db.set_value("Load Exception", row.name, "resolved_at", add_to_date(now_datetime(), hours=-4))
		frappe.get_doc(
			{
				"doctype": "Load Event",
				"load_order": self.load.name,
				"event_type": "Check Call",
				"location_text": "Meridian, MS",
				"event_time": add_to_date(now_datetime(), hours=-3),
			}
		).insert()
		exceptions.run_rules()  # that call's deadline passed an hour ago, after the resolve
		now_open = self.mine("check_call_overdue")
		self.assertEqual(len(now_open), 1)
		self.assertNotEqual(now_open[0].name, row.name)

	def test_free_time_counts_elapsed_minutes_across_a_clock_change(self):
		with (
			patch("vecto.services.tracking.get_system_timezone", return_value="America/New_York"),
			patch("vecto.services.exceptions.get_system_timezone", return_value="America/New_York"),
		):
			self.assertEqual(str(exceptions._later("2027-03-14 01:30:00", 120)), "2027-03-14 04:30:00")

	def test_the_vocabulary_lists_carry_modified(self):
		self.assertTrue(all(t["modified"] for t in exceptions.types()))
		self.assertTrue(all(r["modified"] for r in exceptions.reasons()))

	def test_a_resolved_late_delivery_stays_resolved_with_the_same_eta(self):
		self.status("In Transit")
		self.stop(self.pickup, actual_datetime=add_to_date(now_datetime(), hours=-1))
		frappe.get_doc(
			{
				"doctype": "Load Event",
				"load_order": self.load.name,
				"event_type": "Check Call",
				"location_text": "Meridian, MS",
				"eta": add_to_date(now_datetime(), hours=7),
				"eta_stop": self.delivery.name,
			}
		).insert()
		exceptions.run_rules()
		row = self.mine("late_delivery")[0]
		exceptions.resolve_exception(row.name, "Carrier Delay", dry_run=False)
		exceptions.run_rules()
		self.assertEqual(self.mine("late_delivery"), [])

	def test_a_second_carrier_drop_off_opens_after_the_first_was_resolved(self):
		self.status("Planning")
		name = carrier("_Test Carrier EX")
		first = frappe.get_doc(
			{"doctype": "Tender", "load_order": self.load.name, "carrier": name, "status": "Pending"}
		).insert()
		frappe.db.set_value(
			"Tender",
			first.name,
			{"status": "Accepted", "response_datetime": add_to_date(now_datetime(), hours=-5)},
		)
		exceptions.run_rules()
		row = self.mine("carrier_fell_off")[0]
		exceptions.resolve_exception(row.name, "Carrier Delay", dry_run=False)
		frappe.db.set_value("Load Exception", row.name, "resolved_at", add_to_date(now_datetime(), hours=-4))
		second = frappe.get_doc(
			{
				"doctype": "Tender",
				"load_order": self.load.name,
				"carrier": carrier("_Test Carrier EX Two"),
				"status": "Pending",
			}
		).insert()
		frappe.db.set_value(
			"Tender",
			second.name,
			{"status": "Accepted", "response_datetime": add_to_date(now_datetime(), hours=-2)},
		)
		exceptions.run_rules()  # covered and dropped again between two runs
		now_open = self.mine("carrier_fell_off")
		self.assertEqual(len(now_open), 1)
		self.assertNotEqual(now_open[0].name, row.name)

	def test_act_by_counts_elapsed_minutes(self):
		with patch(
			"vecto.services.exceptions._later", return_value=get_datetime("2030-01-01 00:00:00")
		) as later:
			doc = frappe.get_doc(
				{
					"doctype": "Load Exception",
					"load_order": self.load.name,
					"exception_type": "Other",
					"title": "x",
				}
			).insert()
		later.assert_called_once()
		self.assertEqual(get_datetime(doc.act_by), get_datetime("2030-01-01 00:00:00"))

	def test_detention_lasts_after_delivered_until_the_truck_leaves(self):
		self.status("Delivered")
		frappe.db.set_value("Load Order", self.load.name, "pod_received", 1)
		self.stop(
			self.pickup,
			actual_datetime=add_to_date(now_datetime(), hours=-6),
			actual_departure=add_to_date(now_datetime(), hours=-5),
		)
		self.stop(self.delivery, actual_datetime=add_to_date(now_datetime(), hours=-3))
		exceptions.run_rules()
		self.assertEqual(len(self.mine("detention")), 1)
		self.stop(self.delivery, actual_departure=now_datetime())
		exceptions.run_rules()
		self.assertEqual(self.mine("detention"), [])

	def test_search_keeps_load_details_past_twenty_loads(self):
		for _i in range(21):
			load = make_load()
			frappe.get_doc(
				{
					"doctype": "Load Exception",
					"load_order": load.name,
					"exception_type": "Other",
					"title": "x",
				}
			).insert()
		got = exceptions.search(limit=50)
		self.assertGreaterEqual(len(got["items"]), 21)
		self.assertTrue(all(i["load_number"] for i in got["items"]))
