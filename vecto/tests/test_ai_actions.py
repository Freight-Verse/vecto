# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Vecto AI suggested actions (brief 0051 part 1, boards 122 and 126)."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services import ai_actions
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with

LABEL = "_T action"  # every action a test adds starts with this, so setUp removes only those


def own_actions():
	return frappe.get_all(ai_actions.DOCTYPE, filters={"label": ["like", f"{LABEL}%"]}, pluck="name")


class TestSuggestedActions(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		ai_actions.ensure_defaults()
		cls.dispatcher = user_with("Dispatcher")
		cls.finance = user_with("TMS Finance")
		cls.admin = user_with("TMS Admin")
		cls.website = (
			frappe.get_doc(
				{
					"doctype": "User",
					"email": "_test-actions-website@example.com",
					"first_name": "Web",
					"user_type": "Website User",
					"send_welcome_email": 0,
				}
			)
			.insert(ignore_if_duplicate=True, ignore_permissions=True)
			.name
		)

	def setUp(self):
		frappe.set_user("Administrator")
		for name in own_actions():
			frappe.delete_doc(ai_actions.DOCTYPE, name, force=True)

	def tearDown(self):
		frappe.set_user("Administrator")

	def add(self, **values):
		frappe.set_user(self.admin)
		out = ai_actions.save(
			None, {"label": LABEL, "prompt": "Show loads.", "page": "loads", **values}, dry_run=False
		)
		self.assertTrue(out["ok"], out["errors"])
		frappe.set_user("Administrator")
		return out["action"]

	def labels(self, page, record=None, user=None):
		frappe.set_user(user or self.dispatcher)
		try:
			return [a["label"] for a in ai_actions.for_page(page, record)["actions"]]
		finally:
			frappe.set_user("Administrator")

	def default(self, key):
		return frappe.db.get_value(ai_actions.DOCTYPE, {"vecto_default": key}, "name")

	# What the chat shows
	def test_a_page_shows_its_own_then_any_page_actions_for_the_persons_roles(self):
		self.add(label=f"{LABEL} any", page="any", prompt="Help me.")
		self.add(label=f"{LABEL} finance only", roles=["TMS Finance"])
		self.add(label=f"{LABEL} off", active=0)
		shown = self.labels("loads")
		self.assertEqual(shown[0], "Summarize exceptions")
		self.assertEqual(shown[-1], f"{LABEL} any")  # any page comes after the page's own
		self.assertNotIn(f"{LABEL} finance only", shown)
		self.assertNotIn(f"{LABEL} off", shown)
		self.assertIn(f"{LABEL} finance only", self.labels("loads", user=self.finance))
		self.assertNotIn("Summarize exceptions", self.labels("carriers"))

	def test_vectos_own_actions_read_in_the_persons_language(self):
		mine = self.add(label=f"{LABEL} mine", page="loads", prompt="Summarize the exceptions in {view}.")
		frappe.set_user(self.dispatcher)
		fake = {
			"Summarize exceptions": "Resumir excepciones",
			"Summarize the exceptions in {view}.": "Resume {view}.",
		}
		with patch.object(ai_actions, "_", side_effect=lambda text, *a, **k: fake.get(text, text)):
			shown = {a["name"]: a for a in ai_actions.for_page("loads")["actions"]}
		default = shown[self.default("loads-exceptions")]
		self.assertEqual((default["label"], default["prompt"]), ("Resumir excepciones", "Resume {view}."))
		self.assertEqual(shown[mine]["prompt"], "Summarize the exceptions in {view}.")  # an admin's own stays

	def test_an_edited_default_keeps_the_admins_wording(self):
		name = self.default("loads-exceptions")
		frappe.db.set_value(
			ai_actions.DOCTYPE, name, "label", "Loads in transit"
		)  # text with its own translation
		frappe.set_user(self.dispatcher)
		fake = {
			"Loads in transit": "Cargas en tránsito",
			"Summarize the exceptions in {view}.": "Resume {view}.",
		}
		with patch.object(ai_actions, "_", side_effect=lambda text, *a, **k: fake.get(text, text)):
			shown = {a["name"]: a for a in ai_actions.for_page("loads")["actions"]}
		self.assertEqual(shown[name]["label"], "Loads in transit")  # as the admin wrote it
		self.assertEqual(shown[name]["prompt"], "Resume {view}.")  # still Vecto's: translated

	def test_only_when_reads_the_load_as_the_person_asked_for(self):
		load = make_load()
		self.add(label=f"{LABEL} when", page="load", prompt="Tender it.", only_when="Planning")
		frappe.set_user("Administrator")
		with patch.object(frappe, "has_permission", wraps=frappe.has_permission) as seen:
			ai_actions.for_page("load", load.name, user=self.dispatcher)
		asked = [c for c in seen.call_args_list if c.args[:1] == ("Load Order",)]
		self.assertTrue(asked)
		self.assertTrue(all(c.kwargs.get("user") == self.dispatcher for c in asked))

	def test_a_delete_preview_never_runs_the_delete(self):
		# Frappe queues a deleted record's link cleanup for after the commit: a preview must not start it.
		name = self.add(label=f"{LABEL} kept")
		frappe.set_user(self.admin)
		with patch.object(frappe, "delete_doc") as deleted:
			out = ai_actions.delete(name)
		self.assertTrue(out["ok"], out["errors"])
		deleted.assert_not_called()
		self.assertTrue(frappe.db.exists(ai_actions.DOCTYPE, name))

	def test_roles_must_be_a_list(self):
		name = self.add(label=f"{LABEL} limited", roles=["TMS Finance"])
		frappe.set_user(self.admin)
		for bad in (False, 0, "", [" "], [None], ["TMS Finance", 3]):
			out = ai_actions.save(name, {"roles": bad})
			self.assertEqual(out["errors"][0]["code"], "INVALID_OPTION", bad)
		self.assertEqual(ai_actions._roles_of([name])[name], ["TMS Finance"])

	def test_the_pages_old_questions_are_still_vectos_defaults(self):
		prompts = {d["prompt"] for d in ai_actions.DEFAULTS}
		for old in (
			"Which loads picking up tomorrow have no carrier?",
			"Find the customer we bill in Dallas.",
			"Preview a new customer from this email signature.",
			"Preview a new facility from this address.",
			"Preview changing the dock notes of {record}.",
		):
			self.assertIn(old, prompts)

	def test_a_new_action_reports_its_place_for_the_confirm(self):
		frappe.set_user(self.admin)
		seen = ai_actions.save(None, {"label": f"{LABEL} placed", "prompt": "Help.", "page": "claims"})
		self.assertTrue(seen["ok"])
		self.assertIsInstance(seen["sort_order"], int)

	def test_the_page_name_comes_back_for_view(self):
		load = make_load()
		frappe.set_user(self.dispatcher)
		self.assertEqual(ai_actions.for_page("load", load.name)["view"], "Load Form")
		self.assertEqual(ai_actions.for_page("loads")["view"], "Loads List")

	def test_record_placeholders_need_the_open_record(self):
		self.add(label=f"{LABEL} record anywhere", page="any", prompt="Explain {record}.")
		self.assertNotIn("What's missing", self.labels("load"))  # no record open
		self.assertNotIn(f"{LABEL} record anywhere", self.labels("loads"))
		load = make_load()
		shown = self.labels("load", load.name)
		self.assertIn("What's missing", shown)
		self.assertIn(f"{LABEL} record anywhere", shown)
		self.assertNotIn(
			"Credit left", self.labels("carrier", "some-carrier")
		)  # {customer} isn't on a carrier

	def test_only_when_follows_the_open_loads_status_category(self):
		load = make_load()
		planning = frappe.db.get_value("Load Status", {"category": "Planning"})
		draft = frappe.db.get_value("Load Status", {"category": "Draft"})
		frappe.db.set_value("Load Order", load.name, "status", planning)
		self.assertIn("Tender to best match", self.labels("load", load.name))
		self.assertIn("Tender to best match", self.labels("load", load.load_number))  # by its number too
		# The load's ID comes back, so the chat refreshes these actions when the load changes.
		self.assertEqual(ai_actions.for_page("load", load.load_number)["load"], load.name)
		self.assertIsNone(ai_actions.for_page("loads")["load"])
		frappe.db.set_value("Load Order", load.name, "status", draft)
		self.assertNotIn("Tender to best match", self.labels("load", load.name))

	def test_only_when_actions_stay_hidden_from_who_cant_read_the_load(self):
		load = make_load()
		frappe.db.set_value(
			"Load Order", load.name, "status", frappe.db.get_value("Load Status", {"category": "Planning"})
		)
		self.assertFalse(frappe.has_permission("Load Order", "read", load.name, user=self.website))
		with self.assertRaises(frappe.PermissionError):
			self.labels("load", load.name, user=self.website)
		self.assertEqual(ai_actions._open_load("no-such-load"), (None, None))

	def test_direct_reads_show_others_only_active_actions_for_their_roles(self):
		finance_only = self.add(roles=["TMS Finance"])
		off = self.add(active=0)
		everyone = self.add()
		frappe.set_user(self.dispatcher)
		names = set(
			frappe.get_list(ai_actions.DOCTYPE, filters={"label": ["like", f"{LABEL}%"]}, pluck="name")
		)
		self.assertEqual(names, {everyone})
		self.assertFalse(frappe.has_permission(ai_actions.DOCTYPE, "read", finance_only))
		self.assertFalse(frappe.has_permission(ai_actions.DOCTYPE, "read", off))
		self.assertTrue(frappe.has_permission(ai_actions.DOCTYPE, "read", everyone))
		frappe.set_user(self.finance)
		self.assertTrue(frappe.has_permission(ai_actions.DOCTYPE, "read", finance_only))
		frappe.set_user(self.admin)
		names = set(
			frappe.get_list(ai_actions.DOCTYPE, filters={"label": ["like", f"{LABEL}%"]}, pluck="name")
		)
		self.assertEqual(names, {finance_only, off, everyone})

	def test_a_website_user_is_refused(self):
		with self.assertRaises(frappe.PermissionError):
			self.labels("loads", user=self.website)

	# Settings → Suggested Actions
	def test_only_admins_see_and_change_the_list(self):
		frappe.set_user(self.dispatcher)
		with self.assertRaises(frappe.PermissionError):
			ai_actions.overview()
		out = ai_actions.save(None, {"label": LABEL, "prompt": "x", "page": "loads"}, dry_run=True)
		self.assertEqual(out["errors"][0]["code"], "NOT_PERMITTED")
		frappe.set_user(self.admin)
		over = ai_actions.overview()
		self.assertTrue(over["can_edit"])
		self.assertIn({"id": "load", "label": "Load Form"}, over["pages"])
		self.assertTrue(any(a["vecto_default"] for a in over["actions"]))

	def test_a_dry_run_writes_nothing_and_a_commit_creates_with_every_value(self):
		frappe.set_user(self.admin)
		out = ai_actions.save(None, {"label": LABEL, "prompt": "Show loads.", "page": "loads"}, dry_run=True)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(own_actions(), [])
		fields = {c["field"] for c in out["preview"]["changes"]}
		self.assertLessEqual({"label", "prompt", "page", "kind", "send", "active", "sort_order"}, fields)
		name = self.add()
		doc = frappe.get_doc(ai_actions.DOCTYPE, name)
		self.assertEqual((doc.kind, doc.send, doc.active, doc.vecto_default), ("Ask", "Send", 1, None))
		self.assertGreater(doc.sort_order, 5)  # after Vecto's five Loads actions

	def test_a_change_lists_only_what_changed_and_checks_modified(self):
		name = self.add()
		frappe.set_user(self.admin)
		was = frappe.db.get_value(ai_actions.DOCTYPE, name, "modified")
		out = ai_actions.save(
			name,
			{"label": f"{LABEL} renamed", "page": "loads", "roles": ["Dispatcher"]},
			modified=str(was),
			dry_run=False,
		)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual({c["field"] for c in out["preview"]["changes"]}, {"label", "roles"})
		self.assertEqual(
			ai_actions.save(name, {"label": f"{LABEL} renamed"})["errors"][0]["code"], "NO_CHANGE"
		)
		stale = ai_actions.save(name, {"label": f"{LABEL} again"}, modified=str(was))
		self.assertEqual(stale["errors"][0]["code"], "RECORD_CHANGED")

	def test_placeholders_and_only_when_are_checked(self):
		frappe.set_user(self.admin)

		def code(**v):
			return ai_actions.save(None, {"label": LABEL, "prompt": "x", "page": "loads", **v})["errors"][0][
				"code"
			]

		self.assertEqual(code(prompt="Show {load}."), "UNKNOWN_PLACEHOLDER")
		self.assertEqual(code(prompt="Show {record}."), "PLACEHOLDER_NOT_ON_PAGE")
		self.assertEqual(code(page="carrier", prompt="Credit of {customer}."), "PLACEHOLDER_NOT_ON_PAGE")
		self.assertEqual(code(only_when="Planning"), "ONLY_WHEN_NOT_ON_PAGE")
		self.assertEqual(code(page="nowhere"), "INVALID_OPTION")
		self.assertEqual(code(kind="Write"), "INVALID_OPTION")
		self.assertEqual(code(roles=["No Such Role"]), "INVALID_OPTION")
		self.assertEqual(code(vecto_default="loads-exceptions"), "FIELD_NOT_EDITABLE")
		self.assertTrue(
			ai_actions.save(None, {"label": LABEL, "prompt": "Explain {record}.", "page": "any"})["ok"]
		)

	def test_a_plain_save_can_neither_claim_a_default_nor_skip_the_checks(self):
		doc = frappe.get_doc(
			{
				"doctype": ai_actions.DOCTYPE,
				"label": LABEL,
				"prompt": "x",
				"page": "loads",
				"vecto_default": "loads-exceptions",
			}
		).insert()
		self.assertIsNone(doc.vecto_default)
		doc.prompt = "Show {nothing}."
		self.assertRaises(frappe.ValidationError, doc.save)
		default = frappe.get_doc(ai_actions.DOCTYPE, self.default("loads-exceptions"))
		default.vecto_default = None
		default.save()
		self.assertEqual(
			frappe.db.get_value(ai_actions.DOCTYPE, default.name, "vecto_default"), "loads-exceptions"
		)

	def test_reorder_moves_one_pages_actions(self):
		first, second = self.add(page="claims"), self.add(label=f"{LABEL} 2", page="claims")
		frappe.set_user(self.admin)
		self.assertEqual(ai_actions.reorder("claims", [first])["errors"][0]["code"], "INVALID_ORDER")
		seen = ai_actions.reorder("claims", [second, first])
		out = ai_actions.reorder("claims", [second, first], version=seen["version"], dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(self.labels("claims"), [f"{LABEL} 2", LABEL])
		self.assertEqual(ai_actions.reorder("claims", [second, first])["errors"][0]["code"], "NO_CHANGE")
		frappe.set_user(self.dispatcher)
		self.assertEqual(ai_actions.reorder("claims", [first, second])["errors"][0]["code"], "NOT_PERMITTED")

	def test_reorder_refuses_a_confirm_after_another_admin_changed_the_page(self):
		first, second = self.add(page="claims"), self.add(label=f"{LABEL} 2", page="claims")
		frappe.set_user(self.admin)
		seen = ai_actions.reorder("claims", [second, first])
		self.assertTrue(seen["ok"], seen["errors"])
		# Another admin puts them in that order first, then back: same names, a different page.
		other = ai_actions.reorder("claims", [second, first])
		ai_actions.reorder("claims", [second, first], version=other["version"], dry_run=False)
		out = ai_actions.reorder("claims", [second, first], version=seen["version"], dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "RECORD_CHANGED")
		self.assertEqual(
			ai_actions.reorder("claims", [second, first], dry_run=False)["errors"][0]["code"],
			"RECORD_CHANGED",
		)

	def test_confirms_lock_the_rows_before_checking_them(self):
		first, second = self.add(page="claims"), self.add(label=f"{LABEL} 2", page="claims")
		frappe.set_user(self.admin)
		real = frappe.db.get_value
		locked = []

		def spy(*args, **kwargs):
			if kwargs.get("for_update") and args and args[0] == ai_actions.DOCTYPE:
				locked.append(args[1])
			return real(*args, **kwargs)

		seen = ai_actions.reorder("claims", [second, first])
		gone = ai_actions.delete(first)
		with patch.object(frappe.db, "get_value", side_effect=spy):
			ai_actions.reorder("claims", [second, first])  # a dry run locks nothing
			self.assertEqual(locked, [])
			ai_actions.reorder("claims", [second, first], version=seen["version"], dry_run=False)
			self.assertEqual(sorted(locked), sorted([first, second]))
			locked.clear()
			ai_actions.delete(
				first, modified=frappe.db.get_value(ai_actions.DOCTYPE, first, "modified"), dry_run=False
			)
			self.assertGreaterEqual(
				locked.count(first), 2
			)  # Vecto locks before its check; delete_doc locks again
			locked.clear()
			ai_actions.reset_defaults(version="x", dry_run=False)
			self.assertIn(self.default("loads-exceptions"), locked)
		self.assertTrue(gone["ok"])

	def test_an_order_made_on_an_older_list_is_refused_at_the_preview(self):
		first, second = self.add(page="claims"), self.add(label=f"{LABEL} 2", page="claims")
		frappe.set_user(self.admin)
		loaded = ai_actions.overview()["versions"]["claims"]
		self.assertTrue(ai_actions.reorder("claims", [second, first], version=loaded)["ok"])
		# Another admin saves an order first.
		seen = ai_actions.reorder("claims", [second, first])
		ai_actions.reorder("claims", [second, first], version=seen["version"], dry_run=False)
		stale = ai_actions.reorder("claims", [first, second], version=loaded)
		self.assertEqual(stale["errors"][0]["code"], "RECORD_CHANGED")

	def test_a_confirm_checks_the_locked_rows_not_its_snapshot(self):
		# Another admin's edit committed while the confirm waited for its lock: only the locking read sees it.
		first, second = self.add(page="claims"), self.add(label=f"{LABEL} 2", page="claims")
		frappe.set_user(self.admin)
		seen = ai_actions.reorder("claims", [second, first])
		real = frappe.db.get_value

		def newer(*args, **kwargs):
			row = real(*args, **kwargs)
			if kwargs.get("for_update") and row and isinstance(row, dict) and "modified" in row:
				row["modified"] = "2099-01-01 00:00:00"
			return row

		with patch.object(frappe.db, "get_value", side_effect=newer):
			out = ai_actions.reorder("claims", [second, first], version=seen["version"], dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "RECORD_CHANGED")

	def test_own_actions_are_deleted_and_vectos_turned_off(self):
		name = self.add()
		frappe.set_user(self.admin)
		self.assertTrue(ai_actions.delete(name)["ok"])
		self.assertTrue(frappe.db.exists(ai_actions.DOCTYPE, name))  # a dry run
		self.assertTrue(ai_actions.delete(name, dry_run=False)["ok"])
		self.assertFalse(frappe.db.exists(ai_actions.DOCTYPE, name))
		default = self.default("loads-exceptions")
		self.assertEqual(ai_actions.delete(default)["errors"][0]["code"], "VECTO_DEFAULT")
		frappe.set_user("Administrator")
		self.assertRaises(frappe.ValidationError, frappe.delete_doc, ai_actions.DOCTYPE, default)

	def test_reset_puts_vectos_actions_back_and_keeps_admins_own(self):
		own = self.add()
		default = self.default("loads-exceptions")
		frappe.set_user(self.admin)
		ai_actions.save(
			default, {"label": "Exceptions, please", "active": 0, "roles": ["TMS Finance"]}, dry_run=False
		)
		frappe.set_user("Administrator")
		missing = self.default("home-attention")
		frappe.db.delete(ai_actions.DOCTYPE, {"name": missing})  # as if it never shipped here
		frappe.set_user(self.admin)
		out = ai_actions.reset_defaults()
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(
			frappe.db.get_value(ai_actions.DOCTYPE, default, "label"), "Exceptions, please"
		)  # dry run
		self.assertIn(
			"Needs attention", [c["to"] for c in out["preview"]["changes"] if c["field"] == "added"]
		)
		self.assertTrue(ai_actions.reset_defaults(version=out["version"], dry_run=False)["ok"])
		row = frappe.db.get_value(ai_actions.DOCTYPE, default, ["label", "active"], as_dict=True)
		self.assertEqual((row.label, row.active), ("Summarize exceptions", 1))
		self.assertEqual(ai_actions._roles_of([default]), {})
		self.assertTrue(self.default("home-attention"))
		self.assertTrue(frappe.db.exists(ai_actions.DOCTYPE, own))
		self.assertEqual(ai_actions.reset_defaults()["errors"][0]["code"], "NO_CHANGE")

	def test_reset_refuses_a_confirm_after_another_admin_changed_a_default(self):
		default = self.default("loads-exceptions")
		frappe.set_user(self.admin)
		ai_actions.save(default, {"label": "Exceptions, please"}, dry_run=False)
		seen = ai_actions.reset_defaults()
		self.assertTrue(seen["ok"], seen["errors"])
		# Another admin edits a different Vecto action after the preview.
		other = self.default("loads-missing-pod")
		ai_actions.save(other, {"label": "PODs missing"}, dry_run=False)
		out = ai_actions.reset_defaults(version=seen["version"], dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "RECORD_CHANGED")
		self.assertEqual(frappe.db.get_value(ai_actions.DOCTYPE, other, "label"), "PODs missing")
		self.assertEqual(ai_actions.reset_defaults(dry_run=False)["errors"][0]["code"], "RECORD_CHANGED")
		again = ai_actions.reset_defaults()
		self.assertTrue(ai_actions.reset_defaults(version=again["version"], dry_run=False)["ok"])
		self.assertEqual(frappe.db.get_value(ai_actions.DOCTYPE, other, "label"), "Loads missing a POD")

	def test_delete_refuses_a_confirm_after_the_action_changed(self):
		own = self.add()
		frappe.set_user(self.admin)
		seen = ai_actions.delete(own)
		self.assertTrue(seen["ok"], seen["errors"])
		ai_actions.save(own, {"prompt": "Show loads, changed."}, dry_run=False)
		out = ai_actions.delete(own, modified=seen["modified"], dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "RECORD_CHANGED")
		self.assertTrue(frappe.db.exists(ai_actions.DOCTYPE, own))
		again = ai_actions.delete(own)
		self.assertTrue(ai_actions.delete(own, modified=again["modified"], dry_run=False)["ok"])
		self.assertFalse(frappe.db.exists(ai_actions.DOCTYPE, own))

	def test_disabling_a_role_never_opens_its_actions_to_everyone(self):
		# Frappe deletes a disabled role's Has Role rows everywhere; an action's roles live in their own table.
		finance_only = self.add(roles=["TMS Finance"])
		frappe.db.delete("Has Role", {"role": "TMS Finance", "parenttype": ("!=", "User")})
		self.assertEqual(ai_actions._roles_of([finance_only]), {finance_only: ["TMS Finance"]})
		self.assertNotIn(f"{LABEL}", self.labels("loads"))  # the dispatcher still doesn't see it

	def test_the_editor_offers_a_role_an_action_already_uses(self):
		self.add(roles=["Sales User"])
		frappe.set_user(self.admin)
		self.assertIn("Sales User", ai_actions.overview()["roles"])

	def test_the_chat_model_is_never_offered_these_tools(self):
		from vecto.services import chat

		self.assertTrue("vecto_ai_actions_reset_defaults".startswith(chat.OWN_PREFIX))
		self.assertTrue("vecto_ai_actions_save".startswith(chat.OWN_PREFIX))

	def test_migrate_adds_a_missing_default_and_keeps_an_edited_one(self):
		edited = self.default("carriers-blocked")
		frappe.db.set_value(ai_actions.DOCTYPE, edited, "label", "Blocked, and why")
		frappe.db.delete(ai_actions.DOCTYPE, {"vecto_default": "home-uncovered"})
		ai_actions.ensure_defaults()
		self.assertTrue(self.default("home-uncovered"))
		self.assertEqual(frappe.db.get_value(ai_actions.DOCTYPE, edited, "label"), "Blocked, and why")
		self.assertEqual(
			frappe.db.count(ai_actions.DOCTYPE, {"vecto_default": ["is", "set"]}), len(ai_actions.DEFAULTS)
		)
