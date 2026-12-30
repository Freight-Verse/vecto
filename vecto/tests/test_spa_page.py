# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services.access import can_use_vecto
from vecto.tests.test_roles import user_with
from vecto.www import vecto as page


def setup_complete(test: FrappeTestCase):
	"""The CI site never runs the setup wizard: the page tests act on a set-up site unless a test says otherwise."""
	patcher = patch.object(frappe, "is_setup_complete", return_value=True)
	patcher.start()
	test.addCleanup(patcher.stop)


class TestSpaPage(FrappeTestCase):
	def setUp(self):
		setup_complete(self)

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_guest_is_sent_to_login_with_return_path(self):
		frappe.set_user("Guest")
		with patch.object(page.frappe, "request", SimpleNamespace(path="/vecto/loads/L-00042"), create=True):
			self.assertRaises(frappe.Redirect, page.get_context, frappe._dict())
		self.assertEqual(frappe.local.flags.redirect_location, "/login?redirect-to=/vecto/loads/L-00042")

	def test_website_user_is_refused(self):
		email = "_test_spa_portal@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "Portal",
					"user_type": "Website User",
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		frappe.set_user(email)
		self.assertRaises(frappe.PermissionError, page.get_context, frappe._dict())

	def test_desk_user_gets_boot_and_csrf(self):
		context = page.get_context(frappe._dict())
		boot = context.boot["vecto_boot"]
		self.assertTrue(context.boot["csrf_token"])
		self.assertEqual(boot["user"], "Administrator")
		for key in ("full_name", "roles", "site_name", "vecto_version", "date_format", "currency"):
			self.assertIn(key, boot)

	def test_boot_carries_translations_including_user_renames(self):
		doc = frappe.get_doc(
			{
				"doctype": "Translation",
				"language": "en",
				"source_text": "Open Load",
				"translated_text": "View Load",
			}
		).insert(ignore_permissions=True)
		frappe.translate.clear_cache()
		# The merged dictionary lives in Redis, outside the test's rollback: remove the rename afterwards.
		self.addCleanup(frappe.translate.clear_cache)
		self.addCleanup(doc.delete, ignore_permissions=True)
		boot = page.get_context(frappe._dict()).boot["vecto_boot"]
		self.assertEqual(boot["lang"], frappe.local.lang)
		self.assertEqual(boot["translations"].get("Open Load"), "View Load")

	def test_boot_carries_configured_vocabulary(self):
		boot = page.get_context(frappe._dict()).boot["vecto_boot"]
		configured = frappe.get_meta("Load Order").get_field("load_type").options.split("\n")
		self.assertEqual(boot["load_types"], [o for o in configured if o])
		self.assertIn("Pickup", boot["stop_types"])

	def test_boot_names_the_site_time_zone(self):
		# Server datetimes carry no offset; the SPA reads them in this zone, not the browser's.
		boot = page.get_context(frappe._dict()).boot["vecto_boot"]
		self.assertEqual(boot["time_zone"], frappe.utils.get_system_timezone())

	def test_boot_has_workspace_details(self):
		boot = page.get_context(frappe._dict()).boot["vecto_boot"]
		self.assertIn("company", boot)
		expected = frappe.db.count(
			"User", {"enabled": 1, "user_type": "System User", "name": ["not in", ["Administrator", "Guest"]]}
		)
		self.assertEqual(boot["member_count"], expected)

	def test_boot_says_how_to_reach_vecto_from_an_ai_client(self):
		before = frappe.db.get_single_value("System Settings", "enable_mcp")
		self.addCleanup(frappe.db.set_single_value, "System Settings", "enable_mcp", before)
		for enabled in (0, 1):
			frappe.db.set_single_value("System Settings", "enable_mcp", enabled)
			assistant = page.get_context(frappe._dict()).boot["vecto_boot"]["assistant"]
			self.assertEqual(assistant["mcp_enabled"], bool(enabled))
		self.assertTrue(assistant["reads"] > 0 and assistant["writes"] > 0)
		self.assertIn("oauth_registration", assistant)

	def test_boot_has_realtime_settings(self):
		"""Brief 0031: the poll interval from TMS Settings (60 when empty, never below 15), and the realtime port only
		on a dev server."""
		settings = frappe.get_single("TMS Settings")
		before = settings.refresh_interval
		self.addCleanup(frappe.db.set_single_value, "TMS Settings", "refresh_interval", before)
		for value, expected in ((0, 60), (5, 15), (90, 90)):
			frappe.db.set_single_value("TMS Settings", "refresh_interval", value)
			boot = page.get_context(frappe._dict()).boot["vecto_boot"]
			self.assertEqual(boot["refresh_interval"], expected)
		with patch.object(frappe, "_dev_server", 0):
			self.assertIsNone(page.get_context(frappe._dict()).boot["vecto_boot"]["socketio_port"])
		with patch.object(frappe, "_dev_server", 1), patch.dict(frappe.conf, {"socketio_port": 9005}):
			self.assertEqual(page.get_context(frappe._dict()).boot["vecto_boot"]["socketio_port"], 9005)


