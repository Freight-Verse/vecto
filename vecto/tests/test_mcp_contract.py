# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Vecto tools through Frappe's built-in /api/v2/mcp (ADR-0007). These requests commit; tearDown cleans up."""

import json
from unittest.mock import patch

import frappe
from frappe.mcp.test_utils import McpTestCase

from vecto.mcp import registry
from vecto.services.status import category_of, default_status
from vecto.tests.test_load_lifecycle import make_load


class TestVectoToolsOverMcp(McpTestCase):
	def setUp(self):
		super().setUp()
		frappe.get_doc("User", self.user).add_roles("Dispatcher")
		self.mcp_was = frappe.db.get_single_value("System Settings", "enable_mcp")
		frappe.db.set_single_value("System Settings", "enable_mcp", 1)
		self.load = make_load(po_number="_TMCP-1")
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		self.audit = []
		self._enqueue = patch.object(registry.frappe, "enqueue", side_effect=self._capture)
		self._enqueue.start()

	def _capture(self, method, *args, **kwargs):
		if method == "vecto.mcp.registry.write_audit":
			self.audit.append(kwargs["row"])

	def tearDown(self):
		self._enqueue.stop()
		frappe.set_user("Administrator")
		frappe.db.set_single_value("System Settings", "enable_mcp", self.mcp_was)
		frappe.delete_doc("Load Order", self.load.name, force=True, ignore_permissions=True)
		frappe.db.delete("Vecto Idempotency Key", {"user": self.user})
		frappe.db.commit()  # nosemgrep
		super().tearDown()

	def tool(self, name, **arguments):
		response = self.request(
			{
				"jsonrpc": "2.0",
				"id": 1,
				"method": "tools/call",
				"params": {"name": name, "arguments": arguments},
			}
		)
		self.assertEqual(response.status_code, 200, response.data)
		result = response.json["result"]
		self.assertFalse(result.get("isError"), result)
		return result["structuredContent"]

	def call(self, method, **args):
		return self.tool("call_method", method=method, args=args)["result"]

	def test_report_tools(self):
		head = {"range", "currency", "currencies", "left_out", "kpis"}
		margin = self.call("vecto.api.report.margin", period="30d", currency="USD")
		self.assertLessEqual(head | {"customers", "lanes"}, set(margin))
		self.assertEqual(set(margin["kpis"]), {"revenue", "margin", "margin_pct", "loads", "margin_per_load"})
		self.assertEqual((margin["range"]["period"], margin["currency"]), ("30d", "USD"))
		carriers = self.call(
			"vecto.api.report.carriers", period="custom", date_from="2019-03-01", date_to="2019-03-31"
		)
		self.assertLessEqual(head | {"carriers", "min_loads", "limits"}, set(carriers))
		on_time = self.call("vecto.api.report.on_time")
		self.assertEqual(
			set(on_time["kpis"]),
			{"on_time_pickup", "on_time_delivery", "late_loads", "average_delay_minutes"},
		)
		self.assertIn(on_time["by"], ("week", "month"))
		bad = self.request(
			{
				"jsonrpc": "2.0",
				"id": 1,
				"method": "tools/call",
				"params": {
					"name": "call_method",
					"arguments": {"method": "vecto.api.report.margin", "args": {"period": "week"}},
				},
			}
		)
		self.assertIn("INVALID_RANGE", json.dumps(bad.json))
		denied = self.request(  # a Dispatcher doesn't read receivables aging
			{
				"jsonrpc": "2.0",
				"id": 1,
				"method": "tools/call",
				"params": {
					"name": "call_method",
					"arguments": {"method": "vecto.api.report.aging", "args": {}},
				},
			}
		)
		self.assertNotIn("buckets", json.dumps(denied.json))

	def test_exception_tools(self):
		frappe.set_user("Administrator")
		row = frappe.get_doc(
			{
				"doctype": "Load Exception",
				"load_order": self.load.name,
				"exception_type": "Other",
				"title": "MCP",
			}
		).insert()
		frappe.set_user(self.user)
		try:
			found = self.call("vecto.api.exception.search", load=self.load.name)
			self.assertTrue(
				{"items", "total", "counts", "types", "next_cursor", "has_more", "can_open"} <= set(found)
			)
			self.assertEqual(found["items"][0]["exception_number"], row.exception_number)
			one = self.call("vecto.api.exception.get", exception=row.exception_number)
			self.assertTrue(
				{"timeline", "recipients", "can_email", "actions", "reasons", "modified"} <= set(one)
			)
			opened = self.call(
				"vecto.api.exception.open",
				load=self.load.name,
				exception_type="Document Problem",
				title="BOL",
			)
			self.assertTrue(opened["ok"] and opened["dry_run"], opened["errors"])
			assigned = self.call("vecto.api.exception.assign", exception=row.name)
			self.assertTrue(assigned["ok"] and assigned["dry_run"], assigned["errors"])
			snoozed = self.call("vecto.api.exception.snooze", exception=row.name, minutes=1)
			self.assertEqual(snoozed["errors"][0]["code"], "INVALID_VALUE")
			self.assertEqual(set(snoozed["errors"][0]), {"code", "message", "hint", "field"})
			resolved = self.call(
				"vecto.api.exception.resolve", exception=row.name, reason="Other", note="Done"
			)
			self.assertTrue(resolved["ok"] and resolved["dry_run"], resolved["errors"])
			types = self.call("vecto.api.exception_type.search")
			self.assertEqual(set(types), {"items", "can_edit", "options"})
			self.assertIn("manual", types["options"]["rule"])
			self.assertEqual(types["options"]["severity"], ["Critical", "Warning", "Info"])
			self.assertIn("", types["options"]["color"])  # an empty color takes the severity's
			self.assertTrue({"rule", "severity", "act_within_minutes"} <= set(types["items"][0]))
			refused = self.call("vecto.api.exception_type.save", values={"exception_type_name": "X"})
			self.assertEqual(refused["errors"][0]["code"], "NOT_PERMITTED")  # TMS Admins only
			reasons = self.call("vecto.api.exception_reason.search")
			self.assertTrue({"name", "category"} <= set(reasons["items"][0]))
			self.assertIn("Cleared", reasons["options"]["category"])
			again = self.call("vecto.api.exception_reason.save", name="Other", values={"sequence": 5})
			self.assertEqual(again["errors"][0]["code"], "NOT_PERMITTED")
		finally:
			frappe.set_user("Administrator")
			frappe.delete_doc("Load Exception", row.name, force=True, ignore_permissions=True)

	def test_search_methods_lists_vecto_tools(self):
		from frappe.api import discovery

		# Normally a background job; nothing runs jobs in tests. Only Vecto's methods: building it for every app
		# imports all of Frappe and ERPNext, which took 100 s of a cold CI run. The search itself is Frappe's own.
		# Afterwards the partial cache is dropped, so the site's next discovery call builds the full one.
		keys = (
			discovery.PYTHON_METHOD_CACHE_KEY,
			discovery.PYTHON_SEARCH_CACHE_KEY,
			discovery.DOCTYPE_METHOD_CACHE_KEY,
			discovery.DOCTYPE_SEARCH_CACHE_KEY,
		)
		self.addCleanup(lambda: [frappe.cache.delete_value(k) for k in keys])
		every = discovery._discover_whitelisted_method_paths
		with (
			patch.object(
				discovery,
				"_discover_whitelisted_method_paths",
				lambda: [p for p in every() if p.startswith("vecto.")],
			),
			patch.object(discovery, "_discover_doctype_methods", list),
		):
			discovery.build_cache()
		found = json.dumps(self.tool("search_methods", query="vecto.api.load"))
		for method in (
			"search",
			"summary",
			"stop_events",
			"get",
			"activity",
			"allowed_transitions",
			"transition",
			"update",
			"add_comment",
			"create",
			"assign_dispatch",
			"overview",
			"attention",
			"missing",
			"mark_pod_received",
			"record_stop_time",
		):
			self.assertIn(f"vecto.api.load.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.tender"))
		for method in ("carrier_options", "create", "respond", "cancel", "counter"):
			self.assertIn(f"vecto.api.tender.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.invoice"))
		for method in ("for_load", "create_sales", "create_purchase", "create_supplemental"):
			self.assertIn(f"vecto.api.invoice.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.billing"))
		for method in ("queue", "create_invoices"):
			self.assertIn(f"vecto.api.billing.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.freight_bill"))
		for method in ("search", "get", "create", "approve", "dispute", "resolve", "approve_matched"):
			self.assertIn(f"vecto.api.freight_bill.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.charge"))
		for method in ("search", "suggest_quantity", "pending", "save_code", "add", "approve", "reject"):
			self.assertIn(f"vecto.api.charge.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.carrier"))
		for method in ("search", "get", "compliance", "create", "update", "compliance_events"):
			self.assertIn(f"vecto.api.carrier.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.compliance_region"))
		for method in ("get", "update", "run_now", "update_policy", "set_default"):
			self.assertIn(f"vecto.api.compliance_region.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.ui"))
		for method in ("registry", "space"):
			self.assertIn(f"vecto.api.ui.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.customer"))
		for method in ("search", "get", "credit", "create", "update"):
			self.assertIn(f"vecto.api.customer.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.facility"))
		for method in ("search", "get", "create", "update"):
			self.assertIn(f"vecto.api.facility.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.dispatch"))
		for method in ("board", "fleet", "plan_trip"):
			self.assertIn(f"vecto.api.dispatch.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.capacity"))
		for method in ("search", "create", "close"):
			self.assertIn(f"vecto.api.capacity.{method}", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.search"))
		self.assertIn("vecto.api.search.everything", found)
		found = json.dumps(self.tool("search_methods", query="vecto.api.transition_rule"))
		for method in ("search", "get", "save", "delete"):
			self.assertIn(f"vecto.api.transition_rule.{method}", found)

	def test_home_tools_return_the_documented_shape(self):
		overview = self.call("vecto.api.load.overview")
		self.assertEqual(len(overview["by_category"]), 10)
		self.assertEqual(set(overview["today"]), {"date", "pickups", "deliveries", "at_risk"})
		attention = self.call("vecto.api.load.attention", limit=5)
		self.assertEqual(set(attention), {"items", "total"})
		self.assertLessEqual(len(attention["items"]), 5)

	def test_missing_returns_the_documented_shape(self):
		one = self.call("vecto.api.load.missing", load_id=self.load.load_number)
		(item,) = one["items"]
		self.assertEqual(
			set(item), {"load", "load_number", "url", "category", "next_category", "items", "count"}
		)
		self.assertEqual(item["load"], self.load.name)
		for missing in item["items"]:
			self.assertEqual(set(missing), {"code", "severity", "message", "detail", "fix"})
			self.assertEqual(set(missing["fix"]), {"tab", "action", "carrier", "stop"})
		many = self.call("vecto.api.load.missing", load_ids=[self.load.name])
		self.assertEqual([i["load"] for i in many["items"]], [self.load.name])
		for bad in ({}, {"load_ids": [self.load.name] * 51}):
			response = self.request(
				{
					"jsonrpc": "2.0",
					"id": 1,
					"method": "tools/call",
					"params": {
						"name": "call_method",
						"arguments": {"method": "vecto.api.load.missing", "args": bad},
					},
				}
			)
			self.assertIn("INVALID_LIMIT", json.dumps(response.json))

	def test_search_everything_returns_the_documented_shape(self):
		result = self.call("vecto.api.search.everything", query="_TMCP-1", limit=3)
		self.assertEqual(result["query"], "_TMCP-1")
		loads = next(g for g in result["groups"] if g["type"] == "load")
		self.assertEqual((loads["total"], loads["items"][0]["id"]), (1, self.load.name))
		self.assertEqual(set(loads["items"][0]), {"id", "title", "subtitle", "note", "tone"})

	def test_ui_tools_return_contexts_and_bindings(self):
		found = {c["id"]: c for c in self.call("vecto.api.ui.registry")}
		self.assertEqual(
			found["vecto.load.summary"]["contexts"], [{"doctype": "Load Order", "required": True}]
		)
		self.assertEqual(found["vecto.load.list"]["gives"], ["Load Order"])
		for page in self.call("vecto.api.ui.space")["pages"]:
			for block in page["blocks"]:
				self.assertEqual((block["bindings"], block["takes"], block["message"]), ({}, [], None))

	def test_read_call_is_audited_despite_rollback(self):
		result = self.call("vecto.api.load.search", query="_TMCP-1")
		self.assertEqual([i["name"] for i in result["items"]], [self.load.name])
		self.assertEqual(len(self.audit), 1)
		row = self.audit[0]
		self.assertEqual(
			(row["tool"], row["source"], row["status"], row["user"]),
			("vecto_load_search", "mcp", "Success", self.user),
		)
		# The row travels outside the rolled-back request; the job then inserts it.
		frappe.set_user("Administrator")
		name = registry.write_audit(row)
		self.assertEqual(frappe.db.get_value("Vecto Tool Call", name, "source"), "mcp")
		frappe.db.rollback()

	def test_search_with_list_filters_sort_and_total(self):
		result = self.call(
			"vecto.api.load.search",
			query="_TMCP-1",
			status_category=["Draft", "Planning"],
			status_category_not=["Cancelled"],
			carrier_assigned=False,
			sort=[{"field": "pickup_date", "dir": "asc"}],
		)
		self.assertEqual([i["name"] for i in result["items"]], [self.load.name])
		self.assertEqual(result["total"], 1)
		for key in ("dispatcher_title", "total_sell", "margin", "equipment_type", "weight_uom", "modified"):
			self.assertIn(key, result["items"][0])

	def test_get_and_allowed_transitions(self):
		summary = self.call("vecto.api.load.get", load=self.load.name)
		self.assertEqual(summary["name"], self.load.name)
		self.assertEqual(summary["status_category"], "Draft")
		allowed = self.call("vecto.api.load.allowed_transitions", load=self.load.name)
		self.assertIn("Planning", {row["category"] for row in allowed})

	def test_transition_preview_then_commit(self):
		planning = default_status("Planning")
		preview = self.call("vecto.api.load.transition", load=self.load.name, to_status=planning)
		self.assertTrue(preview["ok"] and preview["dry_run"])
		self.assertEqual(category_of(frappe.db.get_value("Load Order", self.load.name, "status")), "Draft")

		done = self.call(
			"vecto.api.load.transition",
			load=self.load.name,
			to_status=planning,
			dry_run=False,
			idempotency_key="mcp-1",
		)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(frappe.db.get_value("Load Order", self.load.name, "status"), planning)
		self.assertEqual(frappe.db.get_value("Load Status Log", done["status_log"], "source"), "MCP")
		self.assertEqual([r["source"] for r in self.audit], ["mcp", "mcp"])
		self.assertEqual(self.audit[1]["idempotency_key"], "mcp-1")

	def test_commit_twice_with_one_key_acts_once(self):
		planning = default_status("Planning")
		args = {
			"load": self.load.name,
			"to_status": planning,
			"dry_run": False,
			"idempotency_key": "mcp-twice",
		}
		first = self.call("vecto.api.load.transition", **args)
		again = self.call("vecto.api.load.transition", **args)
		self.assertTrue(first["ok"], first["errors"])
		self.assertFalse(first["replayed"])
		self.assertTrue(again["replayed"])
		self.assertEqual(again["status_log"], first["status_log"])
		self.assertEqual(first["preview"]["changes"][0]["to"], planning)
		logs = frappe.get_all("Load Status Log", filters={"parent": self.load.name, "status": planning})
		self.assertEqual(len(logs), 1)

	def test_update_preview_commit_and_replay(self):
		modified = self.call("vecto.api.load.get", load=self.load.name)["modified"]
		preview = self.call(
			"vecto.api.load.update", load=self.load.name, changes={"po_number": "_TMCP-2"}, modified=modified
		)
		self.assertTrue(preview["ok"] and preview["dry_run"], preview["errors"])
		self.assertEqual(frappe.db.get_value("Load Order", self.load.name, "po_number"), "_TMCP-1")

		args = {
			"load": self.load.name,
			"changes": {"po_number": "_TMCP-2"},
			"modified": modified,
			"dry_run": False,
			"idempotency_key": "mcp-update",
		}
		first = self.call("vecto.api.load.update", **args)
		again = self.call("vecto.api.load.update", **args)
		self.assertTrue(first["ok"], first["errors"])
		self.assertTrue(again["replayed"])
		self.assertEqual(frappe.db.get_value("Load Order", self.load.name, "po_number"), "_TMCP-2")

		stale = self.call(
			"vecto.api.load.update",
			load=self.load.name,
			changes={"po_number": "_TMCP-3"},
			modified=modified,
			dry_run=False,
			idempotency_key="mcp-update-2",
		)
		self.assertEqual([e["code"] for e in stale["errors"]], ["LOAD_CHANGED"])

	def test_mark_pod_received_preview_then_commit_once(self):
		frappe.db.set_value("Load Order", self.load.name, "status", default_status("Delivered"))
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		preview = self.call("vecto.api.load.mark_pod_received", load=self.load.load_number)
		self.assertTrue(preview["ok"] and preview["dry_run"], preview["errors"])
		self.assertEqual(set(preview), {"ok", "dry_run", "replayed", "load", "modified", "preview", "errors"})
		args = {"load": self.load.name, "dry_run": False, "idempotency_key": "mcp-pod"}
		first = self.call("vecto.api.load.mark_pod_received", **args)
		again = self.call("vecto.api.load.mark_pod_received", **args)
		self.assertTrue(first["ok"], first["errors"])
		self.assertTrue(again["replayed"])
		self.assertEqual(frappe.db.get_value("Load Order", self.load.name, "pod_received"), 1)

	def test_record_stop_time_preview_then_commit_once(self):
		frappe.db.set_value("Load Order", self.load.name, "status", default_status("In Transit"))
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		stop = self.call("vecto.api.load.get", load=self.load.name)["stops"][0]["name"]
		args = {"load": self.load.load_number, "stop": stop, "actual": "2026-01-05 08:00:00"}
		preview = self.call("vecto.api.load.record_stop_time", **args)
		self.assertTrue(preview["ok"] and preview["dry_run"], preview["errors"])
		self.assertEqual(preview["preview"]["changes"][0]["to"], "2026-01-05 08:00:00")
		args.update(dry_run=False, idempotency_key="mcp-stop-time")
		first = self.call("vecto.api.load.record_stop_time", **args)
		again = self.call("vecto.api.load.record_stop_time", **args)
		self.assertTrue(first["ok"], first["errors"])
		self.assertTrue(again["replayed"])
		self.assertTrue(frappe.db.get_value("Load Stop Detail", stop, "actual_datetime"))
		left = self.call(
			"vecto.api.load.record_stop_time", load=self.load.name, stop=stop, departure="2026-01-05 07:00:00"
		)
		self.assertEqual(left["errors"][0]["code"], "DEPARTURE_BEFORE_ARRIVAL")
		self.assertEqual(set(left["errors"][0]), {"code", "message", "hint", "field"})

	def test_tender_counter_preview_then_commit_once(self):
		from vecto.services import tendering
		from vecto.tests.test_tendering import carrier

		frappe.db.set_value("Load Order", self.load.name, "sell_rate", 2300)
		tender = tendering.create_tender(
			self.load.name, carrier("_Test Carrier MCP Counter"), 1850, dry_run=False
		)["tender"]
		self.addCleanup(lambda: frappe.delete_doc("Tender", tender, force=True, ignore_permissions=True))
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		preview = self.call("vecto.api.tender.counter", tender=tender, rate=1950, side="Carrier")
		self.assertTrue(preview["ok"] and preview["dry_run"], preview["errors"])
		self.assertEqual(set(preview["margin"]["after"]), {"rate", "margin", "margin_pct", "band"})
		args = {
			"tender": tender,
			"rate": 1950,
			"side": "Carrier",
			"dry_run": False,
			"idempotency_key": "mcp-counter",
		}
		first = self.call("vecto.api.tender.counter", **args)
		again = self.call("vecto.api.tender.counter", **args)
		self.assertTrue(first["ok"], first["errors"])
		self.assertTrue(again["replayed"])
		self.assertEqual(float(frappe.db.get_value("Tender", tender, "offered_rate")), 1950)
		bad = self.call("vecto.api.tender.counter", tender=tender, rate=0, side="Us")
		self.assertEqual(set(bad["errors"][0]), {"code", "message", "hint"})

	def test_transition_rule_tools_preview_commit_once_and_read(self):
		from vecto.services.status import default_status

		frappe.get_doc("User", self.user).add_roles("TMS Admin")
		self.addCleanup(
			lambda: (
				frappe.get_doc("User", self.user).remove_roles("TMS Admin") or frappe.db.commit()
			)  # nosemgrep
		)
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		values = {"from_status": default_status("Planning"), "to_status": default_status("Tendering")}
		values["fields"] = ["po_number"]
		preview = self.call("vecto.api.transition_rule.save", rule=values)
		self.assertTrue(preview["ok"] and preview["dry_run"], preview["errors"])
		args = {"rule": values, "dry_run": False, "idempotency_key": "mcp-rule"}
		first = self.call("vecto.api.transition_rule.save", **args)
		again = self.call("vecto.api.transition_rule.save", **args)
		self.assertTrue(first["ok"], first["errors"])
		self.assertTrue(again["replayed"])
		name = first["rule"]["name"]
		self.addCleanup(
			lambda: frappe.db.delete("Load Status Transition", {"name": name}) or frappe.db.commit()
		)
		found = self.call("vecto.api.transition_rule.search", to_status=values["to_status"])
		self.assertIn(name, [r["name"] for r in found["rules"]])
		self.assertEqual(
			set(self.call("vecto.api.transition_rule.get", rule=name)),
			{
				"name",
				"from_status",
				"to_status",
				"customer",
				"load_type",
				"is_active",
				"requires_reason",
				"roles",
			}
			| {"fields", "missing", "description", "modified"},
		)
		bad = self.call("vecto.api.transition_rule.save", rule={**values, "to_status": values["from_status"]})
		self.assertEqual(set(bad["errors"][0]), {"code", "message", "hint"})
		gone = self.call(
			"vecto.api.transition_rule.delete", rule=name, dry_run=False, idempotency_key="mcp-rule-delete"
		)
		self.assertTrue(gone["ok"], gone["errors"])

	def test_facility_tools_preview_commit_once_and_read(self):
		values = {
			"location_name": "_Test Facility MCP",
			"time_zone": "America/Chicago",
			"hours": [{"day": "Monday", "receiving_from": "06:00", "receiving_to": "18:00"}],
			"contacts": [{"contact_name": "Dock office"}],
		}
		preview = self.call("vecto.api.facility.create", values=values)
		self.assertTrue(preview["ok"] and preview["dry_run"], preview["errors"])
		args = {"values": values, "dry_run": False, "idempotency_key": "mcp-facility"}
		first = self.call("vecto.api.facility.create", **args)
		again = self.call("vecto.api.facility.create", **args)
		try:
			self.assertTrue(first["ok"], first["errors"])
			self.assertTrue(again["replayed"])
			self.assertEqual(frappe.db.count("TMS Location", {"location_name": "_Test Facility MCP"}), 1)
			found = self.call("vecto.api.facility.search", query="_Test Facility MCP")
			self.assertEqual(
				set(found),
				{"items", "total", "next_cursor", "has_more"},
			)
			got = self.call("vecto.api.facility.get", facility_id=first["facility"])
			self.assertEqual(got["hours"][0]["receiving_from"], "06:00")
			self.assertTrue({"contacts", "holidays", "last_90_days", "modified", "editable"} <= set(got))
			update = self.call(
				"vecto.api.facility.update",
				facility_id=first["facility"],
				changes={"dock_notes": "Gate 3"},
				modified="2020-01-01 00:00:00",
			)
			self.assertEqual(update["errors"][0]["code"], "FACILITY_CHANGED")
			self.assertEqual(set(update["errors"][0]), {"code", "message", "hint", "field"})
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("TMS Location", {"location_name": "_Test Facility MCP"})
			frappe.db.commit()  # nosemgrep: the MCP request committed it

	def test_dispatch_and_capacity_tools(self):
		board = self.call("vecto.api.dispatch.board")
		self.assertEqual(
			set(board),
			{"day", "days", "counts", "needs_carrier", "timeline", "can_tender", "shown", "truncated"},
		)
		self.assertEqual(set(board["counts"]), {"pickups", "needs_carrier", "not_dispatched", "problems"})
		self.assertEqual(
			set(self.call("vecto.api.dispatch.fleet")), {"day", "drivers", "vehicles", "can_plan"}
		)
		from vecto.tests.test_tendering import carrier as make_carrier

		carrier = make_carrier("_Test Carrier MCP Capacity")
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		values = {"carrier": carrier, "empty_state": "TX", "free_from": f"{frappe.utils.nowdate()} 06:00:00"}
		preview = self.call("vecto.api.capacity.create", values=values)
		self.assertTrue(preview["ok"] and preview["dry_run"], preview["errors"])
		args = {"values": values, "dry_run": False, "idempotency_key": "mcp-capacity"}
		first = self.call("vecto.api.capacity.create", **args)
		again = self.call("vecto.api.capacity.create", **args)
		try:
			self.assertTrue(first["ok"], first["errors"])
			self.assertTrue(again["replayed"])
			self.assertEqual(again["capacity"], first["capacity"])
			found = self.call("vecto.api.capacity.search")
			self.assertIn(first["capacity"], [i["capacity"] for i in found["items"]])
			stale = self.call(
				"vecto.api.capacity.close", capacity_id=first["capacity"], modified="2020-01-01 00:00:00"
			)
			self.assertEqual(stale["errors"][0]["code"], "CAPACITY_CHANGED")
			self.assertEqual(set(stale["errors"][0]), {"code", "message", "hint", "field"})
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("Carrier Capacity", {"name": first.get("capacity")})
			frappe.db.commit()  # nosemgrep: the MCP request committed it

	def _as_admin(self):
		"""Settings are for TMS Admins (brief 0037): a Dispatcher is refused, then the test user gets the role."""
		refused = self.call("vecto.api.settings.update", changes={"refresh_interval": 30})
		self.assertEqual(refused["errors"][0]["code"], "NOT_PERMITTED")
		frappe.get_doc("User", self.user).add_roles("TMS Admin")
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		self.addCleanup(self._drop_admin)

	def _drop_admin(self):
		frappe.set_user("Administrator")
		frappe.get_doc("User", self.user).remove_roles("TMS Admin")
		frappe.db.commit()  # nosemgrep

	def test_settings_tools(self):
		self._as_admin()
		got = self.call("vecto.api.settings.get")
		self.assertEqual(
			set(got),
			{
				"modified",
				"can_edit",
				"values",
				"titles",
				"keys",
				"number_formats",
				"ai_models",
				"intake_model_ready",
				"intake_paused",
				"chat_destinations",
			},
		)
		self.assertTrue(all(isinstance(v, bool) for v in got["keys"].values()))  # keys never leave the server
		now = got["values"]["refresh_interval"]
		new = 55 if now != 55 else 65
		preview = self.call("vecto.api.settings.update", changes={"refresh_interval": new})
		self.assertTrue(preview["ok"] and preview["dry_run"], preview["errors"])
		args = {"changes": {"refresh_interval": new}, "dry_run": False, "idempotency_key": "mcp-settings"}
		try:
			first = self.call("vecto.api.settings.update", **args)
			again = self.call("vecto.api.settings.update", **args)
			self.assertTrue(first["ok"], first["errors"])
			self.assertTrue(again["replayed"])
			bad = self.call("vecto.api.settings.update", changes={"vecto_settings": 1})
			self.assertEqual(set(bad["errors"][0]), {"code", "message", "hint", "field"})
		finally:
			frappe.set_user("Administrator")
			frappe.db.set_single_value("TMS Settings", "refresh_interval", now)
			frappe.db.commit()  # nosemgrep: the MCP request committed it

	def test_ai_intake_status_tool(self):
		got = self.call("vecto.api.ai.intake_status")  # a Dispatcher works Intake
		self.assertEqual(set(got), {"ready", "reads_documents", "model", "model_ready", "reason"})
		self.assertIsInstance(got["ready"], bool)
		if not got["ready"]:
			self.assertTrue(got["reason"])

	def test_intake_tools(self):
		from vecto.services import intake

		frappe.set_user("Administrator")
		made = frappe.get_doc(
			{"doctype": intake.DOCTYPE, "source": "Upload", "subject": "_MCP Intake", "state": "New"}
		)
		made.flags.vecto_intake = True
		made.insert(ignore_permissions=True)
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		try:
			got = self.call("vecto.api.intake.search", view="open")
			self.assertEqual(set(got), {"items", "next_cursor", "open_count", "can_work", "reading"})
			self.assertTrue(got["can_work"])  # a Dispatcher works Intake
			row = next(i for i in got["items"] if i["name"] == made.name)
			self.assertLessEqual(
				{"subject", "state", "document_type", "match", "match_reason", "file_count"}, set(row)
			)
			one = self.call("vecto.api.intake.get", name=made.name)
			self.assertLessEqual({"fields", "files", "body", "summary", "read_error", "can_work"}, set(one))
			out = self.call("vecto.api.intake.edit", name=made.name, document_type="POD")
			self.assertTrue(out["ok"], out["errors"])
			self.assertTrue(out["dry_run"])
			out = self.call("vecto.api.intake.confirm", name=made.name)
			self.assertEqual(out["errors"][0]["code"], "NO_TYPE")  # the edit above was a dry run
			self.assertEqual(set(out["errors"][0]), {"code", "message", "hint", "field"})
			out = self.call("vecto.api.intake.match", name=made.name)
			self.assertEqual(out["errors"][0]["code"], "NO_CHANGE")
			out = self.call("vecto.api.intake.dismiss", name=made.name)
			self.assertTrue(out["ok"] and out["dry_run"], out["errors"])
			out = self.call("vecto.api.intake.upload", files=[])
			self.assertEqual(out["errors"][0]["code"], "NO_FILES")
			out = self.call("vecto.api.intake.read_again", name=made.name)
			self.assertIn(out["errors"][0]["code"] if out["errors"] else "OK", {"AI_NOT_SET_UP", "OK"})
		finally:
			frappe.set_user("Administrator")
			frappe.delete_doc(intake.DOCTYPE, made.name, force=True, ignore_permissions=True)
			frappe.db.commit()  # nosemgrep

	def test_load_status_document_type_and_role_layout_tools(self):
		self._as_admin()
		statuses = self.call("vecto.api.load_status.search")
		self.assertEqual(set(statuses), {"statuses", "categories", "can_edit"})
		first = statuses["statuses"][0]
		preview = self.call(
			"vecto.api.load_status.save", status=first["name"], values={"customer_label": "_MCP"}
		)
		self.assertTrue(preview["ok"] and preview["dry_run"], preview["errors"])
		moved = self.call("vecto.api.load_status.save", status=first["name"], values={"name": "x"})
		self.assertEqual(moved["errors"][0]["code"], "FIELD_NOT_EDITABLE")
		names = [s["name"] for s in statuses["statuses"]]
		same = self.call("vecto.api.load_status.reorder", order=names)
		self.assertEqual(same["errors"][0]["code"], "NO_CHANGE")
		self.assertEqual(set(same["errors"][0]), {"code", "message", "hint", "field"})
		missing = self.call("vecto.api.load_status.reorder", order=names[1:])
		self.assertEqual(missing["errors"][0]["code"], "INVALID_ORDER")

		bill_statuses = self.call("vecto.api.freight_bill_status.search")
		self.assertEqual(set(bill_statuses), {"statuses", "categories", "can_edit"})
		self.assertTrue({"bills", "in_use", "modified"} <= set(bill_statuses["statuses"][0]))
		bill_first = bill_statuses["statuses"][0]
		recolored = self.call(
			"vecto.api.freight_bill_status.save",
			status=bill_first["name"],
			values={"color": "Purple" if bill_first["color"] != "Purple" else "Gray"},
		)
		self.assertTrue(recolored["ok"] and recolored["dry_run"], recolored["errors"])
		bill_names = [s["name"] for s in bill_statuses["statuses"]]
		bill_missing = self.call("vecto.api.freight_bill_status.reorder", order=bill_names[1:])
		self.assertEqual(bill_missing["errors"][0]["code"], "INVALID_ORDER")
		self.assertEqual(set(bill_missing["errors"][0]), {"code", "message", "hint", "field"})

		quote_statuses = self.call("vecto.api.quote_status.search")
		self.assertEqual(set(quote_statuses), {"statuses", "categories", "can_edit"})
		self.assertTrue({"quotes", "in_use", "modified"} <= set(quote_statuses["statuses"][0]))
		quote_first = quote_statuses["statuses"][0]
		recolored = self.call(
			"vecto.api.quote_status.save",
			status=quote_first["name"],
			values={"color": "Purple" if quote_first["color"] != "Purple" else "Gray"},
		)
		self.assertTrue(recolored["ok"] and recolored["dry_run"], recolored["errors"])
		quote_missing = self.call(
			"vecto.api.quote_status.reorder", order=[s["name"] for s in quote_statuses["statuses"]][1:]
		)
		self.assertEqual(quote_missing["errors"][0]["code"], "INVALID_ORDER")
		self.assertEqual(set(quote_missing["errors"][0]), {"code", "message", "hint", "field"})

		tracked = self.call("vecto.api.tracking.get", load=self.load.load_number)
		self.assertTrue(
			{"stops", "eta", "events", "next_due", "every_hours", "can_log", "event_types", "sources"}
			<= set(tracked)
		)
		not_yet = self.call(
			"vecto.api.tracking.log_check_call", load=self.load.name, values={"location": "Here"}
		)
		self.assertTrue(not_yet["dry_run"])  # a new load isn't tracked yet
		self.assertEqual(not_yet["errors"][0]["code"], "NOT_TRACKING")
		self.assertEqual(set(not_yet["errors"][0]), {"code", "message", "hint", "field"})

		types = self.call("vecto.api.carrier_document_type.search")
		self.assertEqual(set(types), {"document_types", "can_edit"})
		added = self.call(
			"vecto.api.carrier_document_type.save", values={"document_type_name": "_Test MCP Doc"}
		)
		self.assertTrue(added["ok"] and added["dry_run"], added["errors"])

		view = self.call("vecto.api.role_layout.get", page="shell", scope="Role", role="Dispatcher")
		self.assertEqual(
			set(view),
			{"page", "scope", "role", "priority", "modified", "settings", "own_layouts", "can_edit"},
		)
		dry = self.call(
			"vecto.api.role_layout.save",
			page="shell",
			scope="Role",
			role="Dispatcher",
			values={"chat.open": not view["settings"][1]["value"]},
		)
		self.assertTrue(dry["ok"] and dry["dry_run"], dry["errors"])

	def test_charge_tools(self):
		from vecto.tests.test_billing import charge_code

		charge_code("_Test MCP Charge", default_amount=25)
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		codes = self.call("vecto.api.charge.search")
		self.assertEqual(set(codes), {"codes", "can_edit", "options"})
		self.assertIn("_Test MCP Charge", [c["name"] for c in codes["codes"]])
		added = self.call("vecto.api.charge.add", load=self.load.load_number, accessorial="_Test MCP Charge")
		self.assertTrue(added["ok"] and added["dry_run"], added["errors"])
		self.assertEqual(
			set(added), {"ok", "dry_run", "replayed", "load", "charge", "approval", "preview", "errors"}
		)
		self.assertEqual(added["approval"], "Approved")  # before delivery: planned
		unknown = self.call("vecto.api.charge.add", load=self.load.load_number, accessorial="_No Such Charge")
		self.assertEqual(unknown["errors"][0]["code"], "UNKNOWN_CHARGE")
		self.assertEqual(set(unknown["errors"][0]), {"code", "message", "hint", "field"})
		refused = self.call("vecto.api.charge.approve", load=self.load.load_number, charge="x")
		self.assertEqual(refused["errors"][0]["code"], "NOT_PERMITTED")  # a Dispatcher doesn't approve
		hours = self.call(
			"vecto.api.charge.suggest_quantity",
			load=self.load.load_number,
			accessorial="_Test MCP Charge",
			stop=1,
		)
		self.assertEqual(hours["errors"][0]["code"], "NOT_HOURLY")
		waiting = self.call("vecto.api.charge.pending")
		self.assertEqual(set(waiting), {"items", "total", "next_cursor", "has_more", "can_approve"})
		self.assertFalse(waiting["can_approve"])
		code = self.call(
			"vecto.api.charge.save_code", values={"accessorial_name": "_Test MCP Code", "billable_to": "Both"}
		)
		self.assertEqual(code["errors"][0]["code"], "NOT_PERMITTED")  # a Dispatcher doesn't change codes
		self.assertEqual(
			set(code), {"ok", "dry_run", "replayed", "charge_code", "modified", "url", "preview", "errors"}
		)

	def test_billing_queue_tools(self):
		queued = self.call("vecto.api.billing.queue", invoice_status="ready", limit=5)
		self.assertEqual(set(queued), {"items", "total", "next_cursor", "has_more", "can_invoice"})
		run = self.call("vecto.api.billing.create_invoices", loads=[])
		self.assertEqual(set(run), {"ok", "dry_run", "replayed", "preview", "results", "errors"})
		self.assertTrue(run["dry_run"])
		self.assertEqual(set(run["errors"][0]), {"code", "message", "hint", "field"})
		self.assertEqual(run["errors"][0]["code"], "NO_LOADS")
		args = {
			"loads": ["x"],
			"expected": "[]",
			"dry_run": True,
		}  # expected is the preview's map, or left out
		bad = self.request(
			{
				"jsonrpc": "2.0",
				"id": 2,
				"method": "tools/call",
				"params": {
					"name": "call_method",
					"arguments": {"method": "vecto.api.billing.create_invoices", "args": args},
				},
			}
		).json["result"]
		self.assertTrue(bad.get("isError"))
		self.assertIn("expected", bad["content"][0]["text"])

	def test_rate_sheet_and_fuel_tools(self):
		found = self.call("vecto.api.rate_sheet.search", limit=5)
		self.assertEqual(set(found), {"items", "total", "next_cursor", "has_more", "can_create"})
		self.assertFalse(
			found["can_create"]
		)  # the MCP user is a Dispatcher: reads rate sheets, doesn't edit them
		zones = self.call("vecto.api.rate_zone.search")
		self.assertEqual(set(zones), {"zones", "can_edit"})
		fuel = self.call("vecto.api.fuel.get")
		self.assertEqual(
			set(fuel),
			{
				"table",
				"tables",
				"fuel",
				"prices",
				"next_update",
				"loads_using",
				"can_edit",
				"can_enter_price",
			},
		)
		for method, args in (
			("vecto.api.rate_sheet.save", {"values": {"rate_sheet_name": "_X", "party_type": "Customer"}}),
			("vecto.api.rate_zone.save", {"values": {"zone_name": "_X", "states": "TX"}}),
			("vecto.api.fuel.set_price", {"price_date": "2026-12-01", "price": 3.7}),
			("vecto.api.fuel.save_table", {"values": {"table_name": "_X"}}),
		):
			out = self.call(method, **args)
			self.assertTrue(out["dry_run"], method)
			self.assertFalse(out["ok"], method)
			self.assertEqual(set(out["errors"][0]), {"code", "message", "hint", "field"}, method)
			self.assertEqual(out["errors"][0]["code"], "NOT_PERMITTED", method)

	def test_rate_sheet_tools_on_a_sheet(self):
		from vecto.tests.test_rating import line, make_sheet, shipper

		frappe.set_user("Administrator")
		sheet = make_sheet([line()], party=shipper(), rate_sheet_name="_MCP Sheet")
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		try:
			got = self.call("vecto.api.rate_sheet.get", name=sheet.rate_sheet_number)
			self.assertEqual(got["rate_sheet_number"], sheet.rate_sheet_number)
			self.assertFalse(got["can_edit"])
			self.assertTrue(set(got["lines"][0]) >= {"name", "idx", "base_rate", "rate_unit", "used"})
			lane = self.call(
				"vecto.api.rate_sheet.test_lane",
				name=sheet.name,
				origin_zip="75247",
				origin_state="TX",
				destination_zip="30308",
				destination_state="GA",
				equipment_type="Dry Van",
			)
			self.assertTrue(lane["matched"])
			self.assertEqual(lane["linehaul"], 2000)
			self.assertEqual([s["level"] for s in lane["steps"]], ["Zip", "State", "Zone"])
			row = got["lines"][0]["name"]
			for method, args in (
				("vecto.api.rate_sheet.save_line", {"name": sheet.name, "values": line(dest="TN")}),
				("vecto.api.rate_sheet.remove_line", {"name": sheet.name, "line": row}),
				("vecto.api.rate_sheet.set_dates", {"name": sheet.name, "effective_date": "2026-01-01"}),
				("vecto.api.rate_sheet.activate", {"name": sheet.name}),
				("vecto.api.rate_sheet.copy", {"name": sheet.name}),
				(
					"vecto.api.rate_sheet.import_lines",
					{"name": sheet.name, "file_url": "/private/files/x.csv"},
				),
			):
				out = self.call(method, **args)
				self.assertTrue(out["dry_run"], method)
				self.assertFalse(out["ok"], method)
				self.assertEqual(set(out["errors"][0]), {"code", "message", "hint", "field"}, method)
				self.assertEqual(out["errors"][0]["code"], "NOT_PERMITTED", method)
		finally:
			frappe.set_user("Administrator")
			frappe.delete_doc("Rate Sheet", sheet.name, force=True, ignore_permissions=True)
			frappe.db.commit()  # nosemgrep

	def test_quote_tools(self):
		from vecto.services import quote
		from vecto.tests.test_quote import place
		from vecto.tests.test_rating import equipment, shipper

		frappe.set_user("Administrator")
		equipment()
		values = {
			"shipper": shipper("_MCP Shipper Q"),
			"origin": place("_MCP Q Dallas", "Dallas", "TX", "75247"),
			"destination": place("_MCP Q Atlanta", "Atlanta", "GA", "30308"),
			"equipment_type": "Dry Van",
			"currency": "USD",
			"quoted_sell_rate": 2000,
			"quoted_buy_rate": 1600,
		}
		made = quote.save(None, values, dry_run=False)["quote"]
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		try:
			got = self.call("vecto.api.quote.search", view="open")
			self.assertTrue({"items", "total", "next_cursor", "has_more", "can_create"} <= set(got))
			got = self.call("vecto.api.quote.get", name=made["quote_number"])
			self.assertEqual(got["name"], made["name"])
			self.assertTrue({"total_sell", "margin_pct", "band", "lane_history", "can_edit"} <= set(got))
			sources = self.call(
				"vecto.api.quote.price_sources", **{k: values[k] for k in ("origin", "destination")}
			)
			self.assertEqual(
				[s["source"] for s in sources["sources"]],
				["Contract", "Recent Loads", "Carrier Quote", "Market Rate"],
			)
			out = self.call("vecto.api.quote.save", values=values)  # a Dispatcher quotes
			self.assertTrue(out["ok"], out["errors"])
			self.assertTrue(out["dry_run"])
			self.assertIsNone(out["quote"]["name"])
			out = self.call("vecto.api.quote.save", name=made["name"], values={"total_sell": 1})
			self.assertFalse(out["ok"])
			self.assertEqual(set(out["errors"][0]), {"code", "message", "hint", "field"})
			self.assertEqual(out["errors"][0]["code"], "INVALID_FIELD")
			# The actions: each dry run answers in the write shape; the refusals in the error shape.
			out = self.call("vecto.api.quote.send", name=made["name"])
			self.assertEqual(out["errors"][0]["code"], "NO_RECIPIENT")
			self.assertEqual(set(out["errors"][0]), {"code", "message", "hint", "field"})
			out = self.call("vecto.api.quote.request_approval", name=made["name"])
			self.assertEqual(out["errors"][0]["code"], "NOT_BELOW_MINIMUM")
			out = self.call("vecto.api.quote.decide_approval", name=made["name"], decision="Approved")
			self.assertEqual(out["errors"][0]["code"], "NOT_PERMITTED")  # a Dispatcher doesn't approve
			out = self.call("vecto.api.quote.mark_won", name=made["name"])
			self.assertEqual(out["errors"][0]["code"], "NOT_SENT")
			out = self.call("vecto.api.quote.create_load", name=made["name"])
			self.assertEqual(out["errors"][0]["code"], "NOT_WON")
			out = self.call("vecto.api.quote.mark_lost", name=made["name"], reason="Price")
			self.assertTrue(out["ok"], out["errors"])
			self.assertTrue(out["dry_run"])
			self.assertEqual(out["quote"]["status_category"], "Lost")
			self.assertEqual(frappe.db.get_value("Quote", made["name"], "status"), "Draft")  # dry run
		finally:
			frappe.set_user("Administrator")
			frappe.delete_doc("Quote", made["name"], force=True, ignore_permissions=True)
			frappe.db.commit()  # nosemgrep

	def test_claim_tools(self):
		from vecto.services import claims
		from vecto.services.status import default_status

		frappe.set_user("Administrator")
		frappe.db.set_value("Load Order", self.load.name, "status", default_status("Delivered"))
		lines = [{"kind": "Product", "description": "2 pallets", "amount": 900}]
		made = claims.save(None, {"load": self.load.name, "lines": lines}, dry_run=False)["claim"]
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		try:
			got = self.call("vecto.api.claim.search", view="open")
			self.assertEqual(set(got), {"items", "total", "next_cursor", "has_more", "can_create"})
			self.assertTrue(got["can_create"])  # a Dispatcher opens claims
			got = self.call("vecto.api.claim.get", name=made["claim_number"])
			self.assertEqual(got["name"], made["name"])
			self.assertTrue(
				{"net_claim", "deadlines", "rules", "progress", "attachments", "actions"} <= set(got)
			)
			self.assertEqual(got["actions"], [])  # and doesn't change them
			out = self.call("vecto.api.claim.save", values={"load": self.load.name, "lines": lines})
			self.assertTrue(out["ok"], out["errors"])
			self.assertTrue(out["dry_run"])
			self.assertIsNone(out["claim"]["name"])
			for method, args in (
				("vecto.api.claim.save", {"name": made["name"], "values": {"notes": "x"}}),
				("vecto.api.claim.file", {"name": made["name"]}),
				("vecto.api.claim.record_payment", {"name": made["name"], "amount": 10}),
				("vecto.api.claim.settle", {"name": made["name"]}),
				("vecto.api.claim.deny", {"name": made["name"], "reason": "x"}),
				("vecto.api.claim.reopen", {"name": made["name"]}),
			):
				out = self.call(method, **args)
				self.assertEqual(out["errors"][0]["code"], "NOT_PERMITTED", method)
				self.assertEqual(set(out["errors"][0]), {"code", "message", "hint", "field"})
			statuses = self.call("vecto.api.claim_status.search")
			self.assertEqual(set(statuses), {"statuses", "categories", "can_edit"})
			self.assertFalse(statuses["can_edit"])
			out = self.call(
				"vecto.api.claim_status.save",
				values={"color": "Gray"},
				status=statuses["statuses"][0]["name"],
			)
			self.assertEqual(out["errors"][0]["code"], "NOT_PERMITTED")
		finally:
			frappe.set_user("Administrator")
			frappe.delete_doc("Claim", made["name"], force=True, ignore_permissions=True)
			frappe.db.commit()  # nosemgrep

	def test_chat_tools(self):
		"""Vecto AI chat's own tools (brief 0049): the status, an empty list, a dry run, and the error shape."""
		self._as_admin()
		now = self.call("vecto.api.chat.status")
		self.assertLessEqual(
			{
				"ready",
				"reason",
				"models",
				"default",
				"can_manage",
				"max_tool_calls",
				"max_tokens",
				"tokens_today",
			},
			set(now),
		)
		listed = self.call("vecto.api.chat.conversations", limit=5)
		self.assertEqual(set(listed), {"items", "next_cursor", "has_more"})
		sent = self.call("vecto.api.chat.send", text="", dry_run=True)
		self.assertEqual(
			set(sent), {"ok", "dry_run", "replayed", "conversation", "message", "preview", "errors"}
		)
		self.assertEqual(set(sent["errors"][0]), {"code", "message", "hint", "field"})
		self.assertEqual(sent["errors"][0]["code"], "INVALID_VALUE")
		gone = self.call("vecto.api.chat.rename", name="no-such-chat", title="x", dry_run=True)
		self.assertEqual(gone["errors"][0]["code"], "NOT_FOUND")
		card = self.call("vecto.api.chat.confirm_preview", message="no-such-answer", part=0, dry_run=True)
		self.assertEqual(set(card), {"ok", "dry_run", "replayed", "preview", "errors"})
		self.assertEqual(set(card["errors"][0]), {"code", "message", "hint", "field"})
		self.assertEqual(card["errors"][0]["code"], "NOT_FOUND")

	def test_ai_models_tools(self):
		"""Settings → AI Models (brief 0050): the overview, a key test, dry runs and the error shape. Nothing commits."""
		refused = self.call("vecto.api.ai_models.connect", kind="anthropic", models=["m1"], dry_run=True)
		self.assertEqual(refused["errors"][0]["code"], "NOT_PERMITTED")
		self._as_admin()
		data = self.call("vecto.api.ai_models.providers")
		self.assertLessEqual({"providers", "models", "defaults", "roles", "chat_on", "modified"}, set(data))
		self.assertEqual({p["kind"] for p in data["providers"]}, {"anthropic", "openai", "openai_compatible"})
		found = [{"model_id": "claude-opus-5-5", "title": "Claude Opus 5.5"}]
		with patch("vecto.integrations.llm.list_models", return_value=found):
			tested = self.call("vecto.api.ai_models.test_provider", kind="anthropic", api_key="sk-test-0000")
		self.assertEqual(set(tested), {"ok", "models", "skipped", "errors"})
		self.assertEqual(set(tested["models"][0]), {"model_id", "title", "tag", "tools", "known"})
		shape = {"ok", "dry_run", "replayed", "preview", "errors"}
		with patch("vecto.integrations.llm.list_models", return_value=found):
			connected = self.call(
				"vecto.api.ai_models.connect",
				kind="anthropic",
				api_key="sk-test-0000",
				models=found,
				default_model="claude-opus-5-5",
				dry_run=True,
			)
		self.assertEqual(set(connected), shape | {"destinations", "version"})
		self.assertTrue(connected["ok"], connected["errors"])
		self.assertNotIn("sk-test-0000", json.dumps(connected))
		empty = self.call("vecto.api.ai_models.connect", kind="anthropic", models=[], dry_run=True)
		self.assertEqual(set(empty["errors"][0]), {"code", "message", "hint", "field"})
		self.assertEqual(empty["errors"][0]["code"], "INVALID_VALUE")
		gone = self.call("vecto.api.ai_models.save_model", name="no-such-model", values={"tag": "Fast"})
		self.assertEqual((set(gone), gone["errors"][0]["code"]), (shape, "NOT_FOUND"))
		extra = self.call("vecto.api.ai_models.save_defaults", values={"chat_sends_data": 1})
		self.assertEqual(extra["errors"][0]["code"], "FIELD_NOT_EDITABLE")
		key = self.call("vecto.api.ai_models.set_provider_key", kind="openai", api_key="sk-x", dry_run=True)
		self.assertEqual(set(key), shape)
		with patch("vecto.integrations.llm.list_models", return_value=[]):
			fetched = self.call("vecto.api.ai_models.fetch_models", kind="openai", dry_run=True)
		self.assertEqual(set(fetched), shape | {"added", "model_ids"})

	def test_ai_keys_tools(self):
		"""My AI Models (brief 0050 part 2): the person's own keys, a key test, dry runs and the error shape. Nothing
		commits, and a key never reaches the audit."""
		shape = {"ok", "dry_run", "replayed", "preview", "errors"}
		mine = self.call("vecto.api.ai_keys.mine")
		self.assertLessEqual({"can_add", "kinds", "keys", "company_models", "choices", "defaults"}, set(mine))
		was = frappe.db.get_single_value("TMS Settings", "personal_keys_on")
		frappe.db.set_single_value("TMS Settings", "personal_keys_on", 0)
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		self.addCleanup(frappe.db.set_single_value, "TMS Settings", "personal_keys_on", was)
		tested = self.call("vecto.api.ai_keys.test", kind="anthropic", api_key="sk-own-contract-0000")
		self.assertEqual(set(tested), {"ok", "models", "errors"})
		self.assertEqual(set(tested["errors"][0]), {"code", "message", "hint", "field"})
		self.assertEqual(tested["errors"][0]["code"], "NOT_PERMITTED")
		saved = self.call(
			"vecto.api.ai_keys.save", kind="anthropic", api_key="sk-own-contract-0000", dry_run=True
		)
		self.assertEqual((set(saved), saved["errors"][0]["code"]), (shape, "NOT_PERMITTED"))
		gone = self.call("vecto.api.ai_keys.remove", kind="openai", dry_run=True)
		self.assertEqual((set(gone), gone["errors"][0]["code"]), (shape, "NOT_FOUND"))
		start = self.call("vecto.api.ai_keys.save_defaults", default_model="own:anthropic:x", dry_run=True)
		self.assertEqual((set(start), start["errors"][0]["code"]), (shape, "MODEL_NOT_ALLOWED"))
		self.assertNotIn("sk-own-contract-0000", json.dumps(self.audit, default=str))
		self._as_admin()
		policy = self.call("vecto.api.ai_models.save_personal_keys", values={"on": 1}, dry_run=True)
		self.assertEqual(set(policy), shape)
		self.assertTrue(policy["ok"], policy["errors"])

	def test_ai_usage_tools(self):
		"""AI usage (brief 0050 part 3): the person's own use, everyone's for admins only, and Ask for More's dry run."""
		mine = self.call("vecto.api.ai_usage.summary", period="this_month")
		self.assertLessEqual(
			{"period", "start", "keys", "everyone", "tiles", "per_day", "by_model", "me"}, set(mine)
		)
		asked = self.call("vecto.api.ai_usage.ask_for_more", dry_run=True)
		self.assertEqual(set(asked), {"ok", "dry_run", "replayed", "preview", "errors"})
		self._as_admin()
		everyone = self.call("vecto.api.ai_usage.summary", period="today", keys="company", everyone=True)
		self.assertIn("by_person", everyone)

	def test_ai_action_tools(self):
		"""Suggested actions (brief 0051): a page's actions for the caller; the admin list and each write's dry run."""
		shown = self.call("vecto.api.ai_actions.for_page", page="loads")
		self.assertEqual(set(shown), {"actions", "can_manage", "load", "view"})
		self.assertEqual(set(shown["actions"][0]), {"name", "label", "prompt", "kind", "send"})
		refused = self.call(
			"vecto.api.ai_actions.save", values={"label": "x", "prompt": "x", "page": "loads"}
		)
		self.assertEqual(refused["errors"][0]["code"], "NOT_PERMITTED")
		self.assertEqual(set(refused["errors"][0]), {"code", "message", "hint", "field"})
		self._as_admin()
		over = self.call("vecto.api.ai_actions.overview")
		self.assertLessEqual(
			{"actions", "pages", "categories", "kinds", "sends", "roles", "can_edit"}, set(over)
		)
		default = next(a for a in over["actions"] if a["vecto_default"])
		shape = {"ok", "dry_run", "replayed", "preview", "errors"}
		saved = self.call(
			"vecto.api.ai_actions.save",
			values={"label": "_T contract", "prompt": "Show {view}.", "page": "loads"},
			dry_run=True,
		)
		self.assertEqual(set(saved), shape | {"action", "modified", "sort_order"})  # a new action's place
		self.assertTrue(saved["ok"], saved["errors"])
		order = [a["name"] for a in over["actions"] if a["page"] == "loads"]
		moved = self.call("vecto.api.ai_actions.reorder", page="loads", order=order[::-1], dry_run=True)
		self.assertEqual(set(moved), shape | {"changed", "version"})
		self.assertTrue(moved["ok"], moved["errors"])
		kept = self.call("vecto.api.ai_actions.delete", action=default["name"], dry_run=True)
		self.assertEqual(kept["errors"][0]["code"], "VECTO_DEFAULT")
		reset = self.call("vecto.api.ai_actions.reset_defaults", dry_run=True)
		self.assertEqual(set(reset), shape | {"changed", "version"})

	def test_ai_report_tools(self):
		"""Table and chart answers, saved as reports (brief 0052): run, fields, the list, and save's dry run."""
		ran = self.call(
			"vecto.api.ai_reports.run",
			spec={"doctype": "Load Order", "group_by": "status_category", "show_as": "bar"},
		)
		self.assertLessEqual(
			{
				"spec",
				"rows",
				"left_out",
				"total",
				"show_as",
				"description",
				"columns",
				"currencies",
				"units",
				"range",
			},
			set(ran),
		)
		self.assertEqual(set(ran["description"]), {"data", "period", "grouped_by", "measure"})
		self.assertEqual(set(ran["rows"][0]), {"key", "label", "value", "count", "currency", "unit"})
		fields = self.call("vecto.api.ai_reports.fields", doctype="Load Order")
		self.assertIn("status_category", [f["field"] for f in fields["fields"]])
		listed = self.call("vecto.api.ai_reports.search", limit=5)
		self.assertEqual(set(listed), {"items", "next_cursor", "can_save", "shareable_roles"})
		saved = self.call(
			"vecto.api.ai_reports.save",
			values={"title": "_T contract", "spec": {"doctype": "Load Order"}},
			dry_run=True,
		)
		self.assertEqual(set(saved), {"ok", "dry_run", "replayed", "preview", "errors", "report", "number"})
		for error in saved["errors"]:  # NOT_PERMITTED where chat isn't set up on this site
			self.assertEqual(set(error), {"code", "message", "hint", "field"})
		missing = self.call("vecto.api.ai_reports.delete", report="nope", dry_run=True)
		self.assertEqual(missing["errors"][0]["code"], "NOT_FOUND")

	def test_ai_job_tools(self):
		"""Scheduled AI jobs (brief 0053): the list, Needs Attention's items, save's dry run, and the writes' errors."""
		listed = self.call("vecto.api.ai_jobs.search", limit=5)
		self.assertEqual(set(listed), {"items", "next_cursor", "can_manage"})
		found = self.call("vecto.api.ai_jobs.items", limit=5)
		self.assertEqual(set(found), {"items", "total"})
		saved = self.call(
			"vecto.api.ai_jobs.save",
			values={"title": "_T contract", "prompt": "x", "schedule": "Weekly", "recipients": []},
			dry_run=True,
		)
		self.assertEqual(set(saved), {"ok", "dry_run", "replayed", "preview", "errors"})
		self.assertFalse(saved["ok"])
		for error in saved["errors"]:
			self.assertEqual(set(error), {"code", "message", "hint", "field"})
		outside = self.call(
			"vecto.api.ai_jobs.flag",
			doctype="Carrier",
			record="x",
			note="y",
			dry_run=False,
			idempotency_key="k",
		)
		self.assertEqual(outside["errors"][0]["code"], "NOT_IN_JOB")
		for method, args in (
			("vecto.api.ai_jobs.confirm", {"run": "nope", "item": "nope", "expected": "x"}),
			("vecto.api.ai_jobs.dismiss", {"run": "nope", "item": "nope"}),
			("vecto.api.ai_jobs.run_now", {"job": "nope"}),
			("vecto.api.ai_jobs.delete", {"job": "nope"}),
		):
			missing = self.call(method, dry_run=True, **args)
			self.assertIn(missing["errors"][0]["code"], {"NOT_FOUND", "NOT_PERMITTED"}, method)

	def test_tool_audit_tools(self):
		# The MCP request runs as self.user on another connection: the row is theirs, and committed.
		name = registry.write_audit(
			{
				"tool": "vecto_load_get",
				"method": "vecto.api.load.get",
				"source": "mcp",
				"user": self.user,
				"status": "Success",
				"args": "{}",
			}
		)
		frappe.db.commit()  # nosemgrep
		self.addCleanup(self._drop_audit_row, name)
		page = self.call("vecto.api.tool_audit.search", view="all", limit=5)
		self.assertLessEqual({"items", "total", "next_cursor", "has_more"}, set(page))
		row = page["items"][0]
		self.assertLessEqual(
			{
				"name",
				"audit_number",
				"time",
				"mode",
				"tool",
				"source",
				"user",
				"user_name",
				"result",
				"record",
				"duration_ms",
				"url",
			},
			set(row),
		)
		number = frappe.db.get_value("Vecto Tool Call", name, "audit_number")
		entry = self.call("vecto.api.tool_audit.get", ref=number)
		self.assertEqual((entry["name"], entry["mode"]), (name, "Read"))
		self.assertLessEqual({"outcome", "args", "result", "changes", "chain"}, set(entry))
		self.assertEqual([c["name"] for c in entry["chain"]], [name])

	def _drop_audit_row(self, name):
		frappe.db.delete(
			"Vecto Tool Call", {"name": name}
		)  # insert-only for people; a test cleans its own row
		frappe.db.commit()  # nosemgrep

	def test_edi_tools(self):
		got = self.call("vecto.api.edi.search", view="all")
		self.assertEqual(set(got), {"items", "total", "next_cursor", "has_more", "attention_count"})
		partners = self.call("vecto.api.edi.partner_list")
		self.assertEqual(set(partners), {"partners", "can_manage"})
		self.assertFalse(partners["can_manage"])  # a Dispatcher answers tenders, doesn't set up partners
		out = self.call("vecto.api.edi.respond", name="EDI-NOPE", accept=True)
		self.assertTrue(out["dry_run"])
		self.assertEqual(out["errors"][0]["code"], "NOT_FOUND")
		self.assertEqual(set(out["errors"][0]), {"code", "message", "hint", "field"})
		for method, args in (
			("vecto.api.edi.receive", {"raw": "ISA*"}),
			("vecto.api.edi.mark_sent", {"name": "EDI-NOPE"}),
			("vecto.api.edi.mark_failed", {"name": "EDI-NOPE", "error": "x"}),
			("vecto.api.edi.partner_save", {"values": {"partner_name": "x"}}),
		):
			out = self.call(method, **args)
			self.assertEqual(out["errors"][0]["code"], "NOT_PERMITTED", method)
		out = self.call("vecto.api.edi.reprocess", name="EDI-NOPE")
		self.assertEqual(out["errors"][0]["code"], "NOT_FOUND")

	def test_shipment_order_tools(self):
		from vecto.services import shipment_order

		frappe.set_user("Administrator")
		stops = [
			{"stop_type": "Pickup", "location": self.load.origin, "window_start": "2026-12-21 06:00:00"},
			{"stop_type": "Delivery", "location": self.load.destination, "weight": 1000, "pieces": 2},
		]
		made = shipment_order.save(
			None, {"shipper": self.load.shipper, "weight_uom": "Pound", "stops": stops}, dry_run=False
		)["order"]
		frappe.db.commit()  # nosemgrep: the MCP request runs on another connection
		try:
			got = self.call("vecto.api.shipment_order.search", view="open")
			self.assertEqual(set(got), {"items", "total", "next_cursor", "has_more", "can_create"})
			self.assertTrue(got["can_create"])  # a Dispatcher creates orders
			got = self.call("vecto.api.shipment_order.get", name=made["shipment_number"])
			self.assertEqual(got["name"], made["name"])
			self.assertTrue({"stops", "loads", "progress", "activity", "actions", "max_payload"} <= set(got))
			self.assertIn("split", got["actions"])
			out = self.call(
				"vecto.api.shipment_order.save",
				values={"shipper": self.load.shipper, "weight_uom": "Pound", "stops": stops},
			)
			self.assertTrue(out["ok"], out["errors"])
			self.assertTrue(out["dry_run"])
			self.assertIsNone(out["order"]["name"])
			out = self.call("vecto.api.shipment_order.split", name=made["name"], mode="per_delivery")
			self.assertEqual(out["errors"][0]["code"], "NO_EQUIPMENT")
			self.assertEqual(set(out["errors"][0]), {"code", "message", "hint", "field"})
			self.assertTrue({"plan", "confirm"} <= set(out))
			out = self.call("vecto.api.shipment_order.cancel", name=made["name"])
			self.assertTrue(out["ok"], out["errors"])
			self.assertTrue(out["dry_run"])
			self.assertEqual(out["order"]["status_category"], "Cancelled")
			statuses = self.call("vecto.api.shipment_order_status.search")
			self.assertEqual(set(statuses), {"statuses", "categories", "can_edit"})
			self.assertFalse(statuses["can_edit"])
		finally:
			frappe.set_user("Administrator")
			frappe.delete_doc("Shipment Order", made["name"], force=True, ignore_permissions=True)
			frappe.db.commit()  # nosemgrep

	def test_freight_bill_tools(self):
		found = self.call("vecto.api.freight_bill.search", view="all", limit=5)
		self.assertEqual(set(found), {"items", "total", "next_cursor", "has_more", "can_create"})
		self.assertFalse(found["can_create"])  # the MCP user is a Dispatcher: reads, doesn't enter
		entry = self.call(
			"vecto.api.freight_bill.create",
			carrier="_Test Nope",
			load="L-NOPE",
			carrier_invoice="X-1",
			bill_date="2026-12-12",
			lines=[{"charge": "Linehaul", "billed": 100}],
		)
		self.assertEqual(set(entry), {"ok", "dry_run", "replayed", "preview", "errors", "bill"})
		self.assertTrue(entry["dry_run"])
		self.assertEqual(set(entry["errors"][0]), {"code", "message", "hint", "field"})
		self.assertEqual(entry["errors"][0]["code"], "NOT_PERMITTED")
		# The bill date is optional (the site's today): a call without it reaches the service.
		undated = self.call(
			"vecto.api.freight_bill.create",
			carrier="_Test Nope",
			load="L-NOPE",
			carrier_invoice="X-1",
			lines=[{"charge": "Linehaul", "billed": 100}],
			tax=10,  # the carrier's tax is an argument of its own
		)
		self.assertEqual(undated["errors"][0]["code"], "NOT_PERMITTED")
		run = self.call("vecto.api.freight_bill.approve_matched", bills=[])
		self.assertEqual(set(run), {"ok", "dry_run", "replayed", "preview", "results", "errors"})
		self.assertEqual(run["errors"][0]["code"], "NO_BILLS")
		self.assertEqual(set(run["errors"][0]), {"code", "message", "hint", "field"})

	def test_customer_create_commits_once_per_key(self):
		args = {
			"values": {"shipper_name": "_Test Customer MCP"},
			"dry_run": False,
			"idempotency_key": "mcp-cust",
		}
		first = self.call("vecto.api.customer.create", **args)
		again = self.call("vecto.api.customer.create", **args)
		try:
			self.assertTrue(first["ok"], first["errors"])
			self.assertTrue(again["replayed"])
			self.assertEqual(again["customer"], first["customer"])
			self.assertEqual(frappe.db.count("Shipper", {"shipper_name": "_Test Customer MCP"}), 1)
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("Shipper", {"shipper_name": "_Test Customer MCP"})
			frappe.db.commit()  # nosemgrep: the MCP request committed it

	def test_add_comment_preview_then_commit_once(self):
		args = {
			"load": self.load.name,
			"text": "Call the dock",
			"dry_run": False,
			"idempotency_key": "mcp-comment",
		}
		self.assertTrue(
			self.call("vecto.api.load.add_comment", load=self.load.name, text="Call the dock")["dry_run"]
		)
		first = self.call("vecto.api.load.add_comment", **args)
		again = self.call("vecto.api.load.add_comment", **args)
		self.assertTrue(first["ok"], first["errors"])
		self.assertTrue(again["replayed"])
		comments = frappe.get_all(
			"Comment", filters={"reference_name": self.load.name, "comment_type": "Comment"}, pluck="name"
		)
		self.assertEqual(comments, [first["comment"]])

	def test_summary_over_mcp(self):
		out = self.call("vecto.api.load.summary", group_by="status", query="_TMCP-")
		self.assertEqual(out["total"]["count"], 1)
		self.assertEqual(out["groups"][0]["count"], 1)
