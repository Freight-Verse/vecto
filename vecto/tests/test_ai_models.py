# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Settings → AI Models (brief 0050 part 1): connecting a provider, testing its key, choosing models and who uses them.
No network: `requests.get` and `llm.list_models` are faked."""

import json
from unittest.mock import Mock, patch

import frappe
import requests
from frappe.tests.utils import FrappeTestCase

from vecto.exceptions import VectoError
from vecto.integrations import llm
from vecto.services import ai_models
from vecto.tests.test_roles import user_with

KEY = "sk-ant-_test-connect-key-1234"
NEW_KEY = "sk-ant-_test-new-key-5678"
FOUND = [
	{"model_id": "claude-opus-5-5", "title": "Claude Opus 5.5"},
	{"model_id": "claude-sonnet-5-5", "title": "Claude Sonnet 5.5"},
	{"model_id": "claude-haiku-5-5", "title": "Claude Haiku 5.5"},
]


class FakeResponse:
	def __init__(self, status=200, body=None, raw=None):
		self.status_code = status
		self._body = raw if raw is not None else json.dumps(body or {}).encode()

	def __enter__(self):
		return self

	def __exit__(self, *a):
		return False

	def iter_content(self, size):
		yield self._body


class TestListModels(FrappeTestCase):
	def test_anthropic_sends_its_key_to_anthropic_only_without_redirects(self):
		body = {"data": [{"id": "claude-opus-5-5", "display_name": "Claude Opus 5.5"}]}
		with patch("requests.get", return_value=FakeResponse(body=body)) as get:
			found = llm.list_models("anthropic", KEY)
		self.assertEqual(found, [{"model_id": "claude-opus-5-5", "title": "Claude Opus 5.5"}])
		url, kw = get.call_args.args[0], get.call_args.kwargs
		self.assertTrue(url.startswith("https://api.anthropic.com/v1/models"))
		self.assertEqual(kw["headers"]["x-api-key"], KEY)
		self.assertFalse(kw["allow_redirects"])
		self.assertEqual(kw["timeout"], llm.LIST_TIMEOUT_SECONDS)

	def test_openai_leaves_out_models_that_dont_chat(self):
		body = {"data": [{"id": "gpt-6.2-sol"}, {"id": "text-embedding-3-large"}, {"id": "whisper-1"}]}
		with patch("requests.get", return_value=FakeResponse(body=body)) as get:
			found = llm.list_models("openai", "sk-openai")
		self.assertEqual([m["model_id"] for m in found], ["gpt-6.2-sol"])
		self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Bearer sk-openai")

	def test_each_problem_has_its_code_and_never_the_key(self):
		cases = [
			(FakeResponse(401), "AI_AUTH"),
			(FakeResponse(429), "AI_RATE_LIMIT"),
			(FakeResponse(302), "AI_NOT_OPENAI"),
			(FakeResponse(500), "AI_FAILED"),
			(FakeResponse(raw=b"<html>hello</html>"), "AI_NOT_OPENAI"),
			(FakeResponse(body={"models": []}), "AI_NOT_OPENAI"),
			(FakeResponse(body={"data": {"error": "invalid key"}}), "AI_NOT_OPENAI"),
			(requests.Timeout(f"timed out {KEY}"), "AI_UNREACHABLE"),
			(requests.ConnectionError(f"no route {KEY}"), "AI_UNREACHABLE"),
		]
		for answer, code in cases:
			kw = {"side_effect": answer} if isinstance(answer, Exception) else {"return_value": answer}
			with patch("requests.get", **kw), self.assertRaises(VectoError) as e:
				llm.list_models("anthropic", KEY)
			self.assertEqual(e.exception.code, code, answer)
			self.assertNotIn(KEY, f"{e.exception.message} {e.exception.hint}")

	def test_a_compatible_server_needs_an_https_address_without_credentials(self):
		for url in (
			"http://llm.example.com/v1",
			"https://user:pass@llm.example.com/v1",
			"https://llm.example.com/v1?key=1",
			"llm.example.com",
			"https://llm.example.com:port/v1",
			"",
		):
			with patch("requests.get") as get, self.assertRaises(VectoError) as e:
				llm.list_models("custom_openai", None, url)
			self.assertEqual(e.exception.code, "INVALID_BASE_URL", url)
			get.assert_not_called()
		with patch("requests.get", return_value=FakeResponse(body={"data": [{"id": "m1"}]})) as get:
			llm.list_models("custom_openai", None, "https://llm.example.com/v1/")
		self.assertEqual(get.call_args.args[0], "https://llm.example.com/v1/models")
		self.assertNotIn("Authorization", get.call_args.kwargs["headers"])  # no key: none sent

	def test_a_compatible_server_with_no_model_list_says_so(self):
		with patch("requests.get", return_value=FakeResponse(404)), self.assertRaises(VectoError) as e:
			llm.list_models("custom_openai", None, "https://llm.example.com/v1")
		self.assertEqual(e.exception.code, "AI_NO_MODEL_LIST")

	def test_a_problem_never_shows_the_base_urls_path(self):
		for answer in (FakeResponse(401), FakeResponse(404), FakeResponse(raw=b"<html/>")):
			with patch("requests.get", return_value=answer), self.assertRaises(VectoError) as e:
				llm.list_models("custom_openai", None, "https://gw.example.com/t0ken-abc/v1")
			self.assertNotIn("t0ken-abc", f"{e.exception.message} {e.exception.hint}")
			self.assertIn("gw.example.com/…", e.exception.message)

	def test_a_hosted_provider_needs_a_key(self):
		with patch("requests.get") as get, self.assertRaises(VectoError) as e:
			llm.list_models("openai", None)
		self.assertEqual(e.exception.code, "AI_AUTH")
		get.assert_not_called()


class TestAIModels(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.admin = user_with("TMS Admin")
		cls.dispatcher = user_with("Dispatcher")

	def setUp(self):
		frappe.set_user(self.admin)
		# Tests turn chat on and change what it agreed to: put the site's own values back.
		chat_was = frappe.db.get_singles_dict("TMS Settings")
		self.addCleanup(
			frappe.db.set_single_value,
			"TMS Settings",
			{f: chat_was.get(f) for f in ("chat_sends_data", "chat_consent", "chat_model")},
		)
		frappe.db.set_single_value(
			"TMS Settings", "chat_sends_data", 0
		)  # a test that needs chat on turns it on
		self.saved = {
			name: frappe.get_doc("Flow Provider", name).as_dict()
			for name in ("anthropic", ai_models.provider_name("openai_compatible"))
			if frappe.db.exists("Flow Provider", name)
		}

	def tearDown(self):
		frappe.set_user("Administrator")

	def connect(self, dry_run=False, **kw):
		args = {"api_key": KEY, "models": FOUND[:2], "default_model": None, **kw}
		kind = args.pop("kind", "anthropic")
		if not isinstance(
			llm.list_models, Mock
		):  # the provider accepts the key, unless a test says otherwise
			with patch("vecto.integrations.llm.list_models", return_value=[]):
				return self.connect(dry_run=dry_run, kind=kind, **args)
		if not dry_run and "version" not in args:
			# As the screen does: Confirm sends back what the preview saw.
			shown = ai_models.connect(kind, dry_run=True, **args)
			args["version"] = shown.get("version")
			args.setdefault("destinations", shown.get("destinations"))
		return ai_models.connect(kind, dry_run=dry_run, **args)

	def save_model(self, name, values, **kw):
		shown = ai_models.save_model(name, values, **kw)
		return ai_models.save_model(
			name, values, defaults_from=shown.get("defaults_from"), dry_run=False, **kw
		)

	def remove_models_of(self, provider, *model_ids):
		frappe.set_user("Administrator")
		for model_id in model_ids:
			name = self.flow_model(model_id, provider)
			if name:
				frappe.db.delete("Vecto AI Model", {"flow_model": name})
				frappe.delete_doc("Flow Model", name, force=True)

	def remove_models(self, *model_ids):
		frappe.set_user("Administrator")
		for model_id in model_ids:
			name = self.flow_model(model_id)
			if name:
				frappe.db.delete("Vecto AI Model", {"flow_model": name})
				frappe.delete_doc("Flow Model", name, force=True)

	def clear_roles(self, flow_model):
		doc = frappe.get_doc("Flow Model", flow_model)
		doc.set("roles", [])
		doc.enabled = 1
		doc.save(ignore_permissions=True)

	def flow_model(self, model_id, provider="anthropic"):
		return frappe.db.get_value("Flow Model", {"provider": provider, "model_id": f"{provider}/{model_id}"})

	# --- who -------------------------------------------------------------------------------------------------------

	def test_only_tms_admins_connect_or_see_ai_models(self):
		frappe.set_user(self.dispatcher)
		with self.assertRaises(VectoError):
			ai_models.overview()
		for result in (
			self.connect(dry_run=True),
			ai_models.test_provider("anthropic", api_key=KEY),
			ai_models.save_model("anything", {"tag": "Fast"}),
			ai_models.save_defaults({"chat_let_choose": 0}),
			ai_models.set_provider_key("anthropic", api_key=KEY),
			ai_models.fetch_models("anthropic"),
		):
			self.assertEqual(result["errors"][0]["code"], "NOT_PERMITTED")

	# --- testing -----------------------------------------------------------------------------------------------------

	def test_testing_lists_the_models_and_saves_nothing(self):
		before = frappe.db.count("Flow Model")
		with patch("vecto.integrations.llm.list_models", return_value=FOUND) as listed:
			result = ai_models.test_provider("anthropic", api_key=KEY)
		self.assertTrue(result["ok"], result["errors"])
		self.assertEqual(listed.call_args.args, ("anthropic", KEY, None))
		self.assertEqual([m["tag"] for m in result["models"]], ["Best", "Balanced", "Fast"])
		self.assertTrue(all(m["tools"] for m in result["models"]))
		self.assertEqual(frappe.db.count("Flow Model"), before)

	def test_a_refused_key_is_a_problem_not_an_exception(self):
		error = VectoError("AI_AUTH", "Anthropic refused the key.", "Check the key.")
		with patch("vecto.integrations.llm.list_models", side_effect=error):
			result = ai_models.test_provider("anthropic", api_key="bad")
		self.assertEqual(result["errors"][0]["code"], "AI_AUTH")

	def test_a_saved_key_never_goes_to_a_new_address(self):
		kind = "openai_compatible"
		with patch("vecto.integrations.llm.list_models", return_value=[{"model_id": "m1", "title": "m1"}]):
			ok = self.connect(kind=kind, base_url="https://one.example.com/v1", models=["m1"])
		self.assertTrue(ok["ok"], ok["errors"])
		with patch("vecto.integrations.llm.list_models", return_value=[]) as listed:
			ai_models.test_provider(kind, base_url="https://one.example.com/v1")
			self.assertEqual(listed.call_args.args[1], KEY)  # its own address: the saved key
			ai_models.test_provider(kind, base_url="https://two.example.com/v1")
			self.assertIsNone(listed.call_args.args[1])  # another address: no key
		moved = self.connect(kind=kind, api_key=None, base_url="https://two.example.com/v1", models=["m1"])
		self.assertTrue(moved["ok"], moved["errors"])
		provider = frappe.get_doc("Flow Provider", ai_models.provider_name(kind))
		self.assertFalse(provider.get_password("api_key", raise_exception=False))
		self.assertIn("Cleared", json.dumps(moved["preview"]))

	def test_typed_model_ids_dont_hide_a_server_that_isnt_openai_style(self):
		error = VectoError("AI_NOT_OPENAI", "That isn't an OpenAI-style server.")
		with patch("vecto.integrations.llm.list_models", side_effect=error):
			result = ai_models.test_provider(
				"openai_compatible", base_url="https://www.example.com", model_ids="m1"
			)
		self.assertFalse(result["ok"])
		self.assertEqual(result["errors"][0]["code"], "AI_NOT_OPENAI")

	def test_typed_model_ids_work_without_a_model_list(self):
		error = VectoError("AI_NO_MODEL_LIST", "No /models list.")
		with patch("vecto.integrations.llm.list_models", side_effect=error):
			result = ai_models.test_provider(
				"openai_compatible", base_url="https://llm.example.com/v1", model_ids="m1, m2"
			)
		self.assertTrue(result["ok"], result["errors"])
		self.assertEqual([m["model_id"] for m in result["models"]], ["m1", "m2"])
		self.assertIsNone(result["models"][0]["tools"])

	# --- connecting ------------------------------------------------------------------------------------------------

	def test_a_dry_run_previews_and_writes_nothing(self):
		before = (frappe.db.count("Flow Model"), frappe.db.count("Vecto AI Model"))
		# A model Vecto doesn't have yet, so turning it on is in the preview whatever earlier tests left on.
		models = [*FOUND[:2], {"model_id": "test-dry-1", "title": "Dry"}]
		result = self.connect(dry_run=True, models=models, default_model="claude-sonnet-5-5")
		self.assertTrue(result["ok"], result["errors"])
		self.assertEqual((frappe.db.count("Flow Model"), frappe.db.count("Vecto AI Model")), before)
		fields = {c["field"] for c in result["preview"]["changes"]}
		self.assertTrue({"provider", "enabled", "chat_model"} <= fields)
		self.assertNotIn(KEY, json.dumps(result))
		self.assertTrue(any("Only TMS Admins" in n for n in result["preview"]["notifications"]))

	def test_connecting_saves_the_provider_its_models_and_their_vecto_rows(self):
		result = self.connect(default_model="claude-sonnet-5-5")
		self.assertTrue(result["ok"], result["errors"])
		provider = frappe.get_doc("Flow Provider", "anthropic")
		self.assertEqual(provider.get_password("api_key"), KEY)
		self.assertTrue(provider.enabled)
		sonnet = self.flow_model("claude-sonnet-5-5")
		self.assertTrue(sonnet)
		self.assertEqual(frappe.db.get_value("Flow Model", sonnet, "enabled"), 1)
		self.assertFalse(frappe.get_doc("Flow Model", sonnet).roles)  # TMS Admins only until roles are added
		row = frappe.get_doc("Vecto AI Model", {"flow_model": sonnet})
		self.assertEqual(row.tag, "Balanced")
		self.assertEqual(frappe.db.get_single_value("TMS Settings", "chat_model"), sonnet)
		again = self.connect()  # the same models again: no second copy
		self.assertTrue(again["ok"], again["errors"])
		self.assertEqual(frappe.db.count("Flow Model", {"model_id": "anthropic/claude-sonnet-5-5"}), 1)

	def test_the_overview_shows_a_key_only_by_its_last_four(self):
		self.connect()
		data = ai_models.overview()
		card = next(p for p in data["providers"] if p["kind"] == "anthropic")
		self.assertEqual((card["state"], card["key_set"], card["key_last4"]), ("connected", True, KEY[-4:]))
		self.assertNotIn(KEY, json.dumps(data, default=str))
		self.assertIn(self.flow_model("claude-opus-5-5"), {m["name"] for m in data["models"]})

	def test_connecting_needs_a_key_and_models(self):
		from frappe.utils.password import delete_all_passwords_for

		delete_all_passwords_for("Flow Provider", "anthropic")
		self.assertEqual(self.connect(api_key="", dry_run=True)["errors"][0]["code"], "NO_KEY")
		self.assertEqual(self.connect(models=[], dry_run=True)["errors"][0]["code"], "INVALID_VALUE")
		wrong = self.connect(default_model="claude-haiku-5-5", dry_run=True)
		self.assertEqual(wrong["errors"][0]["field"], "default_model")
		bad = self.connect(kind="openai_compatible", base_url="http://llm.example.com", dry_run=True)
		self.assertEqual(bad["errors"][0]["code"], "INVALID_BASE_URL")

	def test_with_chat_on_a_new_providers_models_can_chat(self):
		from vecto.services import chat

		self.connect(default_model="claude-sonnet-5-5")
		sonnet = self.flow_model("claude-sonnet-5-5")
		frappe.db.set_single_value("TMS Settings", {"chat_sends_data": 1, "chat_consent": json.dumps([])})
		args = {
			"kind": "openai_compatible",
			"api_key": "k",
			"base_url": "https://llm.example.com/v1",
			"models": ["m1"],
		}
		shown = self.connect(dry_run=True, **args)
		self.assertEqual(len(shown["destinations"]), 1)
		unpinned = self.connect(destinations=None, **args)
		self.assertEqual(
			unpinned["errors"][0]["code"], "DESTINATIONS_CHANGED"
		)  # Confirm names what it agrees to
		result = self.connect(destinations=shown["destinations"], **args)
		self.assertTrue(result["ok"], result["errors"])
		agreed = set(json.loads(frappe.db.get_single_value("TMS Settings", "chat_consent")))
		m1 = self.flow_model("m1", ai_models.provider_name("openai_compatible"))
		self.assertIn(llm.describe(m1)["destination"], agreed)
		self.assertNotIn(llm.describe(sonnet)["destination"], agreed)  # only what this connect named
		self.assertIn(m1, {m["name"] for m in chat.models_for()})

	def test_the_preview_names_where_each_model_sends_chats(self):
		# A Flow Model may route to an endpoint of its own; the agreement covers it only because the preview says so.
		frappe.db.set_single_value("TMS Settings", {"chat_sends_data": 1, "chat_consent": json.dumps([])})
		own = {"provider": "anthropic", "endpoint": "https://own.example.com/…", "destination": "fp-own"}
		with (
			patch("vecto.integrations.llm.model_ready", return_value=True),
			patch("vecto.integrations.llm.describe", return_value=own),
		):
			result = self.connect(dry_run=True)
		self.assertTrue(result["ok"], result["errors"])
		notes = result["preview"]["notifications"]
		self.assertEqual(sum("https://own.example.com/…" in n for n in notes), 1, notes)

	def test_reconnecting_a_model_says_who_can_already_use_it(self):
		self.connect(models=FOUND[:1])
		opus = self.flow_model("claude-opus-5-5")
		doc = frappe.get_doc("Flow Model", opus)
		doc.set("roles", [{"role": "Dispatcher"}])
		doc.enabled = 0
		doc.save(ignore_permissions=True)
		self.addCleanup(self.clear_roles, opus)
		result = self.connect(dry_run=True, models=FOUND[:1])
		notes = " ".join(result["preview"]["notifications"])
		self.assertIn("keeps who can use it: Dispatcher", notes)
		self.assertNotIn("Only TMS Admins", notes)

	def test_a_gateway_path_is_never_shown_but_still_matched_whole(self):
		kind = "openai_compatible"
		url = "https://gw.example.com/t0ken-abc/v1"
		with patch("vecto.integrations.llm.list_models", return_value=[{"model_id": "m1", "title": "m1"}]):
			done = self.connect(kind=kind, base_url=url, models=["m1"])
		self.assertTrue(done["ok"], done["errors"])
		self.assertNotIn("t0ken-abc", json.dumps(done["preview"]))
		card = next(p for p in ai_models.overview()["providers"] if p["kind"] == kind)
		self.assertEqual(card["base_url"], "https://gw.example.com/…")
		with patch("vecto.integrations.llm.list_models", return_value=[]) as listed:
			ai_models.test_provider(kind, base_url=url)
			self.assertEqual(listed.call_args.args[1], KEY)  # the same address: its saved key
			ai_models.test_provider(kind, base_url="https://gw.example.com/other/v1")
			self.assertIsNone(listed.call_args.args[1])  # same host, another path: no key

	def test_anthropic_with_its_own_base_url_is_left_to_frappe(self):
		self.connect()
		frappe.db.set_value("Flow Provider", "anthropic", "base_url", "https://gw.example.com/x")
		self.addCleanup(frappe.db.set_value, "Flow Provider", "anthropic", "base_url", None)
		card = next(p for p in ai_models.overview()["providers"] if p["kind"] == "anthropic")
		self.assertEqual(card["state"], "elsewhere")
		with patch("vecto.integrations.llm.list_models") as listed:
			for result in (
				ai_models.test_provider("anthropic"),
				ai_models.fetch_models("anthropic"),
				ai_models.set_provider_key("anthropic", api_key=NEW_KEY),
				self.connect(dry_run=True, api_key=None),
			):
				self.assertEqual(result["errors"][0]["code"], "MANAGED_ELSEWHERE")
		listed.assert_not_called()  # its saved key never goes to Anthropic's public address

	# --- a model ----------------------------------------------------------------------------------------------------

	def test_saving_a_model_previews_then_changes_who_can_use_it(self):
		self.connect()
		opus = self.flow_model("claude-opus-5-5")
		values = {"display_name": "Opus", "roles": ["Dispatcher"], "note": "Hard problems"}
		preview = ai_models.save_model(opus, values, dry_run=True)
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertFalse(frappe.get_doc("Flow Model", opus).roles)
		done = self.save_model(opus, values)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual([r.role for r in frappe.get_doc("Flow Model", opus).roles], ["Dispatcher"])
		self.assertEqual(frappe.db.get_value("Vecto AI Model", {"flow_model": opus}, "display_name"), "Opus")
		self.assertEqual(ai_models.save_model(opus, values)["errors"][0]["code"], "NO_CHANGE")

	def test_a_role_moves_its_default_from_another_model(self):
		self.connect()
		opus, sonnet = self.flow_model("claude-opus-5-5"), self.flow_model("claude-sonnet-5-5")
		self.addCleanup(self.clear_roles, opus)
		self.addCleanup(self.clear_roles, sonnet)
		both = {"roles": ["Dispatcher"], "default_for": ["Dispatcher"]}
		self.assertTrue(self.save_model(opus, both)["ok"])
		moved = self.save_model(sonnet, both)
		self.assertTrue(moved["ok"], moved["errors"])
		self.assertTrue(any("no longer the default" in n for n in moved["preview"]["notifications"]))
		self.assertFalse(frappe.get_doc("Vecto AI Model", {"flow_model": opus}).default_for)

	def test_a_role_cant_default_to_a_model_it_cant_use(self):
		self.connect()
		sonnet = self.flow_model("claude-sonnet-5-5")
		self.addCleanup(self.clear_roles, sonnet)
		self.assertTrue(self.save_model(sonnet, {"roles": ["TMS Finance"]})["ok"])
		refused = ai_models.save_model(sonnet, {"default_for": ["Dispatcher"]})
		self.assertEqual(refused["errors"][0]["code"], "INVALID_VALUE")
		self.assertEqual(refused["errors"][0]["field"], "default_for")
		allowed = ai_models.save_model(sonnet, {"roles": ["Desk User"], "default_for": ["Dispatcher"]})
		self.assertTrue(allowed["ok"], allowed["errors"])  # All Roles includes them

	def test_a_saved_compatible_server_is_tested_at_its_saved_address(self):
		kind = "openai_compatible"
		url = "https://gw2.example.com/p4th/v1"
		with patch("vecto.integrations.llm.list_models", return_value=[{"model_id": "m1", "title": "m1"}]):
			self.assertTrue(self.connect(kind=kind, base_url=url, models=["m1"])["ok"])
		with patch("vecto.integrations.llm.list_models", return_value=[]) as listed:
			ai_models.test_provider(kind)  # no address: the saved one, with its key
		self.assertEqual(listed.call_args.args[1:], (KEY, url))

	def test_a_placeholder_key_is_refused_and_never_keeps_the_old_one(self):
		kind = "openai_compatible"
		with patch("vecto.integrations.llm.list_models", return_value=[{"model_id": "m1", "title": "m1"}]):
			self.assertTrue(
				self.connect(kind=kind, base_url="https://k1.example.com/v1", models=["m1"])["ok"]
			)
		moved = self.connect(
			kind=kind, api_key="********", base_url="https://k2.example.com/v1", models=["m1"]
		)
		self.assertEqual(moved["errors"][0]["code"], "INVALID_VALUE")
		self.assertEqual(moved["errors"][0]["field"], "api_key")
		self.assertEqual(
			ai_models.set_provider_key(kind, api_key="****")["errors"][0]["code"], "INVALID_VALUE"
		)
		provider = frappe.get_doc("Flow Provider", ai_models.provider_name(kind))
		self.assertEqual(provider.base_url, "https://k1.example.com/v1")

	def test_reconnecting_keeps_a_models_tag_unless_changed_and_shows_a_change(self):
		self.connect()
		opus = self.flow_model("claude-opus-5-5")
		self.addCleanup(frappe.db.set_value, "Vecto AI Model", {"flow_model": opus}, "tag", "Best")
		frappe.db.set_value("Vecto AI Model", {"flow_model": opus}, "tag", "Fast")
		with patch("vecto.integrations.llm.list_models", return_value=FOUND[:1]):
			tested = ai_models.test_provider("anthropic", api_key=KEY)
		self.assertEqual(tested["models"][0]["tag"], "Fast")  # its own tag, not a guess
		changed = self.connect(dry_run=True, models=[{**FOUND[0], "tag": "Balanced"}])
		tags = [c for c in changed["preview"]["changes"] if c["field"] == "tag"]
		self.assertEqual([(c["from"], c["to"]) for c in tags], [("Fast", "Balanced")])

	def test_moving_a_provider_is_refused_while_a_model_has_its_own_key(self):
		kind = "openai_compatible"
		name = ai_models.provider_name(kind)
		with patch(
			"vecto.integrations.llm.list_models", return_value=[{"model_id": "own-key", "title": "own"}]
		):
			self.assertTrue(
				self.connect(kind=kind, base_url="https://mk1.example.com/v1", models=["own-key"])["ok"]
			)
		model = self.flow_model("own-key", name)
		doc = frappe.get_doc("Flow Model", model)
		doc.api_key = "_test-model-own-key"
		doc.save(ignore_permissions=True)
		self.addCleanup(self.remove_models_of, name, "own-key")
		moved = self.connect(
			kind=kind, api_key="k2", base_url="https://mk2.example.com/v1", models=["own-key"]
		)
		self.assertEqual(moved["errors"][0]["code"], "MODEL_KEY")
		self.assertEqual(moved["errors"][0]["field"], "base_url")
		self.assertEqual(frappe.db.get_value("Flow Provider", name, "base_url"), "https://mk1.example.com/v1")

	def test_ids_flow_cant_hold_are_left_out_not_failing_the_rest(self):
		self.connect()
		listed = [
			*FOUND[:2],
			{"model_id": "bad id@1", "title": "Bad"},
			{"model_id": "test-ok-1", "title": "OK"},
		]
		self.addCleanup(self.remove_models, "test-ok-1")
		with patch("vecto.integrations.llm.list_models", return_value=listed):
			tested = ai_models.test_provider("anthropic", api_key=KEY)
			fetched = ai_models.fetch_models("anthropic", model_ids=["test-ok-1"], dry_run=False)
		self.assertEqual(tested["skipped"], ["bad id@1"])
		self.assertNotIn("bad id@1", [m["model_id"] for m in tested["models"]])
		self.assertTrue(fetched["ok"], fetched["errors"])
		self.assertEqual(fetched["model_ids"], ["test-ok-1"])
		self.assertTrue(any("bad id@1" in n for n in fetched["preview"]["notifications"]))

	def test_a_model_with_no_provider_link_is_still_the_providers(self):
		self.connect()
		frappe.set_user("Administrator")
		doc = frappe.get_doc(
			{
				"doctype": "Flow Model",
				"title": "_Test Unlinked",
				"model_id": "anthropic/test-unlinked-1",
				"enabled": 0,
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "Flow Model", doc.name, force=True)
		self.assertFalse(doc.provider)
		frappe.set_user(self.admin)
		with patch(
			"vecto.integrations.llm.list_models", return_value=[{"model_id": "test-unlinked-1", "title": "x"}]
		):
			tested = ai_models.test_provider("anthropic", api_key=KEY)
		self.assertTrue(tested["models"][0]["known"])
		before = frappe.db.count("Flow Model")
		done = self.connect(models=[{"model_id": "test-unlinked-1"}])
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(frappe.db.count("Flow Model"), before)  # reused, not a second one
		frappe.db.delete("Vecto AI Model", {"flow_model": doc.name})

	def test_no_tag_chosen_stays_no_tag(self):
		with patch("vecto.integrations.llm.list_models", return_value=[]):
			done = self.connect(models=[{"model_id": "test-no-tag-1", "title": "x", "tag": ""}])
		self.addCleanup(self.remove_models, "test-no-tag-1")
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(
			frappe.db.get_value("Vecto AI Model", {"flow_model": self.flow_model("test-no-tag-1")}, "tag")
			or "",
			"",
		)

	def test_moving_a_provider_turns_off_the_models_left_out(self):
		kind = "openai_compatible"
		name = ai_models.provider_name(kind)
		self.addCleanup(self.remove_models_of, name, "mv-a", "mv-b")
		with patch("vecto.integrations.llm.list_models", return_value=[]):
			self.assertTrue(
				self.connect(kind=kind, base_url="https://mv1.example.com/v1", models=["mv-a", "mv-b"])["ok"]
			)
		moved = self.connect(kind=kind, api_key="k3", base_url="https://mv2.example.com/v1", models=["mv-a"])
		self.assertTrue(moved["ok"], moved["errors"])
		self.assertEqual(frappe.db.get_value("Flow Model", self.flow_model("mv-b", name), "enabled"), 0)
		self.assertEqual(frappe.db.get_value("Flow Model", self.flow_model("mv-a", name), "enabled"), 1)
		self.assertIn("new address", json.dumps(moved["preview"]))

	def test_a_stale_screen_cant_save_a_model(self):
		self.connect()
		opus = self.flow_model("claude-opus-5-5")
		version = next(m["version"] for m in ai_models.overview()["models"] if m["name"] == opus)
		self.assertTrue(self.save_model(opus, {"tag": "Fast"}, version=version)["ok"])
		stale = ai_models.save_model(opus, {"tag": "Best"}, version=version)
		self.assertEqual(stale["errors"][0]["code"], "RECORD_CHANGED")

	def test_bad_model_values_are_refused(self):
		self.connect()
		opus = self.flow_model("claude-opus-5-5")
		for values, code in (
			({"model_id": "x"}, "FIELD_NOT_EDITABLE"),
			({"tag": "Cheap"}, "INVALID_VALUE"),
			({"roles": ["No Such Role"]}, "INVALID_VALUE"),
			({"roles": "Dispatcher"}, "INVALID_VALUE"),
		):
			self.assertEqual(ai_models.save_model(opus, values)["errors"][0]["code"], code, values)
		self.assertEqual(ai_models.save_model("nope", {"tag": "Fast"})["errors"][0]["code"], "NOT_FOUND")

	# --- defaults, keys, fetching ----------------------------------------------------------------------------------

	def test_chat_defaults_change_only_their_fields(self):
		modified = str(frappe.db.get_single_value("TMS Settings", "modified"))
		bad = ai_models.save_defaults({"chat_sends_data": 1}, modified=modified)
		self.assertEqual(bad["errors"][0]["code"], "FIELD_NOT_EDITABLE")
		bad = ai_models.save_defaults({"chat_on_failure": "Retry Forever"}, modified=modified)
		self.assertEqual(bad["errors"][0]["code"], "INVALID_VALUE")
		before = frappe.db.get_single_value("TMS Settings", "chat_on_failure") or "Show the Problem"
		after = "Try the Next Model" if before == "Show the Problem" else "Show the Problem"
		ok = ai_models.save_defaults({"chat_on_failure": after}, modified=modified, dry_run=False)
		self.assertTrue(ok["ok"], ok["errors"])
		self.assertEqual(frappe.db.get_single_value("TMS Settings", "chat_on_failure"), after)

	def test_a_refused_replacement_key_never_replaces_the_working_one(self):
		self.connect()
		error = VectoError("AI_AUTH", "Anthropic refused the key.", "Check the key.")
		with patch("vecto.integrations.llm.list_models", side_effect=error) as listed:
			refused = ai_models.set_provider_key("anthropic", api_key="sk-mistyped-0000")
		self.assertEqual(refused["errors"][0]["code"], "AI_AUTH")
		self.assertEqual(listed.call_args.args[1], "sk-mistyped-0000")
		self.assertEqual(frappe.get_doc("Flow Provider", "anthropic").get_password("api_key"), KEY)

	def test_connect_never_saves_a_key_the_provider_refuses(self):
		self.connect()
		error = VectoError("AI_AUTH", "Anthropic refused the key.", "Check the key.")
		with patch("vecto.integrations.llm.list_models", side_effect=error):
			refused = self.connect(api_key="sk-mistyped-0000")
		self.assertEqual(refused["errors"][0]["code"], "AI_AUTH")
		self.assertEqual(frappe.get_doc("Flow Provider", "anthropic").get_password("api_key"), KEY)

	def test_connect_confirms_against_the_models_its_preview_saw(self):
		self.connect()
		opus = self.flow_model("claude-opus-5-5")
		self.addCleanup(self.clear_roles, opus)
		with patch("vecto.integrations.llm.list_models", return_value=[]):
			shown = ai_models.connect("anthropic", api_key=KEY, models=FOUND[:1], dry_run=True)
			self.assertTrue(
				self.save_model(opus, {"roles": ["TMS Finance"]})["ok"]
			)  # another admin, meanwhile
			stale = ai_models.connect(
				"anthropic", api_key=KEY, models=FOUND[:1], version=shown["version"], dry_run=False
			)
		self.assertEqual(stale["errors"][0]["code"], "RECORD_CHANGED")

	def test_connect_confirms_against_the_company_default_its_preview_saw(self):
		self.connect()
		self.enterContext(patch("vecto.integrations.llm.list_models", return_value=[]))
		args = {"api_key": KEY, "models": FOUND[:2], "default_model": "claude-sonnet-5-5"}
		shown = ai_models.connect("anthropic", dry_run=True, **args)
		opus, sonnet = self.flow_model("claude-opus-5-5"), self.flow_model("claude-sonnet-5-5")
		now = frappe.db.get_single_value("TMS Settings", "chat_model")
		frappe.db.set_single_value("TMS Settings", "chat_model", sonnet if now == opus else opus)  # meanwhile
		stale = ai_models.connect("anthropic", version=shown["version"], dry_run=False, **args)
		self.assertEqual(stale["errors"][0]["code"], "RECORD_CHANGED")

	def test_connect_confirms_against_the_provider_its_preview_saw(self):
		self.connect()
		self.enterContext(patch("vecto.integrations.llm.list_models", return_value=[]))
		shown = ai_models.connect("anthropic", api_key=NEW_KEY, models=FOUND[:1], dry_run=True)
		frappe.db.set_value("Flow Provider", "anthropic", "enabled", 1, update_modified=True)  # another admin
		stale = ai_models.connect(
			"anthropic", api_key=NEW_KEY, models=FOUND[:1], version=shown["version"], dry_run=False
		)
		self.assertEqual(stale["errors"][0]["code"], "RECORD_CHANGED")
		self.assertEqual(frappe.get_doc("Flow Provider", "anthropic").get_password("api_key"), KEY)

	def test_a_default_moves_only_from_the_model_the_preview_named(self):
		self.connect(models=FOUND)
		opus, sonnet, haiku = (self.flow_model(m["model_id"]) for m in FOUND)
		self.addCleanup(self.remove_models, "claude-haiku-5-5")
		for m in (opus, sonnet, haiku):
			self.addCleanup(self.clear_roles, m)
		everyone = {"roles": ["Desk User"]}
		for m in (opus, sonnet, haiku):
			self.assertTrue(self.save_model(m, everyone)["ok"])
		self.assertTrue(self.save_model(sonnet, {"default_for": ["Dispatcher"]})["ok"])
		shown = ai_models.save_model(opus, {"default_for": ["Dispatcher"]})  # names Sonnet
		self.assertTrue(
			self.save_model(haiku, {"default_for": ["Dispatcher"]})["ok"]
		)  # another admin, meanwhile
		stale = ai_models.save_model(
			opus, {"default_for": ["Dispatcher"]}, defaults_from=shown["defaults_from"], dry_run=False
		)
		self.assertEqual(stale["errors"][0]["code"], "RECORD_CHANGED")
		row = frappe.get_doc("Vecto AI Model", {"flow_model": haiku})
		self.assertEqual([r.role for r in row.default_for], ["Dispatcher"])
		frappe.db.delete(
			"Has Role", {"parenttype": "Vecto AI Model", "parentfield": "default_for", "role": "Dispatcher"}
		)

	def test_replacing_a_key_and_turning_a_provider_off(self):
		self.connect()
		self.enterContext(patch("vecto.integrations.llm.list_models", return_value=[]))
		shown = ai_models.set_provider_key("anthropic", api_key=NEW_KEY)
		unpinned = ai_models.set_provider_key("anthropic", api_key=NEW_KEY, dry_run=False)
		self.assertEqual(unpinned["errors"][0]["code"], "RECORD_CHANGED")  # Confirm names the provider it saw
		frappe.db.set_value(
			"Flow Provider", "anthropic", "enabled", 1, update_modified=True
		)  # changed meanwhile
		stale = ai_models.set_provider_key(
			"anthropic", api_key=NEW_KEY, version=shown["version"], dry_run=False
		)
		self.assertEqual(stale["errors"][0]["code"], "RECORD_CHANGED")
		shown = ai_models.set_provider_key("anthropic", api_key=NEW_KEY)
		replaced = ai_models.set_provider_key(
			"anthropic", api_key=NEW_KEY, version=shown["version"], dry_run=False
		)
		self.assertTrue(replaced["ok"], replaced["errors"])
		self.assertNotIn(NEW_KEY, json.dumps(replaced))
		self.assertEqual(frappe.get_doc("Flow Provider", "anthropic").get_password("api_key"), NEW_KEY)
		version = ai_models.set_provider_key("anthropic", enabled=False)["version"]
		off = ai_models.set_provider_key("anthropic", enabled=False, version=version, dry_run=False)
		self.assertTrue(off["ok"], off["errors"])
		card = next(p for p in ai_models.overview()["providers"] if p["kind"] == "anthropic")
		self.assertEqual(card["state"], "off")
		self.assertEqual(ai_models.set_provider_key("anthropic")["errors"][0]["code"], "NO_CHANGE")

	def test_fetching_adds_new_models_off(self):
		self.connect()
		more = [*FOUND, {"model_id": "claude-fable-5-2", "title": "Claude Fable 5.2"}]
		with patch("vecto.integrations.llm.list_models", return_value=more) as listed:
			unpinned = ai_models.fetch_models("anthropic", dry_run=False)
			self.assertEqual(unpinned["errors"][0]["code"], "MODELS_CHANGED")  # Confirm names what it adds
			shown = ai_models.fetch_models("anthropic")
			result = ai_models.fetch_models("anthropic", model_ids=shown["model_ids"], dry_run=False)
		self.assertTrue(result["ok"], result["errors"])
		self.assertEqual(listed.call_args.args[1], KEY)
		added = {self.flow_model(m) for m in ("claude-haiku-5-5", "claude-fable-5-2")}
		self.assertTrue(all(added))
		self.assertEqual({frappe.db.get_value("Flow Model", m, "enabled") for m in added}, {0})
		with patch("vecto.integrations.llm.list_models", return_value=more):
			self.assertEqual(ai_models.fetch_models("anthropic")["errors"][0]["code"], "NO_CHANGE")

	def test_confirming_a_fetch_adds_only_what_the_preview_showed(self):
		self.connect()
		first = [*FOUND[:2], {"model_id": "test-fetch-a", "title": "_Test Fetch A"}]
		self.addCleanup(self.remove_models, "test-fetch-a", "test-fetch-b")
		with patch("vecto.integrations.llm.list_models", return_value=first):
			shown = ai_models.fetch_models("anthropic")
		self.assertEqual(shown["model_ids"], ["test-fetch-a"])
		later = [*first, {"model_id": "test-fetch-b", "title": "_Test Fetch B"}]
		with patch("vecto.integrations.llm.list_models", return_value=later):
			changed = ai_models.fetch_models("anthropic", model_ids=shown["model_ids"], dry_run=False)
		self.assertEqual(changed["errors"][0]["code"], "MODELS_CHANGED")
		self.assertFalse(self.flow_model("test-fetch-a"))
		with patch("vecto.integrations.llm.list_models", return_value=first):
			done = ai_models.fetch_models("anthropic", model_ids=shown["model_ids"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertTrue(self.flow_model("test-fetch-a"))
		bad = ai_models.fetch_models("anthropic", model_ids="test-fetch-a")
		self.assertEqual(bad["errors"][0]["field"], "model_ids")


class TestAIModelsAudit(FrappeTestCase):
	def test_the_audit_keeps_neither_the_key_nor_the_base_url(self):
		from vecto.mcp import registry

		frappe.set_user("Administrator")
		rows = []

		def capture(method, *a, **kw):
			if method == "vecto.mcp.registry.write_audit":
				rows.append(kw["row"])

		url = "https://llm.example.com/gateway-token-abc/v1"
		with (
			patch.object(registry.frappe, "enqueue", side_effect=capture),
			patch("vecto.integrations.llm.list_models", return_value=[]),
		):
			registry.call_tool(
				"vecto_ai_models_test_provider",
				{"kind": "openai_compatible", "api_key": KEY, "base_url": url},
			)
		self.assertTrue(rows)
		kept = json.dumps(rows, default=str)
		self.assertNotIn(KEY, kept)
		self.assertNotIn("gateway-token-abc", kept)

	def test_the_chat_model_is_never_offered_these_tools(self):
		from vecto.mcp import registry
		from vecto.services import chat

		registry.get_tools()
		names = [n for n in registry._REGISTRY if n.startswith("vecto_ai_models_")]
		self.assertTrue(names)
		self.assertTrue(all(n.startswith(chat.OWN_PREFIX) for n in names))
		self.assertNotIn("vecto_ai_models_", chat.catalog())
