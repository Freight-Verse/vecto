# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from vecto.services import idempotency

SCOPE = "vecto.tests.test_idempotency.tool"


class Counter:
	def __init__(self, result=None):
		self.calls = 0
		self.result = result or {"ok": True, "value": 1}

	def __call__(self):
		self.calls += 1
		return dict(self.result)


class TestIdempotency(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def key(self):
		return f"k-{frappe.generate_hash(length=8)}"

	def test_first_call_runs_and_stores(self):
		fn, key = Counter(), self.key()
		self.assertEqual(idempotency.run_once(SCOPE, key, {"a": 1}, fn), {"ok": True, "value": 1})
		self.assertEqual(fn.calls, 1)
		self.assertTrue(frappe.db.exists("Vecto Idempotency Key", {"idempotency_key": key, "scope": SCOPE}))

	def test_replay_returns_first_result_without_calling(self):
		fn, key = Counter(), self.key()
		idempotency.run_once(SCOPE, key, {"a": 1}, fn)
		again = idempotency.run_once(SCOPE, key, {"a": 1}, fn)
		self.assertEqual(fn.calls, 1)
		self.assertEqual(again, {"ok": True, "value": 1, "replayed": True})

	def test_conflict_on_different_payload(self):
		fn, key = Counter(), self.key()
		idempotency.run_once(SCOPE, key, {"a": 1}, fn)
		result = idempotency.run_once(SCOPE, key, {"a": 2}, fn)
		self.assertEqual(fn.calls, 1)
		self.assertEqual(result["errors"][0]["code"], "IDEMPOTENCY_CONFLICT")

	def test_keys_are_per_user(self):
		key = self.key()
		idempotency.run_once(SCOPE, key, {"a": 1}, Counter())
		email = "_test_idem_other@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": "Other", "send_welcome_email": 0}
			).insert(ignore_permissions=True)
		frappe.set_user(email)
		fn = Counter({"ok": True, "value": 2})
		self.assertEqual(idempotency.run_once(SCOPE, key, {"a": 1}, fn), {"ok": True, "value": 2})
		self.assertEqual(fn.calls, 1)

	def test_failure_stores_nothing_so_retry_works(self):
		key = self.key()
		failed = idempotency.run_once(SCOPE, key, {"a": 1}, Counter({"ok": False, "errors": [{"code": "X"}]}))
		self.assertFalse(failed["ok"])
		self.assertFalse(frappe.db.exists("Vecto Idempotency Key", {"idempotency_key": key}))

		def boom():
			raise frappe.ValidationError("boom")

		self.assertRaises(frappe.ValidationError, idempotency.run_once, SCOPE, key, {"a": 1}, boom)
		self.assertFalse(frappe.db.exists("Vecto Idempotency Key", {"idempotency_key": key}))

		fn = Counter()
		self.assertEqual(idempotency.run_once(SCOPE, key, {"a": 1}, fn)["value"], 1)
		self.assertEqual(fn.calls, 1)

	def test_concurrent_first_calls_act_once(self):
		key, fn = self.key(), Counter()
		idempotency.run_once(SCOPE, key, {"a": 1}, fn)
		# Simulate losing the race: our lookup misses the winner's row, so our insert hits the unique index.
		loser = Counter({"ok": True, "value": 99})
		real_find = idempotency._find
		calls = {"n": 0}

		def find_once_missing(scope, k):
			calls["n"] += 1
			return None if calls["n"] == 1 else real_find(scope, k)

		with patch.object(idempotency, "_find", side_effect=find_once_missing):
			result = idempotency.run_once(SCOPE, key, {"a": 1}, loser)
		self.assertEqual(result, {"ok": True, "value": 1, "replayed": True})
		self.assertEqual(frappe.db.count("Vecto Idempotency Key", {"idempotency_key": key}), 1)

	def test_key_length(self):
		for bad in ("", "x" * 141):
			result = idempotency.run_once(SCOPE, bad, {}, Counter())
			self.assertEqual(result["errors"][0]["code"], "IDEMPOTENCY_KEY_INVALID")

	def test_delete_expired(self):
		old, fresh = self.key(), self.key()
		idempotency.run_once(SCOPE, old, {}, Counter())
		idempotency.run_once(SCOPE, fresh, {}, Counter())
		frappe.db.set_value(
			"Vecto Idempotency Key",
			{"idempotency_key": old},
			"expires_at",
			add_to_date(now_datetime(), hours=-1),
		)
		idempotency.delete_expired()
		self.assertFalse(frappe.db.exists("Vecto Idempotency Key", {"idempotency_key": old}))
		self.assertTrue(frappe.db.exists("Vecto Idempotency Key", {"idempotency_key": fresh}))

	def test_retention_follows_settings(self):
		with patch.object(idempotency.frappe.db, "get_single_value", return_value=48):
			self.assertEqual(idempotency.retention_hours(), 48)
		for unset in (None, 0):
			with patch.object(idempotency.frappe.db, "get_single_value", return_value=unset):
				self.assertEqual(idempotency.retention_hours(), 24)
