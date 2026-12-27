# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Tendering and dispatch (brief 0017): options, tender, accept/reject/cancel, expiry, guard G4, dispatch."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, flt, now_datetime

from vecto.api import load as load_api
from vecto.api import tender as tender_api
from vecto.services import guards, load_query, tendering
from vecto.services.load_edit import assign_dispatch
from vecto.services.load_lifecycle import move_to_category
from vecto.services.status import category_of
from vecto.tests.test_load_lifecycle import ensure, make_load


def make_compliant(carrier_name: str) -> None:
	"""Active authority, insurance a year out and every required document on file (brief 0022)."""
	expiry = frappe.utils.add_days(frappe.utils.nowdate(), 365)
	doc = frappe.get_doc("Carrier", carrier_name)
	doc.update(
		{
			"authority_status": "Active",
			"auto_liability_amount": 1000000,
			"auto_liability_expiry": expiry,
			"cargo_insurance_amount": 100000,
			"cargo_insurance_expiry": expiry,
		}
	)
	have = {d.document_type for d in doc.documents}
	for t in frappe.get_all(
		"Carrier Document Type", filters={"is_required": 1, "is_active": 1}, pluck="name"
	):
		if t not in have:
			doc.append("documents", {"document_type": t, "file": f"/files/_test_{frappe.scrub(t)}.pdf"})
	doc.save(ignore_permissions=True)


def carrier(name, status="Active", compliant=True):
	"""A carrier for tests; compliant unless asked otherwise, so tendering to it needs no override."""
	doc = ensure("Carrier", name, {"carrier_name": name, "status": status})
	if doc.status != status:
		frappe.db.set_value("Carrier", doc.name, "status", status)
	if compliant:
		make_compliant(doc.name)
	return doc.name


