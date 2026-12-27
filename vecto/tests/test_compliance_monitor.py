# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Daily re-checks, change events and alerts, Run Now and the region screen (brief 0029). FMCSA is the recorded
answers of test_fmcsa_adapter, rewritten per test to say what a carrier's next check finds; nothing goes on the
network. The runs commit after each carrier in production; here commits are switched off so each test rolls back."""

import json
from unittest.mock import patch

import frappe
from frappe.utils import add_to_date, formatdate, getdate, now_datetime

from vecto.api import carrier as carrier_api
from vecto.api import compliance_region as region_api
from vecto.patches.v0_2 import compliance_monitoring_defaults
from vecto.services import carrier as carrier_service
from vecto.services import compliance_check, compliance_monitor
from vecto.services.status import default_status
from vecto.tests.test_compliance_check import RegistryTestCase, make_carrier
from vecto.tests.test_fmcsa_adapter import KEY, fixture, response
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with

PREFIX = "_Test Carrier MON"


class MonitorTestCase(RegistryTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.set_value(
			"Compliance Region",
			"US",
			{"cant_operate_state": "Blocked", "recheck_daily": 1, "daily_check_limit": 500},
		)
		self.answers = {}  # USDOT → fixture the next check returns
		self.get.side_effect = self.fmcsa
		for target in (compliance_monitor.frappe.db, compliance_check.frappe.db):
			p = patch.object(target, "commit")
			p.start()
			self.addCleanup(p.stop)
		original = compliance_monitor._due_query
		# Only this module's carriers: the site has others (the demo set) that would be due too.
		self.due = patch.object(
			compliance_monitor,
			"_due_query",
			side_effect=lambda region, hours=None: original(region, hours).where(
				frappe.qb.DocType("Carrier").carrier_name.like(f"{PREFIX}%")
			),
		)
		self.due.start()
		self.addCleanup(self.due.stop)
		frappe.db.delete("Compliance Run", {"region": "US"})

	def fmcsa(self, url, params=None, **kwargs):
		assert params == {"webKey": KEY}, params
		dot = url.rsplit("/", 1)[-1]
		name = self.answers.get(dot, "carrier_active.json")
		body = fixture(name)
		if name == "not_found.json":
			return response(200, body)
		body["content"]["carrier"]["dotNumber"] = int(dot)
		return response(200, body)

	def carrier(self, suffix, dot, **kw):
		return make_carrier(f"{PREFIX} {suffix}", dot=dot, **kw)

	def age(self, carrier, hours=30):
		"""The carrier's checks happened `hours` ago: out of the 24-hour window."""
		then = add_to_date(now_datetime(), hours=-hours)
		frappe.db.set_value("Carrier", carrier, "last_compliance_check", then)
		for name in frappe.get_all("Compliance Snapshot", filters={"carrier": carrier}, pluck="name"):
			frappe.db.set_value("Compliance Snapshot", name, "checked_at", then)

	def checked(self, carrier):
		"""A first, good check, aged out of the window."""
		self.assertTrue(compliance_check.check_carrier(carrier, dry_run=False)["ok"])
		self.age(carrier)

	def events(self, carrier):
		return frappe.get_all("Compliance Event", filters={"carrier": carrier}, fields=["*"])

	def notes(self, document_name):
		return frappe.get_all(
			"Notification Log",
			filters={"document_name": document_name},
			fields=[
				"for_user",
				"subject",
				"email_content",
				"document_type",
				"type",
				"from_user",
				"source_doctype",
				"source_name",
			],
		)


