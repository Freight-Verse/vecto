# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""AI Audit Log (brief 0048): who sees which calls, modes, numbers, the record and What Changed, the chain, search."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.mcp import registry
from vecto.mcp.test_registry import CapturedAudit
from vecto.services import tool_audit
from vecto.services.preview import field_change, preview
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_spa_page import website_user


def row(**values) -> str:
	"""Insert one audit row as the registry's job would."""
	base = {
		"tool": "vecto_load_get",
		"method": "vecto.api.load.get",
		"source": "api",
		"user": "Administrator",
		"status": "Success",
		"args": "{}",
	}
	return registry.write_audit({**base, **values})


class TestToolAudit(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.dispatcher = user_with("Dispatcher")
		cls.admin = user_with("TMS Admin")
		cls.other = user_with("Account Manager")
		cls.load = make_load(po_number="_TAUD-1", sell_rate=1000).name

	def tearDown(self):
		for name in [n for n in registry._REGISTRY if n.startswith("vecto_test_")]:
			registry._REGISTRY.pop(name)
		frappe.set_user("Administrator")

	def setUp(self):
		# Each test its own tool name and key: nothing from another test or run can match.
		self.tool = f"vecto_test_{frappe.generate_hash(length=10)}"

	def _tool(self, fn, read_only=False, **kwargs):
		registry._REGISTRY.pop(self.tool, None)
		return registry.vecto_tool(read_only=read_only, name=self.tool, **kwargs)(fn)

	def _ran(self, fn, *args, **kwargs) -> dict:
		"""Call a tool and insert the audit row it queued; returns that row's values."""
		with CapturedAudit() as audit:
			fn(*args, **kwargs)
		name = registry.write_audit(audit.rows[-1])
		return frappe.get_doc("Vecto Tool Call", name).as_dict()

	# --- who sees what -----------------------------------------------------------------------------------

	def test_others_see_only_their_own_calls_and_admins_see_all(self):
		mine = row(user=self.dispatcher, tool=self.tool)
		theirs = row(user=self.other, tool=self.tool)
		frappe.set_user(self.dispatcher)
		seen = {r["name"] for r in tool_audit.search(tool=self.tool, limit=50)["items"]}
		self.assertEqual(seen, {mine})
		self.assertEqual(tool_audit.get(mine)["name"], mine)
		self.assertRaises(frappe.PermissionError, tool_audit.get, theirs)
		# Desk and REST read through the same permission hooks.
		self.assertNotIn(theirs, frappe.get_list("Vecto Tool Call", pluck="name", limit_page_length=0))
		frappe.set_user(self.admin)
		seen = {r["name"] for r in tool_audit.search(tool=self.tool, limit=50)["items"]}
		self.assertEqual(seen, {mine, theirs})

	def test_website_user_is_refused(self):
		frappe.set_user(website_user())
		self.assertRaises(frappe.PermissionError, tool_audit.search)
		self.assertRaises(frappe.PermissionError, tool_audit.get, "A-00001")

	def test_nobody_edits_or_deletes_an_entry(self):
		doc = frappe.get_doc("Vecto Tool Call", row(tool=self.tool))
		doc.status = "Error"
		self.assertRaises(frappe.PermissionError, doc.save, ignore_permissions=True)
		self.assertRaises(frappe.PermissionError, doc.delete, ignore_permissions=True)

	# --- numbers and modes ---------------------------------------------------------------------------------

	def test_each_row_gets_the_next_audit_number(self):
		first = frappe.db.get_value("Vecto Tool Call", row(), "audit_number")
		second = frappe.db.get_value("Vecto Tool Call", row(), "audit_number")
		self.assertRegex(first, r"^A-\d{5,}$")
		self.assertEqual(int(second[2:]), int(first[2:]) + 1)
		self.assertEqual(
			tool_audit.resolve(second), frappe.db.get_value("Vecto Tool Call", {"audit_number": second})
		)

	def test_modes(self):
		self.assertEqual(tool_audit.mode_for("vecto_load_get", "Success", None, 0), "Read")
		self.assertEqual(tool_audit.mode_for("vecto_load_transition", "Success", None, 1), "Preview")
		self.assertEqual(tool_audit.mode_for("vecto_load_transition", "Success", None, 0), "Confirmed")
		self.assertEqual(tool_audit.mode_for("vecto_load_transition", "Error", "NOT_PERMITTED", 0), "Denied")
		self.assertEqual(tool_audit.mode_for("vecto_load_get", "Error", "PermissionError", 0), "Denied")
		self.assertEqual(tool_audit.mode_for("vecto_load_transition", "Error", "RECORD_CHANGED", 1), "Error")
		# A model call Vecto made (brief 0046) changes nothing in Vecto.
		self.assertEqual(tool_audit.mode_for("vecto_ai_extract", "Success", None, 0), "Read")
		self.assertEqual(
			frappe.db.get_value("Vecto Tool Call", row(dry_run=1, tool="vecto_load_transition"), "mode"),
			"Preview",
		)

	# --- what the registry keeps ---------------------------------------------------------------------------

	def test_a_write_keeps_its_record_and_what_changed(self):
		load = frappe.get_doc("Load Order", self.load)

		def write(dry_run: bool = True, idempotency_key: str | None = None) -> dict:
			"""WRITE: test."""
			return {
				"ok": True,
				"dry_run": dry_run,
				"preview": preview(
					changes=[field_change("Load Order", load.name, "po_number", "_TAUD-1", "_TAUD-2")]
				),
				"errors": [],
			}

		entry = self._ran(self._tool(write), dry_run=True, idempotency_key="k-1")
		self.assertEqual((entry.record_doctype, entry.record_name), ("Load Order", load.name))
		self.assertEqual(entry.record_title, load.load_number)  # the number people read, not the UUID
		self.assertEqual(
			json.loads(entry.changes),
			[
				{
					"doctype": "Load Order",
					"name": load.name,
					"field": "po_number",
					"from": "_TAUD-1",
					"to": "_TAUD-2",
				}
			],
		)
		self.assertEqual((entry.mode, entry.idempotency_key), ("Preview", "k-1"))

	def test_secret_and_private_values_stay_out_of_what_changed(self):
		def write(dry_run: bool = True, idempotency_key: str | None = None) -> dict:
			"""WRITE: test."""
			return {
				"ok": True,
				"preview": preview(
					changes=[
						field_change("TMS Settings", "TMS Settings", "map_api_key", "", "sk-live-123"),
						field_change("EDI Message", "x", "raw", None, "ISA*00*SECRET~"),
						field_change("Load Order", self.load, "po_number", "a", "b"),
					]
				),
				"errors": [],
			}

		entry = self._ran(self._tool(write, private=("raw",)), dry_run=True)
		changes = {c["field"]: c for c in json.loads(entry.changes)}
		self.assertEqual((changes["map_api_key"]["from"], changes["map_api_key"]["to"]), ("", "***"))
		self.assertEqual(changes["raw"]["to"], "<withheld: 14 chars>")
		self.assertIsNone(changes["raw"]["from"])
		self.assertEqual(changes["po_number"]["to"], "b")
		self.assertNotIn("sk-live", entry.changes + entry.args + (entry.result_summary or ""))
		self.assertNotIn("SECRET", entry.changes + (entry.result_summary or ""))

	def test_a_password_field_is_masked_whatever_its_name(self):
		meta = SimpleNamespace(get_field=lambda f: SimpleNamespace(fieldtype="Password"))
		with patch.object(registry.frappe, "get_meta", return_value=meta):
			text = registry._changes_text([field_change("X", "x", "passphrase", "a", "b")], ())
		self.assertEqual(json.loads(text)[0]["to"], "***")

	def test_a_read_keeps_the_record_its_argument_names(self):
		number = frappe.db.get_value("Load Order", self.load, "load_number")

		def read(load: str) -> dict:
			"""READ: test."""
			return {"name": load}

		entry = self._ran(
			self._tool(read, read_only=True), load=number
		)  # `load` names a Load Order by default
		self.assertEqual(
			(entry.record_doctype, entry.record_name, entry.record_title), ("Load Order", self.load, number)
		)

		def claim_read(name: str) -> dict:
			"""READ: test."""
			return {}

		entry = self._ran(self._tool(claim_read, read_only=True, record=("Claim", "name")), name="CL-NOPE")
		# A record that doesn't exist keeps what was asked, without a link.
		self.assertEqual(
			(entry.record_doctype, entry.record_name, entry.record_title), (None, None, "CL-NOPE")
		)

	def test_a_list_keeps_its_count_and_an_error_its_message(self):
		def search(query: str | None = None) -> dict:
			"""READ: test."""
			return {"items": [{}, {}], "total": 12, "next_cursor": "2", "has_more": True}

		entry = self._ran(self._tool(search, read_only=True))
		self.assertEqual(tool_audit.shape_rows([entry])[0]["result_count"], 12)

		def write(dry_run: bool = True, idempotency_key: str | None = None) -> dict:
			"""WRITE: test."""
			return {
				"ok": False,
				"errors": [{"code": "NOT_PERMITTED", "message": "Role cannot approve", "hint": None}],
			}

		entry = self._ran(self._tool(write), dry_run=False, idempotency_key="k-denied")
		self.assertEqual(
			(entry.mode, entry.error_code, entry.error_message),
			("Denied", "NOT_PERMITTED", "Role cannot approve"),
		)
		self.assertEqual(tool_audit.shape_rows([entry])[0]["result"], "Role cannot approve")
		got = tool_audit.get(entry.name)
		self.assertEqual(got["outcome"], "Role cannot approve")  # the entry's `result` is the call's own
		self.assertEqual(got["result"]["errors"][0]["code"], "NOT_PERMITTED")

	def test_a_dry_run_with_a_key_is_never_replayed(self):
		calls = []

		def write(dry_run: bool = True, idempotency_key: str | None = None) -> dict:
			"""WRITE: test."""
			calls.append(dry_run)
			return {"ok": True, "dry_run": dry_run, "preview": None, "errors": []}

		tool = self._tool(write)
		with CapturedAudit():
			key = frappe.generate_hash()
			tool(dry_run=True, idempotency_key=key)
			tool(dry_run=True, idempotency_key=key)
			result = tool(dry_run=False, idempotency_key=key)
		self.assertEqual(calls, [True, True, False])  # each preview ran; the commit ran once
		self.assertFalse(result.get("replayed"))

	def test_vecto_screens_are_marked_app_and_mcp_wins(self):
		headers = {"X-Vecto-Source": "app"}
		with patch.object(
			registry.frappe, "get_request_header", side_effect=lambda k, d=None: headers.get(k, d)
		):
			frappe.local.request = SimpleNamespace(path="/api/method/vecto.api.load.get")
			try:
				self.assertEqual(registry.current_source(), "app")
				self.assertEqual(registry.service_source(), "API")  # status logs keep their value
				frappe.local.request = SimpleNamespace(path="/api/v2/mcp")
				self.assertEqual(registry.current_source(), "mcp")
				headers.clear()
				frappe.local.request = SimpleNamespace(path="/api/method/vecto.api.load.get")
				self.assertEqual(registry.current_source(), "api")
			finally:
				del frappe.local.request

	# --- the chain and search --------------------------------------------------------------------------------

	def test_the_chain_is_this_users_calls_with_the_same_key(self):
		key = frappe.generate_hash()
		tool = "vecto_load_transition"
		preview_row = row(user=self.dispatcher, tool=tool, dry_run=1, idempotency_key=key)
		commit_row = row(user=self.dispatcher, tool=tool, dry_run=0, idempotency_key=key)
		row(user=self.other, tool=tool, dry_run=0, idempotency_key=key)  # someone else's key: not this chain
		row(user=self.dispatcher, tool="vecto_load_update", dry_run=0, idempotency_key=key)  # another tool
		frappe.set_user(self.admin)
		entry = tool_audit.get(frappe.db.get_value("Vecto Tool Call", commit_row, "audit_number"))
		self.assertEqual([c["name"] for c in entry["chain"]], [preview_row, commit_row])
		self.assertEqual([c["mode"] for c in entry["chain"]], ["Preview", "Confirmed"])
		self.assertEqual(
			tool_audit.get(row(tool="vecto_load_get"))["chain"][0]["mode"], "Read"
		)  # no key: itself

	def test_search_views_filters_sort_and_pages(self):
		def write(dry_run: bool = True, idempotency_key: str | None = None) -> dict:
			"""WRITE: test."""

		self._tool(write)  # a write tool, so a call without dry_run is Confirmed
		tool = self.tool
		names = {
			"read": row(tool=tool, dry_run=1, duration_ms=30),
			"confirmed": row(tool=tool, dry_run=0, duration_ms=10),
			"denied": row(tool=tool, status="Error", error_code="NOT_PERMITTED", duration_ms=20),
			"error": row(tool=tool, status="Error", error_code="VALIDATION", duration_ms=40),
		}
		find = lambda **kw: [r["name"] for r in tool_audit.search(tool=tool, limit=50, **kw)["items"]]  # noqa: E731
		self.assertEqual(find(mode="Preview"), [names["read"]])
		self.assertEqual(find(view="changes"), [names["confirmed"]])
		self.assertEqual(find(view="denied"), [names["denied"]])
		self.assertEqual(find(view="errors"), [names["error"]])
		self.assertEqual(find(view="denied", mode="Error"), [])  # within the view

		self.assertEqual(
			find(sort=[{"field": "duration", "dir": "asc"}]),
			[names["confirmed"], names["denied"], names["read"], names["error"]],
		)
		number = frappe.db.get_value("Vecto Tool Call", names["error"], "audit_number")
		self.assertEqual(find(query=number), [names["error"]])
		today = frappe.utils.nowdate()
		self.assertEqual(len(find(date_from=today, date_to=today)), 4)
		self.assertEqual(find(date_to="2000-01-01"), [])
		first = tool_audit.search(tool=tool, limit=3)
		self.assertEqual((first["total"], len(first["items"]), first["has_more"]), (4, 3, True))
		rest = tool_audit.search(tool=tool, limit=3, cursor=first["next_cursor"])
		self.assertEqual(len({r["name"] for r in first["items"] + rest["items"]}), 4)
		self.assertRaises(frappe.ValidationError, tool_audit.search, view="nope")
		self.assertRaises(frappe.ValidationError, tool_audit.search, sort=[{"field": "args"}])
		self.assertRaises(frappe.ValidationError, tool_audit.search, sort="time")

	def test_one_chat_answers_calls(self):
		mine = row(tool=self.tool, source="chat", chat_message="_taud-answer-1")
		row(tool=self.tool, source="chat", chat_message="_taud-answer-2")
		found = tool_audit.search(tool=self.tool, chat_message="_taud-answer-1", limit=50)["items"]
		self.assertEqual([r["name"] for r in found], [mine])

	def test_the_logs_own_reads_have_their_own_view(self):
		mine = row(tool="vecto_tool_audit_search", user="Administrator")
		other = row(tool=self.tool, user="Administrator")
		names = lambda **kw: [r["name"] for r in tool_audit.search(limit=50, **kw)["items"]]  # noqa: E731
		self.assertIn(other, names())
		self.assertNotIn(mine, names())  # left out of All Calls
		self.assertIn(mine, names(view="log_reads"))
		self.assertNotIn(other, names(view="log_reads"))
		self.assertIn(mine, names(tool="vecto_tool_audit_search"))  # asked for by tool
		self.assertEqual(names(view="log_reads", tool=self.tool), [])  # another tool isn't a log read

	def test_a_record_the_caller_cant_read_stays_as_they_gave_it(self):
		theirs = row(user=self.other, tool=self.tool)
		number = frappe.db.get_value("Vecto Tool Call", theirs, "audit_number")
		# A Dispatcher asks for someone else's entry by number: refused, and their own entry names only that number.
		entry = frappe.get_doc(
			"Vecto Tool Call",
			row(
				user=self.dispatcher,
				tool="vecto_tool_audit_get",
				status="Error",
				error_code="PermissionError",
				record_doctype="Vecto Tool Call",
				record_name=number,
			),
		)
		self.assertEqual((entry.record_doctype, entry.record_name, entry.record_title), (None, None, number))
		# An admin asking the same is told the record.
		entry = frappe.get_doc(
			"Vecto Tool Call",
			row(
				user=self.admin,
				tool="vecto_tool_audit_get",
				record_doctype="Vecto Tool Call",
				record_name=number,
			),
		)
		self.assertEqual((entry.record_name, entry.record_title), (theirs, number))

	def test_an_audited_record_can_still_be_deleted(self):
		todo = frappe.get_doc({"doctype": "ToDo", "description": "_audit delete"}).insert()
		entry = row(tool=self.tool, record_doctype="ToDo", record_name=todo.name)
		self.assertEqual(frappe.db.get_value("Vecto Tool Call", entry, "record_name"), todo.name)
		frappe.delete_doc("ToDo", todo.name)  # an audit row is history, not a link that holds the record
		self.assertFalse(frappe.db.exists("ToDo", todo.name))
		self.assertEqual(
			frappe.db.get_value("Vecto Tool Call", entry, "record_title"), "_audit delete"
		)  # its title

	def test_later_pages_read_the_log_as_it_was_at_the_first(self):
		old = [row(tool=self.tool), row(tool=self.tool)]
		first = tool_audit.search(tool=self.tool, limit=1)
		row(tool=self.tool)  # reading the log adds a row before the next page is fetched
		second = tool_audit.search(tool=self.tool, limit=1, cursor=first["next_cursor"])
		self.assertEqual([first["items"][0]["name"], second["items"][0]["name"]], [old[1], old[0]])
		self.assertEqual((first["total"], second["total"], second["has_more"]), (2, 2, False))
		self.assertRaises(frappe.ValidationError, tool_audit.search, cursor="1@not a time")

	def test_a_long_chain_still_shows_the_entry(self):
		key = frappe.generate_hash()
		names = [
			row(tool=self.tool, idempotency_key=key, dry_run=1) for _ in range(tool_audit.CHAIN_LIMIT + 2)
		]
		entry = tool_audit.get(names[-1])
		self.assertEqual(entry["chain_total"], tool_audit.CHAIN_LIMIT + 2)
		self.assertEqual([c["name"] for c in entry["chain"]], [*names[: tool_audit.CHAIN_LIMIT], names[-1]])

	def test_a_create_keeps_the_new_record(self):
		from vecto.api import load as load_api
		from vecto.tests.test_load_lifecycle import ensure

		shipper = ensure("Shipper", "_Test Shipper LC", {"shipper_name": "_Test Shipper LC"}).name
		origin = ensure(
			"TMS Location",
			"_Test Origin LC",
			{"location_name": "_Test Origin LC", "location_type": "Warehouse"},
		).name
		dest = ensure(
			"TMS Location", "_Test Dest LC", {"location_name": "_Test Dest LC", "location_type": "Customer"}
		).name
		args = {"shipper": shipper, "origin": origin, "destination": dest, "po_number": "_TAUD-NEW"}
		with CapturedAudit() as audit:
			load_api.create(**args, dry_run=True)
			created = load_api.create(**args, dry_run=False, idempotency_key=frappe.generate_hash())
		self.assertTrue(created["ok"], created.get("errors"))
		# The audit job may run before the request commits and so not see the new load: the call looked it up.
		frappe.db.delete("Load Order", {"name": created["load"]})
		preview_row, commit_row = (
			frappe.get_doc("Vecto Tool Call", registry.write_audit(r)) for r in audit.rows
		)
		self.assertIsNone(preview_row.record_name)  # a preview has nothing created yet
		self.assertEqual(
			(commit_row.mode, commit_row.record_doctype, commit_row.record_name, commit_row.record_title),
			("Confirmed", "Load Order", created["load"], created["load_number"]),
		)

	def test_other_reads_keep_their_record(self):
		from vecto.api import carrier as carrier_api
		from vecto.tests.test_tendering import carrier

		name = carrier("_Test Carrier AUD")
		with CapturedAudit() as audit:
			carrier_api.get(carrier_id=name)
		entry = frappe.get_doc("Vecto Tool Call", registry.write_audit(audit.rows[-1]))
		self.assertEqual((entry.record_doctype, entry.record_name), ("Carrier", name))

	def test_a_preview_keeps_a_key_sent_as_a_header(self):
		def write(dry_run: bool = True, idempotency_key: str | None = None) -> dict:
			"""WRITE: test."""
			return {"ok": True, "dry_run": dry_run, "preview": None, "errors": []}

		tool = self._tool(write)
		key = frappe.generate_hash()
		frappe.local.request = SimpleNamespace(path="/api/method/x")
		try:
			with (
				patch.object(
					registry.frappe,
					"get_request_header",
					side_effect=lambda k, d=None: key if k == "Idempotency-Key" else d,
				),
				CapturedAudit() as audit,
			):
				tool(dry_run=True)
				tool(dry_run=False)
		finally:
			del frappe.local.request
		self.assertEqual([r["idempotency_key"] for r in audit.rows], [key, key])

	def test_too_many_changes_keep_whole_ones_and_say_how_many_were_left_out(self):
		changes = [field_change("Load Order", self.load, f"f{i}", "a", 'x"\\' * 200) for i in range(40)]
		text = registry._changes_text(changes, ())
		self.assertLessEqual(len(text.encode()), registry.MAX_ARGS_BYTES)
		stored = json.loads(text)
		self.assertEqual(stored[:-1], changes[: len(stored) - 1])  # whole changes, in order
		self.assertEqual(stored[-1], {"omitted": 40 - (len(stored) - 1)})
		entry = row(tool=self.tool, changes=text)
		got = tool_audit.get(entry)
		self.assertEqual(
			(len(got["changes"]), got["changes_omitted"]), (len(stored) - 1, 40 - (len(stored) - 1))
		)

	def test_the_chain_follows_when_calls_ran_not_when_rows_were_inserted(self):
		key = frappe.generate_hash()
		commit_row = row(
			user=self.dispatcher,
			tool="vecto_load_transition",
			idempotency_key=key,
			called_at="2026-12-30 10:00:05",
		)
		preview_row = row(
			user=self.dispatcher,
			tool="vecto_load_transition",
			dry_run=1,
			idempotency_key=key,
			called_at="2026-12-30 10:00:01",
		)
		chain = tool_audit.get(commit_row)["chain"]
		self.assertEqual([c["name"] for c in chain], [preview_row, commit_row])
		self.assertEqual(chain[0]["time"], "2026-12-30 10:00:01")

	def test_a_list_filtered_by_load_is_not_about_that_load(self):
		def search(load: str | None = None) -> dict:
			"""READ: test."""
			return {"items": [], "total": 0, "next_cursor": None, "has_more": False}

		entry = self._ran(self._tool(search, read_only=True), load=self.load)
		self.assertEqual((entry.record_doctype, entry.record_name), (None, None))
		self.assertEqual(tool_audit.shape_rows([entry])[0]["result_count"], 0)  # an empty list counts 0

	def test_a_call_that_returns_no_list_has_no_count(self):
		def get(name: str) -> dict:
			"""READ: test."""
			return {"name": name, "title": "x"}

		entry = self._ran(self._tool(get, read_only=True), name="x")
		self.assertIsNone(tool_audit.shape_rows([entry])[0]["result_count"])  # not "0 results"

	def test_a_claim_create_keeps_the_claim_returned_whole(self):
		from vecto.api import claim as claim_api
		from vecto.services.status import default_status

		carrier = frappe.get_doc(
			{"doctype": "Carrier", "carrier_name": "_Test Carrier AUDCL", "status": "Active"}
		).insert(ignore_permissions=True)
		load = make_load(po_number="_TAUD-CL")
		frappe.db.set_value(
			"Load Order",
			load.name,
			{
				"status": default_status("Delivered"),
				"assigned_carrier": carrier.name,
				"delivery_date": "2026-03-31",
			},
		)
		values = {
			"load": load.name,
			"claim_type": "Damage",
			"lines": [{"kind": "Product", "description": "2 pallets", "amount": 500, "source": "Invoice"}],
		}
		with CapturedAudit() as audit:
			out = claim_api.save(values=values, dry_run=False, idempotency_key=frappe.generate_hash())
		self.assertTrue(out["ok"], out.get("errors"))
		entry = frappe.get_doc("Vecto Tool Call", registry.write_audit(audit.rows[-1]))
		self.assertEqual(
			(entry.record_doctype, entry.record_name, entry.record_title),
			("Claim", out["claim"]["name"], out["claim"]["claim_number"]),
		)

	def test_a_create_is_about_what_it_made_not_the_other_records_it_changes(self):
		todo = frappe.get_doc({"doctype": "ToDo", "description": "_audit made"}).insert()

		def create(dry_run: bool = True, idempotency_key: str | None = None) -> dict:
			"""WRITE: test."""
			return {
				"ok": True,
				"dry_run": False,
				"todo": todo.name,
				"preview": preview(
					changes=[
						field_change("ToDo", None, "description", None, "_audit made"),
						field_change("Load Order", self.load, "status", "Covering", "Tendered"),
					]
				),
				"errors": [],
			}

		entry = self._ran(self._tool(create), dry_run=False, idempotency_key=frappe.generate_hash())
		self.assertEqual((entry.record_doctype, entry.record_name), ("ToDo", todo.name))

	def test_dates_follow_when_the_call_ran(self):
		late = row(tool=self.tool, called_at="2026-12-28 23:59:30")  # inserted later, after midnight
		self.assertEqual(
			[
				r["name"]
				for r in tool_audit.search(tool=self.tool, date_from="2026-12-28", date_to="2026-12-28")[
					"items"
				]
			],
			[late],
		)
		self.assertEqual(
			tool_audit.search(tool=self.tool, date_from="2026-12-29", date_to="2026-12-29")["items"], []
		)

	def test_writes_by_name_name_their_record(self):
		self.assertEqual(registry.get_spec("vecto_claim_file").record, ("Claim", "name"))
		self.assertEqual(registry.get_spec("vecto_rate_sheet_save_line").record, ("Rate Sheet", "name"))
		self.assertEqual(registry.get_spec("vecto_edi_partner_save").record, ("EDI Partner", "name"))
		self.assertEqual(registry.get_spec("vecto_edi_respond").record, ("EDI Message", "name"))
		self.assertIsNone(registry.get_spec("vecto_load_search").record)
		# A refused write keeps the reference it was given.
		entry = frappe.get_doc(
			"Vecto Tool Call",
			row(
				user=self.dispatcher,
				tool="vecto_claim_file",
				status="Error",
				error_code="NOT_PERMITTED",
				record_doctype="Claim",
				record_name="CL-0001-NOPE",
			),
		)
		self.assertEqual((entry.mode, entry.record_title), ("Denied", "CL-0001-NOPE"))

	def test_a_create_whose_preview_says_new_keeps_the_new_record(self):
		todo = frappe.get_doc({"doctype": "ToDo", "description": "_audit new"}).insert()

		def create(dry_run: bool = True, idempotency_key: str | None = None) -> dict:
			"""WRITE: test."""
			# As exceptions and check calls preview a record they are about to make.
			return {
				"ok": True,
				"dry_run": False,
				"todo": todo.name,
				"preview": preview(changes=[field_change("ToDo", "new", "description", None, "_audit new")]),
				"errors": [],
			}

		entry = self._ran(self._tool(create), dry_run=False, idempotency_key=frappe.generate_hash())
		self.assertEqual((entry.record_doctype, entry.record_name), ("ToDo", todo.name))

	def test_the_count_patch_clears_the_zeros_a_number_stored(self):
		from vecto.patches.v0_2 import tool_call_counts

		zero = row(tool=self.tool, result_count="0")
		twelve = row(tool=self.tool, result_count="12")
		tool_call_counts.execute()
		self.assertIsNone(frappe.db.get_value("Vecto Tool Call", zero, "result_count"))
		self.assertEqual(frappe.db.get_value("Vecto Tool Call", twelve, "result_count"), "12")

	def test_rows_look_up_each_tool_once(self):
		from unittest.mock import patch

		rows = [
			frappe.get_doc("Vecto Tool Call", row(tool=t)).as_dict()
			for t in ["vecto_load_get"] * 3 + ["vecto_load_update"]
		]
		with patch.object(tool_audit, "_read_only", wraps=tool_audit._read_only) as looked_up:
			tool_audit.shape_rows(rows)
		self.assertEqual(looked_up.call_count, 2)  # not 4

	def test_a_refused_read_is_still_a_read(self):
		denied = row(tool="vecto_load_search", status="Error", error_code="NOT_PERMITTED")
		write = row(tool="vecto_load_update", status="Error", error_code="NOT_PERMITTED")
		rows = {
			r["name"]: r
			for r in tool_audit.shape_rows(
				[frappe.get_doc("Vecto Tool Call", n).as_dict() for n in (denied, write)]
			)
		}
		self.assertEqual((rows[denied]["mode"], rows[denied]["read_only"]), ("Denied", True))
		self.assertEqual((rows[write]["mode"], rows[write]["read_only"]), ("Denied", False))

	def test_unknown_entry(self):
		self.assertRaises(frappe.DoesNotExistError, tool_audit.get, "A-99999999")

	# --- upgrade ---------------------------------------------------------------------------------------------

	def test_patch_numbers_old_rows_in_creation_order(self):
		from vecto.patches.v0_2 import tool_call_numbers

		old = [row(tool="vecto_load_transition", dry_run=1), row(tool="vecto_load_transition")]
		for name in old:
			frappe.db.set_value(
				"Vecto Tool Call",
				name,
				{"audit_number": None, "mode": None, "called_at": None},
				update_modified=False,
			)
		# The patch commits each batch and creates sequences (DDL commits too); the test must do neither.
		with (
			patch.object(frappe.db, "commit"),
			patch.object(tool_call_numbers, "ensure_sequences"),
			patch.object(tool_call_numbers.frappe, "reload_doc"),
		):
			tool_call_numbers.execute()
		got = [frappe.db.get_value("Vecto Tool Call", n, ["audit_number", "mode"]) for n in old]
		self.assertEqual([g[1] for g in got], ["Preview", "Confirmed"])
		self.assertLess(int(got[0][0][2:]), int(got[1][0][2:]))
		for name in old:  # their call time is their creation
			called, created = frappe.db.get_value("Vecto Tool Call", name, ["called_at", "creation"])
			self.assertEqual(called, created)
