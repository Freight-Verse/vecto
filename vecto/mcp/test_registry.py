# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.exceptions import VectoError
from vecto.mcp import registry

TOOLS = {
	"vecto_load_search": ("vecto.api.load.search", ["GET"]),
	"vecto_load_get": ("vecto.api.load.get", ["GET"]),
	"vecto_load_allowed_transitions": ("vecto.api.load.allowed_transitions", ["GET"]),
	"vecto_load_transition": ("vecto.api.load.transition", ["POST"]),
}


class CapturedAudit:
	"""Capture audit rows instead of queueing them."""

	def __enter__(self):
		self.rows = []
		self._patch = patch.object(registry.frappe, "enqueue", side_effect=self._capture)
		self._patch.start()
		return self

	def _capture(self, method, *args, **kwargs):
		if method == "vecto.mcp.registry.write_audit":
			self.rows.append(kwargs["row"])

	def __exit__(self, *exc):
		self._patch.stop()


class TestRegistry(FrappeTestCase):
	def tearDown(self):
		for name in [n for n in registry._REGISTRY if n.startswith("vecto_test_")]:
			registry._REGISTRY.pop(name)
		frappe.set_user("Administrator")

	def _temp_tool(self, read_only, fn):
		return registry.vecto_tool(read_only=read_only, name=f"vecto_test_{fn.__name__}")(fn)

	def test_tools_are_registered_and_whitelisted(self):
		tools = {t["name"]: t for t in registry.get_tools()}
		for name, (method, http) in TOOLS.items():
			self.assertIn(name, tools)
			self.assertEqual(tools[name]["method"], method)
			self.assertEqual(tools[name]["annotations"]["readOnlyHint"], http == ["GET"])
			# The HTTP method in the source; the MCP contract tests prove the methods are callable.
			registry.check_whitelist(registry._REGISTRY[name])

	def test_tool_counts_split_reads_and_writes(self):
		tools = registry.get_tools()
		counts = registry.tool_counts()
		reads = sum(1 for t in tools if t["annotations"]["readOnlyHint"])
		self.assertEqual(counts, {"reads": reads, "writes": len(tools) - reads})
		self.assertTrue(counts["reads"] and counts["writes"])

	def test_whitelist_must_match_read_only(self):
		import dataclasses

		registry.get_tools()
		for spec in registry._REGISTRY.values():
			if not spec.name.startswith("vecto_test_"):
				registry.check_whitelist(spec)
		transition = registry._REGISTRY["vecto_load_transition"]
		self.assertRaises(
			TypeError, registry.check_whitelist, dataclasses.replace(transition, read_only=True)
		)

	def test_schema_snapshot(self):
		tools = {t["name"]: t for t in registry.get_tools()}
		search = tools["vecto_load_search"]["input_schema"]
		self.assertEqual(
			list(search["properties"]),
			[
				"query",
				"status",
				"status_category",
				"status_category_not",
				"shipper",
				"shipper_not",
				"carrier",
				"carrier_assigned",
				"load_type",
				"equipment_type",
				"pickup_from",
				"pickup_to",
				"costed",
				"sort",
				"group_by",
				"limit",
				"cursor",
			],
		)
		self.assertNotIn("required", search)
		update = tools["vecto_load_update"]["input_schema"]
		self.assertEqual(
			list(update["properties"]), ["load", "changes", "modified", "dry_run", "idempotency_key"]
		)
		self.assertEqual(update["required"], ["load", "changes"])
		self.assertFalse(tools["vecto_load_update"]["annotations"]["readOnlyHint"])
		# A list of categories over MCP, or a JSON string over REST GET.
		category = search["properties"]["status_category"]["anyOf"]
		self.assertIn("In Transit", category[0]["items"]["enum"])
		self.assertEqual(category[1], {"type": "string"})
		self.assertEqual(search["properties"]["carrier_assigned"]["type"], "boolean")
		self.assertEqual(
			search["properties"]["limit"],
			{"type": "integer", "description": "Page size, 1 to 50. Defaults to 20.", "default": 20},
		)

		transition = tools["vecto_load_transition"]["input_schema"]
		self.assertEqual(transition["required"], ["load", "to_status"])
		self.assertEqual(transition["properties"]["dry_run"]["type"], "boolean")
		self.assertIs(transition["properties"]["dry_run"]["default"], True)
		self.assertTrue(tools["vecto_load_transition"]["annotations"]["idempotentHint"])
		self.assertTrue(tools["vecto_load_transition"]["description"].startswith("WRITE:"))
		self.assertNotIn("Args:", tools["vecto_load_get"]["description"])

	def test_docstring_prefix_is_enforced(self):
		def no_prefix(x: str) -> dict:
			"""Does a thing."""

		def wrong_prefix(x: str) -> dict:
			"""WRITE: does a thing."""

		self.assertRaises(TypeError, self._temp_tool, True, no_prefix)
		self.assertRaises(TypeError, self._temp_tool, True, wrong_prefix)

	def test_source_detection(self):
		self.assertEqual(registry.current_source(), "api")
		with patch.object(registry.frappe.local, "request", SimpleNamespace(path="/api/v2/mcp"), create=True):
			self.assertEqual(registry.current_source(), "mcp")
			self.assertEqual(registry.service_source(), "MCP")
		with CapturedAudit() as audit:
			registry.call_tool("vecto_load_search", {"limit": 1})
		self.assertEqual(audit.rows[0]["source"], "chat")
		self.assertEqual(audit.rows[0]["tool"], "vecto_load_search")
		self.assertEqual(audit.rows[0]["status"], "Success")

	def test_read_tool_error_raises_validation_error(self):
		def failing_read(x: str = "a") -> dict:
			"""READ: always fails."""
			raise VectoError("BROKEN", "It broke", "Try again")

		wrapper = self._temp_tool(True, failing_read)
		with CapturedAudit() as audit:
			with self.assertRaises(frappe.ValidationError) as ctx:
				wrapper(x="a")
		self.assertIn("BROKEN: It broke (Try again)", str(ctx.exception))
		self.assertNotIsInstance(ctx.exception, VectoError)
		self.assertEqual((audit.rows[0]["status"], audit.rows[0]["error_code"]), ("Error", "BROKEN"))

	def test_write_tool_error_returns_error_shape(self):
		def failing_write(x: str = "a", dry_run: bool = True, idempotency_key: str | None = None) -> dict:
			"""WRITE: always fails."""
			raise VectoError("BROKEN", "It broke")

		with CapturedAudit() as audit:
			result = self._temp_tool(False, failing_write)(x="a", dry_run=False, idempotency_key="k-err")
		self.assertEqual(
			result, {"ok": False, "errors": [{"code": "BROKEN", "message": "It broke", "hint": None}]}
		)
		self.assertEqual(audit.rows[0]["error_code"], "BROKEN")
		self.assertEqual(audit.rows[0]["dry_run"], 0)

	def test_other_exceptions_pass_through_and_are_audited(self):
		def denied(x: str = "a") -> dict:
			"""READ: always denied."""
			raise frappe.PermissionError("no")

		with CapturedAudit() as audit:
			self.assertRaises(frappe.PermissionError, self._temp_tool(True, denied))
		self.assertEqual(audit.rows[0]["error_code"], "PermissionError")

	def test_audit_failure_does_not_fail_the_call(self):
		with patch.object(registry.frappe, "enqueue", side_effect=ConnectionError("redis down")):
			result = registry.call_tool("vecto_load_search", {"limit": 1})
		self.assertIn("items", result)

	def test_redaction_and_truncation(self):
		text = registry.redact(
			{"password": "p", "nested": {"API_KEY": "k", "ok": 1}, "list": [{"token": "t"}]}
		)
		self.assertEqual(
			json.loads(text),
			{"password": "***", "nested": {"API_KEY": "***", "ok": 1}, "list": [{"token": "***"}]},
		)
		self.assertLessEqual(len(registry.redact({"big": "x" * 50_000}).encode()), registry.MAX_ARGS_BYTES)

	def test_write_audit_inserts_row(self):
		name = registry.write_audit(
			{
				"tool": "vecto_load_get",
				"method": "vecto.api.load.get",
				"source": "mcp",
				"user": "Administrator",
				"status": "Success",
				"args": "{}",
			}
		)
		self.assertEqual(frappe.db.get_value("Vecto Tool Call", name, "source"), "mcp")


