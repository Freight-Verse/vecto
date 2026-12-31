# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Personal keys (brief 0050 part 2): owner-only keys, the admin's switch and roles, My Models in the chat, the
person's key on every request, If Your Key Fails, and Start New Chats With. No network: the provider's model list and
litellm are patched."""

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.exceptions import VectoError
from vecto.mcp import registry
from vecto.mcp.registry import vecto_tool
from vecto.services import ai_keys, ai_models, chat
from vecto.tests.test_chat import KEY, MODEL, ROLE_MODEL, says, uses
from vecto.tests.test_roles import user_with

OWN_KEY = "sk-ant-own-test-1234"
LISTED = [
	{"model_id": "claude-opus-5-5", "title": "Claude Opus 5.5"},  # the company gives it too (MODEL)
	{"model_id": "claude-fable-5-2", "title": "Claude Fable 5.2"},
]
FABLE = ai_keys.own_name("anthropic", "claude-fable-5-2")


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, name="vecto_testkeys_peek")
def peek(number: str) -> dict:
	"""READ: Test tool: look a load up.

	Args:
		number: The load number.
	"""
	return {"number": number}


PEEK = registry._REGISTRY.pop("vecto_testkeys_peek")  # offered only in the test that uses it


def setup_people(cls):
	"""Flow models, people and settings the personal-key and usage tests share."""
	frappe.set_user("Administrator")
	provider = frappe.db.exists("Flow Provider", "anthropic")
	if provider:
		doc = frappe.get_doc("Flow Provider", "anthropic")
		doc.update({"enabled": 1, "api_key": KEY, "base_url": None})
		doc.save()
	else:
		frappe.get_doc(
			{"doctype": "Flow Provider", "provider": "anthropic", "enabled": 1, "api_key": KEY}
		).insert()
	for title, roles in ((MODEL, []), (ROLE_MODEL, [{"role": "Dispatcher"}])):
		if not frappe.db.exists("Flow Model", title):
			frappe.get_doc(
				{
					"doctype": "Flow Model",
					"title": title,
					"enabled": 1,
					"provider": "anthropic",
					"model_id": "anthropic/claude-opus-5-5",
					"api_key": KEY,
					"roles": roles,
				}
			).insert()
	cls.dispatcher = user_with("Dispatcher")
	cls.finance = user_with("TMS Finance")
	cls.other = "_test_other_dispatcher@example.com"  # a second person in the same role
	if not frappe.db.exists("User", cls.other):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": cls.other,
				"first_name": "Other",
				"send_welcome_email": 0,
				"roles": [{"role": "Dispatcher"}],
			}
		).insert(ignore_permissions=True)
	cls.admin = user_with("TMS Admin")
	cls.website = (
		frappe.get_doc(
			{
				"doctype": "User",
				"email": "_test-own-key-website@example.com",
				"first_name": "Web",
				"user_type": "Website User",
				"send_welcome_email": 0,
			}
		)
		.insert(ignore_if_duplicate=True, ignore_permissions=True)
		.name
	)


class TestPersonalKeys(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_people(cls)

	def setUp(self):
		frappe.set_user("Administrator")
		was = frappe.db.get_singles_dict("TMS Settings")
		keep = (
			"chat_model",
			"chat_sends_data",
			"chat_consent",
			"chat_let_choose",
			"personal_keys_on",
			"personal_on_failure",
		)
		self.addCleanup(frappe.db.set_single_value, "TMS Settings", {f: was.get(f) for f in keep})
		roles = ai_keys.key_roles()
		self.addCleanup(self.set_roles, roles)
		agreed = sorted(d["destination"] for d in chat.destinations())
		frappe.db.set_single_value(
			"TMS Settings",
			{
				"chat_model": MODEL,
				"chat_sends_data": 1,
				"chat_consent": json.dumps(agreed),
				"chat_let_choose": 1,
				"personal_keys_on": 1,
				"personal_on_failure": "Show the Problem",
			},
		)
		self.set_roles(["Dispatcher"])
		# Only the test people's keys and choices: the site's own stay (answers commit, so a wider delete would stick).
		people = [self.dispatcher, self.finance, self.other, self.admin, self.website]
		frappe.db.delete(ai_keys.DOCTYPE, {"person": ("in", people)})
		frappe.db.delete("Vecto Layout", {"page": ai_keys.LAYOUT_PAGE, "user": ("in", people)})

	def tearDown(self):
		frappe.set_user("Administrator")

	def set_roles(self, roles):
		frappe.db.delete("Has Role", {"parenttype": "TMS Settings", "parentfield": "personal_key_roles"})
		for i, r in enumerate(roles, 1):
			frappe.get_doc(
				{
					"doctype": "Has Role",
					"parenttype": "TMS Settings",
					"parentfield": "personal_key_roles",
					"parent": "TMS Settings",
					"role": r,
					"idx": i,
				}
			).db_insert()

	def add_key(self, user, models=None, key=OWN_KEY):
		frappe.set_user(user)
		with patch("vecto.integrations.llm.list_models", return_value=LISTED) as listed:
			done = ai_keys.save("anthropic", api_key=key, models=models, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(listed.call_args.args[:2], ("anthropic", key))
		return frappe.db.get_value(ai_keys.DOCTYPE, {"person": user})

	# --- the key is the person's own ----------------------------------------------------------------------------

	def test_adding_a_key_tests_it_and_turns_on_the_models_the_company_doesnt_give(self):
		frappe.set_user(self.dispatcher)
		with patch("vecto.integrations.llm.list_models", return_value=LISTED):
			shown = ai_keys.save("anthropic", api_key=OWN_KEY)
		self.assertTrue(shown["ok"], shown["errors"])
		self.assertFalse(frappe.db.exists(ai_keys.DOCTYPE, {"person": self.dispatcher}))  # a dry run
		self.assertNotIn(OWN_KEY, json.dumps(shown))
		self.assertTrue(any("bills your account" in n for n in shown["preview"]["notifications"]))
		name = self.add_key(self.dispatcher)
		doc = frappe.get_doc(ai_keys.DOCTYPE, name)
		self.assertEqual(doc.last_four, "1234")
		self.assertEqual(doc.get_password("api_key"), OWN_KEY)
		self.assertEqual(
			{r.model_id: r.enabled for r in doc.models}, {"claude-opus-5-5": 0, "claude-fable-5-2": 1}
		)
		mine = ai_keys.mine()
		self.assertNotIn(OWN_KEY, json.dumps(mine, default=str))
		self.assertEqual(mine["keys"][0]["last_four"], "1234")

	def test_a_refused_key_saves_nothing(self):
		frappe.set_user(self.dispatcher)
		error = VectoError("AI_AUTH", "api.anthropic.com refused the key.", "Check the key.")
		with patch("vecto.integrations.llm.list_models", side_effect=error):
			refused = ai_keys.save("anthropic", api_key="sk-bad-0000", dry_run=False)
		self.assertEqual(refused["errors"][0]["code"], "AI_AUTH")
		self.assertFalse(frappe.db.exists(ai_keys.DOCTYPE, {"person": self.dispatcher}))

	def test_only_the_owner_can_read_a_key_anywhere(self):
		name = self.add_key(self.dispatcher)
		for user in (self.other, self.admin, self.website, user_with("System Manager")):
			frappe.set_user(user)
			try:
				listed = frappe.get_list(ai_keys.DOCTYPE, pluck="name")
			except frappe.PermissionError:
				listed = []  # a Website User has no read at all
			self.assertEqual(listed, [], user)
			self.assertFalse(frappe.has_permission(ai_keys.DOCTYPE, "read", name), user)
			self.assertEqual(ai_keys.mine()["keys"], [], user)
		frappe.set_user(self.dispatcher)
		self.assertEqual(frappe.get_list(ai_keys.DOCTYPE, pluck="name"), [name])

	def test_a_key_is_never_saved_or_deleted_outside_the_service(self):
		name = self.add_key(self.dispatcher)
		frappe.set_user("Administrator")
		doc = frappe.get_doc(ai_keys.DOCTYPE, name)
		doc.api_key = "sk-swapped-0000"
		self.assertRaises(frappe.PermissionError, doc.save)
		self.assertRaises(frappe.PermissionError, doc.delete)

	def test_who_may_add_a_key(self):
		frappe.set_user(self.finance)
		self.assertEqual(ai_keys.save("anthropic", api_key=OWN_KEY)["errors"][0]["code"], "NOT_PERMITTED")
		self.assertFalse(ai_keys.mine()["can_add"])
		self.assertTrue(ai_keys.may_add(self.dispatcher))
		self.set_roles([])  # none picked: TMS Admins only
		self.assertFalse(ai_keys.may_add(self.dispatcher))
		self.assertTrue(ai_keys.may_add(self.admin))
		self.set_roles(["Dispatcher"])
		frappe.db.set_single_value("TMS Settings", "personal_keys_on", 0)
		self.assertFalse(ai_keys.may_add(self.dispatcher))

	def test_turning_models_on_and_removing_the_key(self):
		self.add_key(self.dispatcher)
		self.assertEqual(ai_keys.save("anthropic", models=["nope"])["errors"][0]["code"], "INVALID_VALUE")
		done = ai_keys.save("anthropic", models=["claude-opus-5-5", "claude-fable-5-2"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(
			{m["model_id"] for m in ai_keys.mine()["keys"][0]["models"] if m["enabled"]},
			{"claude-opus-5-5", "claude-fable-5-2"},
		)
		self.assertEqual(ai_keys.remove("anthropic")["preview"]["changes"][0]["to"], "Removed")
		self.assertTrue(ai_keys.remove("anthropic", dry_run=False)["ok"])
		self.assertFalse(frappe.db.exists(ai_keys.DOCTYPE, {"person": self.dispatcher}))
		self.assertEqual(ai_keys.remove("anthropic")["errors"][0]["code"], "NOT_FOUND")

	def test_no_copy_of_a_key_is_left_where_others_read(self):
		import json

		from vecto.mcp import registry

		name = self.add_key(self.dispatcher)
		ai_keys.save("anthropic", models=["claude-opus-5-5"], dry_run=False)
		own = ai_keys.own_name("anthropic", "claude-opus-5-5")
		# The AI Audit Log, read by TMS Admins, keeps none of what the tools say about the key.
		audited = json.dumps(
			[
				registry._masked_result(result, registry.get_spec(tool).private)
				for tool, result in (
					("vecto_ai_keys_mine", ai_keys.mine()),
					("vecto_ai_keys_save", ai_keys.save("anthropic", models=["claude-fable-5-2"])),
					("vecto_ai_keys_remove", ai_keys.remove("anthropic")),
					("vecto_chat_status", chat.state()),
					("vecto_ai_keys_save_defaults", ai_keys.save_defaults(own)),
				)
			]
			+ [
				registry.redact({arg: own}, private=registry.get_spec(t).private)
				for t, arg in (("vecto_chat_send", "model"), ("vecto_ai_keys_save_defaults", "default_model"))
			]
		)
		with patch("vecto.services.chat.frappe.enqueue"):
			sent = chat.send("Where is L-00042?", model=own)
		self.assertTrue(sent["ok"], sent["errors"])
		# The note doesn't name their own model either.
		self.assertEqual(sent["preview"]["notifications"], ["Your question goes to your own key's provider."])
		audited += json.dumps(registry._masked_result(sent, registry.get_spec("vecto_chat_send").private))
		self.assertNotIn(f'"last_four": "{OWN_KEY[-4:]}"', audited)
		self.assertNotIn("claude-fable-5-2", audited)  # their own key's models…
		self.assertNotIn("Claude Fable", audited)
		self.assertNotIn("own:anthropic", audited)  # …and the names chat gives them
		# No Version rows (System Managers read them), and removing leaves no Deleted Document.
		self.assertFalse(frappe.db.exists("Version", {"ref_doctype": ai_keys.DOCTYPE, "docname": name}))
		ai_keys.remove("anthropic", dry_run=False)
		self.assertFalse(
			frappe.db.exists("Deleted Document", {"deleted_doctype": ai_keys.DOCTYPE, "deleted_name": name})
		)

	def test_the_replay_record_and_the_audit_keep_nothing_of_my_key(self):
		import json

		from vecto.api import ai_keys as tools
		from vecto.mcp import registry

		self.add_key(self.dispatcher)
		with patch("vecto.integrations.llm.list_models", return_value=LISTED):
			done = tools.save(
				kind="anthropic",
				models=["claude-opus-5-5", "claude-fable-5-2"],
				dry_run=False,
				idempotency_key="k-own",
			)
		self.assertTrue(done["ok"], done["errors"])
		stored = frappe.db.get_value(
			"Vecto Idempotency Key", {"user": self.dispatcher, "idempotency_key": "k-own"}, "response"
		)
		self.assertTrue(stored)
		for private in ("Claude Fable", "claude-fable-5-2", "Anthropic", "anthropic"):
			self.assertNotIn(private, stored)
		spec = registry.get_spec("vecto_ai_keys_test")
		# Withheld without its size, which would tell Anthropic (9) from OpenAI (6).
		self.assertEqual(
			json.loads(registry.redact({"kind": "anthropic"}, private=spec.private, opaque=spec.opaque)),
			{"kind": "<withheld>"},
		)
		with patch("vecto.integrations.llm.list_models", return_value=LISTED):
			adding = ai_keys.save("openai", api_key="sk-openai-test-9999")
		save_spec = registry.get_spec("vecto_ai_keys_save")
		changes = registry._masked_result(adding, save_spec.private, save_spec.opaque)["preview"]["changes"]
		self.assertEqual(next(c for c in changes if c["field"] == "provider_kind")["to"], "<withheld>")
		shown = registry._masked_result(
			ai_keys.remove("anthropic"), registry.get_spec("vecto_ai_keys_remove").private
		)
		self.assertNotIn("nthropic", json.dumps(shown))

	def test_the_whole_audit_row_of_a_key_edit_keeps_nothing_of_my_key(self):
		import json

		from vecto.mcp import registry

		self.add_key(self.dispatcher)
		spec = registry.get_spec("vecto_ai_keys_remove")
		bound = {"kind": "anthropic", "dry_run": True}
		row = registry._captured(spec, bound, ai_keys.remove("anthropic"))
		self.assertEqual(row.get("record_doctype"), ai_keys.DOCTYPE)  # the record is named, by its ID only
		self.assertNotIn("nthropic", json.dumps(row, default=str))

	def test_own_model_names_are_withheld_without_their_size(self):
		import json

		from vecto.mcp import registry

		for tool, arg in (("vecto_chat_send", "model"), ("vecto_ai_keys_save_defaults", "default_model")):
			spec = registry.get_spec(tool)
			shown = json.loads(registry.redact({arg: FABLE}, private=spec.private, opaque=spec.opaque))
			self.assertEqual(shown, {arg: "<withheld>"}, tool)

	def test_a_default_my_role_already_has_is_still_saved_as_mine(self):
		from vecto.services import layout

		self.add_key(self.dispatcher)
		merged = {
			"version": layout.LAYOUT_VERSION,
			"chat": {"default_model": ROLE_MODEL},
		}  # from a role layout
		with patch.object(layout, "get_layout", return_value={"layout": merged}):
			self.assertTrue(ai_keys.save_defaults(ROLE_MODEL, dry_run=False)["ok"])
		self.assertEqual(ai_keys.saved_default(self.dispatcher), ROLE_MODEL)

	def test_a_replacement_key_shows_the_models_that_go(self):
		self.add_key(self.dispatcher)  # Claude Fable 5.2 on
		only_opus = [LISTED[0]]
		with patch("vecto.integrations.llm.list_models", return_value=only_opus):
			replaced = ai_keys.save("anthropic", api_key="sk-ant-own-test-5678")
		self.assertTrue(replaced["ok"], replaced["errors"])
		change = next(c for c in replaced["preview"]["changes"] if c["field"] == "models")
		self.assertIn("Claude Fable 5.2", change["from"])

	def test_company_models_never_take_an_own_name(self):
		from vecto.services import ai_models

		self.assertEqual(ai_models._free_title("own:openai:gpt-4o", "OpenAI"), "openai:gpt-4o")
		rows = [frappe._dict(name=n, title=n) for n in ("own:openai:gpt-4o", "GPT 4o")]
		with (
			patch.object(
				chat.frappe, "get_all", side_effect=lambda dt, **kw: rows if dt == "Flow Model" else []
			),
			patch("vecto.integrations.llm.model_ready", return_value=True),
			patch("vecto.integrations.llm.describe", return_value={"route": "openai"}),
		):
			# A company model in Desk named like an own one is never offered: it would go on the person's key.
			self.assertEqual([m["name"] for m in chat._flow_models()], ["GPT 4o"])

	def test_switching_default_says_whose_key_pays(self):
		self.add_key(self.dispatcher)
		frappe.db.set_single_value("TMS Settings", "chat_let_choose", 1)
		frappe.set_user(self.dispatcher)
		real = chat.state()
		company = next(m for m in real["models"] if not m.get("own"))
		self.assertTrue(ai_keys.save_defaults(company["name"], dry_run=False)["ok"])
		for m in real["models"]:  # the company model and my own share a title
			if m["name"] in (FABLE, company["name"]):
				m["title"] = "Same Title"
		with patch("vecto.services.chat.state", return_value=real):
			change = ai_keys.save_defaults(FABLE)["preview"]["changes"][0]
		self.assertEqual((change["from"], change["to"]), ("Same Title", "Same Title (your key)"))

	def test_a_model_whose_name_wouldnt_fit_a_chat_isnt_offered(self):
		long_id = "m" * 130  # fits a key's row, but "own:anthropic:" + it is past a chat's 140
		listed = [{"model_id": long_id, "title": "T" * 300}, {"model_id": "ok-model", "title": "T" * 300}]
		frappe.set_user(self.dispatcher)
		with patch("vecto.integrations.llm.list_models", return_value=listed):
			found = ai_keys.test("anthropic", api_key=OWN_KEY)
		self.assertEqual([m["model_id"] for m in found["models"]], ["ok-model"])
		self.assertEqual(len(found["models"][0]["title"]), ai_keys.TITLE_MAX)

	def test_a_save_frappe_refuses_doesnt_quote_my_models(self):
		frappe.set_user(self.dispatcher)
		refused = frappe.ValidationError("Value too big: Secret Model Title")
		with (
			patch("vecto.integrations.llm.list_models", return_value=LISTED),
			patch.object(ai_keys, "_save", side_effect=refused),
		):
			answer = ai_keys.save("anthropic", api_key=OWN_KEY, dry_run=False)
		self.assertEqual([e["code"] for e in answer["errors"]], ["VALIDATION"])
		self.assertNotIn("Secret Model", frappe.as_json(answer))

	def test_switching_between_two_of_my_models_with_one_title_says_which(self):
		self.add_key(self.dispatcher)
		frappe.db.set_single_value("TMS Settings", "chat_let_choose", 1)
		frappe.set_user(self.dispatcher)
		real = chat.state()
		twin = {**next(m for m in real["models"] if m["name"] == FABLE), "name": "own:anthropic:claude-twin"}
		real["models"].append(twin)
		with patch("vecto.services.chat.state", return_value=real):
			self.assertTrue(ai_keys.save_defaults(twin["name"], dry_run=False)["ok"])
			change = ai_keys.save_defaults(FABLE)["preview"]["changes"][0]
		self.assertNotEqual(change["from"], change["to"])
		self.assertIn("claude-fable-5-2", change["to"])

	def test_with_no_role_default_my_defaults_name_my_first_model(self):
		self.add_key(self.dispatcher)
		frappe.set_user(self.dispatcher)
		real = chat.state()
		with patch("vecto.services.chat.state", return_value={**real, "company_default": None}):
			mine = ai_keys.mine()
		self.assertEqual(mine["defaults"]["fallback"], FABLE)
		# The audit keeps none of it: which of my models answers names my provider.
		spec = registry.get_spec("vecto_ai_keys_mine")
		self.assertNotIn(
			"own:", json.dumps(registry._masked_result(mine, spec.private, spec.opaque), default=str)
		)

	def test_two_models_with_one_title_can_be_switched(self):
		twins = [
			{"model_id": "gpt-x-2026-01", "title": "GPT X"},
			{"model_id": "gpt-x-2026-06", "title": "GPT X"},
		]
		frappe.set_user(self.dispatcher)
		with patch("vecto.integrations.llm.list_models", return_value=twins):
			ai_keys.save("openai", api_key="sk-openai-test-9999", models=["gpt-x-2026-01"], dry_run=False)
		switched = ai_keys.save("openai", models=["gpt-x-2026-06"])
		self.assertTrue(switched["ok"], switched["errors"])
		change = switched["preview"]["changes"][0]
		self.assertEqual((change["from"], change["to"]), ("GPT X (gpt-x-2026-01)", "GPT X (gpt-x-2026-06)"))

	def test_refusals_dont_name_my_provider(self):
		from vecto.exceptions import VectoError

		frappe.set_user(self.dispatcher)
		self.assertNotIn("nthropic", frappe.as_json(ai_keys.remove("anthropic")["errors"]))
		refused = VectoError("AI_AUTH", "Anthropic refused the key.", "Check the key.")
		with patch("vecto.integrations.llm.list_models", side_effect=refused):
			for answer in (
				ai_keys.test("anthropic", api_key=OWN_KEY),
				ai_keys.save("anthropic", api_key=OWN_KEY),
			):
				self.assertEqual(answer["errors"][0]["code"], "AI_AUTH")
				self.assertNotIn("nthropic", frappe.as_json(answer["errors"]))

	def test_one_key_per_provider_even_when_two_saves_race(self):
		self.add_key(self.dispatcher)
		# The second save read "no key yet" before the first one was saved.
		with (
			patch.object(ai_keys, "_key_name", return_value=None),
			patch("vecto.integrations.llm.list_models", return_value=LISTED),
		):
			raced = ai_keys.save("anthropic", api_key="sk-ant-own-test-5678", dry_run=False)
		self.assertEqual([e["code"] for e in raced["errors"]], ["RECORD_CHANGED"])
		self.assertEqual(frappe.db.count(ai_keys.DOCTYPE, {"person": self.dispatcher}), 1)

	def test_default_changes_for_a_person_wait_for_each_other(self):
		self.add_key(self.dispatcher)
		frappe.set_user(self.dispatcher)
		locks = []
		real_get_value = frappe.db.get_value

		def get_value(*args, **kw):
			if args[:1] == ("User",) and kw.get("for_update"):
				locks.append(args[1])
			return real_get_value(*args, **kw)

		with (
			patch.object(frappe.db, "get_value", side_effect=get_value),
			patch.object(ai_keys, "_keys", wraps=ai_keys._keys) as keys,
		):
			self.assertTrue(ai_keys.save_defaults(FABLE, dry_run=False)["ok"])
		# The person's row is locked first, and their keys are read again under it, not from an older snapshot.
		self.assertEqual(locks, [self.dispatcher])
		self.assertTrue(keys.call_args.kwargs.get("for_update"))

	def test_no_saved_default_while_choosing_is_off(self):
		self.add_key(self.dispatcher)
		frappe.db.set_single_value("TMS Settings", "chat_let_choose", 0)
		self.assertFalse(ai_keys.mine()["defaults"]["choose"])
		refused = ai_keys.save_defaults(ROLE_MODEL)
		self.assertEqual([e["code"] for e in refused["errors"]], ["NOT_PERMITTED"])

	# --- the chat -----------------------------------------------------------------------------------------------

	def test_my_models_join_the_picker_while_keys_are_on(self):
		self.add_key(self.dispatcher)
		now = chat.state()
		own = [m for m in now["models"] if m.get("own")]
		self.assertEqual([m["name"] for m in own], [FABLE])
		self.assertTrue(any(m["name"] == ROLE_MODEL for m in now["models"]))
		frappe.db.set_single_value("TMS Settings", "chat_let_choose", 0)
		self.assertFalse(any(m.get("own") for m in chat.state()["models"]))
		frappe.db.set_single_value("TMS Settings", {"chat_let_choose": 1, "personal_keys_on": 0})
		self.assertFalse(any(m.get("own") for m in chat.state()["models"]))

	def ask(self, model):
		with patch("vecto.services.chat.frappe.enqueue"):
			sent = chat.send("Where is L-00042?", model=model, dry_run=False)
		self.assertTrue(sent["ok"], sent["errors"])
		return sent["message"]

	def run_answer(self, message, side_effect):
		with (
			patch("litellm.completion", side_effect=side_effect) as completion,
			patch("vecto.services.chat.frappe.publish_realtime"),
			patch("vecto.mcp.registry.frappe.enqueue"),
		):
			chat.run(message)
		return completion, frappe.get_doc("Vecto AI Message", message)

	def test_an_answer_on_my_model_uses_my_key(self):
		self.add_key(self.dispatcher)
		message = self.ask(FABLE)
		row = frappe.get_doc("Vecto AI Message", message)
		self.assertEqual((row.model, row.own_model, row.key_kind), (None, FABLE, "Personal"))
		completion, done = self.run_answer(message, lambda **kw: iter(says("On its way.")))
		self.assertEqual(done.status, "done", done.parts)
		sent = completion.call_args.kwargs
		self.assertEqual((sent["model"], sent["api_key"]), ("anthropic/claude-fable-5-2", OWN_KEY))
		self.assertNotIn("api_base", sent)  # the provider's public endpoint
		self.assertEqual(chat.conversation(done.conversation)["messages"][-1]["model"], FABLE)
		# The AI Audit Log says an own key answered, to an admin too (never the key).
		from vecto.mcp import registry
		from vecto.services import tool_audit

		frappe.set_user("Administrator")
		audit = registry.write_audit(
			{
				"tool": "vecto_chat_status",
				"source": "chat",
				"user": self.dispatcher,
				"status": "Success",
				"args": "{}",
				"conversation": done.conversation,
				"chat_message": message,
			}
		)
		frappe.set_user(self.admin)
		entry = tool_audit.get(audit)
		self.assertEqual(entry["key_kind"], "Personal")
		# The key recorded with the call wins over the message's, which a later fallback changes.
		frappe.set_user("Administrator")
		frappe.db.set_value("Vecto AI Message", message, "key_kind", "Company")
		frappe.db.set_value("Vecto Tool Call", audit, "key_kind", "Personal")
		frappe.set_user(self.admin)
		self.assertEqual(tool_audit.get(audit)["key_kind"], "Personal")
		self.assertNotIn(OWN_KEY, frappe.as_json(entry))

	def test_a_key_turned_off_meanwhile_isnt_used(self):
		self.add_key(self.dispatcher)
		message = self.ask(FABLE)
		frappe.db.set_single_value("TMS Settings", "personal_keys_on", 0)
		completion, done = self.run_answer(message, lambda **kw: iter(says("x")))
		completion.assert_not_called()
		self.assertEqual(done.status, "failed")

	def test_if_my_key_fails_the_company_default_answers_when_the_admin_says_so(self):
		self.add_key(self.dispatcher)
		refused = type("AuthenticationError", (Exception,), {})

		def provider(**kw):
			if kw["api_key"] == OWN_KEY:
				raise refused("bad key")
			return iter(says("From the company model."))

		frappe.db.set_single_value("TMS Settings", "personal_on_failure", "Show the Problem")
		_, failed = self.run_answer(self.ask(FABLE), provider)
		self.assertEqual(failed.status, "failed")
		frappe.db.set_single_value("TMS Settings", "personal_on_failure", "Use the Company Default")
		completion, done = self.run_answer(self.ask(FABLE), provider)
		self.assertEqual(done.status, "done", done.parts)
		self.assertEqual((done.model, done.key_kind), (chat.state()["company_default"], "Company"))
		self.assertEqual(completion.call_args.kwargs["api_key"], KEY)

	def test_a_tool_my_key_asked_for_stays_mine_after_a_fallback(self):
		from vecto.mcp import registry

		registry._REGISTRY["vecto_testkeys_peek"] = PEEK
		self.addCleanup(registry._REGISTRY.pop, "vecto_testkeys_peek", None)
		self.add_key(self.dispatcher)
		frappe.db.set_single_value("TMS Settings", "personal_on_failure", "Use the Company Default")
		refused = type("AuthenticationError", (Exception,), {})
		turns = iter(
			[
				uses(("load_tools", {"names": ["vecto_testkeys_peek"]})),
				uses(("vecto_testkeys_peek", {"number": "L-00042"})),
			]
		)

		def provider(**kw):
			if kw["api_key"] == OWN_KEY:
				step = next(turns, None)
				if step is None:
					raise refused(
						"my key ran out"
					)  # my key's next request fails: the company default answers
				return iter(step)
			return iter(says("From the company model."))

		rows = []
		with patch("vecto.mcp.registry._audit", side_effect=rows.append):
			_, done = self.run_answer(self.ask(FABLE), provider)
		self.assertEqual((done.status, done.key_kind), ("done", "Company"), done.parts)
		peeked = [r for r in rows if r["tool"] == "vecto_testkeys_peek"]
		self.assertEqual([r.get("key_kind") for r in peeked], ["Personal"])

	def test_a_failed_company_model_never_moves_on_to_my_key(self):
		self.add_key(self.dispatcher, models=["claude-fable-5-2"])
		frappe.db.set_single_value("TMS Settings", "chat_on_failure", "Try the Next Model")
		self.addCleanup(frappe.db.set_single_value, "TMS Settings", "chat_on_failure", "Show the Problem")
		refused = type("AuthenticationError", (Exception,), {})

		def provider(**kw):
			if kw["api_key"] != OWN_KEY:
				raise refused("bad company key")
			return iter(says("From my key."))

		completion, done = self.run_answer(self.ask(ROLE_MODEL), provider)
		self.assertNotIn(OWN_KEY, [c.kwargs["api_key"] for c in completion.call_args_list])
		self.assertEqual(done.status, "failed")

	def test_start_new_chats_with_my_model(self):
		self.add_key(self.dispatcher)
		refused = ai_keys.save_defaults("own:anthropic:not-mine")
		self.assertEqual(refused["errors"][0]["code"], "MODEL_NOT_ALLOWED")
		self.assertFalse(ai_keys.save_defaults(FABLE)["dry_run"] is False)
		self.assertTrue(ai_keys.save_defaults(FABLE, dry_run=False)["ok"])
		self.assertEqual(chat.state()["default"], FABLE)
		self.assertEqual(ai_keys.save_defaults(FABLE)["errors"][0]["code"], "NO_CHANGE")
		frappe.db.set_single_value("TMS Settings", "personal_keys_on", 0)
		self.assertEqual(chat.state()["default"], chat.state()["company_default"])  # not while keys are off

	def test_my_own_model_default_is_mine_alone(self):
		from vecto.services import layout

		self.add_key(self.dispatcher)
		self.assertTrue(ai_keys.save_defaults(FABLE, dry_run=False)["ok"])
		# Kept on my key's row, not in my layout, which TMS Admins can read and edit.
		self.assertNotIn(FABLE, frappe.as_json(layout.get_layout(ai_keys.LAYOUT_PAGE, self.dispatcher)))
		# A layout naming an own model is ignored: an admin can't pick what bills my key.
		ai_keys.save_defaults(None, dry_run=False)
		current = layout.get_layout(ai_keys.LAYOUT_PAGE, self.dispatcher)["layout"]
		layout.save_user_layout(ai_keys.LAYOUT_PAGE, {**current, "chat": {"default_model": FABLE}})
		self.assertIsNone(ai_keys.saved_default(self.dispatcher))
		self.assertNotEqual(chat.state()["default"], FABLE)
		# A company default clears my own one; turning the model off clears it too.
		ai_keys.save_defaults(FABLE, dry_run=False)
		ai_keys.save_defaults(ROLE_MODEL, dry_run=False)
		self.assertEqual(ai_keys.saved_default(self.dispatcher), ROLE_MODEL)
		ai_keys.save_defaults(FABLE, dry_run=False)
		ai_keys.save("anthropic", models=["claude-opus-5-5"], dry_run=False)
		self.assertNotEqual(ai_keys.saved_default(self.dispatcher), FABLE)

	def test_refusals_dont_name_my_models(self):
		self.add_key(self.dispatcher)
		gone = ai_keys.own_name("anthropic", "claude-gone-1")
		with patch("vecto.services.chat.frappe.enqueue"):
			refusals = [
				ai_keys.save_defaults(gone),
				ai_keys.save("anthropic", models=["claude-gone-1"]),
				chat.send("Where is L-00042?", model=gone),
			]
		for refused in refusals:
			self.assertTrue(refused["errors"], refused)
			self.assertNotIn("claude-gone-1", frappe.as_json(refused["errors"]))

	def test_with_only_my_models_a_new_chat_starts_on_my_key(self):
		self.add_key(self.dispatcher)
		with patch.object(
			chat, "_picker", return_value=([], [], set())
		):  # their roles allow no company model
			now = chat.state()
			self.assertTrue(now["ready"], now["reason"])
			self.assertEqual((now["default"], now["company_default"]), (FABLE, None))
			with patch("vecto.services.chat.frappe.enqueue"):
				sent = chat.send("Where is L-00042?", dry_run=False)
			self.assertTrue(sent["ok"], sent["errors"])

	def test_my_defaults_say_role_default_until_i_pick_one(self):
		self.add_key(self.dispatcher)
		defaults = ai_keys.mine()["defaults"]
		self.assertEqual(defaults["default_model"], None)
		self.assertEqual(defaults["role_default"], chat.state()["company_default"])
		ai_keys.save_defaults(FABLE, dry_run=False)
		self.assertEqual(ai_keys.mine()["defaults"]["default_model"], FABLE)

	# --- the admin's switch -------------------------------------------------------------------------------------

	def test_turning_personal_keys_on_names_where_chats_go(self):
		frappe.db.set_single_value("TMS Settings", "personal_keys_on", 0)
		frappe.set_user(self.dispatcher)
		refused = ai_models.save_personal_keys({"on": 1})
		self.assertEqual(refused["errors"][0]["code"], "NOT_PERMITTED")
		frappe.set_user(self.admin)
		shown = ai_models.save_personal_keys({"on": 1, "roles": ["Dispatcher", "TMS Finance"]})
		self.assertTrue(shown["ok"], shown["errors"])
		self.assertTrue(any("api.anthropic.com" in n for n in shown["preview"]["notifications"]))
		self.assertFalse(frappe.db.get_single_value("TMS Settings", "personal_keys_on"))
		self.assertEqual(ai_models.save_personal_keys({"bad": 1})["errors"][0]["code"], "FIELD_NOT_EDITABLE")
		self.assertEqual(
			ai_models.save_personal_keys({"on_failure": "x"})["errors"][0]["code"], "INVALID_VALUE"
		)
		done = ai_models.save_personal_keys({"on": 1, "roles": ["Dispatcher", "TMS Finance"]}, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertTrue(frappe.db.get_single_value("TMS Settings", "personal_keys_on"))
		self.assertEqual(ai_keys.key_roles(), ["Dispatcher", "TMS Finance"])
		self.assertEqual(ai_models.overview()["personal"]["roles"], ["Dispatcher", "TMS Finance"])
