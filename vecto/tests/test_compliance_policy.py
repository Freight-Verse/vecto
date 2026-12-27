# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Compliance policies as data (brief 0030)."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from vecto.api import compliance_region as region_api
from vecto.patches.v0_2 import compliance_policies as policy_patch
from vecto.patches.v0_2 import insurance_rules_block_or_review
from vecto.services import carrier as carrier_service
from vecto.services import compliance_gate, compliance_policy
from vecto.services.status import default_status
from vecto.tests.test_load_lifecycle import make_load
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
			{
				"rule",
				"label",
				"help",
				"action",
				"actions",
				"threshold",
				"days",
				"amount",
				"needs_data",
				"note",
				"carriers",
			},
		)

	def test_insurance_missing_or_expired_can_only_block_or_review(self):
		frappe.set_user(user_with("TMS Admin"))
		for code in ("INSURANCE_MISSING", "INSURANCE_EXPIRED"):
			for action in ("Warn", "Off"):
				result = compliance_policy.update_policy("US", [{"rule": code, "action": action}])
				self.assertEqual(result["errors"][0]["code"], "INVALID_VALUE", (code, action))
			self.assertTrue(compliance_policy.update_policy("US", [{"rule": code, "action": "Block"}])["ok"])
		rules = {r["rule"]: r for r in compliance_policy.get_policy("US")["rules"]}
		self.assertEqual(rules["INSURANCE_EXPIRED"]["actions"], ["Block", "Review"])
		self.assertEqual(rules["INSURANCE_EXPIRING"]["actions"], ["Block", "Review", "Warn", "Off"])

	def test_get_counts_the_carriers_each_rule_reports_and_each_state(self):
		before = compliance_policy.get_policy("US")
		expired = make_carrier("_Test Policy C1")
		frappe.db.set_value("Carrier", expired, "cargo_insurance_expiry", add_days(nowdate(), -1))
		dnu = make_carrier("_Test Policy C2")
		frappe.db.set_value("Carrier", dnu, "status", "Do Not Use")
		frappe.set_user(user_with("TMS Admin"))
		after = compliance_policy.get_policy("US")
		count = lambda p, code: next(r["carriers"] for r in p["rules"] if r["rule"] == code)  # noqa: E731
		self.assertEqual(count(after, "INSURANCE_EXPIRED"), count(before, "INSURANCE_EXPIRED") + 1)
		self.assertEqual(after["fixed_carriers"], before["fixed_carriers"] + 1)
		self.assertEqual(after["states"]["review"], before["states"]["review"] + 1)
		self.assertEqual(after["states"]["blocked"], before["states"]["blocked"] + 1)
		self.assertEqual(after["carriers"], before["carriers"] + 2)
		self.assertEqual(sum(after["states"].values()), after["carriers"])
		self.assertEqual(after["modified_by_title"] is None, after["modified_by"] is None)