class TestDailyRun(MonitorTestCase):
	def test_checks_active_carriers_that_are_due_oldest_first_up_to_the_limit(self):
		never = self.carrier("Never", "99100001")
		old = self.carrier("Old", "99100002")
		self.checked(old)
		fresh = self.carrier("Fresh", "99100003")
		compliance_check.check_carrier(fresh, dry_run=False)
		inactive = self.carrier("Inactive", "99100004")
		frappe.db.set_value("Carrier", inactive, "status", "Inactive")
		self.carrier("No Number", None)
		older = self.carrier("Older", "99100005")
		self.checked(older)
		self.age(older, hours=60)
		frappe.db.set_value("Compliance Region", "US", "daily_check_limit", 2)
		calls = self.get.call_count

		(run,) = compliance_monitor.run_daily()
		urls = [c.args[0] for c in self.get.call_args_list[calls:]]
		self.assertEqual([u.rsplit("/", 1)[-1] for u in urls], ["99100001", "99100005"])  # never, then oldest
		doc = frappe.get_doc("Compliance Run", run)
		self.assertEqual(
			(doc.trigger, doc.status, doc.due, doc.checked, doc.failed), ("Daily", "Finished", 2, 2, 0)
		)
		self.assertIsNone(doc.started_by)
		snap = frappe.get_all(
			"Compliance Snapshot",
			filters={"carrier": never},
			fields=["checked_by", "compliance_run"],
		)[0]
		self.assertEqual((snap.checked_by, snap.compliance_run), (None, run))
		history = compliance_check.check_summary(never)["history"]
		self.assertEqual(history[0]["checked_by_title"], "Daily Check")

		frappe.db.set_value("Compliance Region", "US", "daily_check_limit", 500)
		compliance_monitor.run_daily()
		urls = [c.args[0].rsplit("/", 1)[-1] for c in self.get.call_args_list[calls + 2 :]]
		self.assertEqual(urls, ["99100002"])  # the rest of the due ones; fresh, inactive and no number never

	def test_a_carrier_never_found_doesnt_take_the_first_place_every_day(self):
		lost = self.carrier("Lost", "99100031")
		self.answers["99100031"] = "not_found.json"
		compliance_check.check_carrier(lost, dry_run=False)  # tried an hour ago: Not Found, no last check
		self.age(lost, hours=1)
		waiting = self.carrier("Waiting", "99100032")
		self.checked(waiting)  # last tried 30 hours ago
		frappe.db.set_value("Compliance Region", "US", "daily_check_limit", 1)
		calls = self.get.call_count
		compliance_monitor.run_daily()
		self.assertEqual(self.get.call_args_list[calls].args[0].rsplit("/", 1)[-1], "99100032")

	def test_the_daily_job_skips_a_region_with_a_run_going(self):
		self.carrier("Busy", "99100041")
		going = compliance_monitor._start("US", "Run Now")
		self.assertIsNone(compliance_monitor._claim("US", "Daily"))
		self.assertEqual(compliance_monitor.run_daily(), [])
		self.assertEqual(frappe.db.get_value("Compliance Run", going, "status"), "Running")
		self.assertEqual(self.get.call_count, 0)

	def test_off_regions_and_runs_without_a_key_make_no_call(self):
		self.carrier("Off", "99100011")
		frappe.db.set_value("Compliance Region", "US", "recheck_daily", 0)
		self.assertEqual(compliance_monitor.run_daily(), [])
		frappe.db.set_value("Compliance Region", "US", {"recheck_daily": 1, "enabled": 0})
		self.assertEqual(compliance_monitor.run_daily(), [])
		self.assertEqual(self.get.call_count, 0)

	def test_a_daily_run_comments_only_on_checks_that_changed_something(self):
		quiet = self.carrier("Quiet", "99100021")
		self.checked(quiet)
		comments = frappe.db.count("Comment", {"reference_name": quiet, "comment_type": "Comment"})
		compliance_monitor.run_daily()
		self.assertEqual(
			frappe.db.count("Comment", {"reference_name": quiet, "comment_type": "Comment"}), comments
		)


