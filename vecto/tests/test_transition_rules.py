# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Status Transition rules (brief 0034)."""

import json
import re
from pathlib import Path

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services import load_missing, tendering, transition_rules
from vecto.services.load_lifecycle import (
	allowed_transitions,
	blocked_transitions,
	move_to_category,
	transition,
)
from vecto.services.status import default_status
from vecto.tests.test_load_lifecycle import make_load

RULE = "Load Status Transition"


def rule(to_status, from_status=None, **values):
	children = {
		"allowed_roles": [{"role": r} for r in values.pop("roles", [])],
		"required_fields": [{"fieldname": f} for f in values.pop("fields", [])],
		"blocking_missing": [{"code": c} for c in values.pop("missing", [])],
	}
	return (
		frappe.get_doc(
			{
				"doctype": RULE,
				"from_status": from_status,
				"to_status": to_status,
				"is_active": 1,
				**values,
				**children,
			}
		)
		.insert()
		.name
	)


def codes(result):
	return [e["code"] for e in result["errors"]]


class TestTransitionRules(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.db.delete(RULE)  # the defaults too; FrappeTestCase rolls the class back
		self.planning, self.tendering = default_status("Planning"), default_status("Tendering")
		self.covered = default_status("Covered")
		self.load = make_load(po_number="_TTR-1", sell_rate=1500)
		move_to_category(self.load.name, "Planning")

	def to_tendering(self, **kw):
		return transition(self.load.name, self.tendering, **{"dry_run": True, **kw})

	def test_with_no_rule_the_category_guards_alone_decide(self):
		self.assertTrue(self.to_tendering()["ok"])
		self.assertEqual(
			{t["status"]: (t["rule"], t["blockers"]) for t in allowed_transitions(self.load.name)}[
				self.tendering
			],
			(None, []),
		)

	def test_default_rules_ask_a_person_for_a_reason_to_go_back(self):
		self.assertEqual(transition_rules.create_default_rules(), 2)  # Tendered and Confirmed → Quoting
		self.assertEqual(transition_rules.create_default_rules(), 0)  # never twice
		self.assertTrue(self.to_tendering(dry_run=False)["ok"])
		back = {t["status"]: t for t in allowed_transitions(self.load.name)}[self.planning]
		self.assertTrue(back["requires_reason"])
		self.assertEqual(codes(transition(self.load.name, self.planning, dry_run=True)), ["REASON_REQUIRED"])
		self.assertTrue(transition(self.load.name, self.planning, reason="Customer moved the date")["ok"])
		# Vecto's own move (a tender rejected or expired) needs no reason
		self.assertTrue(move_to_category(self.load.name, "Planning", source="System", dry_run=True)["ok"])

	def test_roles_hide_the_move_and_refuse_it(self):
		from vecto.tests.test_roles import user_with

		rule(self.tendering, self.planning, roles=["TMS Finance"])
		frappe.set_user(user_with("Dispatcher"))
		self.assertNotIn(self.tendering, [t["status"] for t in allowed_transitions(self.load.name)])
		(refused,) = [b for b in blocked_transitions(self.load.name) if b.get("status") == self.tendering]
		self.assertIn("TMS Finance", refused["reason"])
		self.assertEqual(codes(self.to_tendering()), ["ROLE_NOT_ALLOWED"])
		# Vecto's own moves skip roles
		self.assertTrue(move_to_category(self.load.name, "Tendering", source="System", dry_run=True)["ok"])

	def test_required_fields_are_named_and_filling_them_allows_the_move(self):
		rule(self.tendering, fields=["trailer_number", "po_number"])
		(offered,) = [t for t in allowed_transitions(self.load.name) if t["status"] == self.tendering]
		self.assertEqual(offered["blockers"][0]["fields"][0]["fieldname"], "trailer_number")
		result = self.to_tendering()
		self.assertEqual(codes(result), ["FIELDS_REQUIRED"])
		self.assertEqual([f["fieldname"] for f in result["errors"][0]["fields"]], ["trailer_number"])
		frappe.db.set_value("Load Order", self.load.name, "trailer_number", "TR-1")
		self.assertTrue(self.to_tendering()["ok"])

	def test_missing_items_block_until_fixed(self):
		rule(self.tendering, missing=["NO_SELL_RATE"])
		frappe.db.set_value("Load Order", self.load.name, "sell_rate", 0)
		result = self.to_tendering()
		self.assertEqual(codes(result), ["MISSING_BLOCKS"])
		self.assertEqual(result["errors"][0]["items"][0]["code"], "NO_SELL_RATE")
		frappe.db.set_value("Load Order", self.load.name, "sell_rate", 1500)
		self.assertTrue(self.to_tendering()["ok"])

	def test_the_most_specific_rule_wins(self):
		rule(self.tendering, requires_reason=1)  # any status, all loads
		self.assertEqual(codes(self.to_tendering()), ["REASON_REQUIRED"])
		rule(self.tendering, self.planning, fields=["trailer_number"])  # exact from beats any
		self.assertEqual(codes(self.to_tendering()), ["FIELDS_REQUIRED"])
		rule(self.tendering, load_type="FTL")  # a load type beats all loads
		self.assertTrue(self.to_tendering()["ok"])
		rule(self.tendering, shipper=self.load.shipper, requires_reason=1)  # a customer beats a load type
		self.assertEqual(codes(self.to_tendering()), ["REASON_REQUIRED"])
		from vecto.tests.test_load_lifecycle import ensure

		someone = ensure("Shipper", "_Test Shipper TR", {"shipper_name": "_Test Shipper TR"})
		other = make_load(po_number="_TTR-2", sell_rate=1500, load_type="LTL", shipper=someone.name)
		move_to_category(other.name, "Planning")
		# another customer, not FTL: the exact-from rule for all loads
		self.assertEqual(codes(transition(other.name, self.tendering, dry_run=True)), ["FIELDS_REQUIRED"])

	def test_renaming_a_status_keeps_its_rules(self):
		status = frappe.get_doc(
			{"doctype": "Load Status", "status_name": "_Test Rated", "category": "Tendering", "sequence": 31}
		).insert()
		rule(status.name, requires_reason=1)
		renamed = frappe.rename_doc("Load Status", status.name, "_Test Rated Renamed")
		self.assertEqual(codes(transition(self.load.name, renamed, dry_run=True)), ["REASON_REQUIRED"])

	def test_an_accept_refused_by_the_rule_into_covered_leaves_the_tender_pending(self):
		from vecto.tests.test_tendering import carrier

		tender = tendering.create_tender(self.load.name, carrier("_Test Carrier TR"), 1200, dry_run=False)[
			"tender"
		]
		rule(
			self.covered, fields=["assigned_carrier", "trailer_number"]
		)  # the accept sets the carrier itself
		result = tendering.respond(tender, "accept", dry_run=False)
		self.assertEqual(codes(result), ["FIELDS_REQUIRED"])
		self.assertEqual([f["fieldname"] for f in result["errors"][0]["fields"]], ["trailer_number"])
		self.assertEqual(frappe.db.get_value("Tender", tender, "status"), "Pending")
		frappe.db.set_value("Load Order", self.load.name, "trailer_number", "TR-1")
		self.assertTrue(tendering.respond(tender, "accept", dry_run=False)["ok"])
		self.assertEqual(frappe.db.get_value("Load Order", self.load.name, "status"), self.covered)

	def test_the_carrier_an_accept_assigns_counts_for_missing_items(self):
		from vecto.tests.test_tendering import carrier

		tender = tendering.create_tender(self.load.name, carrier("_Test Carrier TR"), 1200, dry_run=False)[
			"tender"
		]
		rule(self.covered, missing=["NO_CARRIER"])
		result = tendering.respond(tender, "accept", dry_run=False)
		self.assertTrue(result["ok"], result["errors"])

	def test_closing_the_last_tender_is_refused_when_the_move_back_is(self):
		from frappe.utils import add_to_date, now_datetime

		from vecto.tests.test_tendering import carrier

		one = tendering.create_tender(self.load.name, carrier("_Test Carrier TR"), 1200, dry_run=False)[
			"tender"
		]
		rule(self.planning, self.tendering, fields=["trailer_number"])
		self.assertEqual(
			codes(tendering.respond(one, "reject", reason="Too far", dry_run=False)), ["FIELDS_REQUIRED"]
		)
		self.assertEqual(codes(tendering.cancel_tender(one, dry_run=False)), ["FIELDS_REQUIRED"])
		self.assertEqual(frappe.db.get_value("Tender", one, "status"), "Pending")
		# Expiry is a fact: the tender expires, the load stays in Tendering and says why
		frappe.db.set_value("Tender", one, "expiry_datetime", add_to_date(now_datetime(), hours=-1))
		tendering.expire_pending()
		self.assertEqual(frappe.db.get_value("Tender", one, "status"), "Expired")
		self.assertEqual(frappe.db.get_value("Load Order", self.load.name, "status"), self.tendering)
		self.assertTrue(
			frappe.db.exists(
				"Comment",
				{
					"reference_name": self.load.name,
					"content": ["like", "%stays in Tendering%Trailer Number%"],
				},
			)
		)

	def test_missing_items_bind_users_who_cant_read_them(self):
		from vecto.tests.test_roles import user_with

		frappe.db.set_value("Load Order", self.load.name, "status", default_status("Delivered"))
		rule(default_status("Billing"), missing=["NO_CUSTOMER_INVOICE"])
		frappe.set_user(user_with("Dispatcher"))  # can't read Sales Invoices
		result = transition(self.load.name, default_status("Billing"), dry_run=True)
		self.assertEqual(codes(result), ["MISSING_BLOCKS"])

	def test_a_rule_cant_open_a_move_the_guards_forbid(self):
		for frm, to, code in (
			(self.planning, self.planning, "SAME_STATUS"),
			(self.planning, default_status("Delivered"), "MOVE_NOT_ALLOWED"),
		):
			with self.assertRaises(frappe.ValidationError) as caught:
				rule(to, frm)
			self.assertEqual(caught.exception.code, code)
		rule(self.tendering, self.planning)
		with self.assertRaises(frappe.ValidationError) as caught:
			rule(self.tendering, self.planning)
		self.assertEqual(caught.exception.code, "DUPLICATE_RULE")

	def test_save_previews_commits_and_refuses_others(self):
		from vecto.tests.test_roles import user_with

		values = {"from_status": self.planning, "to_status": self.tendering, "fields": ["po_number"]}
		preview = transition_rules.save_rule(values)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertEqual(frappe.db.count(RULE), 0)  # the dry run wrote nothing
		self.assertIn("fields", [c["field"] for c in preview["preview"]["changes"]])
		done = transition_rules.save_rule(values, dry_run=False)
		self.assertEqual(done["rule"]["fields"][0]["fieldname"], "po_number")
		name = done["rule"]["name"]
		self.assertEqual(codes(transition_rules.save_rule(values, name=name)), ["NO_CHANGE"])
		self.assertEqual(
			codes(transition_rules.save_rule({"to_status": self.planning}, name=name)), ["SAME_STATUS"]
		)
		self.assertEqual(
			codes(transition_rules.save_rule({"missing": ["NOT_A_CODE"]}, name=name)), ["INVALID_MISSING"]
		)
		self.assertEqual(transition_rules.list_rules()["rules"][0]["name"], name)
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(transition_rules.get_rule(name)["to_status"], self.tendering)  # everyone reads them
		self.assertEqual(codes(transition_rules.save_rule(values)), ["NOT_PERMITTED"])
		self.assertEqual(codes(transition_rules.delete_rule(name, dry_run=False)), ["NOT_PERMITTED"])
		frappe.set_user("Administrator")
		self.assertTrue(transition_rules.delete_rule(name, dry_run=False)["ok"])
		self.assertFalse(frappe.db.exists(RULE, name))

	def test_the_doctype_offers_the_same_fields_and_missing_items_as_the_service(self):
		folder = Path(frappe.get_app_path("vecto", "vecto", "doctype"))

		def options(child):
			slug = child.lower().replace(" ", "_")
			(field,) = json.loads((folder / slug / f"{slug}.json").read_text())["fields"]
			return tuple(field["options"].split("\n"))

		self.assertEqual(options("Load Status Transition Field Detail"), transition_rules.FIELDS)
		self.assertEqual(options("Load Status Transition Missing Detail"), load_missing.CODES)
		source = Path(load_missing.__file__).read_text()
		emitted = set(re.findall(r'"((?:NO|NOT|STOP|APPOINTMENT|CARRIER|INSURANCE)_[A-Z_]+)"', source))
		self.assertEqual(emitted, set(load_missing.CODES))
