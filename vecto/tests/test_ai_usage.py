# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Vecto AI usage and the daily limit (brief 0050 part 3, boards 128, 133, 134)."""

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, get_datetime, getdate, now_datetime

from vecto.services import ai_models, ai_usage, chat
from vecto.tests import test_ai_keys as keys
from vecto.tests.test_ai_keys import FABLE, OWN_KEY
from vecto.tests.test_chat import MODEL, ROLE_MODEL, says


class TestAiUsage(FrappeTestCase):
	# The personal-key tests' people and helpers (their class isn't imported here, so its tests don't run twice).
	set_roles = keys.TestPersonalKeys.set_roles
	add_key = keys.TestPersonalKeys.add_key
	ask = keys.TestPersonalKeys.ask
	run_answer = keys.TestPersonalKeys.run_answer

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		keys.setup_people(cls)

	def setUp(self):
		keys.TestPersonalKeys.setUp(self)
		was = frappe.db.get_single_value("TMS Settings", "chat_daily_tokens")
		self.addCleanup(frappe.db.set_single_value, "TMS Settings", "chat_daily_tokens", was)
		frappe.db.set_single_value("TMS Settings", "chat_daily_tokens", 1000)
		frappe.db.delete("Vecto AI Message")
		frappe.db.delete("Vecto AI Conversation")
		frappe.db.delete("Notification Log", {"document_type": "User"})

	def tearDown(self):
		frappe.set_user("Administrator")

	def used(self, user, tokens, *, model=ROLE_MODEL, own=None, days_ago=0, title="A chat"):
		"""An answer of `tokens` (input and output) by `user`, `days_ago` days back."""
		convo = frappe.get_doc(
			{
				"doctype": "Vecto AI Conversation",
				"person": user,
				"title": title,
				"model": None if own else model,
			}
		)
		convo.own_model = own
		chat._save(convo, insert=True)
		msg = frappe.get_doc(
			{
				"doctype": "Vecto AI Message",
				"conversation": convo.name,
				"person": user,
				"role": "assistant",
				"status": "done",
				"content": "x",
				"model": None if own else model,
				"own_model": own,
				"key_kind": "Personal" if own else "Company",
				"input_tokens": tokens // 2,
				"output_tokens": tokens - tokens // 2,
			}
		)
		chat._save(msg, insert=True)
		when = add_days(now_datetime(), -days_ago)
		for doctype, name in (("Vecto AI Message", msg.name), ("Vecto AI Conversation", convo.name)):
			frappe.db.set_value(doctype, name, "creation", when, update_modified=False)
		return msg.name

	# --- the daily limit ----------------------------------------------------------------------------------------

	def test_company_tokens_past_the_limit_are_refused_and_own_keys_arent(self):
		self.add_key(self.dispatcher)
		self.used(self.dispatcher, 600, own=FABLE)  # own-key tokens don't count
		self.used(self.dispatcher, 900)
		frappe.set_user(self.dispatcher)
		self.assertTrue(chat.send("Late loads?", model=ROLE_MODEL)["ok"])
		self.used(self.dispatcher, 100)
		frappe.set_user(self.dispatcher)
		refused = chat.send("Late loads?", model=ROLE_MODEL)
		self.assertEqual([e["code"] for e in refused["errors"]], ["DAILY_LIMIT"])
		self.assertIn("midnight", refused["errors"][0]["message"])
		self.assertTrue(chat.send("Late loads?", model=FABLE)["ok"])  # my own key still answers
		status = chat.state()
		self.assertEqual((status["company_tokens_today"], status["daily_limit"]), (1000, 1000))

	def test_yesterdays_tokens_dont_count(self):
		self.used(self.dispatcher, 5000, days_ago=1)
		frappe.set_user(self.dispatcher)
		self.assertTrue(chat.send("Late loads?", model=ROLE_MODEL)["ok"])
		midnight = get_datetime(getdate())
		self.used(self.dispatcher, 5000)
		frappe.db.set_value(
			"Vecto AI Message",
			{"person": self.dispatcher, "creation": (">=", midnight)},
			"creation",
			add_days(midnight, 0).replace(second=1),  # just after midnight: today's
			update_modified=False,
		)
		frappe.set_user(self.dispatcher)
		self.assertEqual(chat.send("Late loads?", model=ROLE_MODEL)["errors"][0]["code"], "DAILY_LIMIT")

	def test_my_failing_key_doesnt_fall_back_to_a_used_up_company(self):
		self.add_key(self.dispatcher)
		frappe.db.set_single_value("TMS Settings", "personal_on_failure", "Use the Company Default")
		refused = type("AuthenticationError", (Exception,), {})

		def provider(**kw):
			if kw["api_key"] == OWN_KEY:
				raise refused("bad key")
			return iter(says("From the company model."))

		message = self.ask(FABLE)
		self.used(self.dispatcher, 1000)  # the company's tokens ran out meanwhile
		completion, done = self.run_answer(message, provider)
		self.assertEqual(done.status, "failed")
		self.assertNotIn(MODEL, [c.kwargs.get("model") for c in completion.call_args_list])

	def test_the_limit_is_a_chat_default_with_a_range(self):
		frappe.set_user(self.admin)
		self.assertIn("chat_daily_tokens", ai_models.overview()["defaults"])
		low = ai_models.save_defaults({"chat_daily_tokens": 10})
		self.assertEqual(low["errors"][0]["field"], "chat_daily_tokens")
		self.assertTrue(ai_models.save_defaults({"chat_daily_tokens": 50000})["ok"])

	# --- usage --------------------------------------------------------------------------------------------------

	def test_admins_see_everyone_without_anyones_own_models(self):
		self.add_key(self.dispatcher)
		self.used(self.dispatcher, 300)
		self.used(self.dispatcher, 200, own=FABLE)
		self.used(self.other, 100)
		self.used(self.other, 999, days_ago=40)  # outside every period
		frappe.set_user(self.admin)
		usage = ai_usage.summary("last_30_days", everyone=True)
		self.assertEqual(
			usage["tiles"] | {"people_total": 0},
			{
				"tokens": 600,
				"answers": 3,
				"people": 2,
				"people_own_key": 1,
				"personal_tokens": 200,
				"people_total": 0,
			},
		)
		self.assertGreaterEqual(usage["tiles"]["people_total"], 2)
		self.assertEqual(len(usage["per_day"]), 30)
		self.assertEqual(usage["per_day"][-1]["tokens"], 600)
		self.assertEqual(
			[(m["title"], m["key_kind"], m["tokens"]) for m in usage["by_model"]],
			[(ROLE_MODEL, "Company", 400), ("Own keys", "Personal", 200)],
		)
		mine = next(p for p in usage["by_person"] if p["user"] == self.dispatcher)
		self.assertEqual(
			(mine["company_tokens"], mine["own_tokens"], mine["most_used"]), (300, 200, ROLE_MODEL)
		)
		self.assertEqual(mine["role"], "Dispatcher")
		self.assertNotIn("Fable", json.dumps(usage))  # a person's own models stay theirs
		company = ai_usage.summary("today", keys="company", everyone=True)
		self.assertEqual((company["tiles"]["tokens"], company["tiles"]["personal_tokens"]), (400, 0))

	def test_only_admins_see_everyone_and_a_website_user_sees_nothing(self):
		frappe.set_user(self.dispatcher)
		with self.assertRaises(frappe.PermissionError):
			ai_usage.summary(everyone=True)
		frappe.set_user(self.website)
		with self.assertRaises(frappe.PermissionError):
			ai_usage.summary()

	def test_my_usage_is_mine_alone(self):
		self.add_key(self.dispatcher)
		self.used(self.dispatcher, 300, title="Uncovered pickups")
		self.used(self.dispatcher, 200, own=FABLE, title="Margin by customer")
		self.used(self.other, 5000)
		frappe.set_user(self.dispatcher)
		usage = ai_usage.summary("this_month")
		self.assertEqual(usage["tiles"]["tokens"], 500)
		self.assertNotIn("by_person", usage)
		self.assertEqual(
			sorted((m["title"], m["key_kind"]) for m in usage["by_model"]),
			[("Claude Fable 5.2", "Personal"), (ROLE_MODEL, "Company")],
		)
		me = usage["me"]
		self.assertEqual((me["company_tokens_today"], me["daily_limit"]), (300, 1000))
		self.assertEqual(
			[(c["title"], c["own"], c["tokens"]) for c in me["largest_conversations"]],
			[("Uncovered pickups", False, 300), ("Margin by customer", True, 200)],
		)

	def test_a_period_or_keys_outside_the_list_is_refused(self):
		from vecto.exceptions import VectoError

		frappe.set_user(self.dispatcher)
		for args in (("last_year", "all"), ("today", "mine")):
			with self.assertRaises(VectoError):
				ai_usage.summary(*args)

	# --- ask for more -------------------------------------------------------------------------------------------

	def test_asking_for_more_tells_the_admins_once_a_day(self):
		self.used(self.dispatcher, 1000)
		frappe.set_user(self.dispatcher)
		shown = ai_usage.ask_for_more()
		self.assertTrue(shown["ok"], shown["errors"])
		self.assertIn("1,000 of 1,000", shown["preview"]["notifications"][0])
		asked = {"from_user": self.dispatcher, "document_type": "User"}
		self.assertFalse(frappe.db.exists("Notification Log", asked))  # a dry run
		with patch.object(ai_usage, "_admins", return_value=[self.admin]):
			self.assertTrue(ai_usage.ask_for_more(dry_run=False)["ok"])
			sent = frappe.get_all("Notification Log", filters=asked, fields=["for_user", "subject"])
			self.assertEqual([s.for_user for s in sent], [self.admin])
			again = ai_usage.ask_for_more(dry_run=False)
		self.assertEqual([e["code"] for e in again["errors"]], ["NO_CHANGE"])