class TestBlockedLoads(PolicyTestCase):
	def test_open_loads_of_a_newly_blocked_carrier_and_one_notification_per_dispatcher(self):
		carrier = make_carrier("_Test Policy B1")
		frappe.db.set_value("Carrier", carrier, "cargo_insurance_expiry", add_days(nowdate(), -1))
		dispatcher = user_with("Dispatcher")
		numbers = []
		for po in ("_TPOL-1", "_TPOL-2"):
			load = make_load(po_number=po, sell_rate=2000)
			frappe.db.set_value(
				"Load Order",
				load.name,
				{
					"assigned_carrier": carrier,
					"dispatcher": dispatcher,
					"status": default_status("Covered"),
				},
			)
			numbers.append(frappe.db.get_value("Load Order", load.name, "load_number"))
		frappe.set_user(user_with("TMS Admin"))
		rules = [{"rule": "INSURANCE_EXPIRED", "action": "Block"}]
		preview = compliance_policy.update_policy("US", rules)
		self.assertTrue(preview["ok"], preview["errors"])
		loads = preview["blocked_loads"]
		self.assertGreaterEqual(loads["count"], 2)
		self.assertTrue(set(numbers) <= {d["load_number"] for d in loads["loads"]})
		self.assertIn("get one notification", " ".join(preview["preview"]["notifications"]))
		alerts = lambda: frappe.get_all(  # noqa: E731
			"Notification Log", filters={"for_user": dispatcher, "subject": ["like", "%Carrier Blocked%"]}
		)
		self.assertEqual(alerts(), [])  # a preview tells no one

		done = region_api.update_policy(region="US", rules=rules, dry_run=False, idempotency_key="pol-blk")
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(len(alerts()), 1)  # one per dispatcher, naming both loads
		region_api.update_policy(region="US", rules=rules, dry_run=False, idempotency_key="pol-blk")
		self.assertEqual(len(alerts()), 1)  # a replay tells no one again
		self.assertEqual(state(carrier)["state"], "blocked")

		# The carrier's history shows the policy change, once, and its reason says who set the rule (board 191)
		detail = carrier_service.compliance(carrier)
		rows = [h for h in detail["history"] if h["result"] == "Policy"]
		self.assertEqual(len(rows), 1)
		event = rows[0]["event"]
		self.assertEqual((event["state_before"], event["state_after"]), ("review", "blocked"))
		self.assertEqual(event["policy_change"], "Policy change: Insurance Expired, Review → Block")
		self.assertIn("expired", event["message"].lower())
		self.assertEqual(event["notified_count"], 1)
		self.assertEqual(rows[0]["checked_by"], frappe.session.user)
		reason = next(r for r in detail["reasons"] if r["code"] == "INSURANCE_EXPIRED")
		self.assertEqual(reason["region"], "US")
		self.assertEqual(reason["set_by_title"], frappe.utils.get_fullname(frappe.session.user))
		self.assertTrue(reason["set_on"])

	def blocked_load(self, carrier_name, po, dispatcher):
		carrier = make_carrier(carrier_name)
		frappe.db.set_value("Carrier", carrier, "cargo_insurance_expiry", add_days(nowdate(), -1))
		load = make_load(po_number=po, sell_rate=2000)
		frappe.db.set_value(
			"Load Order",
			load.name,
			{"assigned_carrier": carrier, "dispatcher": dispatcher, "status": default_status("Covered")},
		)
		return carrier, load.name

	def test_an_editor_who_dispatches_the_load_is_told_too(self):
		"""Frappe reads the payload's type when the sender is a recipient: a plain dict crashed the commit."""
		editor = user_with("TMS Admin")
		self.blocked_load("_Test Policy SELF", "_TPOL-SELF", editor)
		frappe.set_user(editor)
		rules = [{"rule": "INSURANCE_EXPIRED", "action": "Block"}]
		done = region_api.update_policy(region="US", rules=rules, dry_run=False, idempotency_key="pol-self")
		self.assertTrue(done["ok"], done["errors"])
		self.assertTrue(
			frappe.get_all(
				"Notification Log", filters={"for_user": editor, "subject": ["like", "%Carrier Blocked%"]}
			)
		)
		# Other open loads of carriers the change blocked told their dispatchers too: leave no alert for the next test
		frappe.db.delete("Notification Log", {"subject": ["like", "%Carrier Blocked%"]})

	def test_the_preview_counts_and_names_only_carriers_and_loads_the_editor_may_read(self):
		hidden, load = self.blocked_load("_Test Policy HID", "_TPOL-HID", user_with("Dispatcher"))
		other = make_carrier("_Test Policy VIS")
		editor = user_with("TMS Admin")
		for doctype, value in (("Carrier", other), ("Load Order", make_load(po_number="_TPOL-VIS").name)):
			frappe.get_doc(
				{"doctype": "User Permission", "user": editor, "allow": doctype, "for_value": value}
			).insert(ignore_if_duplicate=True)
		frappe.set_user(editor)
		preview = compliance_policy.update_policy("US", [{"rule": "INSURANCE_EXPIRED", "action": "Block"}])
		self.assertTrue(preview["ok"], preview["errors"])
		named = {c["name"] for e in preview["effect"] for c in e["carriers"]}
		self.assertNotIn(hidden, named)
		# Neither named nor counted (Anupam, 2026-12-27): the counts cover only records the editor may read.
		self.assertEqual(sum(e["count"] for e in preview["effect"]), len(named))
		self.assertEqual(preview["blocked_loads"], {"count": 0, "loads": []})
		self.assertNotIn(load, " ".join(preview["preview"]["notifications"]))
		self.assertNotIn("_Test Policy HID", " ".join(preview["preview"]["notifications"]))

	def test_a_plain_save_cant_change_a_rule(self):
		doc = frappe.get_doc("Compliance Policy", compliance_policy.policy_name("US"))
		next(r for r in doc.rules if r.rule == "INSURANCE_EXPIRED").action = "Block"
		self.assertRaises(frappe.PermissionError, doc.save)

	def test_a_new_default_region_names_the_loads_but_tells_no_one(self):
		carrier = make_carrier("_Test Policy B2")
		frappe.db.set_value("Carrier", carrier, "cargo_insurance_expiry", add_days(nowdate(), -1))
		dispatcher = user_with("Dispatcher")
		load = make_load(po_number="_TPOL-3", sell_rate=2000)
		frappe.db.set_value(
			"Load Order",
			load.name,
			{"assigned_carrier": carrier, "dispatcher": dispatcher, "status": default_status("Covered")},
		)
		other = frappe.get_doc(
			{
				"doctype": "Compliance Region",
				"region_code": "ZY",
				"region_name": "_Test Region B",
				"provider": "Manual",
			}
		).insert()
		set_rule("INSURANCE_EXPIRED", region=other.name, action="Block")
		frappe.set_user(user_with("TMS Admin"))
		done = compliance_policy.set_default_region(other.name, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertGreaterEqual(done["blocked_loads"]["count"], 1)
		self.assertIn("No one is notified", " ".join(done["preview"]["notifications"]))
		self.assertEqual(
			frappe.get_all(
				"Notification Log", filters={"for_user": dispatcher, "subject": ["like", "%Carrier Blocked%"]}
			),
			[],
		)

	def test_change_words(self):
		self.assertEqual(
			compliance_policy.change_words(
				[
					{"field": "AUTO_LIABILITY_BELOW_MINIMUM.action", "from": "Off", "to": "Warn"},
					{"field": "AUTO_LIABILITY_BELOW_MINIMUM.amount", "from": 0, "to": 1000000},
					{"field": "DOCUMENT_EXPIRING.days", "from": 30, "to": 45},
				]
			),
			"Policy change: Auto Liability Below Minimum, Off → Warn at {0} · Document Expiring, 30 days → 45 days".format(
				frappe.utils.fmt_money(1000000, currency=compliance_policy.carrier_currency())
			),
		)

	def test_no_open_loads_means_no_one_is_notified(self):
		frappe.set_user(user_with("TMS Admin"))
		result = compliance_policy.update_policy("US", [{"rule": "DOCUMENT_EXPIRING", "days": 40}])
		self.assertEqual(result["blocked_loads"], {"count": 0, "loads": []})
		self.assertIn("no one is notified", " ".join(result["preview"]["notifications"]))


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

	def test_insurance_rules_set_to_warn_or_off_go_back_to_review_once(self):
		set_rule("INSURANCE_MISSING", action="Warn")
		set_rule("INSURANCE_EXPIRED", action="Off")
		set_rule("INSURANCE_EXPIRING", action="Off")
		insurance_rules_block_or_review.execute()
		insurance_rules_block_or_review.execute()
		rules = compliance_policy.policies_for(["US"])["US"]
		self.assertEqual(rules["INSURANCE_MISSING"]["action"], "Review")
		self.assertEqual(rules["INSURANCE_EXPIRED"]["action"], "Review")
		self.assertEqual(rules["INSURANCE_EXPIRING"]["action"], "Off")  # other rules keep their choice
