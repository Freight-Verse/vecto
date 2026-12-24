# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""vecto.api.load.activity and the Load Form fields of vecto.api.load.get (brief 0013 part 2)."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import load as load_api
from vecto.services.load_lifecycle import transition
from vecto.services.status import default_status
from vecto.tests.test_guards import walk_to
from vecto.tests.test_load_lifecycle import make_load


class TestLoadActivity(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.load = make_load(po_number="_TLA-1")

	def tearDown(self):
		frappe.set_user("Administrator")

	def edit(self, **values):
		"""Save like a user would; Frappe skips Version records in tests unless asked."""
		doc = frappe.get_doc("Load Order", self.load.name)
		doc.update(values)
		doc.save(ignore_version=False)

	def test_status_edits_and_comments_newest_first(self):
		self.edit(po_number="_TLA-2")
		transition(self.load.name, default_status("Planning"))
		self.load.reload()
		self.load.add_comment("Comment", "<p>Call the <b>dock</b> first</p>")

		events = load_api.activity(self.load.load_number)
		kinds = [e["kind"] for e in events]
		self.assertEqual(kinds[0], "comment")
		self.assertEqual(events[0]["text"], "Call the dock first")
		self.assertIn("status", kinds)
		change = next(e for e in events if e["kind"] == "change")
		self.assertEqual(
			[(c["field"], c["from"], c["to"]) for c in change["changes"]], [("po_number", "_TLA-1", "_TLA-2")]
		)
		# The status change is reported once, from the log, never again as a field edit.
		self.assertFalse(
			any(c["field"] == "status" for e in events if e["kind"] == "change" for c in e["changes"])
		)
		self.assertEqual(events, sorted(events, key=lambda e: str(e["at"]), reverse=True))

	def test_stop_edits_carry_the_stop_number(self):
		doc = frappe.get_doc("Load Order", self.load.name)
		doc.stops[0].contact_name = "Dock 2"
		doc.save(ignore_version=False)
		change = next(e for e in load_api.activity(self.load.name) if e["kind"] == "change")
		self.assertEqual(change["changes"][0]["row"], 1)
		self.assertEqual(change["changes"][0]["field"], "contact_name")

	def test_charge_rows_are_named_by_their_code(self):
		code = "_TLA Charge"
		if not frappe.db.exists("Accessorial", code):
			frappe.get_doc(
				{
					"doctype": "Accessorial",
					"accessorial_name": code,
					"charge_type": "Flat",
					"billable_to": "Both",
				}
			).insert()
		doc = frappe.get_doc("Load Order", self.load.name)
		doc.append("accessorials", {"accessorial": code, "quantity": 1, "rate": 10, "approval": "Approved"})
		doc.save(ignore_version=False)
		added = next(e for e in load_api.activity(self.load.name) if e["kind"] == "change")["changes"]
		self.assertIn(
			{
				"field": "accessorials",
				"label": "Charge",
				"from": None,
				"to": None,
				"row": None,
				"event": "added",
				"name": code,
			},
			added,
		)
		doc.reload()
		doc.accessorials[0].description = "Dock 2"
		doc.save(ignore_version=False)
		change = next(e for e in load_api.activity(self.load.name) if e["kind"] == "change")["changes"][0]
		# Not "Stop 1 Description": a charge row isn't a stop.
		self.assertEqual((change["label"], change["row"]), (f"Charge {code} Description", None))

	def test_limit_and_permission(self):
		self.assertLessEqual(len(load_api.activity(self.load.name, limit=1)), 1)
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			load_api.activity(self.load.name)

	def test_get_has_the_form_fields(self):
		out = load_api.get(self.load.name)
		for key in ("creation", "dispatcher_title", "margin_pct", "tenders", "trips"):
			self.assertIn(key, out)
		self.assertTrue(out["editable"])
		stop = out["stops"][0]
		self.assertEqual(stop["location_title"], "_Test Origin LC")
		self.assertIn("location_place", stop)

	def test_editable_follows_the_details_lock(self):
		walk_to(self.load, "Dispatched")
		self.assertFalse(load_api.get(self.load.name)["editable"])


class TestLoadComments(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.load = make_load(po_number="_TLC-1")

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_preview_then_comment_as_plain_text(self):
		preview = load_api.add_comment(self.load.load_number, "  Dock 4 <b>only</b>  ")
		self.assertTrue(preview["ok"] and preview["dry_run"])
		self.assertFalse(
			frappe.db.exists("Comment", {"reference_name": self.load.name, "comment_type": "Comment"})
		)
		done = load_api.add_comment(
			self.load.name, "Dock 4 <b>only</b>", dry_run=False, idempotency_key="tlc-1"
		)
		self.assertTrue(done["ok"], done["errors"])
		content = frappe.db.get_value("Comment", done["comment"], "content")
		self.assertNotIn("<b>", content)  # stored escaped, shown as text
		self.assertEqual(load_api.activity(self.load.name)[0]["text"], "Dock 4 <b>only</b>")

	def test_empty_comment_and_permission(self):
		self.assertEqual(
			[e["code"] for e in load_api.add_comment(self.load.name, "   ")["errors"]], ["INVALID_COMMENT"]
		)
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			load_api.add_comment(self.load.name, "hi")