class TestEventsAndAlerts(MonitorTestCase):
	def setUp(self):
		super().setUp()
		self.dispatcher = user_with("Dispatcher")
		self.manager = user_with("Carrier Manager")
		self.sender = user_with("TMS Admin")

	def involve(self, carrier, po):
		"""An open load with a dispatcher and an open tender someone sent, both with this carrier."""
		load = make_load(po_number=po, sell_rate=2000)
		frappe.db.set_value(
			"Load Order",
			load.name,
			{
				"assigned_carrier": carrier,
				"dispatcher": self.dispatcher,
				"status": default_status("Covered"),
			},
		)
		other = make_load(po_number=f"{po}-T", sell_rate=2000)
		tender = frappe.get_doc(
			{
				"doctype": "Tender",
				"load_order": other.name,
				"carrier": carrier,
				"offered_rate": 1500,
				"status": "Pending",
			}
		)
		tender.flags.ignore_validate = True
		tender.insert(ignore_permissions=True)
		frappe.db.set_value("Tender", tender.name, "owner", self.sender)
		return frappe.db.get_value("Load Order", load.name, "load_number"), tender.tender_number

	def test_out_of_service_makes_one_event_and_tells_the_people_involved(self):
		carrier = self.carrier("Goes Out", "99100101")
		self.checked(carrier)
		load_number, tender_number = self.involve(carrier, "_TMON-1")
		self.answers["99100101"] = "carrier_out_of_service.json"

		compliance_monitor.run_daily()
		(event,) = self.events(carrier)
		self.assertEqual((event.state_before, event.state_after), ("compliant", "blocked"))
		kinds = event.kinds.split("\n")
		self.assertIn("STATE_CHANGED", kinds)
		self.assertIn("OUT_OF_SERVICE", kinds)
		self.assertIn("ALLOWED_TO_OPERATE_CHANGED", kinds)
		changes = {c["field"]: c for c in json.loads(event.changes)}
		self.assertEqual((changes["out_of_service"]["from"], changes["out_of_service"]["to"]), (0, 1))

		notes = {n.for_user: n for n in self.notes(carrier)}
		for user in (self.dispatcher, self.manager, self.sender):
			self.assertIn(user, notes)
		self.assertIn(load_number, notes[self.dispatcher].email_content)
		self.assertIn(tender_number, notes[self.sender].email_content)
		self.assertEqual(notes[self.manager].document_type, "Carrier")
		self.assertEqual(notes[self.manager].type, "Alert")  # no email
		self.assertEqual(notes[self.manager].source_doctype, "Compliance Event")
		self.assertTrue(frappe.db.exists("Compliance Event", notes[self.manager].source_name))
		self.assertIsNone(notes[self.manager].from_user)  # the daily run: "Daily Check" in the bell
		self.assertIn("is Blocked", notes[self.manager].subject)
		self.assertIn(formatdate(getdate()), notes[self.manager].email_content)
		self.assertEqual(frappe.db.get_value("Compliance Event", event.name, "notified_count"), len(notes))
		comment = frappe.get_all(
			"Comment",
			filters={"reference_name": carrier, "content": ["like", "Compliance changed:%"]},
			pluck="content",
		)
		self.assertEqual(len(comment), 1)
		self.assertIn("Compliant → Blocked", comment[0])

		count = len(notes)
		compliance_monitor.run_daily()  # the check is fresh now: no call, no event
		self.assertEqual(len(self.events(carrier)), 1)
		self.assertEqual(len(self.notes(carrier)), count)

		self.age(carrier)
		self.answers["99100101"] = "carrier_active.json"
		compliance_monitor.run_daily()
		back = [e for e in self.events(carrier) if e.name != event.name]
		self.assertEqual(len(back), 1)
		self.assertIn("BACK_IN_SERVICE", back[0].kinds)
		subjects = [n.subject for n in self.notes(carrier) if n.for_user == self.manager]
		self.assertTrue(any("is Compliant again" in x for x in subjects), subjects)

	def test_a_change_that_keeps_the_state_is_recorded_but_not_told(self):
		carrier = self.carrier("Rated", "99100102")
		self.checked(carrier)
		self.answers["99100102"] = "carrier_conditional.json"
		compliance_monitor.run_daily()
		(event,) = self.events(carrier)
		self.assertIn("SAFETY_RATING_CHANGED", event.kinds)
		self.assertNotIn("STATE_CHANGED", event.kinds)
		self.assertEqual((event.notified, event.notified_count), (0, 0))
		self.assertEqual(self.notes(carrier), [])
		row = compliance_check.check_summary(carrier)["history"][0]
		self.assertEqual(row["event"]["name"], event.name)
		self.assertTrue(row["event"]["message"].startswith("Safety rating is Conditional"))

	def test_check_fmcsa_and_the_first_check_make_events_the_same_way(self):
		carrier = self.carrier("By Hand", "99100103")
		compliance_check.check_carrier(carrier, dry_run=False)
		self.assertEqual(self.events(carrier), [])  # the first check has nothing to compare with
		self.answers["99100103"] = "carrier_out_of_service.json"
		frappe.set_user(self.dispatcher)
		done = compliance_check.check_carrier(carrier, dry_run=False, force=True)
		frappe.set_user("Administrator")
		self.assertTrue(done["ok"], done["errors"])
		(event,) = self.events(carrier)
		self.assertEqual(done["event"], event.name)
		snap = frappe.db.get_value("Compliance Snapshot", event.snapshot, ["checked_by", "compliance_run"])
		self.assertEqual(snap, (self.dispatcher, None))

	def test_a_dry_run_makes_no_event(self):
		carrier = self.carrier("Preview", "99100104")
		compliance_check.check_carrier(carrier, dry_run=False)
		self.answers["99100104"] = "carrier_out_of_service.json"
		compliance_check.check_carrier(carrier, force=True)
		self.assertEqual(self.events(carrier), [])

	def test_events_tool_lists_events_the_user_can_read(self):
		carrier = self.carrier("Listed", "99100105")
		self.checked(carrier)
		self.answers["99100105"] = "carrier_out_of_service.json"
		compliance_monitor.run_daily()
		frappe.set_user(self.dispatcher)
		page = carrier_api.compliance_events(carrier_id=carrier)
		(item,) = page["items"]
		self.assertEqual(item["carrier_title"], f"{PREFIX} Listed")
		self.assertTrue(item["message"].startswith("Out of service, according to FMCSA on"))
		self.assertEqual(
			set(item),
			{
				"name",
				"carrier",
				"carrier_title",
				"region",
				"checked_at",
				"kinds",
				"changes",
				"state_before",
				"state_after",
				"message",
				"notified_count",
				"snapshot",
				"compliance_policy",
				"policy_change",
			},
		)
		later = add_to_date(now_datetime(), days=1).isoformat()
		self.assertEqual(carrier_api.compliance_events(carrier_id=carrier, since=later)["items"], [])
		with self.assertRaises(Exception):
			carrier_api.compliance_events(since="not a date")
		frappe.set_user(user_with("Tracking Rep"))
		with self.assertRaises(frappe.PermissionError):
			carrier_api.compliance_events(carrier_id=carrier)


