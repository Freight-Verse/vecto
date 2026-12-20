# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Compliance policies as data (brief 0030)."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from vecto.api import compliance_region as region_api
from vecto.patches.v0_2 import compliance_policies as policy_patch
from vecto.services import carrier as carrier_service
from vecto.services import compliance_gate, compliance_policy
from vecto.tests.test_roles import user_with


def set_rule(code: str, region: str = "US", **values) -> None:
	"""Set one rule of a region's policy directly, for tests."""
	name = compliance_policy.ensure_policy(region)
	frappe.db.set_value("Compliance Policy Rule", {"parent": name, "rule": code}, values)


def make_carrier(name: str, **values) -> str:
	from vecto.tests.test_tendering import make_compliant

	doc = frappe.get_doc({"doctype": "Carrier", "carrier_name": name, "status": "Active", **values}).insert()
	make_compliant(doc.name)
	return doc.name


def state(carrier: str) -> dict:
	return carrier_service.compliance_map([carrier])[carrier]


def codes(result: dict) -> list[str]:
	return sorted(r["code"] for r in result["reasons"])


class PolicyTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("TMS Settings", "default_compliance_region", "US")
		policy = compliance_policy.ensure_policy("US")
		for code, value in compliance_policy.defaults().items():
			frappe.db.set_value("Compliance Policy Rule", {"parent": policy, "rule": code}, value)

	def tearDown(self):
		frappe.set_user("Administrator")


class TestRules(PolicyTestCase):
	def test_the_default_policy_keeps_todays_states(self):
		name = make_carrier("_Test Policy P1")
		self.assertEqual(state(name)["state"], "compliant")
		frappe.db.set_value("Carrier", name, "cargo_insurance_expiry", add_days(nowdate(), 10))
		result = state(name)
		self.assertEqual((result["state"], codes(result)), ("warning", ["INSURANCE_EXPIRING"]))
		frappe.db.set_value("Carrier", name, "authority_status", "Revoked")
		self.assertEqual(state(name)["state"], "review")  # the worst action wins

	def test_insurance_below_the_minimum(self):
		name = make_carrier("_Test Policy P2")
		frappe.db.set_value("Carrier", name, "auto_liability_amount", 750000)
		result = state(name)
		self.assertEqual((result["state"], codes(result)), ("review", ["AUTO_LIABILITY_BELOW_MINIMUM"]))
		self.assertIn("below the", result["reasons"][0]["message"])
		set_rule("AUTO_LIABILITY_BELOW_MINIMUM", action="Off")
		self.assertEqual(state(name)["state"], "compliant")
		set_rule("AUTO_LIABILITY_BELOW_MINIMUM", action="Review")
		frappe.db.set_value("Carrier", name, "auto_liability_amount", 0)  # no amount never passes
		result = state(name)
		self.assertEqual(codes(result), ["AUTO_LIABILITY_BELOW_MINIMUM"])
		self.assertIn("No auto liability amount on file", result["reasons"][0]["message"])
		set_rule("AUTO_LIABILITY_BELOW_MINIMUM", amount=0)  # no minimum set: nothing to report
		self.assertEqual(state(name)["state"], "compliant")

	def test_a_block_rule_blocks_with_no_override_even_for_a_tms_admin(self):
		name = make_carrier("_Test Policy P3")
		frappe.db.set_value("Carrier", name, "cargo_insurance_expiry", add_days(nowdate(), -1))
		self.assertEqual(state(name)["state"], "review")
		set_rule("INSURANCE_EXPIRED", action="Block")
		result = state(name)
		self.assertEqual((result["state"], result["blocked_by"]["code"]), ("blocked", "INSURANCE_EXPIRED"))
		frappe.set_user(user_with("TMS Admin"))
		errors = compliance_gate.compliance_errors(
			"P3", result, "tender", "Insurer confirmed renewal", overridden=True
		)
		self.assertEqual([e["code"] for e in errors], ["CARRIER_BLOCKED"])

	def test_warn_alone_gives_warning_and_off_reports_nothing(self):
		name = make_carrier("_Test Policy P4")
		frappe.db.set_value("Carrier", name, "safety_rating", "Unsatisfactory")
		set_rule("SAFETY_UNSATISFACTORY", action="Warn")
		self.assertEqual(state(name)["state"], "warning")
		set_rule("SAFETY_UNSATISFACTORY", action="Off")
		self.assertEqual(state(name), {**state(name), "state": "compliant", "reasons": []})

	def test_the_fixed_rules_stay_blocked_whatever_the_policy_says(self):
		name = make_carrier("_Test Policy P5")
		frappe.db.set_value("Carrier", name, "status", "Do Not Use")
		for code in compliance_policy.RULES:
			if not compliance_policy.RULES[code].needs_data:
				set_rule(code, action="Off")
		self.assertEqual(state(name)["state"], "blocked")
		frappe.set_user(user_with("TMS Admin"))
		result = compliance_policy.update_policy("US", [{"rule": "DO_NOT_USE", "action": "Off"}])
		self.assertEqual(result["errors"][0]["code"], "INVALID_VALUE")

	def test_a_carrier_with_no_region_follows_the_default_regions_policy(self):
		name = make_carrier("_Test Policy P6")
		frappe.db.set_value("Carrier", name, "cargo_insurance_expiry", add_days(nowdate(), 10))
		other = frappe.get_doc(
			{
				"doctype": "Compliance Region",
				"region_code": "ZZ",
				"region_name": "_Test Region",
				"provider": "Manual",
			}
		).insert()
		set_rule("INSURANCE_EXPIRING", region=other.name, action="Off")  # its policy was made on insert
		self.assertEqual(state(name)["state"], "warning")
		frappe.set_user(user_with("TMS Admin"))
		preview = compliance_policy.set_default_region(other.name)
		self.assertTrue(preview["ok"])
		self.assertIn({"name": name, "title": "_Test Policy P6"}, preview["effect"][0]["carriers"])
		self.assertTrue(compliance_policy.set_default_region(other.name, dry_run=False)["ok"])
		self.assertEqual(state(name)["state"], "compliant")
		self.assertEqual(compliance_policy.set_default_region(other.name)["errors"][0]["code"], "NO_CHANGE")