class TestTendering(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.load = make_load(po_number="_TTN-1", sell_rate=2300, fsc_buy=50)
		self.good = carrier("_Test Carrier TN Good")
		self.bad = carrier("_Test Carrier TN Bad", "Do Not Use")

	def tearDown(self):
		frappe.set_user("Administrator")

	def cat(self):
		return category_of(frappe.db.get_value("Load Order", self.load.name, "status"))

	def test_options_rank_blocked_last_and_margin_uses_full_cost(self):
		past = make_load(po_number="_TTN-P", sell_rate=2000)
		tendering.create_tender(past.name, self.good, 1800, dry_run=False)
		options = {o["carrier"]: o for o in tendering.carrier_options(self.load.name)}
		self.assertEqual(options[self.bad]["compliance"], "blocked")
		self.assertEqual(options[self.good]["last_offer"], 1800)
		# Total Sell 2300 - (offer 1800 + fsc_buy 50)
		self.assertEqual(options[self.good]["margin"], 450)
		order = [o["carrier"] for o in tendering.carrier_options(self.load.name)]
		self.assertLess(order.index(self.good), order.index(self.bad))

	def test_tender_preview_then_commit_moves_to_tendering(self):
		preview = tendering.create_tender(self.load.name, self.good, 1850)
		self.assertTrue(preview["ok"] and preview["dry_run"], preview["errors"])
		self.assertFalse(frappe.db.exists("Tender", {"load_order": self.load.name}))
		done = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(self.cat(), "Tendering")
		again = tendering.create_tender(self.load.name, self.good, 1850)
		self.assertEqual(again["errors"][0]["code"], "TENDER_EXISTS")

	def test_preview_runs_the_lifecycle_check(self):
		bare = make_load(po_number="_TTN-B", stops=[])
		result = tendering.create_tender(bare.name, self.good, 1000)
		self.assertEqual([e["code"] for e in result["errors"]], ["STOPS_REQUIRED"])

	def test_retender_after_covered_returns_to_planning(self):
		first = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		tendering.respond(first, "accept", dry_run=False)
		# allowed back-move from Covered; a person gives a reason (default transition rule, brief 0034)
		back = move_to_category(self.load.name, "Planning", source="User", reason="Carrier fell off")
		self.assertTrue(back["ok"], back["errors"])
		second = tendering.create_tender(
			self.load.name, carrier("_Test Carrier TN Two"), 1900, dry_run=False
		)["tender"]
		self.assertEqual(self.cat(), "Tendering")
		tendering.cancel_tender(second, dry_run=False)
		self.assertEqual(self.cat(), "Planning")

	def test_lane_history_respects_record_permissions(self):
		past = make_load(po_number="_TTN-H", sell_rate=2000)
		tendering.create_tender(past.name, self.good, 1800, dry_run=False)
		with patch.object(tendering.frappe, "get_list", wraps=frappe.get_list) as spy:
			tendering.carrier_options(self.load.name)
		# Carriers, loads and tenders are read with the user's permissions (get_all also calls get_list, but with
		# ignore_permissions, for the configuration it reads).
		checked = {c.args[0] for c in spy.call_args_list if not c.kwargs.get("ignore_permissions")}
		self.assertTrue({"Carrier", "Load Order", "Tender"} <= checked, checked)

	def test_carrier_in_review_needs_an_override_reason_from_a_permitted_role(self):
		from vecto.tests.test_roles import user_with  # test_roles imports this module

		review = carrier("_Test Carrier TN Review", compliant=False)
		refused = tendering.create_tender(self.load.name, review, 1000)
		self.assertEqual(refused["errors"][0]["code"], "COMPLIANCE_REVIEW")
		self.assertIn("AUTHORITY_NOT_ACTIVE", [r["code"] for r in refused["errors"][0]["reasons"]])

		frappe.set_user(user_with("Dispatcher"))  # tenders loads, but can't override compliance
		denied = tendering.create_tender(self.load.name, review, 1000, override_reason="Urgent")
		self.assertEqual(denied["errors"][0]["code"], "OVERRIDE_NOT_PERMITTED")

		frappe.set_user(user_with("TMS Admin"))
		preview = tendering.create_tender(
			self.load.name, review, 1000, override_reason="Covered by broker policy"
		)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertIn("compliance_override_reason", [c["field"] for c in preview["preview"]["changes"]])
		done = tendering.create_tender(
			self.load.name, review, 1000, override_reason="Covered by broker policy", dry_run=False
		)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(
			frappe.db.get_value("Tender", done["tender"], "compliance_override_reason"),
			"Covered by broker policy",
		)
		comments = frappe.get_all(
			"Comment", filters={"reference_name": self.load.name, "comment_type": "Comment"}, pluck="content"
		)
		self.assertTrue(any("Covered by broker policy" in c for c in comments))

	def test_carrier_manager_tenders_and_overrides(self):
		from vecto.tests.test_roles import user_with  # test_roles imports this module

		review = carrier("_Test Carrier TN Review CM", compliant=False)
		frappe.set_user(user_with("Carrier Manager"))
		done = tendering.create_tender(
			self.load.name, review, 1000, override_reason="Vetted by phone", dry_run=False
		)
		self.assertTrue(done["ok"], done["errors"])

	def test_compliant_carrier_needs_no_reason_and_stores_none(self):
		done = tendering.create_tender(
			self.load.name, self.good, 1000, override_reason="ignored", dry_run=False
		)
		self.assertTrue(done["ok"], done["errors"])
		self.assertIsNone(frappe.db.get_value("Tender", done["tender"], "compliance_override_reason"))

	def test_blocked_carrier_refused(self):
		result = tendering.create_tender(self.load.name, self.bad, 1000)
		self.assertEqual(result["errors"][0]["code"], "CARRIER_BLOCKED")

	def test_offer_to_a_carrier_marked_do_not_use_later_cant_be_accepted(self):
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		frappe.db.set_value("Carrier", self.good, "status", "Do Not Use")
		self.addCleanup(frappe.db.set_value, "Carrier", self.good, "status", "Active")
		for dry_run in (True, False):
			result = tendering.respond(t, "accept", dry_run=dry_run)
			self.assertEqual(result["errors"][0]["code"], "CARRIER_BLOCKED")
			self.assertFalse(result["ok"])
		# Nor by any other way to save it: Desk, REST or MCP's generic tools.
		with self.assertRaisesRegex(frappe.ValidationError, "can't be changed here"):
			frappe.client.set_value("Tender", t, "status", "Accepted")
		self.assertEqual(frappe.db.get_value("Tender", t, "status"), "Pending")
		self.assertEqual(self.cat(), "Tendering")
		self.assertIsNone(frappe.db.get_value("Load Order", self.load.name, "assigned_carrier"))
		# The offer can still be closed.
		self.assertTrue(tendering.respond(t, "reject", "Carrier blocked", dry_run=False)["ok"])
		self.assertEqual(self.cat(), "Planning")

	def test_respond_tool_refuses_an_offer_to_a_carrier_marked_do_not_use(self):
		"""Contract for vecto_tender_respond: the tool returns CARRIER_BLOCKED, for a preview and a keyed commit alike."""
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		frappe.db.set_value("Carrier", self.good, "status", "Do Not Use")
		self.addCleanup(frappe.db.set_value, "Carrier", self.good, "status", "Active")
		preview = tender_api.respond(tender=t, answer="accept")
		commit = tender_api.respond(tender=t, answer="accept", dry_run=False, idempotency_key="ttn-blocked")
		again = tender_api.respond(tender=t, answer="accept", dry_run=False, idempotency_key="ttn-blocked")
		for result in (preview, commit, again):
			self.assertFalse(result["ok"])
			self.assertEqual(result["errors"][0]["code"], "CARRIER_BLOCKED")
			self.assertTrue(result["errors"][0]["message"])
			self.assertEqual((result["tender"], result["load"]), (t, self.load.name))
			self.assertIsNone(result["preview"])
		self.assertTrue(preview["dry_run"])
		self.assertFalse(commit["dry_run"])
		self.assertEqual(frappe.db.get_value("Tender", t, "status"), "Pending")
		self.assertEqual(self.cat(), "Tendering")
		self.assertIsNone(frappe.db.get_value("Load Order", self.load.name, "assigned_carrier"))

	def direct(self, carrier_name, **fields):
		"""A tender saved without the service, as Desk and the generic REST and MCP tools do."""
		return frappe.get_doc(
			{"doctype": "Tender", "load_order": self.load.name, "carrier": carrier_name, **fields}
		).insert()

	def test_direct_save_follows_the_carrier_rules(self):
		from vecto.tests.test_roles import user_with  # test_roles imports this module

		review = carrier("_Test Carrier TN Review Direct", compliant=False)
		frappe.set_user(user_with("Dispatcher"))
		with self.assertRaisesRegex(frappe.ValidationError, "Do Not Use"):
			self.direct(self.bad)
		with self.assertRaisesRegex(frappe.ValidationError, "can't be changed here"):
			self.direct(self.good, status="Accepted")  # a new tender is a Pending offer
		with self.assertRaisesRegex(frappe.ValidationError, "needs a compliance review"):
			self.direct(review)
		with self.assertRaisesRegex(frappe.ValidationError, "can't be changed here"):
			# Only someone who may override can plant the reason the accept later trusts.
			self.direct(self.good, compliance_override_reason="Urgent")

		tender = self.direct(self.good)
		for field, value in (("carrier", self.bad), ("offered_rate", 9999)):
			tender.reload()
			tender.set(field, value)
			with self.assertRaisesRegex(frappe.ValidationError, "can't be changed here"):
				tender.save()

	def test_dispatcher_records_the_answer_to_an_approved_override(self):
		from vecto.tests.test_roles import user_with  # test_roles imports this module

		review = carrier("_Test Carrier TN Review Answer", compliant=False)
		tender = tendering.create_tender(
			self.load.name, review, 1000, override_reason="Vetted by phone", dry_run=False
		)["tender"]
		frappe.set_user(user_with("Dispatcher"))
		done = tendering.respond(tender, "accept", dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(self.cat(), "Covered")

	def test_accept_covers_once_and_cancels_other_offers(self):
		other = carrier("_Test Carrier TN Other")
		first = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		second = tendering.create_tender(self.load.name, other, 1900, dry_run=False)["tender"]
		accepted = tendering.respond(first, "accept", dry_run=False)
		self.assertTrue(accepted["ok"], accepted["errors"])
		load = frappe.get_doc("Load Order", self.load.name)
		self.assertEqual((load.assigned_carrier, float(load.buy_rate)), (self.good, 1850))
		self.assertEqual(category_of(load.status), "Covered")
		self.assertEqual(frappe.db.get_value("Tender", second, "status"), "Cancelled")
		# The load's totals match what the options promised.
		self.assertEqual(float(load.margin), tendering.margin_at(load, 1850)[1])
		late = tendering.create_tender(self.load.name, other, 1700)
		self.assertEqual(late["errors"][0]["code"], "TENDER_NOT_ALLOWED")

	def test_accept_refuses_an_offer_changed_since_its_preview(self):
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		self.assertTrue(tendering.respond(t, "accept", expected_rate=1850)["ok"])  # the preview at 1,850
		self.assertTrue(
			tendering.counter(t, 1900, "Carrier", dry_run=False)["ok"]
		)  # a counter recorded meanwhile
		late = tendering.respond(t, "accept", expected_rate=1850, dry_run=False)
		self.assertEqual(late["errors"][0]["code"], "RATE_CHANGED")
		self.assertIsNone(frappe.db.get_value("Load Order", self.load.name, "assigned_carrier"))
		# Through the tool, as the screens and MCP send it: the rate as text, a keyed commit.
		via_tool = tender_api.respond(
			tender=t, answer="accept", expected_rate="1850", dry_run=False, idempotency_key="ttn-rate-changed"
		)
		self.assertEqual(via_tool["errors"][0]["code"], "RATE_CHANGED")
		again = tender_api.respond(
			tender=t, answer="accept", expected_rate="1900", dry_run=False, idempotency_key="ttn-rate-ok"
		)  # previewed again
		self.assertTrue(again["ok"], again["errors"])
		self.assertEqual(flt(frappe.db.get_value("Load Order", self.load.name, "buy_rate")), 1900)

	def test_accept_with_no_offer_yet_refuses_a_first_counter_since_its_preview(self):
		t = tendering.create_tender(self.load.name, self.good, 0, dry_run=False)
		if not t["ok"]:
			self.skipTest("a tender without an offer isn't allowed here")
		self.assertTrue(tendering.counter(t["tender"], 1900, "Carrier", dry_run=False)["ok"])
		late = tendering.respond(t["tender"], "accept", expected_rate=0, dry_run=False)
		self.assertEqual(late["errors"][0]["code"], "RATE_CHANGED")

	def test_second_accept_and_expired_accept_refused(self):
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		frappe.db.set_value("Tender", t, "expiry_datetime", add_to_date(now_datetime(), hours=-1))
		self.assertEqual(tendering.respond(t, "accept")["errors"][0]["code"], "TENDER_EXPIRED")
		frappe.db.set_value("Tender", t, "expiry_datetime", add_to_date(now_datetime(), hours=2))
		self.assertTrue(tendering.respond(t, "accept", dry_run=False)["ok"])
		self.assertEqual(tendering.respond(t, "accept")["errors"][0]["code"], "TENDER_CLOSED")

	def test_a_direct_save_cant_answer_a_tender_open_or_closed(self):
		"""Answers go through respond and cancel_tender (whole-app review): a plain save changes only the notes."""
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		for status in ("Accepted", "Rejected", "Cancelled"):
			with self.assertRaisesRegex(frappe.ValidationError, "can't be changed here"):
				frappe.client.set_value("Tender", t, "status", status)
		self.assertEqual(self.cat(), "Tendering")
		frappe.db.set_value("Tender", t, "expiry_datetime", add_to_date(now_datetime(), hours=-1))
		with self.assertRaisesRegex(frappe.ValidationError, "can't be changed here"):
			# Moving the expiry and accepting in one save can't revive an expired offer.
			frappe.client.set_value(
				"Tender",
				t,
				{"status": "Accepted", "expiry_datetime": add_to_date(now_datetime(), hours=5)},
			)
		tendering.expire_pending()
		for status in ("Accepted", "Pending"):
			with self.assertRaisesRegex(frappe.ValidationError, "can't be changed here"):
				frappe.client.set_value("Tender", t, "status", status)
		frappe.client.set_value("Tender", t, "notes", "Called the carrier")  # the notes still save

	def test_reject_needs_reason_and_returns_load_to_planning(self):
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		self.assertEqual(tendering.respond(t, "reject")["errors"][0]["code"], "REASON_REQUIRED")
		self.assertTrue(tendering.respond(t, "reject", "Truck not available", dry_run=False)["ok"])
		self.assertEqual(self.cat(), "Planning")

	def test_expiry_returns_load_to_planning(self):
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		frappe.db.set_value("Tender", t, "expiry_datetime", add_to_date(now_datetime(), hours=-1))
		self.assertGreaterEqual(tendering.expire_pending(), 1)
		self.assertEqual(frappe.db.get_value("Tender", t, "status"), "Expired")
		self.assertEqual(self.cat(), "Planning")

	def test_carrier_set_directly_is_refused(self):
		doc = frappe.get_doc("Load Order", self.load.name)
		doc.assigned_carrier = self.good
		self.assertRaises(guards.CarrierFromTender, doc.save)

	def test_permission_denied(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			tendering.create_tender(self.load.name, self.good, 1000)

	def test_api_commit_replays(self):
		args = {"load": self.load.load_number, "carrier": self.good, "offered_rate": 1850, "dry_run": False}
		first = tender_api.create(**args, idempotency_key="ttn-1")
		again = tender_api.create(**args, idempotency_key="ttn-1")
		self.assertTrue(first["ok"], first["errors"])
		self.assertTrue(again["replayed"])
		self.assertEqual(frappe.db.count("Tender", {"load_order": self.load.name}), 1)


class TestTenderReviewFixes(FrappeTestCase):
	"""Whole-app review: concurrent offers and closures, currency, expiry, the open-offer key."""

	def setUp(self):
		frappe.set_user("Administrator")
		self.load = make_load(po_number="_TTN-RV", sell_rate=2300, fsc_buy=50)
		self.good = carrier("_Test Carrier TN Good")
		self.other = carrier("_Test Carrier TN Other")

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_a_second_open_offer_to_one_carrier_is_refused_by_the_database(self):
		"""Two requests that both passed the check before either inserted: the open key refuses the second."""
		first = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)
		self.assertTrue(first["ok"], first["errors"])
		exists = frappe.db.exists

		def missed(doctype, filters=None, *args, **kwargs):
			if doctype == "Tender" and isinstance(filters, dict) and "carrier" in filters:
				return None  # as if the other request's tender weren't committed yet
			return exists(doctype, filters, *args, **kwargs)

		with patch.object(tendering.frappe.db, "exists", side_effect=missed):
			second = tendering.create_tender(self.load.name, self.good, 1900, dry_run=False)
		self.assertEqual([e["code"] for e in second["errors"]], ["TENDER_EXISTS"])
		self.assertEqual(frappe.db.count("Tender", {"load_order": self.load.name, "status": "Pending"}), 1)

	def test_closing_the_last_offer_reads_the_open_offers_under_a_lock(self):
		"""Two dispatchers closing the last two offers each see the other's: the read locks the load's tenders."""
		a = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		tendering.create_tender(self.load.name, self.other, 1900, dry_run=False)
		with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
			self.assertTrue(tendering.cancel_tender(a, "No answer", dry_run=False)["ok"])
		queries = [str(c.args[0]) for c in sql.call_args_list if c.args]
		self.assertTrue(
			any("tabTender" in q and "load_order" in q and "FOR UPDATE" in q.upper() for q in queries),
			queries,
		)

	def test_an_offer_in_another_currency_than_the_load_cant_be_accepted_or_countered(self):
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		frappe.db.set_value("Load Order", self.load.name, "currency", "CAD")
		self.assertEqual(tendering.respond(t, "accept")["errors"][0]["code"], "CURRENCY_CHANGED")
		self.assertEqual(tendering.counter(t, 1900, "Carrier")["errors"][0]["code"], "CURRENCY_CHANGED")

	def test_a_rejection_is_recorded_and_the_offer_keeps_its_currency(self):
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		before = frappe.db.get_value("Tender", t, "currency")
		frappe.db.set_value("Load Order", self.load.name, "currency", "CAD")
		self.assertTrue(tendering.respond(t, "reject", "No truck", dry_run=False)["ok"])
		self.assertEqual(frappe.db.get_value("Tender", t, "currency"), before)

	def test_a_counters_attribution_and_notes_cant_be_edited(self):
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		self.assertTrue(tendering.counter(t, 1900, "Carrier", notes="Fuel up", dry_run=False)["ok"])
		for field, value in (("notes", "Something else"), ("countered_by", "Guest")):
			doc = frappe.get_doc("Tender", t)
			doc.counters[-1].set(field, value)
			with self.assertRaisesRegex(frappe.ValidationError, "can't be changed here"):
				doc.save()

	def test_a_second_open_offer_from_before_the_key_still_saves(self):
		first = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		legacy = frappe.get_doc(
			{"doctype": "Tender", "load_order": self.load.name, "carrier": self.other, "status": "Pending"}
		).insert()
		# As a duplicate left from before the key: same carrier as the first, no key
		frappe.db.set_value("Tender", legacy.name, {"carrier": self.good, "open_key": None})
		legacy.reload()
		legacy.notes = "Still open"
		legacy.save()
		self.assertIsNone(frappe.db.get_value("Tender", legacy.name, "open_key"))
		self.assertTrue(frappe.db.get_value("Tender", first, "open_key"))

	def test_the_expiry_job_rechecks_an_offer_countered_while_it_waited(self):
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		picked = [
			frappe._dict(name=t, load_order=self.load.name)
		]  # selected before a counter moved its expiry
		with patch.object(tendering.frappe, "get_all", return_value=picked):
			self.assertEqual(tendering.expire_pending(), 0)
		self.assertEqual(frappe.db.get_value("Tender", t, "status"), "Pending")

	def test_accepting_closes_an_offer_committed_while_it_waited(self):
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		other = tendering.create_tender(self.load.name, self.other, 1900, dry_run=False)["tender"]
		get_all = frappe.get_all

		def snapshot(doctype, *args, **kwargs):
			if doctype == "Tender" and (kwargs.get("filters") or {}).get("name") == ["!=", t]:
				return []  # the old snapshot read: the other offer isn't in it
			return get_all(doctype, *args, **kwargs)

		with patch.object(tendering.frappe, "get_all", side_effect=snapshot):
			self.assertTrue(tendering.respond(t, "accept", dry_run=False)["ok"])
		self.assertEqual(frappe.db.get_value("Tender", other, "status"), "Cancelled")

	def test_a_plain_insert_takes_the_loads_currency(self):
		doc = frappe.get_doc(
			{
				"doctype": "Tender",
				"load_order": self.load.name,
				"carrier": self.good,
				"status": "Pending",
				"currency": "CAD",
			}
		).insert()
		self.assertEqual(doc.currency, frappe.db.get_value("Load Order", self.load.name, "currency"))

	def test_a_closing_offer_hands_its_key_to_a_duplicate_from_before(self):
		first = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		legacy = frappe.get_doc(
			{"doctype": "Tender", "load_order": self.load.name, "carrier": self.other, "status": "Pending"}
		).insert()
		frappe.db.set_value("Tender", legacy.name, {"carrier": self.good, "open_key": None})
		self.assertTrue(tendering.cancel_tender(first, "Duplicate", dry_run=False)["ok"])
		self.assertEqual(
			frappe.db.get_value("Tender", legacy.name, "open_key"), f"{self.load.name}:{self.good}"
		)

	def test_a_deleted_offer_hands_its_key_and_a_sub_cent_change_is_refused(self):
		first = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		legacy = frappe.get_doc(
			{"doctype": "Tender", "load_order": self.load.name, "carrier": self.other, "status": "Pending"}
		).insert()
		frappe.db.set_value("Tender", legacy.name, {"carrier": self.good, "open_key": None})
		frappe.delete_doc("Tender", first)
		self.assertEqual(
			frappe.db.get_value("Tender", legacy.name, "open_key"), f"{self.load.name}:{self.good}"
		)
		doc = frappe.get_doc("Tender", legacy.name)
		doc.offered_rate = flt(doc.offered_rate) + 0.004
		with self.assertRaisesRegex(frappe.ValidationError, "can't be changed here"):
			doc.save()

	def test_counters_cant_be_reordered_and_an_insert_takes_an_expiry_with_an_offset(self):
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		self.assertTrue(tendering.counter(t, 1900, "Carrier", dry_run=False)["ok"])
		doc = frappe.get_doc("Tender", t)
		doc.counters[0].idx, doc.counters[1].idx = 2, 1
		with self.assertRaisesRegex(frappe.ValidationError, "can't be changed here"):
			doc.save()
		later = frappe.utils.add_days(frappe.utils.nowdate(), 2)
		other = frappe.get_doc(
			{
				"doctype": "Tender",
				"load_order": self.load.name,
				"carrier": self.other,
				"status": "Pending",
				"expiry_datetime": f"{later}T10:00:00Z",
			}
		).insert()
		self.assertIsNone(frappe.utils.get_datetime(other.expiry_datetime).tzinfo)

	def test_offer_hours_and_counter_expiries(self):
		bad = tendering.create_tender(self.load.name, self.good, 1850, expiry_hours=-1)
		self.assertEqual(bad["errors"][0]["code"], "INVALID_EXPIRY")
		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		later = frappe.utils.add_days(frappe.utils.nowdate(), 3)
		with_offset = tendering.counter(t, 1900, "Carrier", expiry=f"{later}T14:00:00+05:30")
		self.assertTrue(with_offset["ok"], with_offset["errors"])
		self.assertEqual(
			tendering.counter(t, 1900, "Carrier", expiry="soon")["errors"][0]["code"], "INVALID_EXPIRY"
		)

	def test_the_patch_keys_the_oldest_open_offer_per_carrier(self):
		from vecto.patches.v0_2 import tender_open_key

		t = tendering.create_tender(self.load.name, self.good, 1850, dry_run=False)["tender"]
		frappe.db.set_value("Tender", t, "open_key", None)
		tender_open_key.execute()
		self.assertEqual(frappe.db.get_value("Tender", t, "open_key"), f"{self.load.name}:{self.good}")
		tender_open_key.execute()  # twice changes nothing


class TestDispatchAssignment(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.load = make_load(po_number="_TDA-1")
		self.carrier = carrier("_Test Carrier DA")
		self.driver = ensure(
			"TMS Driver", "_Test Driver DA", {"driver_name": "_Test Driver DA", "carrier": self.carrier}
		).name
		self.other = ensure("TMS Driver", "_Test Driver DA2", {"driver_name": "_Test Driver DA2"}).name

	def test_needs_a_carrier_then_takes_only_its_drivers(self):
		self.assertEqual(
			assign_dispatch(self.load.name, driver=self.driver)["errors"][0]["code"], "NO_CARRIER"
		)
		t = tendering.create_tender(self.load.name, self.carrier, 1000, dry_run=False)["tender"]
		tendering.respond(t, "accept", dry_run=False)
		self.assertEqual(
			assign_dispatch(self.load.name, driver=self.other)["errors"][0]["code"], "NOT_CARRIER_DRIVER"
		)
		done = assign_dispatch(self.load.name, driver=self.driver, trailer_number="TR-12", dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		doc = frappe.get_doc("Load Order", self.load.name)
		self.assertEqual((doc.assigned_driver, doc.trailer_number), (self.driver, "TR-12"))

	def test_direct_save_follows_the_dispatch_rules(self):
		def save(**fields):
			doc = frappe.get_doc("Load Order", self.load.name)
			doc.update(fields)
			doc.save()

		with self.assertRaisesRegex(frappe.ValidationError, "Assign a carrier"):
			save(assigned_driver=self.driver)
		tender = tendering.create_tender(self.load.name, self.carrier, 900, dry_run=False)["tender"]
		tendering.respond(tender, "accept", dry_run=False)
		other = ensure(
			"TMS Driver",
			"_Test Driver DA Direct",
			{"driver_name": "_Test Driver DA Direct", "carrier": carrier("_Test Carrier DA Direct")},
		)
		with self.assertRaisesRegex(frappe.ValidationError, "doesn't belong"):
			save(assigned_driver=other.name)
		save(assigned_driver=self.driver)

	def test_get_says_what_the_tab_can_do(self):
		out = load_api.get(self.load.name)
		self.assertTrue(out["can_tender"])
		self.assertFalse(out["can_dispatch"])  # no carrier yet
		t = tendering.create_tender(self.load.name, self.carrier, 1000, dry_run=False)["tender"]
		tendering.respond(t, "accept", dry_run=False)
		assign_dispatch(self.load.name, driver=self.driver, trailer_number="TR-9", dry_run=False)
		out = load_api.get(self.load.name)
		self.assertEqual((out["can_tender"], out["can_dispatch"]), (False, True))
		self.assertEqual(out["trailer_number"], "TR-9")
		self.assertIn("assigned_driver_phone", out)

	def test_clearing_a_driver_with_empty_string(self):
		t = tendering.create_tender(self.load.name, self.carrier, 1000, dry_run=False)["tender"]
		tendering.respond(t, "accept", dry_run=False)
		assign_dispatch(self.load.name, driver=self.driver, dry_run=False)
		cleared = assign_dispatch(self.load.name, driver="", vehicle="", trailer_number="", dry_run=False)
		self.assertTrue(cleared["ok"], cleared["errors"])
		self.assertIsNone(frappe.db.get_value("Load Order", self.load.name, "assigned_driver"))

	def test_driver_phone_needs_driver_read_permission(self):
		t = tendering.create_tender(self.load.name, self.carrier, 1000, dry_run=False)["tender"]
		tendering.respond(t, "accept", dry_run=False)
		frappe.db.set_value("TMS Driver", self.driver, "phone", "+1 555 0100")
		assign_dispatch(self.load.name, driver=self.driver, dry_run=False)
		self.assertEqual(load_api.get(self.load.name)["assigned_driver_phone"], "+1 555 0100")
		real = frappe.has_permission

		def no_driver(doctype, *args, **kwargs):
			return False if doctype == "TMS Driver" else real(doctype, *args, **kwargs)

		with patch.object(frappe, "has_permission", side_effect=no_driver):
			self.assertIsNone(load_api.get(self.load.name)["assigned_driver_phone"])

	def test_api_preview(self):
		result = load_api.assign_dispatch(self.load.name, trailer_number="X")
		self.assertEqual(result["errors"][0]["code"], "NO_CARRIER")


class TestCounters(FrappeTestCase):
	"""Counter offers on a tender (brief 0033). Sell 2300, carrier fuel 50: an offer of X leaves 2250 - X."""

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		stored = frappe.db.get_singles_dict("TMS Settings")
		self.addCleanup(
			lambda: [
				frappe.db.set_single_value("TMS Settings", f, stored.get(f))
				for f in ("margin_low_below", "margin_good_from")
			]
		)
		frappe.db.set_single_value("TMS Settings", {"margin_low_below": 10, "margin_good_from": 15})
		self.load = make_load(po_number="_TTN-C", sell_rate=2300, fsc_buy=50)
		self.carrier = carrier("_Test Carrier TN Counter")
		self.tender = tendering.create_tender(self.load.name, self.carrier, 1850, dry_run=False)["tender"]

	def test_preview_shows_the_margin_and_band_before_and_after(self):
		result = tendering.counter(self.tender, 2000, "Carrier")
		self.assertTrue(result["ok"], result["errors"])
		self.assertEqual(
			result["margin"]["now"], {"rate": 1850, "margin": 400, "margin_pct": 17.4, "band": "good"}
		)
		self.assertEqual(result["margin"]["after"]["band"], "fair")
		(change,) = result["preview"]["changes"]
		self.assertEqual((change["field"], change["from"], change["to"]), ("offered_rate", 1850, 2000))
		self.assertEqual(result["warnings"], [])
		self.assertEqual(float(frappe.db.get_value("Tender", self.tender, "offered_rate")), 1850)

	def test_commit_keeps_the_history_and_accept_takes_the_latest_rate(self):
		self.assertTrue(tendering.counter(self.tender, 2000, "Carrier", "Fuel up", dry_run=False)["ok"])
		self.assertTrue(tendering.counter(self.tender, 1950, "Us", dry_run=False)["ok"])
		doc = frappe.get_doc("Tender", self.tender)
		self.assertEqual(
			[(float(c.rate), c.side) for c in doc.counters], [(1850, "Us"), (2000, "Carrier"), (1950, "Us")]
		)
		self.assertEqual((doc.counters[1].notes, doc.counters[2].countered_by), ("Fuel up", "Administrator"))
		self.assertEqual((doc.status, float(doc.offered_rate)), ("Pending", 1950))
		# The load page lists the history and the band at the tender's rate
		(tender,) = load_query.get_load(self.load.name)["tenders"]
		self.assertEqual([c["side"] for c in tender["counters"]], ["Us", "Carrier", "Us"])
		self.assertEqual([c["is_offer"] for c in tender["counters"]], [True, False, False])
		self.assertEqual((tender["margin"], tender["margin_band"]), (300, "fair"))
		self.assertTrue(tendering.respond(self.tender, "accept", dry_run=False)["ok"])
		self.assertEqual(float(frappe.db.get_value("Load Order", self.load.name, "buy_rate")), 1950)

	def test_a_tender_without_an_offer_starts_its_history_with_the_counter(self):
		frappe.db.set_value("Tender", self.tender, "offered_rate", 0)  # no offer is 0 in the column
		self.assertTrue(tendering.counter(self.tender, 2000, "Carrier", dry_run=False)["ok"])
		(tender,) = load_query.get_load(self.load.name)["tenders"]
		self.assertEqual([(c["side"], c["is_offer"]) for c in tender["counters"]], [("Carrier", False)])

	def test_a_low_margin_is_allowed_with_a_warning(self):
		result = tendering.counter(self.tender, 2050, "Carrier", dry_run=False)
		self.assertTrue(result["ok"], result["errors"])
		self.assertEqual([w["code"] for w in result["warnings"]], ["LOW_MARGIN"])
		self.assertEqual(result["margin"]["after"]["band"], "low")

	def test_a_new_expiry_moves_with_the_counter(self):
		later = add_to_date(now_datetime(), hours=6)
		self.assertTrue(tendering.counter(self.tender, 1900, "Us", expiry=later, dry_run=False)["ok"])
		self.assertEqual(
			str(frappe.db.get_value("Tender", self.tender, "expiry_datetime"))[:16], str(later)[:16]
		)

	def test_refusals(self):
		code = lambda *a, **kw: tendering.counter(self.tender, *a, **kw)["errors"][0]["code"]  # noqa: E731
		self.assertEqual(code(0, "Us"), "INVALID_RATE")
		self.assertEqual(code(1900, "Broker"), "INVALID_SIDE")
		self.assertEqual(code(1850, "Us"), "NO_CHANGE")
		self.assertEqual(code(1900, "Us", expiry=add_to_date(now_datetime(), hours=-1)), "INVALID_EXPIRY")
		frappe.db.set_value("Tender", self.tender, "expiry_datetime", add_to_date(now_datetime(), hours=-1))
		self.assertEqual(code(1900, "Us"), "TENDER_EXPIRED")
		frappe.db.set_value("Tender", self.tender, "expiry_datetime", add_to_date(now_datetime(), hours=2))
		tendering.respond(self.tender, "accept", dry_run=False)
		self.assertEqual(code(1900, "Us"), "TENDER_CLOSED")

	def test_permission_denied_without_write_on_tender(self):
		from vecto.tests.test_roles import user_with  # test_roles imports this module

		frappe.set_user(user_with("TMS Finance"))  # reads tenders, can't change them
		with self.assertRaises(frappe.PermissionError):
			tendering.counter(self.tender, 1900, "Us")

	def test_carrier_options_carry_the_band(self):
		options = {o["carrier"]: o for o in tendering.carrier_options(self.load.name)}
		self.assertEqual(options[self.carrier]["margin_band"], "good")  # last offer 1850 on this lane

	def test_api_takes_the_tender_number_and_commits_once(self):
		number = frappe.db.get_value("Tender", self.tender, "tender_number")
		args = {"tender": number, "rate": 1900, "side": "Us", "dry_run": False}
		first = tender_api.counter(**args, idempotency_key="ttn-counter")
		again = tender_api.counter(**args, idempotency_key="ttn-counter")
		self.assertTrue(first["ok"], first["errors"])
		self.assertTrue(again.get("replayed"))
		self.assertEqual(len(frappe.get_doc("Tender", self.tender).counters), 2)

	def test_preview_and_accepted_load_agree_just_under_a_limit(self):
		edge = make_load(po_number="_TTN-E", sell_rate=1000)
		t = tendering.create_tender(edge.name, carrier("_Test Carrier TN Edge"), 800, dry_run=False)["tender"]
		preview = tendering.counter(t, 900.4, "Carrier")  # 9.96%, shown as 10.0
		self.assertEqual(
			(preview["margin"]["after"]["margin_pct"], preview["margin"]["after"]["band"]), (10.0, "low")
		)
		self.assertEqual([w["code"] for w in preview["warnings"]], ["LOW_MARGIN"])
		self.assertIsNone(load_query.get_load(edge.name)["margin_band"])  # no carrier cost yet
		tendering.counter(t, 900.4, "Carrier", dry_run=False)
		tendering.respond(t, "accept", dry_run=False)
		self.assertEqual(load_query.get_load(edge.name)["margin_band"], "low")
