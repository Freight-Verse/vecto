# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""The module rules of AGENTS.md §3a."""

import json
from pathlib import Path

import frappe
from frappe.tests.utils import FrappeTestCase

APP = Path(frappe.get_app_path("vecto"))
# What Frappe files under a module folder: <module>/<kind>/<name>/<name>.json
KINDS = ("doctype", "page", "report", "workspace", "print_format", "dashboard_chart", "number_card")


def module_files():
	for kind in KINDS:
		yield from APP.glob(f"*/{kind}/*/*.json")


class TestModules(FrappeTestCase):
	def setUp(self):
		self.modules = frappe.get_module_list("vecto")

	def test_names_start_with_vecto(self):
		self.assertEqual([m for m in self.modules if m != "Vecto" and not m.startswith("Vecto ")], [])

	def test_no_other_app_uses_the_name(self):
		for app in frappe.get_installed_apps():
			if app != "vecto":
				self.assertEqual(set(self.modules) & set(frappe.get_module_list(app)), set(), app)

	def test_every_module_is_a_package_and_registered_on_the_site(self):
		for module in self.modules:
			self.assertTrue((APP / frappe.scrub(module) / "__init__.py").exists(), module)
		registered = frappe.get_all("Module Def", {"app_name": "vecto", "custom": 0}, pluck="name")
		self.assertLessEqual(set(self.modules), set(registered))

	def test_every_record_names_the_module_of_its_folder(self):
		folders = {frappe.scrub(m): m for m in self.modules}
		files = list(module_files())
		self.assertTrue(files)
		for path in files:
			folder = path.relative_to(APP).parts[0]
			self.assertIn(folder, folders, f"{path}: not a module in modules.txt")
			self.assertEqual(json.loads(path.read_text()).get("module"), folders[folder], str(path))

	def test_child_tables_live_with_a_doctype_that_uses_them(self):
		ours = {
			d.name: d
			for d in frappe.get_all(
				"DocType", {"module": ["in", self.modules]}, ["name", "module", "istable"]
			)
		}
		parents: dict = {}
		for f in frappe.get_all(
			"DocField",
			{"parent": ["in", list(ours)], "fieldtype": ["in", ["Table", "Table MultiSelect"]]},
			["parent", "options"],
		):
			parents.setdefault(f.options, set()).add(ours[f.parent].module)
		for d in ours.values():
			if d.istable:
				self.assertIn(d.module, parents.get(d.name, ()), d.name)