class TestUpdatePolicy(PolicyTestCase):
	def test_preview_lists_the_changes_and_the_carriers_that_move(self):
		names = [make_carrier(f"_Test Policy U{i}") for i in range(7)]
		for n in names:
			frappe.db.set_value("Carrier", n, "cargo_insurance_expiry", add_days(nowdate(), 10))
		frappe.set_user(user_with("TMS Admin"))
		result = compliance_policy.update_policy(
			"US", [{"rule": "INSURANCE_EXPIRING", "action": "Block", "days": 15}]
		)
		self.assertTrue(result["ok"], result["errors"])
		fields = {c["field"]: (c["from"], c["to"]) for c in result["preview"]["changes"]}
		self.assertEqual(
			fields, {"INSURANCE_EXPIRING.action": ("Warn", "Block"), "INSURANCE_EXPIRING.days": (30, 15)}
		)
		move = next(e for e in result["effect"] if (e["from"], e["to"]) == ("warning", "blocked"))
		self.assertGreaterEqual(move["count"], 7)
		self.assertEqual(len(move["carriers"]), 5)
		notes = " ".join(result["preview"]["notifications"])
		self.assertIn("go from Warning to Blocked", notes)
		self.assertIn("Block has no override", notes)
		self.assertEqual(state(names[0])["state"], "warning")  # a dry run writes nothing

	def test_commit_once_per_key_and_a_stale_modified_is_refused(self):
		frappe.set_user(user_with("TMS Admin"))
		before = compliance_policy.get_policy("US")["modified"]
		rules = [{"rule": "DOCUMENT_EXPIRING", "days": 45}]
		done = region_api.update_policy(region="US", rules=rules, dry_run=False, idempotency_key="pol-1")
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(
			next(r for r in done["policy"]["rules"] if r["rule"] == "DOCUMENT_EXPIRING")["days"], 45
		)
		again = region_api.update_policy(region="US", rules=rules, dry_run=False, idempotency_key="pol-1")
		self.assertTrue(again["replayed"])
		stale = compliance_policy.update_policy(
			"US", [{"rule": "DOCUMENT_EXPIRING", "days": 20}], modified=before
		)
		self.assertEqual(stale["errors"][0]["code"], "POLICY_CHANGED")
		same = compliance_policy.update_policy("US", rules)
		self.assertEqual(same["errors"][0]["code"], "NO_CHANGE")

	def test_carrier_managers_and_dispatchers_cant_change_it(self):
		for role in ("Carrier Manager", "Dispatcher"):
			frappe.set_user(user_with(role))
			result = compliance_policy.update_policy("US", [{"rule": "INSURANCE_EXPIRED", "action": "Block"}])
			self.assertEqual(result["errors"][0]["code"], "NOT_PERMITTED")
			self.assertEqual(compliance_policy.set_default_region("US")["errors"][0]["code"], "NOT_PERMITTED")
		frappe.set_user(user_with("Carrier Manager"))
		self.assertFalse(compliance_policy.get_policy("US")["can_edit"])

	def test_invalid_values_and_rules_that_need_data(self):
		frappe.set_user(user_with("TMS Admin"))
		cases = [
			([{"rule": "AUTHORITY_TOO_NEW", "action": "Warn"}], "RULE_NEEDS_DATA"),
			([{"rule": "BOC3_MISSING", "action": "Review"}], "RULE_NEEDS_DATA"),
			([{"rule": "INSURANCE_EXPIRED", "action": "Maybe"}], "INVALID_VALUE"),
			([{"rule": "INSURANCE_EXPIRING", "days": -1}], "INVALID_VALUE"),
			([{"rule": "AUTO_LIABILITY_BELOW_MINIMUM", "amount": "lots"}], "INVALID_VALUE"),
			([{"rule": "NO_SUCH_RULE"}], "INVALID_VALUE"),
		]
		for rules, code in cases:
			self.assertEqual(compliance_policy.update_policy("US", rules)["errors"][0]["code"], code, rules)
		self.assertEqual(compliance_policy.update_policy("XX", [])["errors"][0]["code"], "REGION_NOT_FOUND")

	def test_desk_edits_follow_the_same_checks_and_keep_the_set_complete(self):
		doc = frappe.get_doc("Compliance Policy", compliance_policy.policy_name("US"))
		doc.rules = [r for r in doc.rules if r.rule != "BOC3_MISSING"]
		doc.save()
		self.assertIn("BOC3_MISSING", [r.rule for r in doc.rules])
		doc.append("rules", {"rule": "INSURANCE_EXPIRED", "action": "Review"})
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_get_returns_the_policy_with_fixed_and_editable_rules(self):
		frappe.set_user(user_with("Carrier Manager"))
		policy = region_api.get(region="US")["region"]["policy"]
		self.assertEqual(policy["currency"], compliance_policy.carrier_currency())
		self.assertTrue(policy["is_default"])
		self.assertEqual(
			[f["rule"] for f in policy["fixed"]],
			["DO_NOT_USE", "OUT_OF_SERVICE", "NOT_ALLOWED_TO_OPERATE", "CARRIER_INACTIVE"],
		)
		self.assertEqual([r["rule"] for r in policy["rules"]], list(compliance_policy.RULES))
		row = next(r for r in policy["rules"] if r["rule"] == "AUTHORITY_TOO_NEW")
		self.assertEqual((row["action"], row["needs_data"], row["threshold"]), ("Off", True, "days"))
		self.assertEqual(
			set(policy["rules"][0]),
			{"rule", "label", "action", "threshold", "days", "amount", "needs_data", "note"},
		)


