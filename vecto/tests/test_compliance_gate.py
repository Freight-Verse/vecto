# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""The compliance gate (brief 0028): tender, accept and the move into Dispatched check FMCSA first when the last
check is out of date. FMCSA is the recorded answers of test_fmcsa_adapter; nothing goes on the network."""

from unittest.mock import patch

import frappe
import requests
from frappe.utils import add_to_date, now_datetime

from vecto.api import load as load_api
from vecto.api import tender as tender_api
from vecto.integrations.compliance import fmcsa
from vecto.services import compliance_check, compliance_gate, load_lifecycle, tendering
from vecto.services.status import default_status
from vecto.tests.test_compliance_check import RegistryTestCase, make_carrier
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with


def timeout(url, params=None, **kwargs):
	raise requests.Timeout("no answer")


class GateTestCase(RegistryTestCase):
	def setUp(self):
		super().setUp()
		self.ok = make_carrier("_Test Carrier CG Active", dot="99000001")
		self.oos = make_carrier("_Test Carrier CG Out Of Service", dot="99000002")

	def snapshot_count(self, carrier):
		return frappe.db.count("Compliance Snapshot", {"carrier": carrier})

	def checked_long_ago(self, carrier):
		"""A good check from three days ago: out of the 24-hour window, on the carrier and its snapshots."""
		long_ago = add_to_date(now_datetime(), days=-3)
		frappe.db.set_value("Carrier", carrier, "last_compliance_check", long_ago)
		for name in frappe.get_all("Compliance Snapshot", filters={"carrier": carrier}, pluck="name"):
			frappe.db.set_value("Compliance Snapshot", name, "checked_at", long_ago)

	def covered_load(self, carrier, po):
		load = make_load(po_number=po, sell_rate=2000)
		t = tendering.create_tender(load.name, carrier, 1500, dry_run=False)
		self.assertTrue(t["ok"], t["errors"])
		self.assertTrue(tendering.respond(t["tender"], "accept", dry_run=False)["ok"])
		return load.name


class TestTenderGate(GateTestCase):
	def test_an_out_of_date_check_is_asked_once_and_kept_on_commit(self):
		self.checked_long_ago(self.ok)
		load = make_load(po_number="_TCG-1", sell_rate=2000)
		preview = tendering.create_tender(load.name, self.ok, 1500)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertEqual(self.get.call_count, 1)
		self.assertTrue(preview["compliance_check"]["ran_now"])
		self.assertEqual(preview["compliance_check"]["result"], "Found")
		self.assertEqual(self.snapshot_count(self.ok), 0)  # the dry run writes nothing

		done = tendering.create_tender(load.name, self.ok, 1500, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(self.get.call_count, 1)  # the commit reuses the previewed answer
		self.assertEqual(self.snapshot_count(self.ok), 1)
		last = frappe.db.get_value("Carrier", self.ok, "last_compliance_check")
		self.assertGreater(last, add_to_date(now_datetime(), hours=-1))

	def test_a_fresh_check_asks_nobody(self):
		compliance_check.check_carrier(self.ok, dry_run=False)
		calls = self.get.call_count
		load = make_load(po_number="_TCG-2", sell_rate=2000)
		preview = tendering.create_tender(load.name, self.ok, 1500)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertIsNone(preview["compliance_check"])
		self.assertEqual(self.get.call_count, calls)

	def test_a_corrected_usdot_is_checked_again(self):
		frappe.db.set_value("Compliance Region", "US", "cant_operate_state", "Blocked")
		compliance_check.check_carrier(self.ok, dry_run=False)
		frappe.db.set_value(
			"Carrier", self.ok, "dot_number", "99000002"
		)  # corrected to the out-of-service one
		load = make_load(po_number="_TCG-12", sell_rate=2000)
		refused = tendering.create_tender(load.name, self.ok, 1500)
		self.assertTrue(refused["compliance_check"]["ran_now"])
		self.assertEqual(refused["errors"][0]["code"], "CARRIER_BLOCKED")

	def test_out_of_service_is_blocked_for_everyone(self):
		frappe.db.set_value("Compliance Region", "US", "cant_operate_state", "Blocked")
		load = make_load(po_number="_TCG-3", sell_rate=2000)
		refused = tendering.create_tender(load.name, self.oos, 1500, override_reason="Cleared by phone")
		self.assertEqual(refused["errors"][0]["code"], "CARRIER_BLOCKED")
		self.assertIn("Out of service, according to FMCSA", refused["errors"][0]["message"])
		self.assertTrue(refused["compliance_check"]["ran_now"])

	def test_out_of_service_on_review_needs_a_carrier_managers_reason(self):
		load = make_load(po_number="_TCG-4", sell_rate=2000)
		refused = tendering.create_tender(load.name, self.oos, 1500)
		self.assertEqual(refused["errors"][0]["code"], "COMPLIANCE_REVIEW")
		self.assertIn("OUT_OF_SERVICE", {r["code"] for r in refused["errors"][0]["reasons"]})
		frappe.set_user(user_with("Dispatcher"))
		refused = tendering.create_tender(load.name, self.oos, 1500, override_reason="Cleared by phone")
		self.assertEqual(refused["errors"][0]["code"], "OVERRIDE_NOT_PERMITTED")
		frappe.set_user(user_with("Carrier Manager"))
		self.assertTrue(
			tendering.create_tender(load.name, self.oos, 1500, override_reason="Cleared by phone")["ok"]
		)

	def test_fmcsa_down_is_review_and_the_override_still_works(self):
		self.get.side_effect = timeout
		load = make_load(po_number="_TCG-5", sell_rate=2000)
		refused = tendering.create_tender(load.name, self.ok, 1500)
		self.assertEqual(refused["errors"][0]["code"], "COMPLIANCE_REVIEW")
		reason = next(r for r in refused["errors"][0]["reasons"] if r["code"] == "REGISTRY_UNCHECKED")
		self.assertIn("FMCSA couldn't be checked", reason["message"])
		self.assertEqual(refused["compliance_check"]["result"], "Error")
		done = tendering.create_tender(
			load.name, self.ok, 1500, override_reason="FMCSA down, checked the website", dry_run=False
		)
		self.assertTrue(done["ok"], done["errors"])
		snap = frappe.get_all("Compliance Snapshot", filters={"carrier": self.ok}, pluck="result")
		self.assertEqual(snap, ["Error"])  # the failed call is in the carrier's history

	def test_no_usdot_or_mc_is_review(self):
		frappe.db.set_value("Carrier", self.ok, "dot_number", None)
		load = make_load(po_number="_TCG-6", sell_rate=2000)
		refused = tendering.create_tender(load.name, self.ok, 1500)
		self.assertEqual(refused["errors"][0]["code"], "COMPLIANCE_REVIEW")
		self.assertIn("REGISTRY_UNCHECKED", {r["code"] for r in refused["errors"][0]["reasons"]})
		self.assertEqual(self.get.call_count, 0)

	def test_setting_off_only_warns(self):
		frappe.db.set_value("Compliance Region", "US", "require_fresh_check", 0)
		self.addCleanup(frappe.db.set_value, "Compliance Region", "US", "require_fresh_check", 1)
		load = make_load(po_number="_TCG-7", sell_rate=2000)
		preview = tendering.create_tender(load.name, self.ok, 1500)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertEqual([w["code"] for w in preview["warnings"]], ["REGISTRY_OUT_OF_DATE"])
		self.assertEqual(self.get.call_count, 0)

	def test_region_off_keeps_todays_rules(self):
		frappe.db.set_value("Compliance Region", "US", "enabled", 0)
		load = make_load(po_number="_TCG-8", sell_rate=2000)
		preview = tendering.create_tender(load.name, self.ok, 1500)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertEqual((preview["compliance_check"], preview["warnings"]), (None, []))
		self.assertEqual(self.get.call_count, 0)

	def test_a_user_who_cant_check_gets_review_not_a_call(self):
		load = make_load(po_number="_TCG-9", sell_rate=2000)
		with patch.object(compliance_gate.compliance_check, "can_run_check", return_value=False):
			refused = tendering.create_tender(load.name, self.ok, 1500)
		self.assertEqual(refused["errors"][0]["code"], "COMPLIANCE_REVIEW")
		self.assertIn("you can't run one", refused["errors"][0]["message"])
		self.assertEqual(self.get.call_count, 0)

	def test_desk_saves_use_the_stored_state_without_a_call(self):
		frappe.db.set_value("Compliance Region", "US", "cant_operate_state", "Blocked")
		frappe.db.set_value(
			"Carrier",
			self.oos,
			{"out_of_service": 1, "last_compliance_check": add_to_date(now_datetime(), days=-3)},
		)
		load = make_load(po_number="_TCG-10", sell_rate=2000)
		tender = frappe.get_doc({"doctype": "Tender", "load_order": load.name, "carrier": self.oos})
		with self.assertRaises(frappe.ValidationError):
			tender.insert()
		self.assertEqual(self.get.call_count, 0)

	def test_a_replayed_commit_asks_nobody(self):
		self.checked_long_ago(self.ok)
		load = make_load(po_number="_TCG-11", sell_rate=2000)
		args = {"load": load.name, "carrier": self.ok, "offered_rate": 1500, "idempotency_key": "cg-11"}
		first = tender_api.create(**args, dry_run=False)
		self.assertTrue(first["ok"], first["errors"])
		calls = self.get.call_count
		self.checked_long_ago(self.ok)
		again = tender_api.create(**args, dry_run=False)
		self.assertTrue(again["replayed"])
		self.assertEqual(self.get.call_count, calls)


class TestAcceptAndDispatchGate(GateTestCase):
	def test_accept_checks_again_when_out_of_date(self):
		load = make_load(po_number="_TCG-20", sell_rate=2000)
		t = tendering.create_tender(load.name, self.ok, 1500, dry_run=False)["tender"]
		self.checked_long_ago(self.ok)
		calls = self.get.call_count
		preview = tendering.respond(t, "accept")
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertTrue(preview["compliance_check"]["ran_now"])
		self.assertEqual(self.get.call_count, calls + 1)

	def test_accept_of_a_carrier_now_in_review_needs_the_tenders_override(self):
		load = make_load(po_number="_TCG-21", sell_rate=2000)
		t = tendering.create_tender(load.name, self.ok, 1500, dry_run=False)["tender"]
		frappe.db.set_value(
			"Carrier", self.ok, "cargo_insurance_expiry", add_to_date(now_datetime(), days=-1)
		)
		refused = tendering.respond(t, "accept")
		self.assertEqual(refused["errors"][0]["code"], "COMPLIANCE_REVIEW")
		frappe.db.set_value("Tender", t, "compliance_override_reason", "Renewal on its way")
		self.assertTrue(tendering.respond(t, "accept")["ok"])

	def test_dispatch_is_gated_and_the_override_goes_in_the_status_log(self):
		load = self.covered_load(self.ok, "_TCG-22")
		dispatched = default_status("Dispatched")
		frappe.db.set_value(
			"Carrier", self.ok, "cargo_insurance_expiry", add_to_date(now_datetime(), days=-1)
		)
		refused = load_lifecycle.transition(load, dispatched, dry_run=True)
		self.assertEqual(refused["errors"][0]["code"], "COMPLIANCE_REVIEW")
		self.assertIn("dispatch anyway", refused["errors"][0]["hint"])
		frappe.set_user(user_with("Dispatcher"))
		refused = load_lifecycle.transition(load, dispatched, override_reason="Renewal sent")
		self.assertEqual(refused["errors"][0]["code"], "OVERRIDE_NOT_PERMITTED")
		frappe.set_user("Administrator")
		done = load_lifecycle.transition(
			load, dispatched, override_reason="Renewal sent", idempotency_key="cg-22"
		)
		self.assertTrue(done["ok"], done["errors"])
		notes = frappe.db.get_value("Load Status Log", done["status_log"], "notes")
		self.assertIn("Dispatched despite a compliance review (INSURANCE_EXPIRED", notes)
		self.assertIn("Reason: Renewal sent", notes)

	def test_dispatch_of_a_carrier_now_out_of_service_is_refused(self):
		frappe.db.set_value("Compliance Region", "US", "cant_operate_state", "Blocked")
		load = self.covered_load(self.ok, "_TCG-23")
		frappe.db.set_value("Carrier", self.ok, "dot_number", "99000002")  # FMCSA now says out of service
		self.checked_long_ago(self.ok)
		refused = load_api.transition(load, default_status("Dispatched"), override_reason="Urgent")
		self.assertEqual(refused["errors"][0]["code"], "CARRIER_BLOCKED")
		self.assertIn("can't be dispatched: Out of service", refused["errors"][0]["message"])
		self.assertTrue(refused["compliance_check"]["ran_now"])

	def test_allowed_transitions_never_call_fmcsa(self):
		load = self.covered_load(self.ok, "_TCG-24")
		self.checked_long_ago(self.ok)
		calls = self.get.call_count
		load_lifecycle.allowed_transitions(load)
		self.assertEqual(self.get.call_count, calls)


class TestGateToolContract(GateTestCase):
	def test_tools_return_the_check_and_warnings(self):
		self.checked_long_ago(self.ok)
		load = make_load(po_number="_TCG-30", sell_rate=2000)
		out = tender_api.create(load=load.name, carrier=self.ok, offered_rate=1500)
		self.assertTrue({"compliance_check", "warnings", "errors"} <= set(out))
		self.assertEqual(set(out["compliance_check"]), {"at", "reused", "ran_now", "result", "message"})
		t = tendering.create_tender(load.name, self.ok, 1500, dry_run=False)["tender"]
		answer = tender_api.respond(tender=t, answer="accept")
		self.assertTrue({"compliance_check", "warnings"} <= set(answer))

	def test_transition_takes_an_override_reason_and_errors_keep_their_shape(self):
		load = self.covered_load(self.ok, "_TCG-31")
		frappe.db.set_value(
			"Carrier", self.ok, "cargo_insurance_expiry", add_to_date(now_datetime(), days=-1)
		)
		refused = load_api.transition(load=load, to_status=default_status("Dispatched"))
		error = refused["errors"][0]
		self.assertTrue({"code", "message", "hint", "reasons"} <= set(error))
		done = load_api.transition(
			load=load,
			to_status=default_status("Dispatched"),
			override_reason="Renewal sent",
			dry_run=False,
			idempotency_key="cg-31",
		)
		self.assertTrue(done["ok"], done["errors"])


class TestGateUnit(GateTestCase):
	def test_regions_for_a_load_are_the_us_for_now(self):
		self.assertEqual(compliance_gate.regions_for_load(None), ["US"])

	def test_unknown_action_is_a_programming_error(self):
		with self.assertRaises(ValueError):
			compliance_gate.gate(self.ok, action="assign")

	def test_fmcsa_is_patched(self):
		self.assertIs(fmcsa.requests.get, self.get)