class TestFailures(MonitorTestCase):
	def test_a_refused_network_stops_the_run_and_tells_tms_admins_once_a_day(self):
		admin = user_with("TMS Admin")
		for i in range(3):
			self.carrier(f"Blocked Net {i}", f"9910020{i}")
		self.get.side_effect = lambda *a, **k: response(403, content_type="text/html")
		calls = self.get.call_count
		(run,) = compliance_monitor.run_daily()
		doc = frappe.get_doc("Compliance Run", run)
		self.assertEqual(
			(doc.status, doc.stop_code, doc.checked, doc.failed), ("Stopped", "REGISTRY_REJECTED", 0, 1)
		)
		self.assertEqual(self.get.call_count - calls, 1)  # stopped at the first refusal
		(note,) = [n for n in self.notes("US") if n.for_user == admin]
		self.assertIn("couldn't run", note.subject)
		self.assertIn("network", note.email_content)

		compliance_monitor.run_daily()
		self.assertEqual(len([n for n in self.notes("US") if n.for_user == admin]), 1)

	def test_three_unanswered_calls_in_a_row_stop_the_run(self):
		import requests

		for i in range(5):
			self.carrier(f"Slow {i}", f"9910030{i}")
		self.get.side_effect = requests.Timeout("no answer")
		(run,) = compliance_monitor.run_daily()
		doc = frappe.get_doc("Compliance Run", run)
		self.assertEqual((doc.status, doc.stop_code, doc.failed), ("Stopped", "REGISTRY_UNAVAILABLE", 3))

	def test_a_carrier_that_fails_is_tried_again_next_time(self):
		carrier = self.carrier("Flaky", "99100401")
		self.get.side_effect = [response(500), response(500)]
		compliance_monitor.run_daily()
		self.assertEqual(frappe.db.get_value("Compliance Snapshot", {"carrier": carrier}, "result"), "Error")
		self.get.side_effect = self.fmcsa
		compliance_monitor.run_daily()
		self.assertEqual(frappe.db.count("Compliance Snapshot", {"carrier": carrier, "result": "Found"}), 1)


