# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Component registry, manifests and the standard Vecto Space (ADR-0010, brief 0023)."""

import copy
import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import ui as ui_api
from vecto.services import schema_check, ui_registry, ui_spaces
from vecto.services.ui_registry import RegistryError
from vecto.tests.test_roles import user_with

COMPONENT = {"id": "acme.lane.insights", "version": "1.2.0", "title": "Lane Insights", "kind": "widget"}


def manifest(app="acme", **component):
	return {"app": app, "sdk": "^1.0", "components": [{**COMPONENT, **component}]}


def vecto_space() -> dict:
	return ui_registry.read_json("vecto", "ui/spaces/vecto.json")


class TestManifests(FrappeTestCase):
	def test_vecto_registers_its_screens_through_the_same_contract(self):
		ui_registry.clear_cache()
		found = ui_registry.components()
		self.assertTrue({"vecto.load.attention", "vecto.load.list", "vecto.customer.list"} <= set(found))
		self.assertEqual(found["vecto.load.list"]["app"], "vecto")

	def test_validation_names_app_file_and_problem(self):
		self.assertEqual(ui_registry.validate_manifest(manifest(), "acme", "m.json"), [])
		cases = {
			"Acme.Lane": "doesn't match",  # ID pattern
			"vecto.lane.insights": "must start with acme.",  # another app's namespace
		}
		for bad_id, expected in cases.items():
			problems = ui_registry.validate_manifest(manifest(id=bad_id), "acme", "m.json")
			self.assertTrue(any(expected in p and p.startswith("acme: m.json") for p in problems), problems)
		self.assertTrue(ui_registry.validate_manifest(manifest(version="1.2"), "acme", "m.json"))
		self.assertTrue(ui_registry.validate_manifest(manifest(kind="tile"), "acme", "m.json"))
		self.assertTrue(ui_registry.validate_manifest(manifest(colour="red"), "acme", "m.json"))
		self.assertTrue(ui_registry.validate_manifest(manifest(app="other"), "acme", "m.json"))

	def test_components_say_what_they_take_and_give(self):
		takes = [{"doctype": "Load Order", "required": True}]
		self.assertEqual(ui_registry.validate_manifest(manifest(contexts=takes), "acme", "m.json"), [])
		self.assertEqual(ui_registry.validate_manifest(manifest(gives=["Load Order"]), "acme", "m.json"), [])
		for bad in (
			{"contexts": ["Load Order"]},
			{"contexts": [{"required": True}]},
			{"gives": "Load Order"},
		):
			self.assertTrue(ui_registry.validate_manifest(manifest(**bad), "acme", "m.json"), bad)

		found = {c["id"]: c for c in ui_api.registry()}
		self.assertEqual(found["vecto.load.summary"]["contexts"], takes)
		self.assertEqual(found["vecto.load.summary"]["gives"], [])
		gives = {
			"vecto.load.list": "Load Order",
			"vecto.customer.list": "Shipper",
			"vecto.carrier.list": "Carrier",
		}
		for component, doctype in gives.items():
			self.assertEqual((found[component]["gives"], found[component]["contexts"]), ([doctype], []))

	def test_components_declare_their_refresh_modes(self):
		"""A list of modes (brief 0031); the older single string still validates and reads as a list."""
		for good in (["realtime", "poll"], ["poll"], [], "realtime", "none"):
			self.assertEqual(
				ui_registry.validate_manifest(manifest(refresh=good), "acme", "m.json"), [], good
			)
		for bad in (["push"], "sometimes", ["poll", "poll"]):
			self.assertTrue(ui_registry.validate_manifest(manifest(refresh=bad), "acme", "m.json"), bad)
		self.assertEqual(ui_registry.refresh_modes({"refresh": ["realtime", "poll"]}), ["realtime", "poll"])
		self.assertEqual(ui_registry.refresh_modes({"refresh": "poll"}), ["poll"])
		self.assertEqual(ui_registry.refresh_modes({"refresh": "none"}), [])
		self.assertEqual(ui_registry.refresh_modes({}), [])
		ui_spaces.sync_standard_spaces()
		blocks = [b for p in ui_api.space()["pages"] for b in p["blocks"]]
		self.assertTrue(blocks)
		# The AI Audit Log reads itself into the log: refreshing on each new call would refresh forever.
		loop = {b["component"]: b["refresh"] for b in blocks if b["component"] == "vecto.audit.list"}
		self.assertEqual(loop, {"vecto.audit.list": ["poll"]})
		others = [b for b in blocks if b["component"] != "vecto.audit.list"]
		self.assertTrue(all(b["refresh"] == ["realtime", "poll"] for b in others), others)

	def test_duplicate_ids_are_refused(self):
		# IDs carry their app's name, so a duplicate comes from one app registering an ID twice (two manifests).
		with (
			patch.object(ui_registry.frappe, "get_installed_apps", return_value=["acme"]),
			patch.object(ui_registry.frappe, "get_hooks", return_value=["a.json", "b.json"]),
			patch.object(ui_registry, "read_json", side_effect=lambda app, path: manifest()),
		):
			with self.assertRaises(RegistryError) as e:
				ui_registry.load()
		self.assertIn("acme.lane.insights is registered twice: by acme and by acme", e.exception.message)
		self.assertEqual(e.exception.code, "INVALID_MANIFEST")

	def test_version_ranges(self):
		self.assertTrue(ui_registry.satisfies("1.2.0", "^1.0"))
		self.assertFalse(ui_registry.satisfies("2.0.0", "^1.0"))
		self.assertTrue(ui_registry.satisfies("1.2.5", "~1.2"))
		self.assertFalse(ui_registry.satisfies("1.3.0", "~1.2"))
		self.assertTrue(ui_registry.satisfies("3.0.0", ">=1.2"))
		self.assertTrue(ui_registry.satisfies("1.2.0", "1.2.0"))
		self.assertFalse(ui_registry.satisfies("1.2.0", "latest"))

	def test_the_validator_refuses_schemas_it_cant_check(self):
		self.assertIn("unsupported keywords", schema_check.errors({}, {"oneOf": []})[0])
		self.assertIn(
			"unsupported keywords", schema_check.errors(1, {"anyOf": [{"type": "string"}, {"not": {}}]})[0]
		)
		self.assertEqual(schema_check.errors(True, {"type": "integer"}), ["/: expected integer"])


