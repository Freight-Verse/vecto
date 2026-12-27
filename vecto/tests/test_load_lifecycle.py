# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

from itertools import pairwise
from typing import ClassVar
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import load as load_api
from vecto.api.v1.loads import tender_load
from vecto.services.load_lifecycle import (
	allowed_transitions,
	blocked_transitions,
	move_to_category,
	transition,
)
from vecto.services.status import STATUS_CATEGORIES, category_of, check_category_move, default_status


def status_in(category):
	return default_status(category)


def tonu():
	return frappe.db.get_value("Load Status", {"billable_cancellation": 1, "is_active": 1}, "name")


def ensure(doctype, title, values):
	"""Reuse a record by its display name (masters have UUID IDs, ADR-0008), else create it."""
	existing = frappe.db.get_value(doctype, {frappe.get_meta(doctype).title_field: title})
	if existing:
		return frappe.get_doc(doctype, existing)
	return frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True)


def make_load(**kwargs):
	shipper = ensure("Shipper", "_Test Shipper LC", {"shipper_name": "_Test Shipper LC"})
	origin = ensure(
		"TMS Location", "_Test Origin LC", {"location_name": "_Test Origin LC", "location_type": "Warehouse"}
	)
	destination = ensure(
		"TMS Location", "_Test Dest LC", {"location_name": "_Test Dest LC", "location_type": "Customer"}
	)
	doc = frappe.get_doc(
		{
			"doctype": "Load Order",
			"shipper": shipper.name,
			"origin": origin.name,
			"destination": destination.name,
			"load_type": "FTL",
			"stops": [{"sequence": 1, "stop_type": "Pickup", "location": origin.name}],
			**kwargs,
		}
	).insert(ignore_permissions=True)
	return doc


class TestCategoryGuards(FrappeTestCase):
	def assertAllowed(self, a, b, **kw):
		self.assertIsNone(check_category_move(a, b, **kw), f"{a} -> {b} should be allowed")

	def assertBlocked(self, a, b, **kw):
		result = check_category_move(a, b, **kw)
		self.assertIsNotNone(result, f"{a} -> {b} should be blocked")
		self.assertEqual(result["code"], "CATEGORY_GUARD")
		self.assertTrue(result["message"])

	def test_forward_one_step_and_skip_one(self):
		main = STATUS_CATEGORIES[:-1]
		for a, b in pairwise(main):
			self.assertAllowed(a, b)
		self.assertAllowed("Draft", "Tendering")
		self.assertAllowed("Covered", "In Transit")
		self.assertAllowed("Dispatched", "Delivered")

	def test_skip_two_blocked(self):
		self.assertBlocked("Draft", "Covered")
		self.assertBlocked("Planning", "Dispatched")

	def test_billing_only_from_delivered_and_closed_only_from_billing(self):
		self.assertBlocked("In Transit", "Billing")
		self.assertBlocked("Delivered", "Closed")
		self.assertAllowed("Delivered", "Billing")
		self.assertAllowed("Billing", "Closed")

	def test_backward_only_to_planning(self):
		self.assertAllowed("Tendering", "Planning")
		self.assertAllowed("Covered", "Planning")
		self.assertBlocked("Covered", "Tendering")
		self.assertBlocked("Covered", "Draft")
		self.assertBlocked("In Transit", "Dispatched")
		self.assertBlocked("Closed", "Billing")

	def test_cancel_only_before_in_transit(self):
		for a in ("Draft", "Planning", "Tendering", "Covered", "Dispatched"):
			self.assertAllowed(a, "Cancelled")
		for a in ("In Transit", "Delivered", "Billing", "Closed"):
			self.assertBlocked(a, "Cancelled")

	def test_nothing_leaves_cancelled_except_tonu_to_billing(self):
		self.assertAllowed("Cancelled", "Cancelled")
		self.assertAllowed("Cancelled", "Billing", from_billable_cancellation=True)
		self.assertBlocked("Cancelled", "Billing")
		self.assertBlocked("Cancelled", "Draft")
		self.assertBlocked("Cancelled", "Closed", from_billable_cancellation=True)


