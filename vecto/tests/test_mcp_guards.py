# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Frappe's generic /api/v2/mcp tools can't bypass Vecto's guards (ADR-0007 §6). These requests commit."""

from unittest.mock import patch

import frappe
from frappe.mcp.test_utils import McpTestCase

from vecto.mcp import registry
from vecto.services import idempotency
from vecto.services.status import default_status
from vecto.tests.test_guards import walk_to
from vecto.tests.test_load_lifecycle import make_load


class TestMcpGuards(McpTestCase):
	def setUp(self):
		super().setUp()
		frappe.get_doc("User", self.user).add_roles("Dispatcher", "TMS Admin", "System Manager")
		self.mcp_was = frappe.db.get_single_value("System Settings", "enable_mcp")
		frappe.db.set_single_value("System Settings", "enable_mcp", 1)
		self.load = make_load(submit=True, sell_rate=1000, buy_rate=800)
		self._enqueue = patch.object(registry.frappe, "enqueue")
		self._enqueue.start()
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection

	def tearDown(self):
		self._enqueue.stop()
		frappe.set_user("Administrator")
		frappe.db.set_single_value("System Settings", "enable_mcp", self.mcp_was)
		frappe.db.delete("Load Status Log", {"parent": self.load.name})
		frappe.db.delete("Load Stop Detail", {"parent": self.load.name})
		frappe.db.delete("Load Order", {"name": self.load.name})
		for doctype in ("Vecto Tool Call", "Vecto Idempotency Key"):
			frappe.db.delete(
				doctype, {"user": ["in", [self.user, "Administrator"]], "creation": [">=", self.started]}
			)
		frappe.db.commit()  # nosemgrep
		super().tearDown()

	@property
	def started(self):
		return self.load.creation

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

	def assertRejected(self, tool_name, /, **arguments):
		result = self.tool(tool_name, **arguments)
		self.assertTrue(result.get("isError"), result)
		return result

	def test_status_cannot_be_set_directly(self):
		self.assertRejected(
			"update_document",
			doctype="Load Order",
			name=self.load.name,
			data={"status": default_status("Planning")},
		)
		self.assertEqual(frappe.db.get_value("Load Order", self.load.name, "status"), default_status("Draft"))

	def test_status_log_cannot_be_rewritten(self):
		self.assertRejected(
			"update_document", doctype="Load Order", name=self.load.name, data={"status_log": []}
		)
		self.assertEqual(frappe.db.count("Load Status Log", {"parent": self.load.name}), 1)

	def test_load_number_cannot_change(self):
		self.assertRejected(
			"update_document", doctype="Load Order", name=self.load.name, data={"load_number": "L-HACKED"}
		)
		self.assertNotEqual(frappe.db.get_value("Load Order", self.load.name, "load_number"), "L-HACKED")

	def test_money_locked_at_billing(self):
		walk_to(self.load, "Billing")
		frappe.db.commit()  # nosemgrep
		self.assertRejected(
			"update_document", doctype="Load Order", name=self.load.name, data={"buy_rate": 1}
		)
		self.assertEqual(frappe.db.get_value("Load Order", self.load.name, "buy_rate"), 800)

	def test_audit_tables_are_insert_only(self):
		frappe.set_user("Administrator")
		idempotency.run_once(
			"vecto.tests.scope", f"k-{frappe.generate_hash(length=8)}", {}, lambda: {"ok": True}
		)
		key = frappe.get_all("Vecto Idempotency Key", limit=1, pluck="name")[0]
		call = registry.write_audit(
			{
				"tool": "vecto_load_get",
				"method": "vecto.api.load.get",
				"source": "api",
				"user": self.user,
				"status": "Success",
				"args": "{}",
			}
		)
		frappe.db.commit()  # nosemgrep
		for doctype, name in (("Vecto Tool Call", call), ("Vecto Idempotency Key", key)):
			self.assertRejected("create_document", doctype=doctype, data={"user": self.user})
			self.assertRejected("update_document", doctype=doctype, name=name, data={"user": "Guest"})
			self.assertRejected("delete_document", doctype=doctype, name=name)
			self.assertTrue(frappe.db.exists(doctype, name))