def website_user() -> str:
	email = "_test_spa_website@example.com"
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "Website",
				"user_type": "Website User",
				"send_welcome_email": 0,
			}
		).insert(ignore_permissions=True)
	return email


class TestLanding(FrappeTestCase):
	"""Vecto as the Default App (brief 0025)."""

	def setUp(self):
		setup_complete(self)
		self.was = frappe.db.get_single_value("System Settings", "default_app")
		frappe.db.set_single_value("System Settings", "default_app", "vecto")
		frappe.clear_document_cache("System Settings", "System Settings")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("System Settings", "default_app", self.was)
		frappe.clear_document_cache("System Settings", "System Settings")

	def open(self, user: str, path: str):
		"""The page as `user` gets it: a context, or where it sends them."""
		frappe.set_user(user)
		frappe.local.flags.redirect_location = None
		# The page commits its CSRF token; here that would keep the Default App and the test users.
		with (
			patch.object(frappe.local, "request", SimpleNamespace(path=path), create=True),
			patch.object(frappe.db, "commit"),
		):
			try:
				return page.get_context(frappe._dict())
			except frappe.Redirect:
				return frappe.local.flags.redirect_location

	def test_who_can_use_vecto(self):
		for user, expected in (
			(user_with("Dispatcher"), True),
			(user_with("Carrier Manager"), True),
			(user_with("Desk User"), False),
			(website_user(), False),
		):
			frappe.set_user(user)
			self.assertEqual(can_use_vecto(), expected, user)

	def test_login_sends_a_dispatcher_to_vecto(self):
		from frappe.apps import get_default_path

		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(get_default_path(), "/vecto")
		self.assertIn("vecto_boot", self.open(user_with("Dispatcher"), "/vecto").boot)

	def test_setup_wizard_comes_first_on_a_new_site(self):
		with patch.object(page.frappe, "is_setup_complete", return_value=False):
			for path in ("/vecto", "/vecto/loads/L-00042"):
				self.assertEqual(self.open("Administrator", path), "/desk", path)
				self.assertEqual(self.open(user_with("Dispatcher"), path), "/desk", path)
			# Guests still log in first; the wizard follows from Desk.
			self.assertTrue(self.open("Guest", "/vecto").startswith("/login"))
			self.assertRaises(frappe.PermissionError, self.open, website_user(), "/vecto/loads/L-00042")
		self.assertIn("vecto_boot", self.open("Administrator", "/vecto").boot)

	def test_people_without_vecto_access_move_on_from_its_address_only(self):
		desk_user = user_with("Desk User")
		self.assertEqual(self.open(desk_user, "/vecto"), "/desk")
		self.assertEqual(self.open(desk_user, "/vecto/"), "/desk")
		self.assertEqual(self.open(website_user(), "/vecto"), "/me")
		# A shared link explains itself instead.
		self.assertIn("vecto_boot", self.open(desk_user, "/vecto/loads/L-00042").boot)
		self.assertRaises(frappe.PermissionError, self.open, website_user(), "/vecto/loads/L-00042")