class TestLoadLifecycle(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.carrier = ensure(
			"Carrier", "_Test Carrier LC", {"carrier_name": "_Test Carrier LC", "status": "Active"}
		)
		from vecto.tests.test_tendering import make_compliant  # test_tendering imports this module

		make_compliant(self.carrier.name)  # tendering needs a compliant carrier (brief 0022)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _load(self, **kwargs):
		return make_load(**kwargs)

	def _move(self, load, category, **kw):
		result = transition(load.name, status_in(category), **kw)
		self.assertTrue(result["ok"], result["errors"])
		return result

	def _status(self, load):
		return frappe.db.get_value("Load Order", load.name, "status")

	def test_new_load_starts_in_draft_category(self):
		load = self._load()
		self.assertEqual(category_of(load.status), "Draft")
		self.assertEqual(load.status_log[0].status, load.status)

	def test_walks_the_main_path(self):
		load = self._load()
		for category in STATUS_CATEGORIES[1:-1]:
			result = self._move(load, category)
			self.assertEqual(result["to_category"], category)
			self.assertEqual(self._status(load), status_in(category))
		log = frappe.get_all("Load Status Log", filters={"parent": load.name}, pluck="status")
		self.assertEqual(len(log), len(STATUS_CATEGORIES) - 1)

	def test_draft_document_transition_writes_log(self):
		load = self._load()
		result = self._move(load, "Planning", reason="quoting now")
		load.reload()
		self.assertEqual(load.status, status_in("Planning"))
		row = next(r for r in load.status_log if r.name == result["status_log"])
		self.assertEqual(row.notes, "quoting now")
		self.assertEqual(row.source, "User")

	def test_guard_error_writes_nothing(self):
		load = self._load()
		result = transition(load.name, status_in("Covered"))
		self.assertFalse(result["ok"])
		self.assertEqual(result["errors"][0]["code"], "CATEGORY_GUARD")
		self.assertEqual(self._status(load), status_in("Draft"))

	def test_error_codes(self):
		load = self._load()
		self.assertEqual(transition(load.name, "_No Such Status")["errors"][0]["code"], "STATUS_NOT_FOUND")
		self.assertEqual(transition(load.name, load.status)["errors"][0]["code"], "NO_CHANGE")
		result = transition(load.name, status_in("Cancelled"))
		self.assertEqual(result["errors"][0]["code"], "REASON_REQUIRED")

	def test_inactive_status_rejected(self):
		load = self._load()
		extra = frappe.get_doc(
			{
				"doctype": "Load Status",
				"status_name": "_Test Inactive",
				"category": "Planning",
				"sequence": 21,
			}
		).insert(ignore_permissions=True)
		extra.db_set("is_active", 0)
		self.assertEqual(transition(load.name, extra.name)["errors"][0]["code"], "STATUS_INACTIVE")

	def test_cancel_with_reason_then_tonu_to_billing(self):
		load = self._load()
		self._move(load, "Planning")
		result = transition(load.name, tonu(), reason="carrier turned away")
		self.assertTrue(result["ok"], result["errors"])
		self._move(load, "Billing")
		self.assertEqual(category_of(self._status(load)), "Billing")

	def test_plain_cancelled_cannot_bill(self):
		load = self._load()
		self._move(load, "Cancelled", reason="customer cancelled")
		result = transition(load.name, status_in("Billing"))
		self.assertEqual(result["errors"][0]["code"], "CATEGORY_GUARD")

	def test_dry_run_writes_nothing(self):
		load = self._load()
		before = frappe.db.count("Load Status Log", {"parent": load.name})
		result = transition(load.name, status_in("Planning"), dry_run=True)
		self.assertTrue(result["ok"])
		self.assertTrue(result["dry_run"])
		self.assertIsNone(result["status_log"])
		self.assertEqual(self._status(load), status_in("Draft"))
		self.assertEqual(frappe.db.count("Load Status Log", {"parent": load.name}), before)

	def test_idempotent_replay_and_conflict(self):
		load = self._load()
		first = transition(load.name, status_in("Planning"), idempotency_key="k-1")
		again = transition(load.name, status_in("Planning"), idempotency_key="k-1")
		self.assertTrue(again["ok"])
		self.assertTrue(again["replayed"])
		self.assertEqual(again["status_log"], first["status_log"])
		self.assertEqual(again["from_status"], first["from_status"])
		self.assertEqual(
			frappe.db.count("Load Status Log", {"parent": load.name, "idempotency_key": "k-1"}), 1
		)

		conflict = transition(load.name, status_in("Tendering"), idempotency_key="k-1")
		self.assertEqual(conflict["errors"][0]["code"], "IDEMPOTENCY_CONFLICT")
		self.assertEqual(self._status(load), status_in("Planning"))

	def test_permission_denied(self):
		load = self._load()
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, transition, load.name, status_in("Planning"))
		self.assertRaises(frappe.PermissionError, allowed_transitions, load.name)

	def test_direct_status_edits_rejected(self):
		draft = self._load()
		draft.status = status_in("Planning")
		self.assertRaises(frappe.ValidationError, draft.save)

		submitted = self._load()
		self.assertRaises(
			frappe.ValidationError,
			frappe.client.set_value,
			"Load Order",
			submitted.name,
			"status",
			status_in("Planning"),
		)
		self.assertEqual(self._status(submitted), status_in("Draft"))

		self.assertRaises(frappe.ValidationError, self._load, status=status_in("Delivered"))

	def test_rollback_when_save_fails(self):
		load = self._load()
		with patch("vecto.services.load.status_log_row", side_effect=RuntimeError("boom")):
			self.assertRaises(RuntimeError, transition, load.name, status_in("Planning"))
		self.assertEqual(self._status(load), status_in("Draft"))

	def test_leaving_draft_needs_a_stop(self):
		load = self._load(stops=[])
		result = transition(load.name, status_in("Planning"))
		self.assertEqual([e["code"] for e in result["errors"]], ["STOPS_REQUIRED"])
		cancelled = transition(load.name, status_in("Cancelled"), reason="Duplicate", dry_run=True)
		self.assertTrue(cancelled["ok"], cancelled["errors"])

	def test_blocked_transitions_say_why(self):
		load = self._load()
		blocked = {row["category"]: row["reason"] for row in blocked_transitions(load.name)}
		self.assertIn("Billing", blocked)
		self.assertIn("Delivered", blocked)
		self.assertNotIn("Planning", blocked)
		self.assertNotIn("Draft", blocked)
		allowed = {row["category"] for row in allowed_transitions(load.name)}
		self.assertFalse(allowed & set(blocked), "a category is either allowed or blocked")

	def test_stale_modified_returns_load_changed(self):
		load = self._load()
		stale = str(load.modified)
		transition(load.name, status_in("Planning"))
		result = transition(load.name, status_in("Tendering"), modified=stale)
		self.assertEqual([e["code"] for e in result["errors"]], ["LOAD_CHANGED"])
		self.assertEqual(self._status(load), status_in("Planning"))

	def test_allowed_transitions_follow_guards(self):
		load = self._load()
		options = {row["category"] for row in allowed_transitions(load.name)}
		self.assertIn("Planning", options)
		self.assertIn("Tendering", options)
		self.assertIn("Cancelled", options)
		self.assertNotIn("Covered", options)
		self.assertNotIn("Billing", options)

	def test_move_to_category_is_noop_when_already_there(self):
		load = self._load()
		result = move_to_category(load.name, "Draft")
		self.assertTrue(result["ok"])
		self.assertIsNone(result["status_log"])

	def test_tender_flow_uses_categories_not_names(self):
		# A renamed/added default for Covered must be picked up without code changes.
		old_default = status_in("Covered")
		frappe.db.set_value("Load Status", old_default, "is_default_for_category", 0)
		booked = frappe.get_doc(
			{
				"doctype": "Load Status",
				"status_name": "_Test Booked",
				"category": "Covered",
				"sequence": 41,
				"is_default_for_category": 1,
			}
		).insert(ignore_permissions=True)

		load = self._load()
		result = tender_load(
			load.name,
			self.carrier.name,
			offered_rate=700,
			dry_run=False,
			idempotency_key=frappe.generate_hash(),
		)
		self.assertEqual(category_of(self._status(load)), "Tendering")
		from vecto.services import tendering

		self.assertTrue(tendering.respond(result["tender"], "accept", dry_run=False)["ok"])
		self.assertEqual(self._status(load), booked.name)