class TestSpaces(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		ui_registry.clear_cache()

	def tearDown(self):
		frappe.set_user("Administrator")
		ui_registry.clear_cache()

	def test_the_standard_space_is_valid_and_points_only_to_its_pages(self):
		self.assertEqual(ui_spaces.validate_space(vecto_space(), "vecto"), [])
		broken = vecto_space()
		broken["navigation"][0]["items"][0]["page"] = "nowhere"
		broken["pages"][1]["blocks"][0]["instance"] = broken["pages"][0]["blocks"][0]["instance"]
		problems = ui_spaces.validate_space(broken, "vecto")
		self.assertTrue(any("unknown page 'nowhere'" in p for p in problems))
		self.assertTrue(any("used twice" in p for p in problems))

	def test_home_is_three_blocks(self):
		home = next(p for p in vecto_space()["pages"] if p["id"] == "home")
		self.assertEqual(
			[b["component"] for b in home["blocks"]],
			["vecto.load.categories", "vecto.load.attention", "vecto.load.today"],
		)

	def test_sync_is_idempotent_and_standard_spaces_are_read_only(self):
		ui_spaces.sync_standard_spaces()
		self.assertEqual(ui_spaces.sync_standard_spaces(), [])  # nothing changed
		name = frappe.db.get_value("Vecto Space", {"space_id": "vecto"})
		doc = frappe.get_doc("Vecto Space", name)
		doc.title = "Mine"
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		with self.assertRaises(frappe.ValidationError):
			doc.delete()

	def test_a_space_no_app_ships_is_kept_and_flagged(self):
		ui_spaces.sync_standard_spaces()
		real = frappe.get_hooks
		with patch.object(
			ui_spaces.frappe,
			"get_hooks",
			side_effect=lambda hook=None, *a, **k: [] if hook == "vecto_ui_spaces" else real(hook, *a, **k),
		):
			log = ui_spaces.sync_standard_spaces()
		self.assertTrue(any("no longer shipped" in line for line in log))
		self.assertEqual(frappe.db.get_value("Vecto Space", {"space_id": "vecto"}, "is_standard"), 0)

	def test_removing_a_page_from_the_json_removes_it_from_the_sidebar(self):
		space = vecto_space()
		space["navigation"][1]["items"] = [
			i for i in space["navigation"][1]["items"] if i["page"] != "customers"
		]
		ui_registry.components()  # cached: the patched reader returns only the Space
		with patch.object(ui_spaces.registry, "read_json", return_value=space):
			ui_spaces.sync_standard_spaces()
		items = [i["page"] for g in ui_api.space()["navigation"] for i in g["items"]]
		self.assertEqual(
			items,
			[
				"home",
				"intake",
				"ai",
				"shipments",
				"loads",
				"dispatch",
				"exceptions",
				"carriers",
				"facilities",
				"claims",
				"quotes",
				"rate-sheets",
				"billing-queue",
				"freight-bills",
				"charges-to-approve",
				"reports",
				"edi",
				"ai-audit-log",
				"settings",
			],
		)

	def test_space_for_user_filters_navigation_and_marks_blocks(self):
		ui_spaces.sync_standard_spaces()
		got = ui_api.space()
		self.assertEqual(
			[i["page"] for g in got["navigation"] for i in g["items"]],
			[
				"home",
				"intake",
				"ai",
				"shipments",
				"loads",
				"dispatch",
				"exceptions",
				"customers",
				"carriers",
				"facilities",
				"claims",
				"quotes",
				"rate-sheets",
				"billing-queue",
				"freight-bills",
				"charges-to-approve",
				"reports",
				"edi",
				"ai-audit-log",
				"settings",
			],
		)
		self.assertEqual({b["state"] for p in got["pages"] for b in p["blocks"]}, {"ok"})

		frappe.set_user(user_with("Dispatcher"))  # Settings is for TMS Admin, System Manager, Carrier Manager
		got = ui_api.space()
		self.assertNotIn("settings", [i["page"] for g in got["navigation"] for i in g["items"]])
		self.assertIn("reports", [i["page"] for g in got["navigation"] for i in g["items"]])
		frappe.set_user("Administrator")

		# The AI Audit Log item shows for any working TMS role (each sees their own calls).
		for role in ("Tracking Rep", "Claims Manager", "TMS Finance"):
			frappe.set_user(user_with(role))
			got = ui_api.space()
			self.assertIn("ai-audit-log", [i["page"] for g in got["navigation"] for i in g["items"]], role)
			frappe.set_user("Administrator")
		# Reports is for the roles the report service serves; these two read loads but get no report.
		for role in ("Tracking Rep", "Carrier Manager"):
			frappe.set_user(user_with(role))
			got = ui_api.space()
			self.assertNotIn("reports", [i["page"] for g in got["navigation"] for i in g["items"]], role)
			frappe.set_user("Administrator")

		frappe.set_user(user_with("Desk User"))  # a Desk user with no TMS role: no data permissions
		got = ui_api.space()
		# No sidebar at all: the AI Audit Log item is for TMS roles. The page still opens (their own calls).
		self.assertEqual(got["navigation"], [])
		states = {p["id"]: p["blocks"][0]["state"] for p in got["pages"]}
		self.assertEqual(
			states,
			{
				"home": "no_access",
				"intake": "no_access",
				"ai": "ok",
				"loads": "no_access",
				"dispatch": "no_access",
				"exceptions": "no_access",
				"customers": "no_access",
				"carriers": "no_access",
				"facilities": "no_access",
				"claims": "no_access",
				"shipments": "no_access",
				"quotes": "no_access",
				"rate-sheets": "no_access",
				"billing-queue": "no_access",
				"freight-bills": "no_access",
				"charges-to-approve": "no_access",
				"reports": "no_access",
				"settings": "no_access",
				"settings-compliance": "no_access",
				"settings-numbers": "no_access",
				"settings-documents": "no_access",
				"settings-charge-codes": "no_access",
				"settings-bill-statuses": "no_access",
				"settings-quote-statuses": "no_access",
				"settings-claim-statuses": "no_access",
				"settings-trading-partners": "no_access",
				"edi": "no_access",
				"ai-audit-log": "ok",
				"settings-shipment-order-statuses": "no_access",
				"settings-exception-types": "no_access",
				"settings-exception-reasons": "no_access",
				"settings-fuel": "no_access",
				"settings-layouts": "no_access",
				"settings-vecto": "no_access",
				"settings-ai-models": "no_access",
				"settings-my-ai-models": "ok",  # their own keys and the company models they may use
				"settings-suggested-actions": "no_access",
				"settings-ai-usage": "no_access",
				"settings-my-ai-usage": "ok",  # their own use
			},
		)

	def test_missing_and_outdated_components_stay_as_placeholders(self):
		ui_spaces.sync_standard_spaces()
		known = copy.deepcopy(ui_registry.components())
		known.pop("vecto.customer.list")
		known["vecto.load.list"]["version"] = "2.0.0"
		with patch.object(ui_spaces.registry, "components", return_value=known):
			pages = {p["id"]: p["blocks"][0] for p in ui_api.space()["pages"]}
		self.assertEqual(pages["customers"]["state"], "unavailable")
		self.assertEqual(pages["loads"]["state"], "needs_update")
		self.assertEqual(pages["loads"]["component_version"], "2.0.0")
		with self.assertRaises(RegistryError):
			ui_spaces.space_for_user("nowhere")

	def test_registry_tool_lists_what_the_user_can_use(self):
		ids = [c["id"] for c in ui_api.registry()]
		self.assertEqual(ids, sorted(ids))
		self.assertIn("vecto.customer.list", ids)
		frappe.set_user(user_with("Desk User"))
		# Only their own chats and calls: everyone may read their own (briefs 0048 and 0049).
		self.assertEqual(
			[c["id"] for c in ui_api.registry()],
			[
				"vecto.ai.page",
				"vecto.audit.list",
				"vecto.settings.my_ai_models",
				"vecto.settings.my_ai_usage",
			],
		)
		json.dumps(ui_api.space())  # plain data only


LIST, SUMMARY = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"


def two_block_space(binding: dict | None, source="vecto.load.list") -> dict:
	"""The documented example (docs/ui/REGISTRY.md): a list and a Load Summary bound to it."""
	summary = {
		"instance": SUMMARY,
		"component": "vecto.load.summary",
		"version": "^1.0",
		"layout": {"x": 8, "y": 0, "w": 4},
	}
	if binding:
		summary["bindings"] = {"record": binding}
	return {
		"id": "two-blocks",
		"title": "Two Blocks",
		"sdk": "^1.0",
		"navigation": [{"items": [{"id": "dispatch", "label": "Dispatch", "page": "dispatch"}]}],
		"pages": [
			{
				"id": "dispatch",
				"slug": "dispatch",
				"title": "Dispatch",
				"blocks": [
					{
						"instance": LIST,
						"component": source,
						"version": "^1.0",
						"layout": {"x": 0, "y": 0, "w": 8},
					},
					summary,
				],
			}
		],
	}


class TestBindings(FrappeTestCase):
	BROKEN = (
		(None, "vecto.load.list", "isn't connected to one"),
		({"from": "block", "instance": "gone"}, "vecto.load.list", "isn't another block on this page"),
		({"from": "block", "instance": SUMMARY}, "vecto.load.list", "isn't another block on this page"),
		({"from": "block", "instance": LIST}, "vecto.carrier.list", "which Carriers doesn't give"),
		({"from": "record", "doctype": "Shipper", "name": "x"}, "vecto.load.list", "not a Customer"),
		({"from": "record"}, "vecto.load.list", "without a doctype and name"),
	)

	def setUp(self):
		frappe.set_user("Administrator")
		ui_registry.clear_cache()

	def serve(self, space: dict) -> dict:
		"""The summary block as served. The Space is saved valid, then its definition replaced: a saved binding only
		breaks later, when an app changes what its components take or give."""
		frappe.db.delete("Vecto Space", {"space_id": space["id"]})
		valid = two_block_space({"from": "block", "instance": LIST})
		doc = frappe.get_doc(
			{
				"doctype": "Vecto Space",
				"space_id": space["id"],
				"title": space["title"],
				"definition": json.dumps(valid),
			}
		).insert()
		doc.db_set("definition", json.dumps(space))
		page = ui_api.space(space["id"])["pages"][0]
		self.assertEqual([b["instance"] for b in page["blocks"]], [LIST, SUMMARY])  # never dropped
		self.assertEqual(page["blocks"][0]["state"], "ok")
		return page["blocks"][1]

	def test_valid_bindings(self):
		bindings = (
			{"from": "block", "instance": LIST},
			{"from": "record", "doctype": "Load Order", "name": "L-00001"},
		)
		for binding in bindings:
			space = two_block_space(binding)
			self.assertEqual(ui_spaces.validate_space(space, "x"), [])
			block = self.serve(space)
			self.assertEqual((block["state"], block["message"]), ("ok", None))
			self.assertEqual(block["bindings"], {"record": binding})
			self.assertEqual(block["takes"], ["Load Order"])

	def test_broken_bindings_fail_validation_and_are_served_in_place(self):
		for binding, source, expected in self.BROKEN:
			space = two_block_space(binding, source)
			problems = ui_spaces.validate_space(space, "x")
			self.assertEqual(len(problems), 1, problems)
			self.assertIn(expected, problems[0])
			self.assertIn(SUMMARY, problems[0])
			block = self.serve(space)
			self.assertEqual(block["state"], "needs_context")
			self.assertIn(expected, block["message"])

	def test_sync_and_save_refuse_a_broken_binding(self):
		space = two_block_space({"from": "block", "instance": "gone"})
		ui_registry.components()
		with patch.object(ui_spaces.registry, "read_json", return_value=space):
			with self.assertRaises(RegistryError) as e:
				ui_spaces.sync_standard_spaces()
		self.assertEqual(e.exception.code, "INVALID_SPACE")
		doc = frappe.get_doc(
			{
				"doctype": "Vecto Space",
				"space_id": space["id"],
				"title": space["title"],
				"definition": json.dumps(space),
			}
		)
		self.assertRaises(frappe.ValidationError, doc.insert)

	def test_a_route_binding_is_valid_but_has_no_record_yet(self):
		space = two_block_space({"from": "route"})
		self.assertEqual(ui_spaces.validate_space(space, "x"), [])
		self.assertEqual(self.serve(space)["state"], "needs_context")

	def test_a_component_that_takes_nothing_cant_be_bound(self):
		space = two_block_space({"from": "block", "instance": LIST})
		space["pages"][0]["blocks"][1]["component"] = "vecto.load.today"
		self.assertIn("doesn't take a record", ui_spaces.validate_space(space, "x")[0])

	def test_components_that_arent_registered_are_left_to_their_own_state(self):
		space = two_block_space({"from": "block", "instance": LIST}, "acme.lane.list")
		self.assertEqual(ui_spaces.validate_space(space, "x"), [])

	def test_missing_access_wins_over_a_broken_binding(self):
		self.serve(two_block_space(None))
		frappe.set_user(user_with("Desk User"))
		self.addCleanup(frappe.set_user, "Administrator")
		self.assertEqual(ui_api.space("two-blocks")["pages"][0]["blocks"][1]["state"], "no_access")
