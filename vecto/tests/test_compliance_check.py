# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Registry checks (brief 0027): lookup, check, reuse, the two new reasons, permissions, snapshots, patch, tools.
FMCSA is the recorded answers of test_fmcsa_adapter; nothing goes on the network."""

from unittest.mock import patch

import frappe
import requests
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from vecto.api import carrier as carrier_api
from vecto.api import tender as tender_api
from vecto.integrations.compliance import fmcsa, registry
from vecto.patches.v0_2 import add_us_compliance_region
from vecto.services import carrier as carrier_service
from vecto.services import compliance_check, tendering
from vecto.tests import test_fmcsa_adapter
from vecto.tests.test_fmcsa_adapter import KEY, fake_get
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_tendering import make_compliant

REGISTRY_FIELDS = (
	"authority_status",
	"safety_rating",
	"out_of_service",
	"allowed_to_operate",
	"last_compliance_check",
)


def make_carrier(name, dot=None, mc=None, compliant=True):
	if frappe.db.exists("Carrier", {"carrier_name": name}):
		doc = frappe.get_doc("Carrier", {"carrier_name": name})
	else:
		doc = frappe.get_doc({"doctype": "Carrier", "carrier_name": name, "status": "Active"}).insert()
	# A fresh, never-checked carrier for every test: names are reused across tests and runs.
	frappe.db.delete("Compliance Snapshot", {"carrier": doc.name})
	frappe.db.set_value(
		"Carrier",
		doc.name,
		{
			"dot_number": dot,
			"mc_number": mc,
			"status": "Active",
			"authority_status": "Not Checked",
			"safety_rating": "Not Rated",
			"out_of_service": 0,
			"allowed_to_operate": "Not Checked",
			"last_compliance_check": None,
			"compliance_region": None,
		},
	)
	if compliant:
		make_compliant(doc.name)
	return doc.name


class RegistryTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		add_us_compliance_region.execute()
		region = frappe.get_doc("Compliance Region", "US")
		before = region.as_dict()
		region.update({"enabled": 1, "web_key": KEY, "freshness_hours": 24, "cant_operate_state": "Review"})
		region.save()
		self.addCleanup(self.restore_region, before)
		frappe.cache.delete_keys("vecto:registry_answer")
		self.calls = patch.object(fmcsa.requests, "get", side_effect=fake_get)
		self.get = self.calls.start()
		self.addCleanup(self.calls.stop)

	def restore_region(self, before):
		frappe.set_user("Administrator")
		frappe.db.set_value(
			"Compliance Region",
			"US",
			{
				k: before[k]
				for k in ("enabled", "freshness_hours", "cant_operate_state", "require_fresh_check")
			},
		)

	def tearDown(self):
		frappe.set_user("Administrator")

	def snapshots(self, carrier):
		return frappe.get_all(
			"Compliance Snapshot",
			filters={"carrier": carrier},
			fields=["*"],
			order_by="checked_at desc, creation desc",
		)

	def values(self, carrier):
		return frappe.db.get_value("Carrier", carrier, REGISTRY_FIELDS, as_dict=True)


class TestRegistryLookup(RegistryTestCase):
	def test_lookup_by_usdot_and_mc_flags_an_existing_carrier(self):
		existing = make_carrier("_Test Carrier RC Existing", mc="MC-9900001")
		found = compliance_check.registry_lookup("dot", "99000001")
		self.assertEqual((found["region"], found["source"]), ("US", "FMCSA"))
		(match,) = found["matches"]
		self.assertEqual(
			(match["legal_name"], match["authority_status"]), ("Test Fixture Prairie Freight LLC", "Active")
		)
		self.assertIsNone(
			match["existing_carrier"]
		)  # dot lookups don't know the MC; the carrier has no USDOT
		(match,) = compliance_check.registry_lookup("mc", "9900001")["matches"]
		self.assertEqual(match["existing_carrier"]["name"], existing)
		self.assertEqual(compliance_check.registry_lookup("dot", "99000999")["matches"], [])

	def test_lookup_needs_a_configured_region_and_a_valid_number(self):
		with self.assertRaises(frappe.ValidationError) as e:
			compliance_check.registry_lookup("dot", "12a")
		self.assertEqual(e.exception.code, "INVALID_IDENTIFIER")
		frappe.db.set_value("Compliance Region", "US", "enabled", 0)
		with self.assertRaises(frappe.ValidationError) as e:
			compliance_check.registry_lookup("dot", "99000001")
		self.assertEqual(e.exception.code, "REGION_NOT_CONFIGURED")
		self.assertEqual(self.get.call_count, 0)

	def test_lookup_needs_permission_to_add_or_edit_carriers(self):
		frappe.set_user(user_with("Carrier Manager"))
		self.assertEqual(len(compliance_check.registry_lookup("dot", "99000001")["matches"]), 1)
		frappe.set_user(user_with("Dispatcher"))
		with self.assertRaises(frappe.PermissionError):
			compliance_check.registry_lookup("dot", "99000001")

	def test_a_region_cant_be_enabled_without_its_key(self):
		"""On the US region: a second region for the same registry is refused (compliance_monitor.validate_region)."""
		from frappe.utils.password import remove_encrypted_password

		remove_encrypted_password("Compliance Region", "US", "web_key")
		region = frappe.get_doc("Compliance Region", "US")
		region.enabled, region.web_key = 1, None
		with self.assertRaisesRegex(frappe.ValidationError, "web key"):
			region.save()
		region = frappe.get_doc("Compliance Region", "US")
		region.enabled, region.web_key = 1, "_k"
		region.save()
		self.assertTrue(region.is_dummy_password(region.web_key))
		region.save()  # the stored key counts


class TestComplianceCheck(RegistryTestCase):
	def setUp(self):
		super().setUp()
		self.ok = make_carrier("_Test Carrier RC Good", dot="99000001")
		self.oos = make_carrier("_Test Carrier RC Grounded", dot="99000002")

	def test_preview_writes_nothing_and_shows_the_changes(self):
		before = self.values(self.oos)
		result = compliance_check.check_carrier(self.oos)
		self.assertTrue(result["ok"] and result["dry_run"], result["errors"])
		self.assertEqual(result["result"], "Found")
		changes = {c["field"]: (c["from"], c["to"]) for c in result["preview"]["changes"]}
		self.assertEqual(changes["authority_status"], ("Active", "Inactive"))
		self.assertEqual(changes["safety_rating"], ("Not Rated", "Unsatisfactory"))
		self.assertEqual(changes["out_of_service"], (0, 1))
		self.assertEqual(changes["allowed_to_operate"], ("Not Checked", "No"))
		self.assertEqual(result["compliance"]["state"], "review")
		self.assertIn("OUT_OF_SERVICE", [r["code"] for r in result["compliance"]["reasons"]])
		self.assertEqual(self.values(self.oos), before)
		self.assertEqual(self.snapshots(self.oos), [])

	def test_commit_writes_one_snapshot_and_the_carrier_with_one_registry_call(self):
		compliance_check.check_carrier(self.ok)
		done = compliance_check.check_carrier(self.ok, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(self.get.call_count, 1)  # Confirm applies the answer the preview showed
		(snap,) = self.snapshots(self.ok)
		self.assertEqual(
			(done["snapshot"], snap.result, snap.checked_by), (snap.name, "Found", "Administrator")
		)
		self.assertEqual(
			(snap.legal_name, snap.dot_number, snap.allowed_to_operate, snap.bipd_on_file),
			("Test Fixture Prairie Freight LLC", "99000001", "Yes", 1000000),
		)
		self.assertNotIn(KEY, snap.raw_payload)
		v = self.values(self.ok)
		self.assertEqual(
			(v.authority_status, v.safety_rating, v.out_of_service, v.allowed_to_operate),
			("Active", "Satisfactory", 0, "Yes"),
		)
		self.assertTrue(v.last_compliance_check)
		self.assertEqual(frappe.db.get_value("Carrier", self.ok, "compliance_region"), "US")
		self.assertEqual(carrier_service.compliance(self.ok)["state"], "compliant")
		activity = carrier_service.get_carrier(self.ok)["activity"]
		self.assertTrue(
			any(
				e["kind"] == "comment" and e["text"].startswith("FMCSA check: authority Active")
				for e in activity
			)
		)

	def test_a_recent_check_is_reused_unless_forced(self):
		compliance_check.check_carrier(self.ok, dry_run=False)
		self.assertEqual(self.get.call_count, 1)
		again = compliance_check.check_carrier(self.ok, dry_run=False)
		self.assertTrue(again["ok"] and again["reused"], again)
		self.assertEqual((self.get.call_count, len(self.snapshots(self.ok))), (1, 1))
		self.assertEqual(again["preview"]["changes"], [])
		forced = compliance_check.check_carrier(self.ok, dry_run=False, force=True)
		self.assertFalse(forced["reused"])
		self.assertEqual((self.get.call_count, len(self.snapshots(self.ok))), (2, 2))
		# Older than the window: asked again
		frappe.db.set_value(
			"Compliance Snapshot", {"carrier": self.ok}, "checked_at", add_to_date(now_datetime(), hours=-25)
		)
		self.assertFalse(compliance_check.check_carrier(self.ok)["reused"])
		self.assertEqual(self.get.call_count, 3)

	def test_a_reused_check_still_overrides_a_hand_edit(self):
		compliance_check.check_carrier(self.ok, dry_run=False)
		frappe.db.set_value("Carrier", self.ok, "safety_rating", "Conditional")
		again = compliance_check.check_carrier(self.ok, dry_run=False)
		self.assertTrue(again["reused"])
		self.assertEqual([c["field"] for c in again["preview"]["changes"]], ["safety_rating"])
		self.assertEqual(frappe.db.get_value("Carrier", self.ok, "safety_rating"), "Satisfactory")

	def test_a_corrected_number_is_asked_again(self):
		compliance_check.check_carrier(self.ok, dry_run=False)
		frappe.db.set_value("Carrier", self.ok, "dot_number", "99000002")
		again = compliance_check.check_carrier(self.ok, dry_run=False)
		self.assertFalse(again["reused"])
		self.assertEqual(self.get.call_count, 2)
		self.assertEqual(self.values(self.ok).allowed_to_operate, "No")

	def test_a_check_by_usdot_isnt_reused_for_an_mc_it_didnt_verify(self):
		"""The registry answered for the USDOT and returned no MC: the carrier's MC was never checked."""
		answer = {"content": {"carrier": {"dotNumber": 99000006, "legalName": "Test Fixture No MC"}}}
		self.get.side_effect = lambda url, **k: test_fmcsa_adapter.response(200, answer)
		name = make_carrier("_Test Carrier RC No MC", dot="99000006", mc="MC-765432")
		compliance_check.check_carrier(name, dry_run=False)
		self.assertFalse(self.snapshots(name)[0].mc_number)
		frappe.db.set_value("Carrier", name, "dot_number", None)
		again = compliance_check.check_carrier(name, dry_run=False)
		self.assertFalse(again["reused"])
		self.assertEqual(self.get.call_count, 2)

	def test_an_unknown_operating_answer_stays_unknown_when_reused(self):
		unknown = {
			"content": {
				"carrier": {
					"dotNumber": 99000004,
					"legalName": "Test Fixture Quiet Freight",
					"commonAuthorityStatus": "A",
				}
			}
		}
		self.get.side_effect = lambda url, **k: test_fmcsa_adapter.response(200, unknown)
		quiet = make_carrier("_Test Carrier RC Quiet", dot="99000004")
		compliance_check.check_carrier(quiet, dry_run=False)
		self.assertEqual(self.snapshots(quiet)[0].allowed_to_operate, "Unknown")
		again = compliance_check.check_carrier(quiet, dry_run=False)
		self.assertTrue(again["reused"])
		self.assertEqual(again["preview"]["changes"], [])
		self.assertEqual(self.values(quiet).allowed_to_operate, "Not Checked")
		self.assertNotIn("NOT_ALLOWED_TO_OPERATE", [r["code"] for r in again["compliance"]["reasons"]])

	def test_an_mc_only_carrier_is_checked_by_its_mc(self):
		mc_only = make_carrier("_Test Carrier RC MC", mc="MC 9900001")
		done = compliance_check.check_carrier(mc_only, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(self.snapshots(mc_only)[0].dot_number, "99000001")
		shared = make_carrier("_Test Carrier RC MC Shared", mc="9900002")
		self.assertEqual(compliance_check.check_carrier(shared)["errors"][0]["code"], "IDENTIFIER_MISSING")
		none = make_carrier("_Test Carrier RC None")
		self.assertEqual(compliance_check.check_carrier(none)["errors"][0]["code"], "IDENTIFIER_MISSING")

	def test_not_found_and_errors_keep_a_snapshot_and_leave_the_carrier_alone(self):
		ghost = make_carrier("_Test Carrier RC Ghost", dot="99000999")
		before = self.values(ghost)
		preview = compliance_check.check_carrier(ghost)
		self.assertTrue(preview["ok"])
		self.assertEqual((preview["result"], preview["preview"]["changes"]), ("Not Found", []))
		done = compliance_check.check_carrier(ghost, dry_run=False)
		self.assertEqual((done["result"], self.snapshots(ghost)[0].result), ("Not Found", "Not Found"))
		self.assertEqual(self.values(ghost), before)

		self.get.side_effect = [requests.Timeout(f"https://x/?webKey={KEY}")] * 4
		preview = compliance_check.check_carrier(self.ok, force=True)
		self.assertEqual((preview["ok"], preview["errors"][0]["code"]), (False, "REGISTRY_UNAVAILABLE"))
		self.assertEqual(self.snapshots(self.ok), [])  # a preview writes nothing
		before = self.values(self.ok)
		done = compliance_check.check_carrier(self.ok, dry_run=False, force=True)
		self.assertEqual(done["errors"][0]["code"], "REGISTRY_UNAVAILABLE")
		(snap,) = self.snapshots(self.ok)
		self.assertEqual((snap.result, done["snapshot"]), ("Error", snap.name))
		self.assertEqual(self.values(self.ok), before)
		for text in (frappe.as_json(done), frappe.as_json(snap)):
			self.assertNotIn(KEY, text)

	def test_without_a_configured_region_nothing_is_asked_or_stored(self):
		frappe.db.set_value("Compliance Region", "US", "enabled", 0)
		result = compliance_check.check_carrier(self.ok, dry_run=False)
		self.assertEqual(result["errors"][0]["code"], "REGION_NOT_CONFIGURED")
		self.assertEqual((self.get.call_count, self.snapshots(self.ok)), (0, []))
		self.assertFalse(carrier_service.compliance(self.ok)["registry_configured"])

	def test_cant_operate_is_review_by_default_and_blocked_when_the_region_says_so(self):
		compliance_check.check_carrier(self.oos, dry_run=False)
		state = carrier_service.compliance(self.oos)
		self.assertEqual(state["state"], "review")
		reasons = {r["code"]: r for r in state["reasons"]}
		self.assertIn("according to FMCSA on", reasons["OUT_OF_SERVICE"]["message"])
		self.assertEqual(reasons["NOT_ALLOWED_TO_OPERATE"]["field"], "allowed_to_operate")
		self.assertIsNone(state["blocked_by"])
		self.assertEqual(state["last_check"]["result"], "Found")
		self.assertEqual(state["last_check"]["source"], "FMCSA")
		self.assertTrue(state["last_check"]["reused_until"])

		load = make_load(po_number="_TRC-1", sell_rate=2000)
		refused = tendering.create_tender(load.name, self.oos, 1500)
		self.assertEqual(refused["errors"][0]["code"], "COMPLIANCE_REVIEW")
		self.assertTrue(
			tendering.create_tender(load.name, self.oos, 1500, override_reason="Cleared by phone")["ok"]
		)

		frappe.db.set_value("Compliance Region", "US", "cant_operate_state", "Blocked")
		state = carrier_service.compliance(self.oos)
		self.assertEqual((state["state"], state["blocked_by"]["code"]), ("blocked", "OUT_OF_SERVICE"))
		refused = tendering.create_tender(load.name, self.oos, 1500, override_reason="Cleared by phone")
		self.assertEqual(refused["errors"][0]["code"], "CARRIER_BLOCKED")
		self.assertIn(
			"can't be tendered: Out of service, according to FMCSA", refused["errors"][0]["message"]
		)
		options = {o["carrier"]: o for o in tendering.carrier_options(load.name)}
		self.assertTrue(options[self.oos]["blocked_reason"].startswith("Out of service"))

	def test_an_offer_sent_before_a_blocking_check_cant_be_accepted(self):
		load = make_load(po_number="_TRC-2", sell_rate=2000)
		# The gate checks FMCSA first (out of service, region on Review): the offer needs an override reason.
		t = tendering.create_tender(
			load.name, self.oos, 1500, override_reason="Cleared by phone", dry_run=False
		)["tender"]
		frappe.db.set_value("Compliance Region", "US", "cant_operate_state", "Blocked")
		compliance_check.check_carrier(self.oos, dry_run=False)
		refused = tendering.respond(t, "accept", dry_run=False)
		self.assertEqual(refused["errors"][0]["code"], "CARRIER_BLOCKED")
		self.assertIn("can't be accepted: Out of service", refused["errors"][0]["message"])
		self.assertTrue(tendering.respond(t, "reject", "Out of service", dry_run=False)["ok"])

	def test_a_carrier_marked_do_not_use_keeps_its_message(self):
		frappe.db.set_value("Compliance Region", "US", "cant_operate_state", "Blocked")
		compliance_check.check_carrier(self.oos, dry_run=False)
		frappe.db.set_value("Carrier", self.oos, "status", "Do Not Use")
		state = carrier_service.compliance(self.oos)
		self.assertEqual(state["blocked_by"]["code"], "DO_NOT_USE")
		load = make_load(po_number="_TRC-3", sell_rate=2000)
		refused = tendering.create_tender(load.name, self.oos, 1500)
		self.assertIn("is marked Do Not Use", refused["errors"][0]["message"])


class TestCheckPermissions(RegistryTestCase):
	def setUp(self):
		super().setUp()
		self.ok = make_carrier("_Test Carrier RC Perm", dot="99000003")

	def test_a_dispatcher_can_check_but_not_edit_compliance_by_hand(self):
		frappe.set_user(user_with("Dispatcher"))
		done = compliance_check.check_carrier(self.ok, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(self.values(self.ok).safety_rating, "Conditional")
		self.assertEqual(self.snapshots(self.ok)[0].checked_by, user_with("Dispatcher"))
		self.assertTrue(carrier_service.compliance(self.ok)["can_run_check"])
		with self.assertRaises(frappe.PermissionError):
			doc = frappe.get_doc("Carrier", self.ok)
			doc.safety_rating = "Satisfactory"
			doc.save()

	def test_others_cant_run_a_check(self):
		for role in ("TMS Finance", "Tracking Rep"):
			frappe.set_user(user_with(role))
			result = compliance_check.check_carrier(self.ok, dry_run=False)
			self.assertEqual(result["errors"][0]["code"], "NOT_PERMITTED", role)
			self.assertFalse(carrier_service.compliance(self.ok)["can_run_check"])
		self.assertEqual(self.get.call_count, 0)
		frappe.set_user("Administrator")
		self.assertEqual(self.snapshots(self.ok), [])
		self.assertEqual(
			compliance_check.check_carrier("_no such carrier")["errors"][0]["code"], "CARRIER_NOT_FOUND"
		)

	def test_the_registry_fields_change_only_through_a_check(self):
		doc = frappe.get_doc("Carrier", self.ok)
		doc.out_of_service = 1
		with self.assertRaisesRegex(frappe.PermissionError, "set by the registry check"):
			doc.save()
		doc.reload()
		doc.allowed_to_operate = "Yes"
		with self.assertRaises(frappe.PermissionError):
			doc.save()
		result = carrier_service.update_carrier(self.ok, {"out_of_service": 1})
		self.assertFalse(result["ok"])
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc(
				{"doctype": "Carrier", "carrier_name": "_Test Carrier RC New", "allowed_to_operate": "Yes"}
			).insert()

	def test_snapshots_cant_be_made_changed_or_deleted_by_hand(self):
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc(
				{
					"doctype": "Compliance Snapshot",
					"carrier": self.ok,
					"region": "US",
					"result": "Found",
					"checked_at": now_datetime(),
				}
			).insert()
		compliance_check.check_carrier(self.ok, dry_run=False)
		snap = frappe.get_doc("Compliance Snapshot", self.snapshots(self.ok)[0].name)
		snap.legal_name = "Changed"
		with self.assertRaises(frappe.PermissionError):
			snap.save()
		with self.assertRaises(frappe.PermissionError):
			frappe.delete_doc("Compliance Snapshot", snap.name)
		with self.assertRaises(frappe.LinkExistsError):  # a checked carrier is kept: mark it Inactive instead
			frappe.delete_doc("Carrier", self.ok)


class TestHistory(RegistryTestCase):
	def test_history_lists_the_last_ten_checks_with_their_changes(self):
		ok = make_carrier("_Test Carrier RC History", dot="99000001")
		now = now_datetime()
		compliance_check.record_check(
			ok, "US", checked_at=add_to_date(now, days=-12), safety_rating="Satisfactory"
		)
		for days in range(-11, -1):
			compliance_check.record_check(
				ok, "US", checked_at=add_to_date(now, days=days), safety_rating="Satisfactory"
			)
		compliance_check.record_check(
			ok,
			"US",
			checked_at=add_to_date(now, hours=-1),
			safety_rating="Conditional",
			allowed=False,
			oos=True,
		)
		summary = compliance_check.check_summary(ok)
		history = summary["history"]
		self.assertEqual(len(history), 10)
		self.assertEqual(
			{c["field"]: (c["from"], c["to"]) for c in history[0]["changes"]},
			{
				"safety_rating": ("Satisfactory", "Conditional"),
				"out_of_service": (0, 1),
				"allowed_to_operate": ("Yes", "No"),
			},
		)
		self.assertEqual(history[1]["changes"], [])  # same as the check before it
		self.assertEqual(history[0]["checked_by_title"], "Administrator")
		self.assertEqual(summary["last_check"]["snapshot"], history[0]["snapshot"])
		self.assertIn("query_string=99000001", summary["registry_url"])
		v = self.values(ok)
		self.assertEqual((v.out_of_service, v.allowed_to_operate, v.safety_rating), (1, "No", "Conditional"))

	def test_the_first_check_and_failed_checks(self):
		ok = make_carrier("_Test Carrier RC First", dot="99000001")
		compliance_check.check_carrier(ok, dry_run=False)
		self.get.side_effect = [requests.Timeout("x")] * 2
		compliance_check.check_carrier(ok, dry_run=False, force=True)
		failed, first = compliance_check.check_summary(ok)["history"]
		self.assertIsNone(first["changes"])
		self.assertEqual((failed["result"], failed["changes"]), ("Error", []))
		self.assertIn("didn't answer", failed["error_message"])
		self.assertIsNone(
			compliance_check.check_summary(make_carrier("_Test Carrier RC NoDot"))["registry_url"]
		)

	def test_last_check_filter(self):
		fresh = make_carrier("_Test Carrier RC Fresh", dot="99000001")
		old = make_carrier("_Test Carrier RC Old", dot="99000003")
		never = make_carrier("_Test Carrier RC Never")
		compliance_check.record_check(fresh, "US", checked_at=now_datetime())
		compliance_check.record_check(old, "US", checked_at=add_to_date(now_datetime(), hours=-30))

		def names(last_check):
			items = carrier_service.search_carriers(
				query="_Test Carrier RC", last_check=last_check, limit=50
			)["items"]
			return {i["name"] for i in items} & {fresh, old, never}

		self.assertEqual(names("never"), {never})
		self.assertEqual(names("stale"), {old, never})
		frappe.db.set_value(
			"Compliance Region", "US", "freshness_hours", 0
		)  # no reuse: every check is out of date
		self.assertEqual(names("stale"), {fresh, old, never})
		frappe.db.set_value("Compliance Region", "US", "freshness_hours", 24)
		with (
			patch.object(carrier_service, "_stale_cutoff", wraps=carrier_service._stale_cutoff) as cutoff,
			patch.object(registry, "region_for", wraps=registry.region_for) as regions,
		):
			names("stale")
		self.assertEqual((cutoff.call_count, regions.call_count), (1, 1))
		with self.assertRaises(frappe.ValidationError) as e:
			carrier_service.search_carriers(last_check="soon")
		self.assertEqual(e.exception.code, "INVALID_FILTER")


class TestPatchAndTools(RegistryTestCase):
	def test_the_patch_adds_the_us_region_once_and_keeps_its_settings(self):
		frappe.db.delete("Compliance Region", {"name": "US"})
		add_us_compliance_region.execute()
		region = frappe.get_doc("Compliance Region", "US")
		self.assertEqual(
			(region.provider, region.regulator, region.enabled, region.cant_operate_state),
			("FMCSA QCMobile", "FMCSA", 0, "Blocked"),
		)
		self.assertEqual(region.require_fresh_check, 1)
		frappe.db.set_value("Compliance Region", "US", "cant_operate_state", "Review")
		add_us_compliance_region.execute()
		self.assertEqual(frappe.db.count("Compliance Region", {"region_code": "US"}), 1)
		self.assertEqual(frappe.db.get_value("Compliance Region", "US", "cant_operate_state"), "Review")

	def test_check_tool_contract(self):
		ok = make_carrier("_Test Carrier RC Tool", dot="99000001")
		preview = carrier_api.compliance_check(carrier_id=ok)
		self.assertTrue(preview["ok"] and preview["dry_run"])
		self.assertEqual(
			set(preview),
			{
				"ok",
				"dry_run",
				"replayed",
				"carrier",
				"result",
				"reused",
				"message",
				"preview",
				"compliance",
				"snapshot",
				"event",
				"last_check",
				"errors",
			},
		)
		self.assertFalse(carrier_api.compliance_check(carrier_id=ok, dry_run=False)["ok"])  # no key
		done = carrier_api.compliance_check(carrier_id=ok, dry_run="false", idempotency_key="rc-tool-1")
		again = carrier_api.compliance_check(carrier_id=ok, dry_run="false", idempotency_key="rc-tool-1")
		self.assertTrue(done["ok"] and not done["replayed"])
		self.assertTrue(again["replayed"])
		self.assertEqual((again["snapshot"], self.get.call_count), (done["snapshot"], 1))
		self.assertEqual(len(self.snapshots(ok)), 1)
		forced = carrier_api.compliance_check(
			carrier_id=ok, force="true", dry_run=False, idempotency_key="rc-tool-2"
		)
		self.assertFalse(forced["reused"])
		state = carrier_api.compliance(carrier_id=ok)
		self.assertEqual(state["last_check"]["snapshot"], forced["snapshot"])
		self.assertTrue(state["registry_configured"])
		self.assertEqual(
			carrier_api.get(carrier_id=ok)["compliance_detail"]["last_check"]["snapshot"], forced["snapshot"]
		)

	def test_lookup_tool_contract(self):
		found = carrier_api.registry_lookup(id_type="mc", value="MC-9900001")
		self.assertEqual(found["matches"][0]["dot_number"], "99000001")
		self.assertNotIn("raw", found["matches"][0])
		frappe.db.set_value("Compliance Region", "US", "enabled", 0)
		with self.assertRaisesRegex(frappe.ValidationError, "REGION_NOT_CONFIGURED"):
			carrier_api.registry_lookup(id_type="dot", value="99000001")

	def test_search_tool_filters_by_last_check(self):
		never = make_carrier("_Test Carrier RC Tool Never")
		items = carrier_api.search(query="_Test Carrier RC Tool Never", last_check="never")["items"]
		self.assertEqual([i["name"] for i in items], [never])

	def test_search_has_the_last_check_column(self):
		ok = make_carrier("_Test Carrier RC Search", dot="99000001")
		compliance_check.check_carrier(ok, dry_run=False)
		items = carrier_service.search_carriers(
			query="_Test Carrier RC Search", sort=[{"field": "last_compliance_check", "dir": "desc"}]
		)["items"]
		self.assertTrue(items[0]["last_compliance_check"])
