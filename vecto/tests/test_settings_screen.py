# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""The Settings screen's services (brief 0037): TMS Settings, Load Statuses, carrier document types, role layouts."""

import json

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from vecto.services import carrier, layout, load_status, numbering, settings, status_settings
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with


class SettingsCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")


class TestTMSSettings(SettingsCase):
	def test_overview_hides_keys_and_gives_the_next_number(self):
		data = settings.overview()
		self.assertTrue(data["can_edit"])
		self.assertEqual(set(data["keys"]), set(settings.KEYS))
		self.assertTrue(all(isinstance(v, bool) for v in data["keys"].values()))
		load = next(f for f in data["number_formats"] if f["document_type"] == "Load Order")
		self.assertEqual(
			load["next"],
			numbering.render(numbering.number_format("Load Order"), numbering.peek("Load Order")),
		)
		self.assertIn("#", load["format"])
		self.assertNotIn("vecto_api_key", data["values"])

	def test_dry_run_previews_and_commit_saves(self):
		now = frappe.db.get_single_value("TMS Settings", "refresh_interval")
		new = 45 if now != 45 else 50
		dry = settings.update({"refresh_interval": new})
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertEqual(dry["preview"]["changes"][0]["to"], new)
		self.assertEqual(frappe.db.get_single_value("TMS Settings", "refresh_interval"), now)
		done = settings.update({"refresh_interval": new}, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(frappe.db.get_single_value("TMS Settings", "refresh_interval"), new)

	def test_a_save_keeps_the_defaults_of_never_saved_settings(self):
		bands = ("margin_low_below", "margin_good_from")
		defaults = {f: settings._default(frappe.get_meta("TMS Settings").get_field(f)) for f in bands}
		frappe.db.delete("Singles", {"doctype": "TMS Settings", "field": ("in", bands)})
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		now = frappe.db.get_single_value("TMS Settings", "refresh_interval")
		done = settings.update({"refresh_interval": 45 if now != 45 else 50}, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual([c["field"] for c in done["preview"]["changes"]], ["refresh_interval"])
		stored = frappe.db.get_singles_dict("TMS Settings")
		self.assertEqual({f: flt(stored.get(f)) for f in bands}, {f: flt(v) for f, v in defaults.items()})
		# One band edited alone is checked against the other band's default, not 0.
		frappe.db.delete("Singles", {"doctype": "TMS Settings", "field": ("in", bands)})
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		low = flt(defaults["margin_low_below"]) + 1
		self.assertLess(low, flt(defaults["margin_good_from"]))
		dry = settings.update({"margin_low_below": low})
		self.assertTrue(dry["ok"], dry["errors"])

	def test_keys_are_write_only(self):
		done = settings.update({"dat_api_key": "secret-value-1"}, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertTrue(done["settings"]["keys"]["dat_api_key"])
		self.assertNotIn("secret-value-1", frappe.as_json(done))
		replaced = settings.update({"dat_api_key": "secret-value-2"})
		self.assertEqual(replaced["preview"]["changes"][0]["to"], "Replaced")
		cleared = settings.update({"dat_api_key": ""}, dry_run=False)
		self.assertEqual(cleared["preview"]["changes"][0]["to"], "Cleared")
		self.assertFalse(cleared["settings"]["keys"]["dat_api_key"])

	def test_refuses_bad_values(self):
		codes = lambda r: {e["code"] for e in r["errors"]}  # noqa: E731
		self.assertIn("FIELD_NOT_EDITABLE", codes(settings.update({"default_compliance_region": "US"})))
		self.assertIn("INVALID_VALUE", codes(settings.update({"refresh_interval": 1})))
		self.assertIn(
			"INVALID_MARGIN_BANDS", codes(settings.update({"margin_low_below": 30, "margin_good_from": 20}))
		)
		self.assertIn("LINK_NOT_FOUND", codes(settings.update({"default_weight_uom": "_No Such UOM"})))
		self.assertIn(
			"INVALID_VALUE",
			codes(
				settings.update(
					{"number_formats": [{"document_type": "Load Order", "digits": 0, "prefix": "L-"}]}
				)
			),
		)
		self.assertIn(
			"SETTINGS_CHANGED", codes(settings.update({"refresh_interval": 40}, modified="2001-01-01"))
		)

	def test_number_format_change(self):
		dry = settings.update({"number_formats": [{"document_type": "Trip", "prefix": "TRP-", "digits": 4}]})
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertEqual(dry["preview"]["changes"][0]["to"], "TRP-####")

	def test_only_admins_write_settings_in_desk_too(self):
		for role, doctype in (("TMS Finance", "TMS Settings"), ("Carrier Manager", "Carrier Document Type")):
			frappe.set_user(user_with(role))
			self.assertTrue(frappe.has_permission(doctype, "read"), (role, doctype))
			self.assertFalse(frappe.has_permission(doctype, "write"), (role, doctype))
			self.assertFalse(frappe.has_permission(doctype, "create"), (role, doctype))
			frappe.set_user("Administrator")

	def test_a_dispatcher_cant_change_settings(self):
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(settings.update({"refresh_interval": 40})["errors"][0]["code"], "NOT_PERMITTED")


class TestLoadStatuses(SettingsCase):
	def setUp(self):
		super().setUp()
		for name in ("_Test Rolled", "_Test Rolled Again", "_Test Rolled Used"):
			if frappe.db.exists("Load Status", name):
				frappe.delete_doc("Load Status", name, force=True)

	def test_lists_every_category_in_order(self):
		data = load_status.statuses()
		cats = [s["category"] for s in data["statuses"]]
		order = data["categories"]
		self.assertEqual(cats, sorted(cats, key=order.index))
		self.assertTrue(data["can_edit"])

	def test_add_then_rename(self):
		added = load_status.save(
			None, {"status_name": "_Test Rolled", "category": "In Transit", "color": "Orange"}, dry_run=False
		)
		self.assertTrue(added["ok"], added["errors"])
		renamed = load_status.save(
			"_Test Rolled",
			{"status_name": "_Test Rolled Again", "customer_label": "On The Way"},
			dry_run=False,
		)
		self.assertTrue(renamed["ok"], renamed["errors"])
		self.assertFalse(frappe.db.exists("Load Status", "_Test Rolled"))
		self.assertEqual(
			frappe.db.get_value("Load Status", "_Test Rolled Again", "customer_label"), "On The Way"
		)

	def test_a_status_in_use_keeps_its_category(self):
		load_status.save(None, {"status_name": "_Test Rolled Used", "category": "In Transit"}, dry_run=False)
		load = make_load().name
		frappe.db.set_value("Load Order", load, "status", "_Test Rolled Used")
		moved = load_status.save("_Test Rolled Used", {"category": "Delivered"})
		self.assertEqual(moved["errors"][0]["code"], "CATEGORY_IN_USE")
		renamed = load_status.save("_Test Rolled Used", {"status_name": "_Test Rolled Again"}, dry_run=False)
		self.assertTrue(renamed["ok"], renamed["errors"])
		self.assertEqual(frappe.db.get_value("Load Order", load, "status"), "_Test Rolled Again")
		frappe.delete_doc("Load Order", load, force=True)

	def test_reorder_moves_within_the_category(self):
		load_status.save(None, {"status_name": "_Test Rolled", "category": "In Transit"}, dry_run=False)
		rows = load_status.statuses()["statuses"]
		names = [r["name"] for r in rows]
		transit = [r for r in rows if r["category"] == "In Transit"]
		slots = sorted(r["sequence"] for r in transit)
		# move the new status to the top of In Transit
		i = names.index("_Test Rolled")
		names.insert(names.index(transit[0]["name"]), names.pop(i))
		dry = load_status.reorder(names)
		self.assertTrue(dry["ok"] and dry["dry_run"], dry["errors"])
		self.assertIn("_Test Rolled", dry["changed"])
		self.assertEqual(frappe.db.get_value("Load Status", "_Test Rolled", "sequence"), slots[-1])
		done = load_status.reorder(names, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(frappe.db.get_value("Load Status", "_Test Rolled", "sequence"), slots[0])
		after = load_status.statuses()["statuses"]
		self.assertEqual([r["category"] for r in after], [r["category"] for r in rows])
		self.assertEqual(load_status.reorder(names)["errors"][0]["code"], "NO_CHANGE")
		self.assertEqual(load_status.reorder(names[1:])["errors"][0]["code"], "INVALID_ORDER")
		self.assertEqual(load_status.reorder(names + names[:1])["errors"][0]["code"], "INVALID_ORDER")
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(load_status.reorder(names)["errors"][0]["code"], "NOT_PERMITTED")

	def test_reorder_saves_tied_sequences(self):
		rows = [
			frappe._dict(name="A", category="Tendering", sequence=10),
			frappe._dict(name="B", category="Tendering", sequence=10),
			frappe._dict(name="C", category="Tendering", sequence=20),
		]
		self.assertEqual(status_settings.sequences_for(rows, ["B", "A", "C"]), {"B": 10, "A": 11, "C": 20})

	def test_refusals(self):
		self.assertEqual(
			load_status.save(None, {"status_name": "_Test Rolled"})["errors"][0]["code"], "REQUIRED"
		)
		first = load_status.statuses()["statuses"][0]["name"]
		self.assertEqual(
			load_status.save(None, {"status_name": first, "category": "Draft"})["errors"][0]["code"],
			"DUPLICATE",
		)
		self.assertEqual(load_status.save(first, {"name": "x"})["errors"][0]["code"], "FIELD_NOT_EDITABLE")
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(load_status.save(first, {"color": "Red"})["errors"][0]["code"], "NOT_PERMITTED")


class TestDocumentTypes(SettingsCase):
	def test_add_and_edit(self):
		name = "_Test Doc Type Settings"
		if frappe.db.exists("Carrier Document Type", name):
			frappe.delete_doc("Carrier Document Type", name, force=True)
		added = carrier.save_document_type(None, {"document_type_name": name, "has_expiry": 1}, dry_run=False)
		self.assertTrue(added["ok"], added["errors"])
		self.assertIn(name, [d["name"] for d in carrier.document_types()["document_types"]])
		edited = carrier.save_document_type(name, {"is_required": 1})
		self.assertTrue(edited["ok"], edited["errors"])
		self.assertEqual(
			carrier.save_document_type(name, {"document_type_name": "x"})["errors"][0]["code"],
			"FIELD_NOT_EDITABLE",
		)
		frappe.set_user(
			user_with("Carrier Manager")
		)  # may edit in Desk; Settings are for admins (brief 0037)
		self.assertEqual(
			carrier.save_document_type(name, {"is_required": 0})["errors"][0]["code"], "NOT_PERMITTED"
		)


class TestRoleLayouts(SettingsCase):
	def setUp(self):
		super().setUp()
		for name in frappe.get_all(
			"Vecto Layout", filters={"scope": "Role", "role": "Tracking Rep"}, pluck="name"
		):
			frappe.delete_doc("Vecto Layout", name, force=True)

	def test_a_locked_role_value_wins_over_the_users(self):
		user = user_with("Tracking Rep")
		frappe.set_user(user)
		layout.save_user_layout("shell", {"version": 1, "nav": {"collapsed": False}})
		frappe.set_user("Administrator")
		view = layout.admin_view("shell", "Role", "Tracking Rep")
		self.assertEqual(
			[s["path"] for s in view["settings"]], [p for p, _l in layout.ADMIN_SETTINGS["shell"]]
		)
		self.assertEqual(view["own_layouts"], 1)
		dry = layout.save_admin_layout(
			"shell", "Role", "Tracking Rep", {"nav.collapsed": True}, locks=["nav.collapsed"], priority=20
		)
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertTrue(dry["preview"]["notifications"])
		done = layout.save_admin_layout(
			"shell",
			"Role",
			"Tracking Rep",
			{"nav.collapsed": True},
			locks=["nav.collapsed"],
			priority=20,
			dry_run=False,
		)
		self.assertTrue(done["ok"], done["errors"])
		self.assertTrue(done["layout"]["settings"][0]["locked"])
		self.assertTrue(layout.get_layout("shell", user)["layout"]["nav"]["collapsed"])

	def test_a_website_user_cant_read_role_layouts(self):
		email = "_test_layout_portal@example.com"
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
		self.assertRaises(frappe.PermissionError, layout.admin_view, "shell", "Role", "Dispatcher")

	def test_a_save_keeps_locks_the_screen_does_not_show(self):
		frappe.get_doc(
			{
				"doctype": "Vecto Layout",
				"scope": "Role",
				"role": "Tracking Rep",
				"page": "shell",
				"layout_json": json.dumps({"version": 1, "chat": {"width": 420}}),
				"locks": [{"path": "chat.width"}],
			}
		).insert()
		done = layout.save_admin_layout(
			"shell", "Role", "Tracking Rep", {"nav.collapsed": True}, locks=["nav.collapsed"], dry_run=False
		)
		self.assertTrue(done["ok"], done["errors"])
		name = frappe.db.get_value("Vecto Layout", {"scope": "Role", "role": "Tracking Rep", "page": "shell"})
		self.assertEqual(
			sorted(frappe.get_all("Vecto Layout Lock", filters={"parent": name}, pluck="path")),
			["chat.width", "nav.collapsed"],
		)

	def test_refusals(self):
		codes = lambda r: r["errors"][0]["code"]  # noqa: E731
		self.assertEqual(codes(layout.save_admin_layout("shell", "Role", "_No Role", {})), "ROLE_NOT_FOUND")
		self.assertEqual(
			codes(layout.save_admin_layout("shell", "Role", "Dispatcher", {"nav.width": True})),
			"FIELD_NOT_EDITABLE",
		)
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(
			codes(layout.save_admin_layout("shell", "App", None, {"chat.open": True})), "NOT_PERMITTED"
		)
