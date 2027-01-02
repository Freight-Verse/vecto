# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Vecto AI usage and the daily limit (brief 0050 part 3, boards 128, 133, 134)."""

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, cint, getdate, now_datetime

from vecto.services import ai_models, ai_usage, chat
from vecto.tests import test_ai_keys as keys
from vecto.tests.test_ai_keys import FABLE, OWN_KEY
from vecto.tests.test_chat import MODEL, ROLE_MODEL, says, uses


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
		# Only the test people's chats and requests: the site's own stay (answers commit, so a wider delete would stick).
		people = [self.dispatcher, self.other, self.admin]
		frappe.db.delete("Vecto AI Message", {"person": ("in", people)})
		frappe.db.delete("Vecto AI Conversation", {"person": ("in", people)})
		frappe.db.delete("Vecto AI Usage", {"person": ("in", people)})
		frappe.db.delete("Notification Log", {"document_type": "User", "from_user": ("in", people)})
		for person in people:  # Ask for More's reservation outlives a test (Redis)
			frappe.cache.delete(frappe.cache.make_key(f"vecto:ai_usage:asked:{person}:{getdate()}"))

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
		row = frappe.get_doc(
			{
				"doctype": "Vecto AI Usage",
				"person": user,
				"day": getdate(when),
				"answer": msg.name,
				"conversation": convo.name,
				"key_kind": "Personal" if own else "Company",
				"model": None if own else model,
				"own_model": own,
				"input_tokens": tokens // 2,
				"output_tokens": tokens - tokens // 2,
			}
		)
		chat._save(row, insert=True)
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
		self.used(self.dispatcher, 5000)
		frappe.set_user(self.dispatcher)
		self.assertEqual(chat.send("Late loads?", model=ROLE_MODEL)["errors"][0]["code"], "DAILY_LIMIT")

	def test_deleting_a_chat_keeps_what_it_used(self):
		self.used(self.dispatcher, 1000, title="Spent")
		convo = frappe.db.get_value("Vecto AI Conversation", {"person": self.dispatcher})
		frappe.set_user(self.dispatcher)
		self.assertTrue(chat.delete(convo, dry_run=False)["ok"])
		self.assertFalse(frappe.db.exists("Vecto AI Conversation", convo))
		self.assertEqual(chat.send("Late loads?", model=ROLE_MODEL)["errors"][0]["code"], "DAILY_LIMIT")
		mine = ai_usage.summary("today")
		self.assertEqual(mine["tiles"]["tokens"], 1000)
		self.assertEqual(
			[(c["title"], c["conversation"]) for c in mine["me"]["largest_conversations"]],
			[("A deleted chat", None)],
		)
		row = frappe.get_doc("Vecto AI Usage", {"person": self.dispatcher})
		with self.assertRaises(frappe.PermissionError):
			row.delete(ignore_permissions=True)
		row.input_tokens = 0
		with self.assertRaises(frappe.PermissionError):
			row.save(ignore_permissions=True)  # only the chat service writes it

	def test_a_queued_company_answer_stops_when_the_limit_was_reached_meanwhile(self):
		frappe.set_user(self.dispatcher)
		message = self.ask(ROLE_MODEL)  # under the limit when asked
		self.used(self.dispatcher, 1000)  # another chat's answer used it up before this one started
		completion, done = self.run_answer(message, lambda **kw: iter(says("Late loads.")))
		self.assertEqual((done.status, done.error_code), ("failed", "DAILY_LIMIT"))
		completion.assert_not_called()

	def test_an_answer_that_falls_back_splits_its_tokens_by_key(self):
		self.add_key(self.dispatcher)
		frappe.db.set_single_value("TMS Settings", "personal_on_failure", "Use the Company Default")
		refused = type("AuthenticationError", (Exception,), {})
		turns = iter(
			[
				uses(("load_tools", {"names": []}), tokens=10),  # my key's first request
				refused("bad key"),  # my key fails on the next
				says("From the company model.", tokens=30),
			]
		)

		def provider(**kw):
			got = next(turns)
			if isinstance(got, Exception):
				raise got
			return iter(got)

		frappe.set_user(self.dispatcher)
		message = self.ask(FABLE)
		_completion, done = self.run_answer(message, provider)
		self.assertEqual(done.status, "done", done.parts)
		rows = frappe.get_all(
			"Vecto AI Usage",
			filters={"answer": message},
			fields=["key_kind", "model", "own_model", "input_tokens", "output_tokens"],
			order_by="key_kind",
		)
		self.assertEqual(
			[(r.key_kind, r.model, r.own_model, r.output_tokens) for r in rows],
			[("Company", ROLE_MODEL, None, 30), ("Personal", None, FABLE, 10)],
		)
		self.assertEqual(chat.tokens_today(self.dispatcher, company_only=True), 130)  # 100 in + 30 out
		frappe.set_user(self.dispatcher)
		self.assertEqual(ai_usage.summary("today")["tiles"]["answers"], 1)  # one answer, two keys

	def test_my_failing_key_doesnt_fall_back_to_a_used_up_company(self):
		self.add_key(self.dispatcher)
		frappe.db.set_single_value("TMS Settings", "personal_on_failure", "Use the Company Default")
		refused = type("AuthenticationError", (Exception,), {})

		def provider(**kw):
			if kw["api_key"] == OWN_KEY:
				raise refused("bad key")
			return iter(says("From the company model."))

		frappe.set_user(self.dispatcher)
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
		# The site may have chats of its own: compare with what it showed before the test's answers.
		frappe.set_user(self.admin)
		before = ai_usage.summary("last_30_days", everyone=True)
		self.add_key(self.dispatcher)
		self.used(self.dispatcher, 300)
		self.used(self.dispatcher, 200, own=FABLE)
		self.used(self.other, 100)
		self.used(self.other, 999, days_ago=40)  # outside every period
		frappe.set_user(self.admin)
		usage = ai_usage.summary("last_30_days", everyone=True)
		grew = {k: usage["tiles"][k] - before["tiles"][k] for k in usage["tiles"]}
		self.assertEqual(
			grew,
			{
				"tokens": 600,
				"answers": 3,
				"people": 2,
				"people_own_key": 1,
				"personal_tokens": 200,
				"people_total": 0,
				"job_tokens": 0,  # scheduled jobs' tokens (brief 0053): none here
			},
		)
		self.assertGreaterEqual(usage["tiles"]["people_total"], 2)
		self.assertEqual(len(usage["per_day"]), 30)
		self.assertEqual(usage["per_day"][-1]["tokens"] - before["per_day"][-1]["tokens"], 600)

		def rows(u):
			return {(m["title"], m["key_kind"]): m["tokens"] for m in u["by_model"]}

		for key, added in (((ROLE_MODEL, "Company"), 400), (("Own keys", "Personal"), 200)):
			self.assertEqual(rows(usage)[key] - rows(before).get(key, 0), added)
		self.assertEqual({k for _t, k in rows(usage)}, {"Company", "Personal"})
		self.assertEqual(sum(1 for _t, k in rows(usage) if k == "Personal"), 1)  # one row for every own key
		mine = next(p for p in usage["by_person"] if p["user"] == self.dispatcher)
		self.assertEqual(
			(mine["company_tokens"], mine["own_tokens"], mine["most_used"]), (300, 200, ROLE_MODEL)
		)
		self.assertEqual(mine["role"], "Dispatcher")
		self.assertNotIn("Fable", json.dumps(usage))  # a person's own models stay theirs
		company = ai_usage.summary("today", keys="company", everyone=True)
		self.assertEqual(company["tiles"]["personal_tokens"], 0)
		self.assertEqual({m["key_kind"] for m in company["by_model"]}, {"Company"})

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

	def test_the_patch_copies_tokens_answers_saved_before_usage_once(self):
		from vecto.patches.v0_2 import ai_usage_from_messages

		answer = self.used(self.dispatcher, 700)
		frappe.db.delete("Vecto AI Usage", {"answer": answer})  # an answer from before Vecto AI Usage
		ai_usage_from_messages.execute()
		ai_usage_from_messages.execute()  # migrate can run it again
		rows = frappe.get_all(
			"Vecto AI Usage", filters={"answer": answer}, fields=["key_kind", "model", "day"]
		)
		self.assertEqual([(r.key_kind, r.model, r.day) for r in rows], [("Company", ROLE_MODEL, getdate())])
		self.assertEqual(chat.tokens_today(self.dispatcher, company_only=True), 700)

	def test_a_stream_with_no_usage_still_counts_its_prompt(self):
		from vecto.tests.test_chat import chunk

		frappe.set_user(self.dispatcher)
		message = self.ask(ROLE_MODEL)
		# A stopped stream, or a provider that sends no usage: no prompt or completion counts come back.
		self.run_answer(message, lambda **kw: iter([chunk("Late loads."), chunk(finish="stop")]))
		row = frappe.get_doc("Vecto AI Usage", {"answer": message})
		self.assertGreater(
			row.input_tokens, 100
		)  # the system prompt and the tools, about four characters a token

	def test_changes_confirmed_counts_the_chats_cards_not_audit_rows(self):
		from vecto.mcp import registry

		self.used(self.dispatcher, 100)
		message = frappe.get_all("Vecto AI Message", filters={"person": self.dispatcher}, pluck="name")[0]

		def card(key, **more):
			return {
				"type": "preview",
				"method": "vecto.api.load.tender",
				"args": {"idempotency_key": key},
				**more,
			}

		parts = [card("k1", outcome="confirmed"), card("k2", outcome="cancelled"), card("k3")]
		frappe.db.set_value("Vecto AI Message", message, "parts", json.dumps(parts), update_modified=False)
		# k1's confirm, and one the audit kept but whose change rolled back: no card says confirmed, so it doesn't count.
		for key in ("k1", "rolled-back"):
			registry.write_audit(
				{
					"tool": "vecto_load_tender",
					"method": "vecto.api.load.tender",
					"source": "chat",
					"user": self.dispatcher,
					"called_at": now_datetime(),
					"status": "Success",
					"mode": "Confirmed",
					"dry_run": 0,
					"idempotency_key": key,
				}
			)
		frappe.set_user(self.dispatcher)
		me = ai_usage.summary("today")["me"]
		self.assertEqual((me["previews"], me["changes_confirmed"]), (3, 1))

	def test_my_failing_key_checks_the_limit_as_it_is_now(self):
		self.add_key(self.dispatcher)
		frappe.db.set_single_value("TMS Settings", "personal_on_failure", "Use the Company Default")
		refused = type("AuthenticationError", (Exception,), {})
		seen, failed = [], []

		def provider(**kw):
			if kw["api_key"] == OWN_KEY:
				failed.append(True)
				raise refused("bad key")
			return iter(says("From the company model."))

		def other_requests_show():
			# What the fresh snapshot brings: an admin lowered the limit while the own key was answering.
			if failed:
				frappe.db.set_single_value("TMS Settings", "chat_daily_tokens", 5000)

		frappe.set_user(self.dispatcher)
		message = self.ask(FABLE)
		real = chat.limit_reached
		with (
			patch.object(chat, "_commit", side_effect=other_requests_show),
			patch.object(
				chat,
				"limit_reached",
				side_effect=lambda u, v: seen.append(cint(v.get("chat_daily_tokens"))) or real(u, v),
			),
		):
			self.run_answer(message, provider)
		self.assertEqual(seen, [5000])

	def test_the_people_tile_counts_someone_who_used_it_and_left(self):
		self.used(self.other, 100)
		frappe.db.set_value("User", self.other, "enabled", 0)
		self.addCleanup(frappe.db.set_value, "User", self.other, "enabled", 1)
		frappe.set_user(self.admin)
		tiles = ai_usage.summary("today", everyone=True)["tiles"]
		self.assertGreaterEqual(tiles["people_total"], tiles["people"])
		enabled = frappe.db.count("User", {"enabled": 1, "user_type": "System User", "name": ("!=", "Guest")})
		self.assertEqual(tiles["people_total"], enabled + 1)  # the disabled person who used it

	def test_asking_with_no_admin_who_gets_notifications_is_refused(self):
		self.used(self.dispatcher, 1000)
		frappe.set_user(self.dispatcher)
		with patch.object(ai_usage, "is_notifications_enabled", return_value=False):
			asked = ai_usage.ask_for_more(dry_run=False)
		self.assertEqual([e["code"] for e in asked["errors"]], ["NOT_PERMITTED"])
		self.assertFalse(
			frappe.db.exists("Notification Log", {"from_user": self.dispatcher, "document_type": "User"})
		)

	def test_a_stream_that_fails_after_writing_still_counts(self):
		from vecto.tests.test_chat import chunk

		timeout = type("Timeout", (Exception,), {})

		def provider(**kw):
			def stream():
				yield chunk("The late loads are " * 20)
				raise timeout("the connection dropped")

			return stream()

		frappe.set_user(self.dispatcher)
		message = self.ask(ROLE_MODEL)
		_completion, done = self.run_answer(message, provider)
		self.assertEqual(done.status, "failed")
		row = frappe.get_doc("Vecto AI Usage", {"answer": message})
		self.assertGreater(row.input_tokens, 100)  # the prompt it took
		self.assertGreaterEqual(row.output_tokens, 90)  # what it wrote, about four characters a token

	def test_two_requests_at_once_ask_once(self):
		self.used(self.dispatcher, 1000)
		frappe.set_user(self.dispatcher)
		self.assertTrue(ai_usage._reserve_today(self.dispatcher))  # the other request took it a moment ago
		with patch.object(ai_usage, "_admins", return_value=[self.admin]):
			again = ai_usage.ask_for_more(dry_run=False)
		self.assertEqual([e["code"] for e in again["errors"]], ["NO_CHANGE"])
		self.assertFalse(
			frappe.db.exists("Notification Log", {"from_user": self.dispatcher, "document_type": "User"})
		)

	def test_the_key_filter_holds_for_my_largest_chats_and_answers(self):
		self.add_key(self.dispatcher)
		self.used(self.dispatcher, 300, title="Company chat")
		self.used(self.dispatcher, 900, own=FABLE, title="My key chat")
		frappe.set_user(self.dispatcher)
		me = ai_usage.summary("today", keys="company")["me"]
		self.assertEqual([c["title"] for c in me["largest_conversations"]], ["Company chat"])
		self.assertEqual((me["company_answers"], me["own_answers"]), (1, 0))
		# One answer that two company models finished (Try the Next Model) counts once.
		answer = frappe.db.get_value(
			"Vecto AI Usage", {"person": self.dispatcher, "key_kind": "Company"}, "answer"
		)
		chat._save(
			frappe.get_doc(
				{
					"doctype": "Vecto AI Usage",
					"person": self.dispatcher,
					"day": getdate(),
					"answer": answer,
					"key_kind": "Company",
					"model": MODEL,
					"input_tokens": 1,
					"output_tokens": 1,
				}
			),
			insert=True,
		)
		self.assertEqual(ai_usage.summary("today")["me"]["company_answers"], 1)

	def test_a_rolled_back_request_can_ask_again(self):
		self.used(self.dispatcher, 1000)
		frappe.set_user(self.dispatcher)
		from frappe.utils import CallbackManager

		on_rollback = CallbackManager()
		with (
			patch.object(ai_usage, "_admins", return_value=[self.admin]),
			patch.object(frappe.db, "after_rollback", on_rollback),
		):
			self.assertTrue(ai_usage.ask_for_more(dry_run=False)["ok"])
			# The request failed after asking: its rollback runs what the request registered and drops the
			# notifications. (A real rollback here would also undo the test's people and models.)
			on_rollback.run()
			frappe.db.delete("Notification Log", {"from_user": self.dispatcher, "document_type": "User"})
			self.assertTrue(ai_usage.ask_for_more(dry_run=False)["ok"])

	def test_a_chat_that_switched_keys_shows_the_model_its_filtered_tokens_went_to(self):
		self.add_key(self.dispatcher)
		self.used(self.dispatcher, 300, title="Switched")
		convo = frappe.db.get_value("Vecto AI Conversation", {"person": self.dispatcher, "title": "Switched"})
		frappe.db.set_value(
			"Vecto AI Conversation", convo, {"model": None, "own_model": FABLE}
		)  # now on my key
		row = frappe.get_doc("Vecto AI Usage", {"conversation": convo})
		chat._save(
			frappe.get_doc(
				{
					**row.as_dict(),
					"name": None,
					"answer": "a2",
					"key_kind": "Personal",
					"model": None,
					"own_model": FABLE,
				}
			),
			insert=True,
		)
		frappe.set_user(self.dispatcher)
		company = ai_usage.summary("today", keys="company")["me"]["largest_conversations"]
		self.assertEqual([(c["model"], c["own"], c["tokens"]) for c in company], [(ROLE_MODEL, False, 300)])
		both = ai_usage.summary("today")["me"]["largest_conversations"]
		self.assertEqual([(c["model"], c["own"], c["tokens"]) for c in both], [("2 models", False, 600)])

	def test_another_notification_about_me_isnt_an_ask_for_more(self):
		self.used(self.dispatcher, 1000)
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"for_user": self.admin,
				"from_user": self.dispatcher,
				"type": "Alert",
				"subject": "Something else about this person",
				"document_type": "User",
				"document_name": self.dispatcher,
			}
		).insert(ignore_permissions=True)
		frappe.set_user(self.dispatcher)
		with patch.object(ai_usage, "_admins", return_value=[self.admin]):
			self.assertTrue(ai_usage.ask_for_more(dry_run=False)["ok"])

	def test_the_prompt_estimate_counts_characters_not_escapes(self):
		messages = [{"role": "user", "content": "配送の遅れ" * 40}]
		self.assertLess(chat._estimated_prompt(messages, None), 80)  # 200 characters, not 1,200 escapes

	def test_a_stream_that_fails_while_calling_a_tool_still_counts(self):
		from vecto.tests.test_chat import call_chunk, chunk

		timeout = type("Timeout", (Exception,), {})

		def provider(**kw):
			def stream():
				yield chunk(calls=[call_chunk(0, "c0", "vecto_load_search", '{"query": "' + "late " * 80)])
				raise timeout("the connection dropped")

			return stream()

		frappe.set_user(self.dispatcher)
		message = self.ask(ROLE_MODEL)
		_completion, done = self.run_answer(message, provider)
		self.assertEqual(done.status, "failed")
		row = frappe.get_doc("Vecto AI Usage", {"answer": message})
		self.assertGreaterEqual(row.output_tokens, 100)  # the tool call's arguments it wrote

	def test_my_failing_key_reads_todays_usage_afresh_before_the_company_answers(self):
		self.add_key(self.dispatcher)
		frappe.db.set_single_value("TMS Settings", "personal_on_failure", "Use the Company Default")
		refused = type("AuthenticationError", (Exception,), {})
		order = []

		def provider(**kw):
			if kw["api_key"] == OWN_KEY:
				raise refused("bad key")
			return iter(says("From the company model."))

		frappe.set_user(self.dispatcher)
		message = self.ask(FABLE)
		real = chat.limit_reached
		with (
			patch.object(chat, "_commit", side_effect=lambda: order.append("commit")),
			patch.object(chat, "limit_reached", side_effect=lambda *a: order.append("check") or real(*a)),
		):
			self.run_answer(message, provider)
		self.assertIn("check", order)
		self.assertEqual(order[order.index("check") - 1 : order.index("check")], ["commit"])

	def test_a_stream_that_fails_keeps_the_counts_the_provider_sent(self):
		from vecto.tests.test_chat import chunk, usage

		timeout = type("Timeout", (Exception,), {})

		def provider(**kw):
			def stream():
				yield chunk(usage=usage(prompt=7000, completion=900))
				raise timeout("the connection dropped")

			return stream()

		frappe.set_user(self.dispatcher)
		message = self.ask(ROLE_MODEL)
		self.run_answer(message, provider)
		row = frappe.get_doc("Vecto AI Usage", {"answer": message})
		self.assertEqual((row.input_tokens, row.output_tokens), (7000, 900))

	def test_my_preview_counts_follow_the_key_filter(self):
		self.used(self.dispatcher, 100)
		message = frappe.get_all("Vecto AI Message", filters={"person": self.dispatcher}, pluck="name")[0]
		card = {"type": "preview", "method": "vecto.api.load.tender", "args": {"idempotency_key": "k"}}
		parts = [{**card, "key_kind": "Company", "outcome": "confirmed"}, {**card, "key_kind": "Personal"}]
		frappe.db.set_value("Vecto AI Message", message, "parts", json.dumps(parts), update_modified=False)
		frappe.set_user(self.dispatcher)
		mine = {k: ai_usage.summary("today", keys=k)["me"] for k in ("all", "company", "personal")}
		self.assertEqual(
			[(m["previews"], m["changes_confirmed"]) for m in mine.values()], [(2, 1), (1, 1), (1, 0)]
		)

	def test_the_patch_copies_in_batches_and_resumes(self):
		from vecto.patches.v0_2 import ai_usage_from_messages as backfill

		answers = [self.used(self.dispatcher, 100 * (i + 1)) for i in range(3)]
		frappe.db.delete("Vecto AI Usage", {"answer": ("in", answers)})
		total = frappe.db.count("Vecto AI Message", {"role": "assistant"})
		with patch.object(backfill, "BATCH", 1), patch.object(backfill, "_commit") as commit:
			backfill.execute()
		self.assertEqual(commit.call_count, total)  # one transaction a batch
		self.assertEqual(frappe.db.count("Vecto AI Usage", {"answer": ("in", answers)}), 3)

	def test_a_reported_zero_stays_zero(self):
		from vecto.tests.test_chat import chunk, usage

		timeout = type("Timeout", (Exception,), {})

		def provider(**kw):
			def stream():
				yield chunk(usage=usage(prompt=6000, completion=0))  # took the prompt, wrote nothing
				raise timeout("the connection dropped")

			return stream()

		frappe.set_user(self.dispatcher)
		message = self.ask(ROLE_MODEL)
		self.run_answer(message, provider)
		row = frappe.get_doc("Vecto AI Usage", {"answer": message})
		self.assertEqual((row.input_tokens, row.output_tokens), (6000, 0))

	def test_a_reported_zero_isnt_replaced_by_an_estimate(self):
		from vecto.tests.test_chat import chunk, usage

		frappe.set_user(self.dispatcher)
		message = self.ask(ROLE_MODEL)
		# The provider counts these as cached or free: 0 output tokens, though text came back.
		reply = [
			chunk("The late loads are DEMO-1042 and DEMO-1043."),
			chunk(finish="stop", usage=usage(6000, 0)),
		]
		self.run_answer(message, lambda **kw: iter(reply))
		row = frappe.get_doc("Vecto AI Usage", {"answer": message})
		self.assertEqual((row.input_tokens, row.output_tokens), (6000, 0))

	def test_counts_sent_in_separate_chunks_are_both_kept(self):
		from types import SimpleNamespace

		from vecto.tests.test_chat import chunk

		frappe.set_user(self.dispatcher)
		message = self.ask(ROLE_MODEL)
		reply = [
			chunk(usage=SimpleNamespace(prompt_tokens=6000, completion_tokens=None)),
			chunk("Late loads."),
			chunk(finish="stop", usage=SimpleNamespace(prompt_tokens=None, completion_tokens=40)),
		]
		self.run_answer(message, lambda **kw: iter(reply))
		row = frappe.get_doc("Vecto AI Usage", {"answer": message})
		self.assertEqual((row.input_tokens, row.output_tokens), (6000, 40))

	def test_an_answer_past_midnight_counts_on_the_day_it_started(self):
		frappe.set_user(self.dispatcher)
		message = self.ask(ROLE_MODEL)
		yesterday = add_days(now_datetime(), -1)
		frappe.db.set_value("Vecto AI Message", message, "creation", yesterday, update_modified=False)
		self.run_answer(message, lambda **kw: iter(says("Late loads.")))
		self.assertEqual(
			frappe.db.get_value("Vecto AI Usage", {"answer": message}, "day"), getdate(yesterday)
		)
