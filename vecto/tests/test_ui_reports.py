# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Block states (brief 0039): Report Problem and the deployed build."""

import time
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import ui as ui_api
from vecto.services import ui_reports
from vecto.tests.test_roles import user_with

DETAILS = {
	"component": "vecto.load.list",
	"component_version": "1.0.0",
	"app_version": "0.2.0-dev",
	"build": "abc123",
	"page": "Loads · /vecto/loads",
	"time": "2026-12-24T14:12:08-06:00",
	"error": "TypeError: Cannot read properties of undefined (reading 'columns')",
	"attempts": 2,
}


class TestReportProblem(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.dispatcher = user_with("Dispatcher")
		self.admin = user_with("TMS Admin")
		frappe.cache.delete_keys(f"{ui_reports._LIMIT_KEY}{self.dispatcher}")

	def tearDown(self):
		frappe.set_user("Administrator")

	def report(self, details=None, note=None):
		frappe.set_user(self.dispatcher)
		try:
			return ui_api.report_problem(details=details or DETAILS, note=note)
		finally:
			frappe.set_user("Administrator")

	def test_a_report_keeps_only_the_technical_details(self):
		details = {**DETAILS, "customer": "Acme Retail", "rate": 2050, "error": "x" * 5000}
		ref = self.report(details, note="  opened Loads from Home  ")["reference"]
		log = frappe.get_doc("Error Log", ref)
		self.assertEqual(log.method, "Vecto block: vecto.load.list")
		self.assertIn("component: vecto.load.list", log.error)
		self.assertIn("attempts: 2", log.error)
		self.assertIn("note: opened Loads from Home", log.error)
		self.assertIn(f"user: {self.dispatcher}", log.error)
		# Record data the caller adds is dropped, and the error is trimmed.
		self.assertNotIn("Acme", log.error)
		self.assertNotIn("2050", log.error)
		self.assertIn("x" * ui_reports.MAX_ERROR, log.error)
		self.assertNotIn("x" * (ui_reports.MAX_ERROR + 1), log.error)

	def test_admins_are_notified_with_the_details(self):
		ref = self.report()["reference"]
		notes = frappe.get_all(
			"Notification Log",
			filters={"document_type": "Error Log", "document_name": ref},
			fields=["for_user", "email_content"],
		)
		users = {n.for_user for n in notes}
		self.assertIn(self.admin, users)
		self.assertNotIn(self.dispatcher, users)
		self.assertTrue(all("vecto.load.list" in n.email_content for n in notes))
		self.assertIn(self.admin, ui_reports.admins())
		self.assertNotIn(self.dispatcher, ui_reports.admins())

	def test_website_users_and_guests_cant_report(self):
		portal = "_test_ui_reports_portal@example.com"
		if not frappe.db.exists("User", portal):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": portal,
					"first_name": "Portal",
					"user_type": "Website User",
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		for user in (portal, "Guest"):
			frappe.set_user(user)
			with self.assertRaises(frappe.PermissionError):
				ui_reports.report_problem(DETAILS)
		frappe.set_user("Administrator")

	def test_reports_are_limited_per_hour(self):
		with patch.object(ui_reports, "HOURLY_LIMIT", 2):
			self.report()
			self.report()
			with self.assertRaises(frappe.ValidationError):
				self.report()
			# A new hour starts a new count: a report doesn't extend the window it was counted in.
			with patch("vecto.services.ui_reports.time.time", return_value=time.time() + 3600):
				self.report()

	def test_reports_sent_at_the_same_moment_cant_pass_the_limit_together(self):
		# A second report arrives while the first is still writing its log: the first has already taken its slot.
		inner = []

		def concurrent(*args):
			if not inner:
				inner.append(True)
				with self.assertRaises(frappe.ValidationError):
					ui_reports.report_problem(DETAILS)

		with (
			patch.object(ui_reports, "HOURLY_LIMIT", 1),
			patch.object(ui_reports, "_notify", side_effect=concurrent),
		):
			self.report()
		self.assertEqual(inner, [True])

	def test_the_build_comes_from_the_served_page(self):
		page = '<script type="module" src="/assets/vecto/frontend/assets/index-Cc7VAe_oB.js"></script>'
		ui_reports._build.clear()
		with (
			patch("vecto.services.ui_reports.os.path.getmtime", return_value=1.0),
			patch("builtins.open", patch_open(page)),
		):
			self.assertEqual(ui_api.build(), {"build": "Cc7VAe_oB"})
		ui_reports._build.clear()
		with patch("vecto.services.ui_reports.os.path.getmtime", side_effect=OSError):
			self.assertIsNone(ui_reports.build_id())
		ui_reports._build.clear()


def patch_open(text: str):
	from unittest.mock import mock_open

	return mock_open(read_data=text)