class TestRunNow(MonitorTestCase):
	def setUp(self):
		super().setUp()
		self.carrier("Run Now", "99100501")
		self.enqueue = patch.object(compliance_monitor.frappe, "enqueue")
		self.enqueued = self.enqueue.start()
		self.addCleanup(self.enqueue.stop)

	def runs_enqueued(self):
		return [
			c.kwargs["run"]
			for c in self.enqueued.call_args_list
			if c.args and c.args[0] == "vecto.services.compliance_monitor.execute_run"
		]

	def test_a_tms_admin_starts_one_run_at_a_time(self):
		frappe.set_user(user_with("TMS Admin"))
		preview = region_api.run_now(region="US")
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertEqual((preview["due"], self.runs_enqueued()), (1, []))
		self.assertEqual(frappe.db.count("Compliance Run", {"region": "US"}), 0)

		done = region_api.run_now(region="US", dry_run=False, idempotency_key="mon-run-1")
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(done["run"]["status"], "Running")
		self.assertEqual(done["run"]["trigger"], "Run Now")
		self.assertEqual(self.runs_enqueued(), [done["run"]["name"]])
		again = region_api.run_now(region="US", dry_run=False, idempotency_key="mon-run-1")
		self.assertTrue(again["replayed"])
		other = region_api.run_now(region="US", dry_run=False, idempotency_key="mon-run-2")
		self.assertEqual(other["errors"][0]["code"], "RUN_IN_PROGRESS")
		self.assertEqual(frappe.db.count("Compliance Run", {"region": "US"}), 1)

		compliance_monitor.execute_run(done["run"]["name"])  # what the job does, as this user
		snap = frappe.get_all(
			"Compliance Snapshot", filters={"compliance_run": done["run"]["name"]}, pluck="checked_by"
		)
		self.assertEqual(snap, [frappe.session.user])
		summary = compliance_monitor.region_summary("US")
		self.assertEqual(summary["last_run"]["status"], "Finished")
		self.assertEqual(summary["last_run"]["started_by"], frappe.session.user)

	def test_progress_tells_open_screens(self):
		"""Each progress write sends the run's list_update and doc_update (brief 0031), so the screen follows it."""
		frappe.set_user(user_with("TMS Admin"))
		done = region_api.run_now(region="US", dry_run=False, idempotency_key="mon-run-live")
		run = done["run"]["name"]
		with patch("frappe.publish_realtime") as publish:
			compliance_monitor.execute_run(run)
		sent = [
			(c.args[0], (c.args[1] if len(c.args) > 1 else c.kwargs.get("message") or {}).get("name"))
			for c in publish.call_args_list
			if c.args and c.args[0] in ("list_update", "doc_update")
		]
		# Start and one carrier: two progress writes, each telling both rooms; then the save at the end.
		self.assertGreaterEqual(sent.count(("doc_update", run)), 3)
		self.assertGreaterEqual(sent.count(("list_update", run)), 3)
		counts = frappe.db.get_value("Compliance Run", run, ["due", "checked"], as_dict=True)
		self.assertEqual((counts.due, counts.checked), (1, 1))

	def test_only_tms_admins_and_system_managers_may_run_it(self):
		for role in ("Dispatcher", "Carrier Manager"):
			frappe.set_user(user_with(role))
			self.assertEqual(region_api.run_now(region="US")["errors"][0]["code"], "NOT_PERMITTED")
		frappe.set_user(user_with("System Manager"))
		self.assertTrue(region_api.run_now(region="US")["ok"])

	def test_a_region_that_is_off_or_unknown_cant_run(self):
		frappe.db.set_value("Compliance Region", "US", "enabled", 0)
		self.assertEqual(region_api.run_now(region="US")["errors"][0]["code"], "REGION_NOT_CONFIGURED")
		self.assertEqual(region_api.run_now(region="XX")["errors"][0]["code"], "REGION_NOT_FOUND")

	def test_a_run_left_by_a_crashed_job_doesnt_block_the_next(self):
		stuck = compliance_monitor._start("US", "Daily")
		frappe.db.set_value("Compliance Run", stuck, "started_at", add_to_date(now_datetime(), hours=-7))
		self.assertTrue(region_api.run_now(region="US")["ok"])
		# The preview writes nothing; the commit stops the old run and starts the new one.
		self.assertEqual(frappe.db.get_value("Compliance Run", stuck, "status"), "Running")
		self.assertTrue(compliance_monitor.region_summary("US"))
		self.assertEqual(frappe.db.get_value("Compliance Run", stuck, "status"), "Running")
		done = region_api.run_now(region="US", dry_run=False, idempotency_key="mon-stuck")
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(
			frappe.db.get_value("Compliance Run", stuck, ["status", "stop_code"]),
			("Stopped", "RUN_ABANDONED"),
		)

	def test_a_second_running_run_is_refused_even_when_the_check_misses_the_first(self):
		"""Two Run Nows that read before either inserted: the database's running key refuses the second."""
		first = compliance_monitor._claim("US", "Run Now")
		self.assertTrue(first)
		with patch.object(compliance_monitor, "_running", return_value=None):
			self.assertIsNone(compliance_monitor._claim("US", "Run Now"))
		self.assertEqual(frappe.db.count("Compliance Run", {"region": "US", "status": "Running"}), 1)