class TestCurrency(PolicyTestCase):
	def test_the_policy_uses_the_currency_of_carrier_amounts(self):
		doc = frappe.get_doc("Compliance Policy", compliance_policy.policy_name("US"))
		doc.currency = "EUR"
		doc.save()
		self.assertEqual(doc.currency, compliance_policy.carrier_currency())
		name = make_carrier("_Test Policy C1")
		frappe.db.set_value("Carrier", name, "auto_liability_amount", 750000)
		message = state(name)["reasons"][0]["message"]
		self.assertIn(
			frappe.utils.fmt_money(1_000_000, currency=compliance_policy.carrier_currency()), message
		)


class TestPatch(PolicyTestCase):
	def test_events_recorded_as_expiring_read_warning(self):
		from vecto.tests.test_compliance_check import make_carrier as registry_carrier

		carrier = registry_carrier("_Test Policy E1")
		snapshot = frappe.get_doc(
			{
				"doctype": "Compliance Snapshot",
				"carrier": carrier,
				"region": "US",
				"result": "Found",
				"checked_at": frappe.utils.now_datetime(),
			}
		)
		snapshot.flags.ignore_permissions = True
		snapshot.flags.via_compliance_check = True
		snapshot.insert()
		event = frappe.get_doc(
			{
				"doctype": "Compliance Event",
				"carrier": carrier,
				"region": "US",
				"snapshot": snapshot.name,
				"checked_at": frappe.utils.now_datetime(),
				"state_before": "expiring",
				"state_after": "review",
			}
		)
		event.flags.via_compliance_monitor = True
		event.insert(ignore_permissions=True)
		policy_patch.execute()
		self.assertEqual(
			frappe.db.get_value("Compliance Event", event.name, ["state_before", "state_after"]),
			("warning", "review"),
		)

	def test_moves_the_warning_days_into_the_policy_once(self):
		frappe.db.delete("Singles", {"doctype": "TMS Settings", "field": "insurance_warning_days"})
		frappe.db.sql(
			"insert into tabSingles (doctype, field, value) values ('TMS Settings', 'insurance_warning_days', '14')"
		)
		set_rule("DOCUMENT_EXPIRING", days=60)  # someone chose 60: kept
		frappe.db.set_single_value("TMS Settings", "default_compliance_region", None)
		policy_patch.execute()
		rules = compliance_policy.policies_for(["US"])["US"]
		self.assertEqual((rules["INSURANCE_EXPIRING"]["days"], rules["DOCUMENT_EXPIRING"]["days"]), (14, 60))
		self.assertEqual(compliance_policy.default_region(), "US")
		self.assertFalse(
			frappe.db.exists("Singles", {"doctype": "TMS Settings", "field": "insurance_warning_days"})
		)
		set_rule("INSURANCE_EXPIRING", days=30)
		policy_patch.execute()  # the stored value is gone: a second run changes nothing
		self.assertEqual(compliance_policy.policies_for(["US"])["US"]["INSURANCE_EXPIRING"]["days"], 30)