class TestLoadApi(FrappeTestCase):
	"""Contract for vecto.api.load: input handling and output shape."""

	KEYS: ClassVar[set[str]] = {
		"ok",
		"dry_run",
		"replayed",
		"load",
		"from_status",
		"to_status",
		"from_category",
		"to_category",
		"status_log",
		"preview",
		"compliance_check",
		"warnings",
		"errors",
	}

	def setUp(self):
		frappe.set_user("Administrator")
		self.load = make_load()
		# Audit rows go to the background queue; keep tests from queueing real jobs.
		self._enqueue = patch("vecto.mcp.registry.frappe.enqueue")
		self._enqueue.start()

	def tearDown(self):
		self._enqueue.stop()

	def test_dry_run_is_the_default(self):
		result = load_api.transition(self.load.name, status_in("Planning"))
		self.assertEqual(set(result), self.KEYS)
		self.assertTrue(result["dry_run"])
		self.assertEqual(category_of(frappe.db.get_value("Load Order", self.load.name, "status")), "Draft")

	def test_commit_requires_idempotency_key(self):
		result = load_api.transition(self.load.name, status_in("Planning"), dry_run="0")
		self.assertFalse(result["ok"])
		self.assertEqual(result["errors"][0]["code"], "IDEMPOTENCY_KEY_REQUIRED")
		self.assertEqual(set(result["errors"][0]), {"code", "message", "hint"})

	def test_commit_with_key(self):
		result = load_api.transition(
			self.load.name, status_in("Planning"), dry_run="false", idempotency_key="api-1"
		)
		self.assertTrue(result["ok"], result["errors"])
		self.assertEqual(
			frappe.db.get_value("Load Status Log", result["status_log"], ["source", "idempotency_key"]),
			("API", "api-1"),
		)

	def test_allowed_transitions_shape(self):
		rows = load_api.allowed_transitions(self.load.name)
		self.assertTrue(rows)
		self.assertEqual(
			set(rows[0]), {"status", "category", "color", "requires_reason", "billable", "rule", "blockers"}
		)