class TestWriteContract(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.calls = []

	def tearDown(self):
		for name in [n for n in registry._REGISTRY if n.startswith("vecto_test_")]:
			registry._REGISTRY.pop(name)

	def _tool(self):
		calls = self.calls

		def record(x: str = "a", dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
			"""WRITE: records its calls."""
			calls.append((x, dry_run, idempotency_key))
			return {"ok": True, "x": x}

		return registry.vecto_tool(read_only=False, name="vecto_test_record")(record)

	def test_write_signature_is_enforced(self):
		def no_key(dry_run: bool = True) -> dict:
			"""WRITE: no key."""

		def commits_by_default(dry_run: bool = False, idempotency_key: str | None = None) -> dict:
			"""WRITE: unsafe default."""

		for fn in (no_key, commits_by_default):
			self.assertRaises(TypeError, registry.vecto_tool(read_only=False, name="vecto_test_bad"), fn)

	def test_dry_run_is_default_and_audited(self):
		with CapturedAudit() as audit:
			self.assertEqual(self._tool()(x="b"), {"ok": True, "x": "b"})
		self.assertEqual(self.calls, [("b", True, None)])
		self.assertEqual(audit.rows[0]["dry_run"], 1)

	def test_commit_requires_a_key(self):
		with CapturedAudit() as audit:
			result = self._tool()(x="b", dry_run=False)
		self.assertEqual(result["errors"][0]["code"], "IDEMPOTENCY_KEY_REQUIRED")
		self.assertEqual(self.calls, [])
		self.assertEqual(audit.rows[0]["error_code"], "IDEMPOTENCY_KEY_REQUIRED")

	def test_idempotency_key_header_is_used(self):
		request = SimpleNamespace(path="/api/method/x", headers={})
		with (
			CapturedAudit() as audit,
			patch.object(registry.frappe.local, "request", request, create=True),
			patch.object(registry.frappe, "get_request_header", return_value="hdr-1"),
		):
			self._tool()(x="b", dry_run="0")
		self.assertEqual(self.calls, [("b", "0", "hdr-1")])
		self.assertEqual(audit.rows[0]["idempotency_key"], "hdr-1")

	def test_retry_replays_and_is_audited(self):
		tool, key = self._tool(), f"k-{frappe.generate_hash(length=8)}"
		with CapturedAudit() as audit:
			first = tool(x="b", dry_run=False, idempotency_key=key)
			again = tool(x="b", dry_run=False, idempotency_key=key)
		self.assertEqual(len(self.calls), 1)
		self.assertEqual(again, {**first, "replayed": True})
		self.assertEqual([r["replayed"] for r in audit.rows], [0, 1])

	def test_same_key_other_args_conflicts(self):
		tool, key = self._tool(), f"k-{frappe.generate_hash(length=8)}"
		with CapturedAudit():
			tool(x="b", dry_run=False, idempotency_key=key)
			result = tool(x="c", dry_run=False, idempotency_key=key)
		self.assertEqual(result["errors"][0]["code"], "IDEMPOTENCY_CONFLICT")
		self.assertEqual(len(self.calls), 1)
