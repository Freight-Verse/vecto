# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Reports: margin, carrier scorecards, on-time and receivables aging (brief 0043 part 1)."""

from datetime import date, datetime, timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import getdate, nowdate

from vecto.exceptions import VectoError
from vecto.services import reports, settings
from vecto.services.status import default_status
from vecto.tests.test_load_lifecycle import ensure, make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_tendering import carrier

FIRST, LAST = "2019-03-04", "2019-03-31"  # a Monday to a Sunday, far from other test and demo data
T0 = datetime(2019, 3, 5, 8, 0)


def rng(**kw):
	return {"period": "custom", "date_from": FIRST, "date_to": LAST, **kw}


class TestReports(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("reports_test")
		self.a = ensure("Shipper", "_Test Shipper RP A", {"shipper_name": "_Test Shipper RP A"}).name
		self.b = ensure("Shipper", "_Test Shipper RP B", {"shipper_name": "_Test Shipper RP B"}).name
		self.dest = ensure(
			"TMS Location",
			"_Test Dest RP",
			{"location_name": "_Test Dest RP", "location_type": "Customer", "city": "Atlanta", "state": "GA"},
		).name

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="reports_test")
		for role in ("TMS Finance", "Dispatcher"):  # roles and user permissions added here are cached
			frappe.clear_cache(user=user_with(role))

	def load(
		self,
		*,
		shipper=None,
		day="2019-03-06",
		sell=1000,
		margin=200,
		currency="USD",
		category="Delivered",
		**values,
	):
		doc = make_load(shipper=shipper or self.a)
		doc.append("stops", {"sequence": 2, "stop_type": "Delivery", "location": self.dest})
		doc.save(ignore_permissions=True)
		frappe.db.set_value(
			"Load Order",
			doc.name,
			{
				"status": default_status(category),
				"delivery_date": day,
				"currency": currency,
				"total_sell": sell,
				"total_buy": sell - margin,
				"margin": margin,
				**values,
			},
		)
		return frappe.get_doc("Load Order", doc.name)

	def times(self, doc, *, pickup=None, delivery=None, window=T0, departed=None):
		"""Window end at `window` for both stops; arrivals are minutes after it (None leaves no arrival)."""
		pick, drop = sorted(doc.stops, key=lambda s: s.sequence)
		for row, late in ((pick, pickup), (drop, delivery)):
			frappe.db.set_value(
				"Load Stop Detail",
				row.name,
				{
					"window_start": window - timedelta(hours=1),
					"window_end": window,
					"actual_datetime": window + timedelta(minutes=late) if late is not None else None,
				},
			)
		if departed:
			frappe.db.set_value("Load Stop Detail", pick.name, "actual_departure", departed)

	# --- range ---
	def test_the_range_presets_and_custom_limits(self):
		today = getdate(nowdate())
		self.assertEqual(reports.date_range("30d"), (today - timedelta(days=29), today))
		self.assertEqual(reports.date_range(None), (today - timedelta(days=89), today))
		self.assertEqual(reports.date_range("year"), (date(today.year, 1, 1), today))
		self.assertEqual(reports.date_range("custom", FIRST, LAST), (date(2019, 3, 4), date(2019, 3, 31)))
		for args in (
			("week",),
			("custom", None, LAST),
			("custom", LAST, FIRST),
			("custom", "2017-01-01", "2019-01-02"),
		):
			with self.assertRaises(VectoError) as e:
				reports.date_range(*args)
			self.assertEqual(e.exception.code, "INVALID_RANGE")
		self.assertEqual(
			reports.date_range("custom", "2017-01-01", "2018-12-31")[1], date(2018, 12, 31)
		)  # 2 years
		for missing in (None, "", "2026-01", "2026-1-5", "05/01/2026"):  # not today, not a guess at a day
			with self.assertRaises(VectoError):
				reports.date_range("custom", "2025-12-01", missing)

	# --- margin ---
	def test_margin_counts_delivered_loads_in_the_range_in_one_currency(self):
		self.load(sell=1000, margin=200)
		self.load(sell=500, margin=50, rate_override=1)  # totals entered by hand, no lines
		self.load(shipper=self.b, sell=1000, margin=300, day=LAST)  # the last day counts
		self.load(currency="EUR", sell=9000, margin=900)
		self.load(category="Cancelled", sell=7000, margin=700)
		self.load(category="Closed", day="2019-04-01", sell=8000, margin=800)  # the day after
		got = reports.margin(**rng(currency="USD"))
		self.assertEqual(got["currency"], "USD")
		self.assertEqual(
			got["kpis"],
			{"revenue": 2500.0, "margin": 550.0, "margin_pct": 22.0, "loads": 3, "margin_per_load": 183.33},
		)
		self.assertEqual(got["left_out"], {"count": 1, "currencies": ["EUR"]})
		self.assertEqual(
			got["currencies"], [{"currency": "EUR", "count": 1}, {"currency": "USD", "count": 3}]
		)
		self.assertEqual(
			[(c["title"], c["margin"], c["loads"]) for c in got["customers"]],
			[("_Test Shipper RP B", 300.0, 1), ("_Test Shipper RP A", 250.0, 2)],
		)
		lane = got["lanes"][0]
		self.assertEqual((lane["destination"], lane["loads"], lane["margin_pct"]), ("Atlanta, GA", 3, 22.0))

	def test_ties_in_top_customers_keep_a_stable_order(self):
		self.load(shipper=self.b, margin=100)
		self.load(shipper=self.a, margin=100)
		got = reports.margin(**rng(currency="USD"))
		self.assertEqual([c["title"] for c in got["customers"]], ["_Test Shipper RP A", "_Test Shipper RP B"])

	def test_a_user_limited_to_one_shipper_sees_only_theirs(self):
		self.load(shipper=self.a, margin=100)
		self.load(shipper=self.b, margin=300)
		user = user_with("Dispatcher")
		frappe.permissions.add_user_permission("Shipper", self.b, user, ignore_permissions=True)
		frappe.set_user(user)
		got = reports.margin(**rng(currency="USD"))
		self.assertEqual((got["kpis"]["loads"], got["kpis"]["margin"]), (1, 300.0))
		self.assertEqual([c["title"] for c in got["customers"]], ["_Test Shipper RP B"])

	def test_never_saved_settings_get_their_defaults_stored_and_saved_zeros_stay(self):
		frappe.db.delete(
			"Singles",
			{"doctype": "TMS Settings", "field": ["in", ["on_time_grace_minutes", "scorecard_good_from"]]},
		)
		frappe.db.set_single_value("TMS Settings", "scorecard_watch_from", 0)  # a real choice
		stored = settings.store_defaults()
		self.assertIn("on_time_grace_minutes", stored)
		self.assertNotIn("scorecard_watch_from", stored)
		values = frappe.db.get_singles_dict("TMS Settings")
		self.assertEqual((int(values.on_time_grace_minutes), float(values.scorecard_good_from)), (30, 90.0))
		self.assertEqual(float(values.scorecard_watch_from), 0.0)
		frappe.get_doc("TMS Settings").save(ignore_permissions=True)  # a Desk save keeps them
		self.assertEqual(reports.grace_minutes(), 30)

	def test_defaults_are_stored_before_billing_setup_saves_the_settings(self):
		from vecto import install

		for hook in (install.after_install, install.after_migrate):
			order = []
			others = [n for n in dir(install) if n.startswith(("create_", "ensure_", "set_", "sync_"))]
			patches = [patch.object(install, n) for n in others if callable(getattr(install, n))]
			patches += [
				patch.object(install, "store_setting_defaults", side_effect=lambda: order.append("defaults")),
				patch.object(install, "setup_billing", side_effect=lambda: order.append("billing")),
				patch("frappe.db.commit"),
			]
			for p in patches:
				p.start()
			try:
				hook()
			finally:
				for p in patches:
					p.stop()
			self.assertEqual(order, ["defaults", "billing"], hook.__name__)

	def test_reports_are_for_the_report_roles(self):
		for role in ("Tracking Rep", "Carrier Manager"):  # they read loads, but not reports
			frappe.set_user(user_with(role))
			with self.assertRaises(frappe.PermissionError):
				reports.margin(**rng())
		frappe.set_user(user_with("Account Manager"))
		self.assertIn("kpis", reports.carriers(**rng()))

	def test_reads_need_permission(self):
		portal = "_test_rp_portal@example.com"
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
		frappe.set_user(portal)
		for f in (reports.margin, reports.carriers, reports.on_time, reports.aging):
			with self.assertRaises(frappe.PermissionError):
				f(**rng())

	# --- on time ---
	def test_on_time_uses_the_grace_and_skips_stops_without_an_arrival(self):
		self.times(self.load(), pickup=0, delivery=20)  # within 30 min: on time
		self.times(self.load(), pickup=-10, delivery=40)  # late by 40
		self.times(self.load(), pickup=None, delivery=None)  # not counted
		self.times(self.load(currency="EUR"), pickup=0, delivery=300)  # another currency: left out
		got = reports.on_time(**rng(currency="USD"))
		self.assertEqual(got["left_out"], {"count": 1, "currencies": ["EUR"]})
		self.assertEqual(got["kpis"]["on_time_pickup"], {"pct": 100.0, "n": 2})
		self.assertEqual(got["kpis"]["on_time_delivery"], {"pct": 50.0, "n": 2})
		self.assertEqual((got["kpis"]["late_loads"], got["kpis"]["average_delay_minutes"]), (1, 40))
		frappe.db.set_single_value(
			"TMS Settings", "on_time_grace_minutes", 0
		)  # a real choice, not the default
		self.assertEqual(
			reports.on_time(**rng(currency="USD"))["kpis"]["on_time_delivery"], {"pct": 0.0, "n": 2}
		)

	def test_on_time_by_week_and_by_month_past_26_weeks(self):
		self.times(self.load(day="2019-03-06"), delivery=0)
		self.times(self.load(day="2019-03-17"), delivery=90)  # Sunday: still the week of 11 March
		got = reports.on_time(**rng(currency="USD"))
		self.assertEqual(got["by"], "week")
		self.assertEqual(
			got["series"],
			[{"start": "2019-03-04", "pct": 100.0, "n": 1}, {"start": "2019-03-11", "pct": 0.0, "n": 1}],
		)
		# 182 days from a Tuesday touch 27 Monday weeks: more than 26 bars, so by month
		self.assertEqual(reports.on_time("custom", "2019-03-05", "2019-09-02", "USD")["by"], "month")
		self.assertEqual(
			reports.on_time("custom", "2019-03-04", "2019-09-01", "USD")["by"], "week"
		)  # 26 weeks
		wide = reports.on_time("custom", "2018-10-01", "2019-04-30", "USD")
		self.assertEqual((wide["by"], [s["start"] for s in wide["series"]]), ("month", ["2019-03-01"]))

	def test_late_deliveries_by_the_reason_on_the_resolved_exception(self):
		weather = frappe.db.get_value("Exception Reason", {"category": "Weather"}, "name")
		cleared = frappe.db.get_value("Exception Reason", {"category": "Cleared"}, "name")
		late = self.load()
		self.times(late, delivery=120)
		other = self.load()
		self.times(other, delivery=60)
		third = self.load()
		self.times(third, delivery=90)
		for doc, reason, at in (
			(late, weather, T0),
			(other, cleared, T0),
			(third, weather, T0),
			(third, cleared, T0 + timedelta(hours=1)),  # the latest is Cleared: No Reason
		):
			row = frappe.new_doc("Load Exception")
			row.update(
				{
					"load_order": doc.name,
					"exception_type": "Late Delivery Risk",
					"status": "Resolved",
					"reason": reason,
					"resolved_at": at,
					"title": "x",
				}
			)
			row.set_new_name()
			row.db_insert()
		got = reports.on_time(**rng(currency="USD"))["causes"]
		self.assertEqual(got, [{"category": "No Reason", "count": 2}, {"category": "Weather", "count": 1}])
		real = frappe.has_permission

		def no_reasons(doctype, *a, **kw):
			return False if doctype == "Exception Reason" else real(doctype, *a, **kw)

		with patch("vecto.services.reports.frappe.has_permission", side_effect=no_reasons):
			hidden = reports.on_time(**rng(currency="USD"))["causes"]
		self.assertEqual(hidden, [{"category": "No Reason", "count": 3}])

	# --- carrier scorecards ---
	def test_a_stop_late_by_seconds_is_late(self):
		stop = frappe._dict(
			actual_datetime=T0 + timedelta(seconds=20),
			window_end=T0,
			window_start=None,
			scheduled_datetime=None,
		)
		self.assertEqual(reports.stop_delay(stop, 0), 1)
		self.assertEqual(reports.stop_delay(stop, 1), 0)

	def test_the_grade_uses_the_unrounded_share(self):
		good = carrier("_Test Carrier RP Good")
		for _i in range(5):
			self.load(assigned_carrier=good)
		real = reports._on_time_counts
		with patch.object(
			reports,
			"_on_time_counts",
			side_effect=lambda t, key: (113, 119) if key == "delivery" else real(t, key),
		):
			row = reports.carriers(**rng(currency="USD"))["carriers"][0]
		self.assertEqual((row["on_time_delivery"]["pct"], row["grade"]), (95.0, "good"))  # 94.96%

	def test_tender_acceptance_counts_only_loads_the_user_may_read(self):
		good = carrier("_Test Carrier RP Good")
		mine, theirs = self.load(shipper=self.b, assigned_carrier=good), self.load(shipper=self.a)
		for doc, status in ((mine, "Accepted"), (theirs, "Rejected")):
			row = frappe.new_doc("Tender")
			row.update(
				{
					"load_order": doc.name,
					"carrier": good,
					"status": status,
					"response_datetime": T0,
					"currency": "USD",
				}
			)
			row.set_new_name()
			row.db_insert()
		user = user_with("Dispatcher")
		frappe.permissions.add_user_permission("Shipper", self.b, user, ignore_permissions=True)
		frappe.set_user(user)
		self.assertEqual(
			reports.carriers(**rng(currency="USD"))["kpis"]["tender_acceptance"], {"pct": 100.0, "n": 1}
		)

	def test_grade_bands_at_their_limits(self):
		limits = (95.0, 90.0, 80.0)
		self.assertEqual(
			[reports.grade(p, limits) for p in (95, 94.9, 90, 80, 79.9, None)],
			["excellent", "good", "good", "watch", "poor", None],
		)

	def test_a_scorecard_needs_five_loads_and_grades_from_on_time_delivery(self):
		good = carrier("_Test Carrier RP Good")
		few = carrier("_Test Carrier RP Few")
		for i in range(5):
			doc = self.load(assigned_carrier=good, miles=500 if i < 2 else 0, sell=1500, margin=500)
			self.times(doc, pickup=0, delivery=0 if i else 45)  # 4 of 5 on time
		for _i in range(4):
			self.load(assigned_carrier=few)
		got = reports.carriers(**rng(currency="USD"))
		self.assertEqual(got["kpis"]["carriers_used"], 2)
		self.assertEqual([c["title"] for c in got["carriers"]], ["_Test Carrier RP Good"])
		row = got["carriers"][0]
		self.assertEqual(row["loads"], 5)
		self.assertEqual(row["on_time_delivery"], {"pct": 80.0, "n": 5})
		self.assertEqual(row["grade"], "watch")
		self.assertEqual(row["cost_per_mile"], 2.0)  # 2 loads with miles: 2000 buy over 1000 miles

	def test_tender_acceptance_counts_answered_offers_in_the_range(self):
		good = carrier("_Test Carrier RP Good")
		doc = self.load(assigned_carrier=good)
		for status, at, cur in (
			("Accepted", T0, "USD"),
			("Accepted", T0, "USD"),
			("Rejected", T0, "USD"),
			("Expired", T0, "USD"),
			("Accepted", datetime(2019, 5, 1), "USD"),
			("Rejected", T0, "EUR"),  # another currency: not in the USD report
		):
			row = frappe.new_doc("Tender")
			row.update(
				{
					"load_order": doc.name,
					"carrier": good,
					"status": status,
					"response_datetime": at,
					"currency": cur,
				}
			)
			row.set_new_name()
			row.db_insert()
		got = reports.carriers(**rng(currency="USD"))
		self.assertEqual(got["kpis"]["tender_acceptance"], {"pct": 66.7, "n": 3})

	def test_check_calls_on_time_are_the_gaps_no_longer_than_check_calls_every(self):
		from vecto.services import reports as r

		doc = self.load()
		self.times(doc, pickup=0, delivery=0, window=T0 + timedelta(hours=5), departed=T0)
		# pickup left at T0, delivery reached at T0 + 5 h; every 2 h by default
		times = r._load_times([doc], 30)
		self.assertEqual(r._check_calls([doc], times), {doc.name: (7200, 18000)})  # 5 h silent: 2 h covered
		for hours in (2, 4):
			event = frappe.new_doc("Load Event")
			event.update(
				{
					"load_order": doc.name,
					"event_type": frappe.db.get_value("Load Event Type", {"category": "Check Call"}, "name"),
					"category": "Check Call",
					"event_time": T0 + timedelta(hours=hours),
					"notes": "x",
				}
			)
			event.set_new_name()
			event.db_insert()
		self.assertEqual(r._check_calls([doc], times), {doc.name: (18000, 18000)})

	# --- receivables aging ---
	def test_aging_buckets_at_their_edges(self):
		self.assertEqual(
			[reports._bucket(d) for d in (-3, 0, 1, 30, 31, 60, 61, 90, 91)],
			["current", "current", "1_30", "1_30", "31_60", "31_60", "61_90", "61_90", "over_90"],
		)

	@patch.object(reports, "company", return_value="_Test Company RP")  # the test site may have none
	def test_aging_totals_by_bucket_and_customer_in_one_currency(self, _company):
		today = getdate(nowdate())
		rows = [
			frappe._dict(
				name=f"SI-{i}",
				customer=c,
				customer_name=c,
				currency="EUR",  # billed in EUR against a receivable account in `cur`: aging counts in `cur`
				party_account_currency=cur,
				due_date=today - timedelta(days=d),
				posting_date=today - timedelta(days=d + 30),
				outstanding_amount=amt,
			)
			for i, (c, cur, d, amt) in enumerate(
				(
					("Acme", "USD", -5, 100),
					("Acme", "USD", 10, 50),
					("Bolt", "USD", 75, 25),
					("Bolt", "EUR", 75, 999),
				)
			)
		]
		real = frappe.get_list

		asked = {}

		def fake(doctype, *a, **kw):
			if doctype == "Sales Invoice" and kw.get("filters", {}).get("outstanding_amount") == [">", 0]:
				asked.update(kw["filters"])
				return rows
			return real(doctype, *a, **kw)

		with patch("vecto.services.reports.frappe.get_list", side_effect=fake):
			got = reports.aging(currency="USD")
		self.assertEqual(
			asked["posting_date"], ["<=", today]
		)  # an invoice posted for a later date isn't owed yet
		self.assertTrue(asked["company"])
		self.assertEqual(got["left_out"], {"count": 1, "currencies": ["EUR"]})
		self.assertEqual(
			(
				got["kpis"]["open"],
				got["kpis"]["overdue"],
				got["kpis"]["over_60"],
				got["kpis"]["over_60_invoices"],
			),
			(175.0, 75.0, 25.0, 1),
		)
		self.assertEqual({b["bucket"]: b["amount"] for b in got["buckets"]}["1_30"], 50.0)
		self.assertEqual(
			[(c["title"], c["total"]) for c in got["customers"]], [("Acme", 150.0), ("Bolt", 25.0)]
		)
		# Board 99's 61+ column, added up here at the currency's precision rather than by the screen.
		self.assertEqual([c["over_60"] for c in got["customers"]], [0.0, 25.0])

	@patch.object(reports, "company", return_value="_Test Company RP")  # the test site may have none
	def test_aging_adds_back_what_later_dated_entries_took_off(self, _company):
		today = getdate(nowdate())
		row = lambda name, amt: frappe._dict(  # noqa: E731
			name=name,
			customer="Acme",
			customer_name="Acme",
			party_account_currency="USD",
			due_date=today - timedelta(days=40),
			posting_date=today - timedelta(days=70),
			outstanding_amount=amt,
		)
		open_now = [row("SI-PART", 30)]  # 100, of which 70 paid by a payment dated tomorrow
		settled = [row("SI-ALL", 0)]  # paid in full by a payment dated tomorrow
		real = frappe.get_list

		def fake(doctype, *a, **kw):
			if doctype != "Sales Invoice":
				return real(doctype, *a, **kw)
			f = kw.get("filters", {})
			if f.get("outstanding_amount") == [">", 0]:
				return open_now
			if f.get("name") == ["in", ["SI-ALL"]]:
				return settled
			return real(doctype, *a, **kw)

		with (
			patch("vecto.services.reports.frappe.get_list", side_effect=fake),
			patch.object(reports, "_future_settlements", return_value={"SI-PART": 70.0, "SI-ALL": 50.0}),
		):
			got = reports.aging(currency="USD")
		self.assertEqual((got["kpis"]["open"], got["kpis"]["overdue"]), (150.0, 150.0))
		self.assertEqual({b["bucket"]: b["amount"] for b in got["buckets"]}["31_60"], 150.0)

	def test_days_to_pay_counts_old_invoices_and_skips_unreadable_payments(self):
		paid = [
			frappe._dict(
				name="SI-OLD", posting_date=date(2016, 1, 1), due=100
			),  # older than two years, paid in range
			frappe._dict(name="SI-NEW", posting_date=date(2019, 3, 1), due=100),
			frappe._dict(name="SI-HID", posting_date=date(2019, 3, 1), due=100),  # one payment can't be read
			frappe._dict(
				name="SI-LATE", posting_date=date(2019, 3, 1), due=100
			),  # last payment after the range
			frappe._dict(
				name="SI-CN", posting_date=date(2019, 3, 1), due=100
			),  # half paid, a credit note did the rest
		]
		payments = {
			"SI-OLD": [("PE-1", date(2019, 3, 10), 100)],
			"SI-NEW": [("PE-2", date(2019, 3, 5), 40), ("PE-3", date(2019, 3, 11), 60)],
			"SI-HID": [("PE-4", date(2019, 3, 5), 50), ("PE-X", date(2019, 3, 6), 50)],
			"SI-LATE": [("PE-5", date(2019, 3, 10), 50), ("PE-6", date(2019, 4, 2), 50)],
		}
		payments["SI-CN"] = [("PE-7", date(2019, 3, 3), 50)]
		readable = {"PE-1", "PE-2", "PE-3", "PE-4", "PE-5", "PE-6", "PE-7"}
		got = reports.average_days_to_pay(paid, payments, readable, date(2019, 3, 4), date(2019, 3, 31))
		self.assertEqual(got, round(((date(2019, 3, 10) - date(2016, 1, 1)).days + 10) / 2))

	def test_settled_in_full_is_judged_at_the_currency_precision(self):
		paid = [frappe._dict(name="SI-3", posting_date=date(2019, 3, 1), due=100)]
		payments = {"SI-3": [("PE-1", date(2019, 3, 10), 99.996)]}  # a credit note settled 0.004
		args = (paid, payments, {"PE-1"}, date(2019, 3, 4), date(2019, 3, 31))
		self.assertIsNone(reports.average_days_to_pay(*args, precision=3))
		self.assertEqual(reports.average_days_to_pay(*args, precision=2), 9)

	def test_a_prepaid_invoice_takes_zero_days(self):
		paid = [frappe._dict(name="SI-PRE", posting_date=date(2019, 3, 20), due=100)]
		payments = {"SI-PRE": [("PE-1", date(2019, 3, 10), 100)]}  # an advance reconciled later
		self.assertEqual(
			reports.average_days_to_pay(paid, payments, {"PE-1"}, date(2019, 3, 4), date(2019, 3, 31)), 0
		)

	def test_lane_names_need_location_read(self):
		self.load()
		real = frappe.has_permission

		def no_locations(doctype, *a, **kw):
			return False if doctype == "TMS Location" else real(doctype, *a, **kw)

		with patch("vecto.services.reports.frappe.has_permission", side_effect=no_locations):
			lane = reports.margin(**rng(currency="USD"))["lanes"][0]
		self.assertEqual((lane["origin"], lane["destination"]), (None, None))

	def test_aging_needs_a_default_company(self):
		with patch.object(reports, "company", return_value=None):
			with self.assertRaises(VectoError) as e:
				reports.aging()
		self.assertEqual(e.exception.code, "NO_COMPANY")

	def test_the_company_is_the_one_vecto_bills_in(self):
		billing = frappe.db.get_value("Company", {}, "name")
		frappe.db.set_single_value("TMS Settings", "default_company", billing)
		with patch("erpnext.get_default_company", return_value="_Some Other Company"):
			self.assertEqual(reports.company(), billing)
		frappe.db.set_single_value("TMS Settings", "default_company", None)
		with patch("erpnext.get_default_company", return_value="_Some Other Company"):
			self.assertEqual(reports.company(), "_Some Other Company")

	@patch.object(reports, "company", return_value="_Test Company RP")  # the test site may have none
	def test_only_finance_and_admins_read_aging(self, _company):
		frappe.set_user(user_with("Dispatcher"))
		self.assertTrue(reports.margin(**rng())["range"])  # Dispatchers read the other reports
		with self.assertRaises(frappe.PermissionError):
			reports.aging()
		from vecto.install import grant_finance_reads

		frappe.set_user("Administrator")
		grant_finance_reads()  # install and the patch give TMS Finance the invoice read
		frappe.clear_cache(doctype="Sales Invoice")
		finance = user_with("TMS Finance")
		frappe.set_user(finance)
		self.assertIn("kpis", reports.aging())
		frappe.set_user("Administrator")
		frappe.db.delete(
			"Custom DocPerm", {"parent": "Sales Invoice", "role": "TMS Finance"}
		)  # an admin removed it
		frappe.clear_cache(doctype="Sales Invoice")
		frappe.set_user(finance)
		with self.assertRaises(frappe.PermissionError):  # ERPNext's own Sales Invoice read is needed too
			reports.aging()
		frappe.set_user("Administrator")
		frappe.get_doc("User", finance).add_roles("Accounts User")
		frappe.set_user(finance)
		self.assertIn("kpis", reports.aging())

	# --- settings ---
	def test_a_direct_save_checks_the_report_settings(self):
		for field, value in (
			("scorecard_good_from", 99),
			("on_time_grace_minutes", -5),
			("scorecard_watch_from", 120),
		):
			doc = frappe.get_doc("TMS Settings")
			doc.set(field, value)
			with self.assertRaises(frappe.ValidationError):
				doc.save(ignore_permissions=True)

	def test_scorecard_limits_keep_their_order(self):
		codes = [e["code"] for e in settings.update({"scorecard_good_from": 97})["errors"]]
		self.assertIn("INVALID_GRADE_BANDS", codes)
		self.assertEqual(
			settings.update({"scorecard_good_from": 92, "on_time_grace_minutes": 0})["errors"], []
		)