class TestRegionSaves(MonitorTestCase):
	"""A save through Desk or REST follows the screen's rules (whole-app review)."""

	def test_numbers_stay_in_range(self):
		doc = frappe.get_doc("Compliance Region", "US")
		doc.daily_check_limit = 0
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_the_keys_audit_fields_change_only_with_a_new_key(self):
		doc = frappe.get_doc("Compliance Region", "US")
		before = (doc.web_key_set_by, doc.web_key_set_on)
		doc.web_key_set_by, doc.web_key_set_on = "Guest", "2020-01-01 00:00:00"
		doc.save()
		doc.reload()
		self.assertEqual((doc.web_key_set_by, doc.web_key_set_on), before)

	def test_a_second_region_for_the_same_registry_is_refused(self):
		region = frappe.get_doc(
			{
				"doctype": "Compliance Region",
				"region_code": "ZZ",
				"region_name": "_Test Second FMCSA",
				"provider": "FMCSA QCMobile",
				"enabled": 0,
			}
		)
		self.assertRaises(frappe.ValidationError, region.insert)


class TestRegionScreen(MonitorTestCase):
	def test_summary_never_returns_the_key(self):
		self.carrier("Counted", "99100601")
		frappe.set_user(user_with("Carrier Manager"))
		got = region_api.get()
		self.assertNotIn(KEY, json.dumps(got, default=str))
		region = got["region"]
		self.assertEqual(region["name"], "US")
		self.assertTrue(region["web_key"]["set"])
		self.assertEqual(region["settings"]["cant_operate_state"], "Blocked")
		self.assertGreaterEqual(region["affected"]["out_of_date"], 1)
		self.assertFalse(region["can_edit"] or region["can_run"])
		self.assertIn("US", [r["name"] for r in got["regions"]])

	def test_update_previews_its_effect_then_commits_once(self):
		self.carrier("Window", "99100602")
		admin = user_with("TMS Admin")
		frappe.set_user(admin)
		modified = region_api.get(region="US")["region"]["modified"]
		changes = {"daily_check_limit": 800, "web_key": "_test-new-key-5678", "recheck_daily": True}
		preview = region_api.update(region="US", changes=changes, modified=modified)
		self.assertTrue(preview["ok"], preview["errors"])
		fields = {c["field"]: c for c in preview["preview"]["changes"]}
		self.assertEqual(set(fields), {"daily_check_limit", "web_key"})  # recheck_daily was already on
		self.assertEqual((fields["web_key"]["from"], fields["web_key"]["to"]), ("Set", "Replaced (new key)"))
		self.assertNotIn("_test-new-key-5678", json.dumps(preview, default=str))
		self.assertTrue(any("800" in n for n in preview["preview"]["notifications"]))
		self.assertEqual(frappe.db.get_value("Compliance Region", "US", "daily_check_limit"), 500)

		done = region_api.update(
			region="US", changes=changes, modified=modified, dry_run=False, idempotency_key="mon-upd-1"
		)
		self.assertTrue(done["ok"], done["errors"])
		self.assertNotIn("_test-new-key-5678", json.dumps(done, default=str))
		self.assertEqual(done["region"]["settings"]["daily_check_limit"], 800)
		self.assertEqual(done["region"]["web_key"]["set_by"], admin)
		self.assertIsNotNone(done["region"]["web_key"]["set_on"])
		again = region_api.update(
			region="US", changes=changes, modified=modified, dry_run=False, idempotency_key="mon-upd-1"
		)
		self.assertTrue(again["replayed"])
		versions = frappe.get_all(
			"Version", filters={"ref_doctype": "Compliance Region", "docname": "US"}, pluck="data"
		)
		self.assertFalse(any("_test-new-key-5678" in v for v in versions))
		stale = region_api.update(region="US", changes={"daily_check_limit": 900}, modified=modified)
		self.assertEqual(stale["errors"][0]["code"], "REGION_CHANGED")

	def test_a_shorter_window_says_how_many_more_carriers_are_out_of_date(self):
		carrier = self.carrier("Twelve", "99100603")
		compliance_check.check_carrier(carrier, dry_run=False)
		self.age(carrier, hours=13)
		frappe.set_user(user_with("TMS Admin"))
		preview = region_api.update(region="US", changes={"freshness_hours": 12})
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertTrue(any("1 more carriers" in n for n in preview["preview"]["notifications"]))

	def test_refusals(self):
		frappe.set_user(user_with("TMS Admin"))
		code = lambda changes: region_api.update(region="US", changes=changes)["errors"][0]["code"]  # noqa: E731
		self.assertEqual(code({"cant_operate_state": "Review"}), "FIELD_NOT_EDITABLE")
		self.assertEqual(code({"timeout_seconds": 0}), "INVALID_VALUE")
		self.assertEqual(code({"daily_check_limit": "many"}), "INVALID_VALUE")
		self.assertEqual(code({"daily_check_limit": 500}), "NO_CHANGE")
		frappe.set_user(user_with("Carrier Manager"))
		self.assertEqual(code({"daily_check_limit": 100}), "NOT_PERMITTED")


