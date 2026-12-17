# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

import json
from unittest.mock import patch

import frappe
from frappe.mcp.test_utils import McpTestCase
from frappe.tests.utils import FrappeTestCase

from vecto.api import layout as layout_api
from vecto.exceptions import VectoError
from vecto.mcp import registry
from vecto.services import layout

# The tests create their own users; don't let Frappe walk User's links into apps this site lacks.
IGNORE_TEST_RECORD_DEPENDENCIES = ["User"]

PAGE = "test-layout"
APP = {"version": 1, "nav": {"collapsed": False}, "chat": {"open": False, "fullScreen": False}}


def make_user(email, *roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	frappe.get_doc("User", email).add_roles(*roles)
	return email


def make_layout(scope, data, role=None, user=None, priority=0, locks=(), page=PAGE):
	return frappe.get_doc(
		{
			"doctype": "Vecto Layout",
			"scope": scope,
			"page": page,
			"role": role,
			"user": user,
			"priority": priority,
			"layout_json": json.dumps(data),
			"locks": [{"path": p} for p in locks],
		}
	).insert()


def clear(page=PAGE):
	for name in frappe.get_all("Vecto Layout", filters={"page": page}, pluck="name"):
		frappe.db.delete("Vecto Layout Lock", {"parent": name})
		frappe.db.delete("Vecto Layout", {"name": name})


class TestVectoLayout(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		clear()
		self.alice = make_user("_test_layout_alice@example.com", "Dispatcher")
		self.bob = make_user("_test_layout_bob@example.com", "Dispatcher")
		self.finance = make_user("_test_layout_fin@example.com", "Dispatcher", "TMS Finance")
		self.nobody = make_user("_test_layout_none@example.com", "Carrier Manager")
		make_layout("App", APP)
		self.dispatcher = make_layout(
			"Role", {"version": 1, "chat": {"open": True}}, role="Dispatcher", priority=1, locks=["chat.open"]
		)

	def tearDown(self):
		frappe.set_user("Administrator")
		clear()

	# --- resolve order -------------------------------------------------------------------------------

	def test_user_without_role_layout_gets_app_layout(self):
		frappe.set_user(self.nobody)
		result = layout.get_layout(PAGE)
		self.assertEqual(result["layout"], APP)
		self.assertEqual(result["source"], "App")
		self.assertEqual(result["locked_paths"], [])

	def test_new_user_gets_role_layout_merged_on_app(self):
		frappe.set_user(self.alice)
		result = layout.get_layout(PAGE)
		self.assertEqual(result["source"], "Role")
		self.assertEqual(result["layout"]["chat"], {"open": True, "fullScreen": False})
		self.assertEqual(result["layout"]["nav"], {"collapsed": False})
		self.assertEqual(result["locked_paths"], ["chat.open"])
		self.assertEqual(result["locked_by"], "Dispatcher")

	def test_highest_priority_role_wins(self):
		make_layout("Role", {"version": 1, "nav": {"collapsed": True}}, role="TMS Finance", priority=5)
		frappe.set_user(self.finance)
		result = layout.get_layout(PAGE)
		self.assertTrue(result["layout"]["nav"]["collapsed"])
		self.assertFalse(result["layout"]["chat"]["open"])  # Dispatcher's layout is not applied

	def test_no_rows_returns_empty_layout(self):
		frappe.set_user(self.alice)
		result = layout.get_layout("nothing-here")
		self.assertEqual(
			result,
			{
				"page": "nothing-here",
				"layout": {"version": 1},
				"locked_paths": [],
				"locked_by": None,
				"source": None,
			},
		)

	# --- save, locks, reset --------------------------------------------------------------------------

	def test_save_persists_for_the_user_across_sessions(self):
		frappe.set_user(self.alice)
		layout.save_user_layout(PAGE, {"version": 1, "nav": {"collapsed": True}})
		frappe.set_user("Administrator")
		frappe.set_user(self.alice)
		result = layout.get_layout(PAGE)
		self.assertEqual(result["source"], "User")
		self.assertTrue(result["layout"]["nav"]["collapsed"])
		# Saving again updates the same row.
		layout.save_user_layout(PAGE, {"version": 1, "nav": {"collapsed": False}})
		self.assertEqual(frappe.db.count("Vecto Layout", {"page": PAGE, "user": self.alice}), 1)

	def test_locked_path_is_not_saved(self):
		frappe.set_user(self.alice)
		result = layout.save_user_layout(PAGE, {"version": 1, "chat": {"open": False, "fullScreen": True}})
		self.assertTrue(result["layout"]["chat"]["open"])
		self.assertTrue(result["layout"]["chat"]["fullScreen"])
		stored = frappe.db.get_value("Vecto Layout", {"page": PAGE, "user": self.alice}, "layout_json")
		self.assertNotIn("open", json.loads(stored)["chat"])

	def test_lock_added_after_user_override_wins_on_next_load(self):
		frappe.set_user(self.alice)
		layout.save_user_layout(PAGE, {"version": 1, "nav": {"collapsed": True}})
		frappe.set_user("Administrator")
		self.dispatcher.layout_json = json.dumps(
			{"version": 1, "chat": {"open": True}, "nav": {"collapsed": False}}
		)
		self.dispatcher.append("locks", {"path": "nav.collapsed"})
		self.dispatcher.save()
		frappe.set_user(self.alice)
		self.assertFalse(layout.get_layout(PAGE)["layout"]["nav"]["collapsed"])

	def test_scalar_on_the_way_to_a_lock_is_dropped(self):
		frappe.set_user(self.alice)
		result = layout.save_user_layout(PAGE, {"version": 1, "chat": "closed"})
		self.assertEqual(result["layout"]["chat"]["open"], True)

	def test_reset_returns_role_layout(self):
		frappe.set_user(self.alice)
		layout.save_user_layout(PAGE, {"version": 1, "nav": {"collapsed": True}})
		result = layout.reset_user_layout(PAGE)
		self.assertEqual(result["source"], "Role")
		self.assertFalse(result["layout"]["nav"]["collapsed"])
		self.assertFalse(frappe.db.exists("Vecto Layout", {"page": PAGE, "user": self.alice}))
		layout.reset_user_layout(PAGE)  # nothing to delete is fine

	def test_lists_replace_instead_of_merging(self):
		self.assertEqual(
			layout.merge({"a": [1, 2], "b": {"c": 1}}, {"a": [3], "b": {"d": 2}}),
			{"a": [3], "b": {"c": 1, "d": 2}},
		)

	# --- validation ----------------------------------------------------------------------------------

	def test_invalid_input(self):
		frappe.set_user(self.alice)
		cases = {
			"LAYOUT_VERSION": {"nav": {}},
			"INVALID_LAYOUT": "not json",
			"LAYOUT_TOO_LARGE": {"version": 1, "blob": "x" * (layout.MAX_LAYOUT_BYTES + 1)},
		}
		for code, value in cases.items():
			with self.subTest(code), self.assertRaises(VectoError) as raised:
				layout.save_user_layout(PAGE, value)
			self.assertEqual(raised.exception.code, code)
		with self.assertRaises(VectoError) as raised:
			layout.get_layout("../Bad Page")
		self.assertEqual(raised.exception.code, "INVALID_PAGE")

	def test_lock_path_must_exist(self):
		with self.assertRaises(frappe.ValidationError):
			make_layout("Role", {"version": 1}, role="TMS Finance", locks=["chat.open"])

	def test_one_row_per_scope_owner_page(self):
		with self.assertRaises(frappe.UniqueValidationError):
			make_layout("Role", {"version": 1}, role="Dispatcher")

	# --- permissions ---------------------------------------------------------------------------------

	def test_users_cannot_touch_other_users_layouts(self):
		frappe.set_user(self.bob)
		layout.save_user_layout(PAGE, {"version": 1, "nav": {"collapsed": True}})
		bob_row = frappe.db.get_value("Vecto Layout", {"page": PAGE, "user": self.bob})

		frappe.set_user(self.alice)
		self.assertNotIn(bob_row, frappe.get_list("Vecto Layout", pluck="name"))
		for ptype in ("read", "write", "delete"):
			self.assertFalse(frappe.has_permission("Vecto Layout", ptype, bob_row), ptype)
		with self.assertRaises(frappe.PermissionError):
			frappe.client.get("Vecto Layout", bob_row)
		with self.assertRaises(frappe.PermissionError):
			frappe.client.set_value("Vecto Layout", bob_row, "layout_json", json.dumps({"version": 1}))
		with self.assertRaises(frappe.PermissionError):
			frappe.client.delete("Vecto Layout", bob_row)
		with self.assertRaises(frappe.PermissionError):
			make_layout("User", {"version": 1}, user=self.bob)

	def test_non_admin_cannot_create_or_edit_role_or_app_layouts(self):
		frappe.set_user(self.alice)
		self.assertIn(self.dispatcher.name, frappe.get_list("Vecto Layout", pluck="name"))
		with self.assertRaises(frappe.PermissionError):
			make_layout("Role", {"version": 1}, role="TMS Finance")
		with self.assertRaises(frappe.PermissionError):
			make_layout("App", {"version": 1}, page="other-page")
		with self.assertRaises(frappe.PermissionError):
			frappe.client.set_value("Vecto Layout", self.dispatcher.name, "priority", 9)
		with self.assertRaises(frappe.PermissionError):
			frappe.client.delete("Vecto Layout", self.dispatcher.name)

	def test_default_app_layout_is_seeded_once(self):
		clear("shell")
		layout.ensure_default_layouts()
		layout.ensure_default_layouts()
		self.assertEqual(frappe.db.count("Vecto Layout", {"layout_key": "App::shell"}), 1)


class TestLayoutApi(FrappeTestCase):
	"""Contract of vecto.api.layout.get/save/reset: input, output shape, error codes."""

	def setUp(self):
		frappe.set_user("Administrator")
		clear()
		make_layout("App", APP)
		self.alice = make_user("_test_layout_alice@example.com", "Dispatcher")
		frappe.set_user(self.alice)

	def tearDown(self):
		frappe.set_user("Administrator")
		clear()

	def test_get_save_reset_shape(self):
		keys = {"page", "layout", "locked_paths", "locked_by", "source"}
		self.assertEqual(set(layout_api.get(PAGE)), keys)
		saved = layout_api.save(PAGE, json.dumps({"version": 1, "nav": {"collapsed": True}}))
		self.assertEqual(set(saved), keys)
		self.assertEqual(saved["source"], "User")
		reset = layout_api.reset(PAGE)
		self.assertEqual(reset["source"], "App")

	def test_errors_carry_codes(self):
		with self.assertRaisesRegex(frappe.ValidationError, r"^LAYOUT_VERSION: .+ \(Send .+\)$"):
			layout_api.save(PAGE, {"nav": {}})
		with self.assertRaisesRegex(frappe.ValidationError, r"^INVALID_PAGE: "):
			layout_api.get("Bad Page")

	def test_website_users_are_refused(self):
		frappe.set_user("Administrator")
		portal = make_user("_test_layout_portal@example.com")
		frappe.db.set_value("User", portal, "user_type", "Website User")
		frappe.set_user(portal)
		with self.assertRaises(frappe.PermissionError):
			layout_api.get(PAGE)


class TestLayoutMcp(McpTestCase):
	"""Frappe's generic MCP tools respect the same row rules (acceptance criterion: get/update_document)."""

	def setUp(self):
		super().setUp()
		frappe.get_doc("User", self.user).add_roles("Dispatcher")
		self.mcp_was = frappe.db.get_single_value("System Settings", "enable_mcp")
		frappe.db.set_single_value("System Settings", "enable_mcp", 1)
		self._enqueue = patch.object(registry.frappe, "enqueue")
		self._enqueue.start()
		frappe.set_user("Administrator")
		clear()
		self.bob = make_user("_test_layout_bob@example.com", "Dispatcher")
		self.bob_row = make_layout("User", {"version": 1, "nav": {"collapsed": True}}, user=self.bob).name
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection

	def tearDown(self):
		self._enqueue.stop()
		frappe.set_user("Administrator")
		frappe.db.set_single_value("System Settings", "enable_mcp", self.mcp_was)
		clear()
		frappe.db.commit()  # nosemgrep
		super().tearDown()

	def tool(self, tool_name, /, **arguments):
		response = self.request(
			{
				"jsonrpc": "2.0",
				"id": 1,
				"method": "tools/call",
				"params": {"name": tool_name, "arguments": arguments},
			}
		)
		self.assertEqual(response.status_code, 200, response.data)
		return response.json["result"]

	def test_cannot_read_or_change_another_users_layout(self):
		self.assertTrue(self.tool("get_document", doctype="Vecto Layout", name=self.bob_row).get("isError"))
		result = self.tool(
			"update_document",
			doctype="Vecto Layout",
			name=self.bob_row,
			data={"layout_json": '{"version": 1}'},
		)
		self.assertTrue(result.get("isError"), result)
		stored = json.loads(frappe.db.get_value("Vecto Layout", self.bob_row, "layout_json"))
		self.assertTrue(stored["nav"]["collapsed"])
