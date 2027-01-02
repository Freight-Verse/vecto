# Copyright (c) 2027, Freightverse and contributors
# For license information, please see license.txt

"""Vecto AI table and chart answers, saved as reports (brief 0052 part 1, board 185)."""

import inspect
import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, nowdate

from vecto.exceptions import VectoError
from vecto.services import ai_reports
from vecto.tests.test_load_lifecycle import ensure, make_load
from vecto.tests.test_roles import user_with

TITLE = "_T report"  # every report a test saves starts with this, so setUp removes only those
READY = patch("vecto.services.ai_reports.can_save", return_value=True)


def own_reports():
	return frappe.get_all(ai_reports.DOCTYPE, filters={"title": ["like", f"{TITLE}%"]}, pluck="name")


class TestAiReports(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.shipper = ensure("Shipper", "_Test Shipper AIR", {"shipper_name": "_Test Shipper AIR"}).name
		cls.other = ensure("Shipper", "_Test Shipper AIR 2", {"shipper_name": "_Test Shipper AIR 2"}).name
		cls.dispatcher = user_with("Dispatcher")
		cls.finance = user_with("TMS Finance")
		cls.admin = user_with("TMS Admin")
		cls.website = (
			frappe.get_doc(
				{
					"doctype": "User",
					"email": "_test-reports-website@example.com",
					"first_name": "Web",
					"user_type": "Website User",
					"send_welcome_email": 0,
				}
			)
			.insert(ignore_if_duplicate=True, ignore_permissions=True)
			.name
		)

	def setUp(self):
		frappe.set_user("Administrator")
		for name in own_reports():
			frappe.delete_doc(ai_reports.DOCTYPE, name, force=True)
		for name in frappe.get_all(
			"Load Order", filters={"shipper": ["in", [self.shipper, self.other]]}, pluck="name"
		):
			frappe.delete_doc("Load Order", name, force=True)

	def tearDown(self):
		frappe.set_user("Administrator")

	def loads(self, *rows):
		for values in rows:
			make_load(shipper=values.pop("shipper", self.shipper), **values)

	def spec(self, **values):
		return {"doctype": "Load Order", "filters": [["shipper", "in", [self.shipper, self.other]]], **values}

	def rows(self, user=None, **values):
		frappe.set_user(user or "Administrator")
		try:
			return ai_reports.run(self.spec(**values))["rows"]
		finally:
			frappe.set_user("Administrator")

	def code(self, spec, user=None):
		frappe.set_user(user or "Administrator")
		try:
			with self.assertRaises(VectoError) as e:
				ai_reports.run(spec)
			return e.exception.code
		finally:
			frappe.set_user("Administrator")

	def saved(self, user=None, **values):
		frappe.set_user(user or self.dispatcher)
		with READY:
			out = ai_reports.save(
				{"title": TITLE, "spec": self.spec(group_by="shipper"), **values}, dry_run=False
			)
		frappe.set_user("Administrator")
		self.assertTrue(out["ok"], out["errors"])
		return out["report"]

	# --- running a report ---------------------------------------------------------------------------------------

	def test_a_sum_of_a_total_field_reads_once(self):
		spec = {
			"doctype": "Load Order",
			"filters": [],
			"measure": "sum",
			"measure_field": "total_sell",
			"show_as": "table",
		}
		self.assertEqual(ai_reports.describe(ai_reports.check(spec))["measure"], "Total Sell")
		spec["measure"] = "avg"
		self.assertEqual(ai_reports.describe(ai_reports.check(spec))["measure"], "Average Total Sell")

	def test_group_by_a_link_shows_the_records_title_largest_first(self):
		self.loads({}, {}, {"shipper": self.other})
		rows = self.rows(group_by="shipper")
		self.assertEqual(
			[(r["label"], r["value"]) for r in rows], [("_Test Shipper AIR", 2), ("_Test Shipper AIR 2", 1)]
		)

	def test_a_sum_of_money_is_kept_per_currency(self):
		self.loads(
			{"currency": "USD", "sell_rate": 100, "rate_override": 1, "total_sell": 100},
			{"currency": "USD", "sell_rate": 50, "rate_override": 1, "total_sell": 50},
			{"currency": "CAD", "sell_rate": 70, "rate_override": 1, "total_sell": 70},
		)
		rows = self.rows(measure="sum", measure_field="total_sell")
		self.assertEqual(sorted((r["currency"], r["value"]) for r in rows), [("CAD", 70.0), ("USD", 150.0)])
		avg = self.rows(measure="avg", measure_field="total_sell")
		self.assertIn(("USD", 75.0), [(r["currency"], r["value"]) for r in avg])

	def test_a_weight_is_summed_per_unit(self):
		self.loads({"weight": 1000, "weight_uom": "Pound"}, {"weight": 10, "weight_uom": "Kg"})
		rows = self.rows(measure="sum", measure_field="weight")
		self.assertEqual(sorted((r["unit"], r["value"]) for r in rows), [("Kg", 10.0), ("Pound", 1000.0)])

	def test_a_status_is_read_by_its_category_never_its_name(self):
		self.loads({}, {})
		rows = self.rows(group_by="status_category")
		self.assertEqual([(r["key"], r["value"]) for r in rows], [("Draft", 2)])
		mine = ["shipper", "=", self.shipper]
		self.assertEqual(self.rows(filters=[mine, ["status_category", "=", "Delivered"]]), [])
		self.assertEqual(self.rows(filters=[mine, ["status_category", "!=", "Delivered"]])[0]["value"], 2)
		self.assertEqual(self.code(self.spec(group_by="status")), "NOT_ALLOWED")
		self.assertEqual(self.code(self.spec(filters=[["status", "=", "Draft"]])), "NOT_ALLOWED")
		self.assertEqual(self.code(self.spec(filters=[["status_category", "=", "Nope"]])), "INVALID_VALUE")

	def test_a_rolling_range_counts_from_today_and_a_fixed_one_stays(self):
		today = nowdate()
		self.loads({"delivery_date": today}, {"delivery_date": add_days(today, -60)})
		rolling = self.rows(date_field="delivery_date", period="30d")
		self.assertEqual(rolling[0]["value"], 1)
		ran = ai_reports.run(self.spec(date_field="delivery_date", period="30d"))
		self.assertEqual(ran["range"], {"from": add_days(today, -29), "to": today, "field": "Delivery Date"})
		self.assertIsNone(ai_reports.run(self.spec())["range"])
		self.assertEqual(self.rows(date_field="delivery_date", period="90d")[0]["value"], 2)
		fixed = self.rows(
			date_field="delivery_date",
			period="custom",
			**{"from": add_days(today, -61), "to": add_days(today, -59)},
		)
		self.assertEqual(fixed[0]["value"], 1)

	def test_the_range_it_says_is_the_one_it_counted(self):
		# A run across midnight: each read of the range moves a day. The days it returns are the days it counted.
		today = nowdate()
		days = [-31, -30, -29, -2, -1, 0, 1]
		self.loads(*[{"delivery_date": add_days(today, d)} for d in days])
		reads = iter(range(100))

		def moving(*_args):
			shift = next(reads)
			return getdate(add_days(today, shift - 30)), getdate(add_days(today, shift - 1))

		with patch("vecto.services.ai_reports.reports.date_range", side_effect=moving):
			ran = ai_reports.run(
				self.spec(
					date_field="delivery_date", period="30d", group_by="delivery_date", date_group="day"
				)
			)
		first, last = ran["range"]["from"], ran["range"]["to"]
		counted = sorted(r["key"] for r in ran["rows"])
		expected = sorted(add_days(today, d) for d in days if first <= add_days(today, d) <= last)
		self.assertEqual(counted, expected)

	def test_a_saved_report_opens_for_another_rolling_range_without_saving_it(self):
		today = nowdate()
		self.loads({"delivery_date": today}, {"delivery_date": add_days(today, -60)})
		name = self.saved(
			spec=self.spec(date_field="delivery_date", period="custom", **{"from": today, "to": today})
		)
		before = frappe.db.get_value("Vecto AI Saved Report", name, ["spec", "modified"])
		frappe.set_user(self.dispatcher)
		opened = ai_reports.open_report(name, period="90d")
		self.assertEqual(opened["result"]["rows"][0]["value"], 2)
		self.assertEqual(opened["result"]["spec"]["period"], "90d")
		self.assertNotIn("from", opened["result"]["spec"])
		self.assertEqual(frappe.db.get_value("Vecto AI Saved Report", name, ["spec", "modified"]), before)
		with self.assertRaises(VectoError) as e:
			ai_reports.open_report(name, period="custom")
		self.assertEqual(e.exception.code, "INVALID_VALUE")
		undated = self.saved(spec=self.spec())
		frappe.set_user(self.dispatcher)
		with self.assertRaises(VectoError):
			ai_reports.open_report(undated, period="30d")

	def test_dates_group_by_month_in_order(self):
		self.loads(
			{"pickup_date": "2026-11-05"}, {"pickup_date": "2026-12-20"}, {"pickup_date": "2026-12-21"}
		)
		rows = self.rows(group_by="pickup_date", date_group="month")
		self.assertEqual([(r["key"], r["value"]) for r in rows], [("2026-11", 1), ("2026-12", 2)])

	def test_only_the_first_groups_show_and_the_rest_are_counted(self):
		self.loads({}, {"shipper": self.other})
		frappe.set_user("Administrator")
		with patch.object(ai_reports, "MAX_GROUPS", 1):
			out = ai_reports.run(self.spec(group_by="shipper"))
		self.assertEqual((len(out["rows"]), out["left_out"], out["total"]), (1, 1, 2))

	def test_too_many_records_is_refused(self):
		self.loads({}, {})
		with patch.object(ai_reports, "MAX_RECORDS", 1):
			self.assertEqual(self.code(self.spec()), "TOO_MANY_RECORDS")

	def test_only_the_six_types_and_their_own_plain_fields(self):
		self.assertEqual(self.code({"doctype": "User"}), "NOT_ALLOWED")
		self.assertEqual(self.code(self.spec(group_by="stops")), "NOT_ALLOWED")  # a child table
		self.assertEqual(self.code(self.spec(group_by="no_such_field")), "NOT_ALLOWED")
		self.assertEqual(self.code(self.spec(measure="sum")), "INVALID_VALUE")
		self.assertEqual(self.code(self.spec(measure="sum", measure_field="shipper")), "INVALID_VALUE")
		self.assertEqual(self.code(self.spec(filters=[["shipper", "=", {"a": 1}]])), "INVALID_VALUE")
		self.assertEqual(self.code(self.spec(filters=[["shipper", "; drop", "x"]])), "INVALID_VALUE")
		self.assertEqual(self.code({**self.spec(), "sql": "select 1"}), "INVALID_VALUE")
		for doctype in ai_reports.TYPES:
			self.assertEqual(ai_reports.run({"doctype": doctype})["spec"]["doctype"], doctype)

	def test_a_field_above_permission_level_0_is_not_offered(self):
		meta = frappe.get_meta("Load Order")
		df = meta.get_field("margin")
		with patch.object(df, "permlevel", 1):
			self.assertEqual(self.code(self.spec(measure="sum", measure_field="margin")), "NOT_ALLOWED")
			self.assertNotIn("margin", [f["field"] for f in ai_reports.fields("Load Order")["fields"]])

	def test_the_fields_list_offers_status_category_not_status(self):
		names = [f["field"] for f in ai_reports.fields("Claim")["fields"]]
		self.assertIn("status_category", names)
		self.assertNotIn("status", names)

	def test_each_viewer_counts_only_the_records_they_may_read(self):
		self.loads({}, {"shipper": self.other})
		permission = frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": self.dispatcher,
				"allow": "Shipper",
				"for_value": self.shipper,
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User Permission", permission.name, force=True)
		rows = self.rows(user=self.dispatcher, group_by="shipper")
		self.assertEqual([(r["label"], r["value"]) for r in rows], [("_Test Shipper AIR", 1)])

	def test_a_viewer_who_cant_read_the_type_is_refused_not_shown_nothing(self):
		self.assertEqual(self.code(self.spec(), user=self.website), "NOT_PERMITTED")

	# --- saving and sharing -------------------------------------------------------------------------------------

	def test_a_dry_run_previews_and_writes_nothing_and_the_commit_saves_the_spec(self):
		frappe.set_user(self.dispatcher)
		with READY:
			dry = ai_reports.save({"title": TITLE, "spec": self.spec(group_by="shipper")}, dry_run=True)
		self.assertTrue(dry["ok"], dry["errors"])
		self.assertEqual(own_reports(), [])
		self.assertIn("Saves the question, not the numbers", dry["preview"]["notifications"][0])
		name = self.saved()
		doc = frappe.get_doc(ai_reports.DOCTYPE, name)
		self.assertTrue(doc.report_number.startswith("AIR-"))
		self.assertEqual(json.loads(doc.spec)["group_by"], "shipper")
		self.assertEqual((doc.owner, doc.only_me, doc.record_type), (self.dispatcher, 1, "Load Order"))

	def test_saving_needs_chat_and_a_name(self):
		frappe.set_user(self.dispatcher)
		with patch("vecto.services.chat.state", return_value={"ready": False}):
			out = ai_reports.save({"title": TITLE, "spec": self.spec()}, dry_run=True)
		self.assertEqual(out["errors"][0]["code"], "NOT_PERMITTED")
		with READY:
			out = ai_reports.save({"title": " ", "spec": self.spec()}, dry_run=True)
		self.assertEqual(out["errors"][0]["code"], "REQUIRED")

	def test_a_repeated_key_replays_the_save(self):
		from vecto.mcp import registry

		frappe.set_user(self.dispatcher)
		save = registry.get_spec("vecto_ai_reports_save").wrapper
		values = {"title": TITLE, "spec": self.spec()}
		with READY:
			first = save(values=values, dry_run=False, idempotency_key="_t-air-1")
			again = save(values=values, dry_run=False, idempotency_key="_t-air-1")
		frappe.set_user("Administrator")
		self.addCleanup(frappe.db.delete, "Vecto Idempotency Key", {"user": self.dispatcher})
		self.assertTrue(first["ok"], first["errors"])
		self.assertTrue(again["replayed"])
		self.assertEqual(again["report"], first["report"])
		self.assertEqual(len(own_reports()), 1)

	def test_people_share_with_roles_they_hold_and_a_tms_admin_with_any(self):
		frappe.set_user(self.dispatcher)
		with READY:
			refused = ai_reports.save(
				{"title": TITLE, "spec": self.spec(), "only_me": 0, "roles": ["TMS Finance"]}, dry_run=True
			)
			empty = ai_reports.save(
				{"title": TITLE, "spec": self.spec(), "only_me": 0, "roles": []}, dry_run=True
			)
		self.assertEqual(refused["errors"][0]["code"], "ROLE_NOT_ALLOWED")
		self.assertEqual(empty["errors"][0]["code"], "REQUIRED")
		self.saved(only_me=0, roles=["Dispatcher"])
		self.saved(user=self.admin, only_me=0, roles=["TMS Finance"])

	def test_an_only_me_report_is_invisible_to_everyone_else_at_every_door(self):
		name = self.saved()
		frappe.set_user(self.finance)
		self.assertNotIn(name, [r["name"] for r in ai_reports.list_reports()["items"]])
		self.assertNotIn(name, frappe.get_list(ai_reports.DOCTYPE, pluck="name"))
		self.assertFalse(frappe.has_permission(ai_reports.DOCTYPE, "read", name))
		with self.assertRaises(VectoError) as e:
			ai_reports.open_report(name)
		self.assertEqual(e.exception.code, "NOT_FOUND")

	def test_a_shared_report_runs_with_the_viewers_permissions(self):
		self.loads({}, {"shipper": self.other})
		name = self.saved(user=self.admin, only_me=0, roles=["Dispatcher"])
		permission = frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": self.dispatcher,
				"allow": "Shipper",
				"for_value": self.other,
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User Permission", permission.name, force=True)
		frappe.set_user(self.dispatcher)
		row = next(r for r in ai_reports.list_reports()["items"] if r["name"] == name)
		self.assertEqual((row["mine"], row["can_edit"], row["can_delete"]), (False, False, False))
		rows = ai_reports.open_report(name)["result"]["rows"]
		self.assertEqual([(r["label"], r["value"]) for r in rows], [("_Test Shipper AIR 2", 1)])
		frappe.set_user(self.finance)
		self.assertNotIn(name, [r["name"] for r in ai_reports.list_reports()["items"]])

	def test_sharing_roles_live_in_their_own_table(self):
		name = self.saved(only_me=0, roles=["Dispatcher"])
		doc = frappe.get_doc(ai_reports.DOCTYPE, name)
		self.assertEqual([(r.doctype, r.role) for r in doc.roles], [(ai_reports.ROLE_TABLE, "Dispatcher")])

	def test_a_share_is_refused(self):
		name = self.saved()
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "DocShare",
					"share_doctype": ai_reports.DOCTYPE,
					"share_name": name,
					"user": self.finance,
					"read": 1,
				}
			).insert(ignore_permissions=True)

	def test_a_report_comes_from_one_of_the_persons_own_chats(self):
		chat = frappe.get_doc({"doctype": "Vecto AI Conversation", "title": TITLE, "person": self.finance})
		chat.flags.vecto_chat = True
		chat.insert(ignore_permissions=True)
		self.addCleanup(frappe.db.delete, "Vecto AI Conversation", chat.name)
		frappe.set_user(self.dispatcher)
		with READY:
			out = ai_reports.save(
				{"title": TITLE, "spec": self.spec(), "conversation": chat.name}, dry_run=True
			)
		self.assertEqual(out["errors"][0]["code"], "NOT_FOUND")

	# --- changing and deleting ----------------------------------------------------------------------------------

	def test_the_owner_renames_reshares_and_changes_the_range(self):
		name = self.saved(spec=self.spec(date_field="delivery_date", period="30d"))
		frappe.set_user(self.dispatcher)
		out = ai_reports.update(
			name,
			{"title": f"{TITLE} 2", "only_me": 0, "roles": ["Dispatcher"], "period": "year"},
			dry_run=False,
		)
		self.assertTrue(out["ok"], out["errors"])
		doc = frappe.get_doc(ai_reports.DOCTYPE, name)
		self.assertEqual((doc.title, doc.only_me, json.loads(doc.spec)["period"]), (f"{TITLE} 2", 0, "year"))
		self.assertEqual(ai_reports.update(name, {"title": f"{TITLE} 2"})["errors"][0]["code"], "NO_CHANGE")
		stale = ai_reports.update(name, {"title": "x"}, modified="2020-01-01 00:00:00")
		self.assertEqual(stale["errors"][0]["code"], "RECORD_CHANGED")

	def second_dispatcher(self):
		return (
			frappe.get_doc(
				{
					"doctype": "User",
					"email": "_test-reports-dispatcher-2@example.com",
					"first_name": "Second Dispatcher",
					"send_welcome_email": 0,
					"roles": [{"role": "Dispatcher"}],
				}
			)
			.insert(ignore_if_duplicate=True, ignore_permissions=True)
			.name
		)

	def test_only_the_owner_changes_it_and_the_owner_or_an_admin_deletes_it(self):
		name = self.saved(only_me=0, roles=["Dispatcher"])
		other = self.second_dispatcher()
		frappe.set_user(other)
		self.assertEqual(ai_reports.update(name, {"title": "x"})["errors"][0]["code"], "NOT_PERMITTED")
		self.assertEqual(ai_reports.delete(name)["errors"][0]["code"], "NOT_PERMITTED")
		frappe.set_user(self.admin)
		self.assertEqual(ai_reports.update(name, {"title": "x"})["errors"][0]["code"], "NOT_FOUND")
		frappe.set_user(self.dispatcher)
		mine = next(r for r in ai_reports.list_reports()["items"] if r["name"] == name)
		self.assertEqual((mine["can_edit"], mine["can_delete"]), (True, True))
		frappe.set_user(self.admin)
		self.assertTrue(ai_reports.delete(name, dry_run=True)["ok"])
		frappe.set_user(self.dispatcher)
		self.assertTrue(ai_reports.delete(name, dry_run=False)["ok"])
		self.assertFalse(frappe.db.exists(ai_reports.DOCTYPE, name))

	def test_a_plain_save_cant_change_the_spec(self):
		name = self.saved()
		frappe.set_user(self.dispatcher)
		doc = frappe.get_doc(ai_reports.DOCTYPE, name)
		doc.spec = json.dumps({"doctype": "Claim"})
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		doc.reload()
		doc.title = f"{TITLE} renamed"
		doc.save()  # its name may change anywhere

	def test_a_plain_save_cant_share_with_a_role_the_owner_doesnt_hold(self):
		name = self.saved()
		frappe.set_user(self.dispatcher)
		doc = frappe.get_doc(ai_reports.DOCTYPE, name)
		doc.only_me = 0
		doc.set("roles", [{"role": "TMS Finance"}])
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_a_shared_viewer_cant_take_a_report_over_by_naming_themselves_owner(self):
		name = self.saved(only_me=0, roles=["Dispatcher"])
		viewer = self.second_dispatcher()
		frappe.set_user(viewer)
		doc = frappe.get_doc(ai_reports.DOCTYPE, name)
		doc.owner = viewer
		doc.title = f"{TITLE} mine now"
		with self.assertRaises(frappe.PermissionError):
			doc.save()
		self.assertEqual(frappe.db.get_value(ai_reports.DOCTYPE, name, "owner"), self.dispatcher)

	def test_a_plain_insert_needs_chat_too(self):
		frappe.set_user(self.dispatcher)
		doc = frappe.get_doc(
			{"doctype": ai_reports.DOCTYPE, "title": TITLE, "spec": json.dumps(self.spec()), "only_me": 1}
		)
		with patch("vecto.services.chat.state", return_value={"ready": False}):
			with self.assertRaises(frappe.PermissionError):
				doc.insert()

	def test_a_report_stays_editable_after_its_chat_is_deleted(self):
		chat = frappe.get_doc({"doctype": "Vecto AI Conversation", "title": TITLE, "person": self.dispatcher})
		chat.flags.vecto_chat = True
		chat.insert(ignore_permissions=True)
		name = self.saved(conversation=chat.name)
		frappe.db.delete("Vecto AI Conversation", chat.name)
		frappe.set_user(self.dispatcher)
		out = ai_reports.update(name, {"title": f"{TITLE} after"}, dry_run=False)
		self.assertTrue(out["ok"], out["errors"])

	def test_a_date_range_needs_a_date_field(self):
		self.assertEqual(self.code(self.spec(period="30d")), "INVALID_VALUE")
		self.assertEqual(self.code(self.spec(**{"from": "2026-01-01", "to": "2026-02-01"})), "INVALID_VALUE")

	def test_a_filter_needs_its_value_unless_it_asks_for_empty(self):
		self.assertEqual(self.code(self.spec(filters=[["status_category", "="]])), "INVALID_VALUE")
		self.assertEqual(self.code(self.spec(filters=[["po_number", "=", None]])), "INVALID_VALUE")
		self.assertEqual(
			ai_reports.run(self.spec(filters=[["po_number", "is not set"]]))["spec"]["filters"][0][2], None
		)

	def test_the_largest_date_groups_are_kept_then_read_in_order(self):
		self.loads(
			{"pickup_date": "2026-11-05"}, {"pickup_date": "2026-12-20"}, {"pickup_date": "2026-12-20"}
		)
		frappe.set_user("Administrator")
		with patch.object(ai_reports, "MAX_GROUPS", 1):
			out = ai_reports.run(self.spec(group_by="pickup_date", date_group="month"))
		self.assertEqual([(r["key"], r["value"]) for r in out["rows"]], [("2026-12", 2)])

	def test_a_report_always_runs_as_the_person_asking(self):
		# No other viewer may be named: linked titles are read with the asker's permissions as well.
		self.assertEqual(list(inspect.signature(ai_reports.run).parameters), ["spec"])

	def test_a_private_report_keeps_no_roles_to_share_with_later(self):
		name = self.saved()
		frappe.set_user(self.dispatcher)
		doc = frappe.get_doc(ai_reports.DOCTYPE, name)
		doc.set("roles", [{"role": "Dispatcher"}])
		doc.save()
		self.assertEqual(frappe.get_doc(ai_reports.DOCTYPE, name).roles, [])
		doc = frappe.get_doc(ai_reports.DOCTYPE, name)
		doc.only_me = 0
		with self.assertRaises(frappe.ValidationError):
			doc.save()  # shared again: the roles are picked, and checked, then

	def test_a_zero_in_a_filter_shows_in_the_description(self):
		out = ai_reports.run(self.spec(filters=[["pieces", "=", 0]]))
		self.assertIn("= 0", out["description"]["data"])

	def test_from_and_to_without_a_period_are_a_fixed_range(self):
		today = nowdate()
		self.loads({"delivery_date": add_days(today, -60)})
		window = {"from": add_days(today, -61), "to": add_days(today, -59)}
		out = ai_reports.run(self.spec(date_field="delivery_date", **window))
		self.assertEqual((out["spec"]["period"], out["rows"][0]["value"]), ("custom", 1))
		self.assertEqual(
			self.code(self.spec(date_field="delivery_date", period="30d", **window)), "INVALID_VALUE"
		)

	def test_people_group_by_their_full_names_in_one_query(self):
		self.loads({"dispatcher": self.dispatcher}, {"dispatcher": self.finance})
		with patch("frappe.utils.get_fullname", side_effect=AssertionError("one query per person")):
			rows = self.rows(group_by="dispatcher")
		self.assertEqual(sorted(r["label"] for r in rows), ["Dispatcher", "TMS Finance"])

	def test_only_me_takes_a_clear_yes_or_no(self):
		frappe.set_user(self.dispatcher)
		with READY:
			odd = ai_reports.save(
				{"title": TITLE, "spec": self.spec(), "only_me": "maybe", "roles": ["Dispatcher"]},
				dry_run=True,
			)
			yes = ai_reports.save(
				{"title": TITLE, "spec": self.spec(), "only_me": "true", "roles": ["Dispatcher"]},
				dry_run=False,
			)
		self.assertEqual(odd["errors"][0]["code"], "INVALID_OPTION")
		self.assertEqual(frappe.db.get_value(ai_reports.DOCTYPE, yes["report"], "only_me"), 1)

	def test_an_update_with_from_and_to_makes_the_range_fixed(self):
		today = nowdate()
		name = self.saved(spec=self.spec(date_field="delivery_date", period="30d"))
		frappe.set_user(self.dispatcher)
		window = {"from": add_days(today, -61), "to": add_days(today, -59)}
		out = ai_reports.update(name, window, dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		spec = json.loads(frappe.db.get_value(ai_reports.DOCTYPE, name, "spec"))
		self.assertEqual((spec["period"], spec["from"]), ("custom", window["from"]))
		refused = ai_reports.update(name, {"period": "90d", **window})
		self.assertEqual(refused["errors"][0]["code"], "INVALID_VALUE")

	def test_an_admin_deleting_a_private_report_doesnt_see_its_name(self):
		name = self.saved(title=f"{TITLE} secret")
		frappe.set_user(self.admin)
		out = ai_reports.delete(name, dry_run=True)
		self.assertTrue(out["ok"], out["errors"])
		self.assertNotIn("secret", json.dumps(out["preview"]))

	def test_an_admins_stale_delete_doesnt_show_a_private_name(self):
		name = self.saved(title=f"{TITLE} secret")
		frappe.set_user(self.admin)
		out = ai_reports.delete(name, modified="2020-01-01 00:00:00", dry_run=True)
		self.assertEqual(out["errors"][0]["code"], "RECORD_CHANGED")
		self.assertNotIn("secret", json.dumps(out))

	def test_text_that_isnt_json_is_refused_with_a_code(self):
		from vecto.mcp import registry

		frappe.set_user(self.dispatcher)
		with self.assertRaises(VectoError) as e:
			ai_reports.run("{not json")
		self.assertEqual(e.exception.code, "INVALID_VALUE")
		with READY:
			out = registry.get_spec("vecto_ai_reports_save").wrapper(values="{not json", dry_run=True)
		self.assertEqual(out["errors"][0]["code"], "INVALID_VALUE")

	def test_a_sum_keeps_the_fields_own_precision(self):
		self.loads({"weight": 1.234, "weight_uom": "Kg"})
		with patch("frappe.get_precision", return_value=3):
			rows = self.rows(measure="sum", measure_field="weight")
		self.assertEqual(rows[0]["value"], 1.234)

	def test_update_and_delete_lock_the_report_before_checking_it(self):
		name = self.saved()
		frappe.set_user(self.dispatcher)
		real = frappe.get_doc
		for act in (
			lambda: ai_reports.delete(name, dry_run=True),
			lambda: ai_reports.update(name, {"title": f"{TITLE} x"}, dry_run=True),
		):
			with patch("frappe.get_doc", side_effect=real) as got:
				act()
			first = next(c for c in got.call_args_list if c.args[:2] == (ai_reports.DOCTYPE, name))
			self.assertTrue(first.kwargs.get("for_update"))  # locked before `modified` is compared

	def test_a_currency_with_no_decimals_rounds_to_whole_units(self):
		self.loads({"weight": 100, "weight_uom": "Kg"}, {"weight": 101, "weight_uom": "Kg"})
		with patch("frappe.get_precision", return_value=0):
			rows = self.rows(measure="avg", measure_field="weight")
		self.assertEqual(rows[0]["value"], 100.0)  # 100.5 rounded to 0 places

	def test_empty_and_missing_values_are_one_group(self):
		self.loads({"po_number": ""}, {})
		frappe.db.set_value(
			"Load Order",
			frappe.get_all("Load Order", filters={"shipper": self.shipper}, pluck="name")[0],
			"po_number",
			None,
		)
		rows = self.rows(group_by="po_number")
		self.assertEqual([(r["label"], r["value"]) for r in rows], [("(None)", 2)])

	def test_a_virtual_field_is_not_offered(self):
		df = frappe.get_meta("Load Order").get_field("po_number")
		with patch.object(df, "is_virtual", 1, create=True):
			self.assertEqual(self.code(self.spec(group_by="po_number")), "NOT_ALLOWED")

	def test_a_measure_whose_unit_is_restricted_is_refused(self):
		df = frappe.get_meta("Load Order").get_field("weight_uom")
		with patch.object(df, "permlevel", 1):
			self.assertEqual(self.code(self.spec(measure="sum", measure_field="weight")), "NOT_ALLOWED")

	def test_a_website_user_cant_list_reports(self):
		frappe.set_user(self.website)
		with self.assertRaises(frappe.PermissionError):
			ai_reports.list_reports()
