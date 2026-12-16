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
		self.assertTrue({"vecto.home", "vecto.load.list", "vecto.customer.list"} <= set(found))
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
		with patch.object(ui_spaces.registry, "read_json", return_value=space):
			ui_spaces.sync_standard_spaces()
		items = [i["page"] for g in ui_api.space()["navigation"] for i in g["items"]]
		self.assertEqual(items, ["home", "loads", "carriers"])

	def test_space_for_user_filters_navigation_and_marks_blocks(self):
		ui_spaces.sync_standard_spaces()
		got = ui_api.space()
		self.assertEqual(
			[i["page"] for g in got["navigation"] for i in g["items"]],
			["home", "loads", "customers", "carriers"],
		)
		self.assertEqual({b["state"] for p in got["pages"] for b in p["blocks"]}, {"ok"})

		frappe.set_user(user_with("Desk User"))  # a Desk user with no TMS role: no data permissions
		got = ui_api.space()
		self.assertEqual(got["navigation"], [])
		states = {p["id"]: p["blocks"][0]["state"] for p in got["pages"]}
		self.assertEqual(
			states,
			{"home": "no_access", "loads": "no_access", "customers": "no_access", "carriers": "no_access"},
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
		self.assertEqual(ui_api.registry(), [])
		json.dumps(ui_api.space())  # plain data only