class TestPatchAndDates(MonitorTestCase):
	def test_the_patch_fills_only_missing_values(self):
		frappe.db.set_value("Compliance Region", "US", "daily_check_limit", 0)
		compliance_monitoring_defaults.execute()
		self.assertEqual(frappe.db.get_value("Compliance Region", "US", "daily_check_limit"), 500)
		frappe.db.set_value("Compliance Region", "US", {"recheck_daily": 0, "daily_check_limit": 40})
		compliance_monitoring_defaults.execute()
		compliance_monitoring_defaults.execute()
		self.assertEqual(
			frappe.db.get_value("Compliance Region", "US", ["recheck_daily", "daily_check_limit"]), (0, 40)
		)

	def test_compliance_messages_use_the_system_date_format(self):
		carrier = self.carrier("Dated", "99100701")
		self.answers["99100701"] = "carrier_out_of_service.json"
		compliance_check.check_carrier(carrier, dry_run=False)
		reasons = {r["code"]: r for r in carrier_service.compliance_map([carrier])[carrier]["reasons"]}
		message = reasons["OUT_OF_SERVICE"]["message"]
		self.assertIn(formatdate(getdate()), message)
		if formatdate(getdate()) != getdate().isoformat():
			self.assertNotIn(getdate().isoformat(), message)

	def test_the_audit_log_never_keeps_the_web_key(self):
		from vecto.mcp import registry as tools

		for changes in ({"web_key": "_test-new-key-9"}, '{"web_key": "_test-new-key-9", "enabled": 1}'):
			text = tools.redact({"region": "US", "changes": changes})
			self.assertNotIn("_test-new-key-9", text)
			self.assertIn("US", text)
