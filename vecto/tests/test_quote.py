# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Quotes, part 2a (brief 0041): totals, price sources, the lane's last 90 days, Save and the plain-save guard."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from vecto.services import fuel_surcharge, quote, quote_status
from vecto.tests.test_billing import charge_code
from vecto.tests.test_load_lifecycle import ensure
from vecto.tests.test_rating import clean_rating, equipment, line, make_sheet, shipper
from vecto.tests.test_roles import user_with
from vecto.tests.test_spa_page import website_user


def place(name, city, state, zip_code):
	return ensure(
		"TMS Location",
		name,
		{
			"location_name": name,
			"location_type": "Warehouse",
			"city": city,
			"state": state,
			"zip_code": zip_code,
		},
	).name


def fsc():
	fuel_surcharge.save_table(
		None,
		{
			"table_name": "_DOE Q",
			"rows": [
				{"diesel_price_low": 3.00, "diesel_price_high": 3.59, "surcharge_rate": 12},
				{"diesel_price_low": 3.60, "diesel_price_high": 3.79, "surcharge_rate": 16},
			],
		},
		activate=True,
		dry_run=False,
	)
	fuel_surcharge.set_price(add_days(today(), -2), 3.71, dry_run=False)


def clean_quotes():
	frappe.db.delete("Quote")
	frappe.db.delete("Quote Accessorial Detail")


class QuoteCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		clean_rating()
		clean_quotes()
		fsc()
		self.shipper = shipper("_Test Shipper Q")
		self.dallas = place("_Q Dallas DC", "Dallas", "TX", "75247")
		self.atlanta = place("_Q Atlanta Store", "Atlanta", "GA", "30308")
		self.unload = charge_code("_Q Driver Unload", default_amount=75)
		equipment()

	def tearDown(self):
		frappe.set_user("Administrator")

	def values(self, **kw):
		return {
			"shipper": self.shipper,
			"origin": self.dallas,
			"destination": self.atlanta,
			"equipment_type": "Dry Van",
			"load_type": "FTL",
			"pickup_date": add_days(today(), 3),
			"currency": "USD",
			"quoted_sell_rate": 2000,
			"quoted_buy_rate": 1600,
			**kw,
		}

	def create(self, **kw):
		out = quote.save(None, self.values(**kw), dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		return out["quote"]


class TestQuote(QuoteCase):
	# --- totals -----------------------------------------------------------------------------------------------
	def test_totals_are_linehaul_fuel_and_charges_on_each_side(self):
		q = self.create(accessorials=[{"accessorial": self.unload}])
		self.assertEqual(q["fuel_percent"], 16)
		self.assertEqual((q["fsc_sell"], q["fsc_buy"]), (320, 256))
		self.assertEqual(q["accessorials"][0]["rate"], 75)  # the code's default, both sides
		self.assertEqual((q["total_sell"], q["total_buy"]), (2395, 1931))
		self.assertEqual(q["margin"], 464)
		self.assertEqual(q["margin_pct"], 19.37)
		self.assertEqual(q["band"], "good")
		self.assertFalse(q["below_minimum"])
		self.assertEqual(q["status_category"], "Draft")
		self.assertTrue(q["quote_number"].startswith("Q-"))

	def test_a_percent_of_linehaul_code_is_an_amount_on_its_side(self):
		pct = charge_code(
			"_Q Hazmat Pct", charge_type="Percent of Linehaul", billable_to="Customer", default_amount=5
		)
		q = self.create(accessorials=[{"accessorial": pct}])
		row = q["accessorials"][0]
		self.assertEqual((row["total"], row["carrier_total"]), (100, 0))
		self.assertEqual(q["total_sell"], 2420)

	def test_below_the_minimum_is_flagged(self):
		q = self.create(quoted_sell_rate=1700)
		self.assertEqual(q["band"], "low")
		self.assertTrue(q["below_minimum"])
		self.assertEqual((q["minimum_pct"], q["target_pct"]), (10, 15))

	# --- save -------------------------------------------------------------------------------------------------
	def test_a_dry_run_writes_nothing_and_shows_the_money(self):
		out = quote.save(None, self.values(), dry_run=True)
		self.assertTrue(out["ok"], out["errors"])
		self.assertIsNone(out["quote"]["name"])
		self.assertEqual(out["preview"]["money"]["sell_delta"], 2320)
		self.assertFalse(frappe.db.count("Quote"))

	def test_edit_record_changed_no_change_and_bad_values(self):
		q = self.create()
		out = quote.save(q["name"], {"quoted_sell_rate": 2100}, modified="2000-01-01 00:00:00", dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "RECORD_CHANGED")
		out = quote.save(q["name"], {"quoted_sell_rate": 2000}, dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "NO_CHANGE")
		out = quote.save(q["name"], {"quoted_sell_rate": "abc"}, dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "INVALID_VALUE")
		out = quote.save(q["name"], {"total_sell": 1}, dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "INVALID_FIELD")
		out = quote.save(q["name"], {"quoted_sell_rate": 2100}, modified=q["modified"], dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["quote"]["total_sell"], 2436)

	def test_only_a_draft_is_edited(self):
		q = self.create()
		frappe.db.set_value("Quote", q["name"], "status", quote.default_status("Sent"))
		out = quote.save(q["name"], {"quoted_sell_rate": 2100}, dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "NOT_EDITABLE")

	def test_a_contract_source_records_the_sheet_that_priced_it(self):
		sheet = make_sheet([line(rate=2050)], party=self.shipper)
		q = self.create(price_source="Contract", quoted_sell_rate=2050)
		self.assertEqual(q["rate_sheet_sell"], sheet.name)
		# A newer sheet takes over the lane at the same price: applying Contract again records it.
		frappe.db.set_value("Rate Sheet", sheet.name, "expiry_date", add_days(today(), -1))
		newer = make_sheet([line(rate=2050)], party=self.shipper, rate_sheet_name="_Newer", start=today())
		out = quote.save(q["name"], {"price_source": "Contract"}, dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["quote"]["rate_sheet_sell"], newer.name)
		q = quote.save(q["name"], {"price_source": "Entered"}, dry_run=False)["quote"]
		self.assertIsNone(q["rate_sheet_sell"])

	def test_contract_is_refused_at_another_price_and_follows_the_lane(self):
		make_sheet([line(rate=2050)], party=self.shipper)
		out = quote.save(None, self.values(price_source="Contract", quoted_sell_rate=2100), dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "VALIDATION")
		self.assertIn("2050", out["errors"][0]["message"])
		q = self.create(price_source="Contract", quoted_sell_rate=2050)
		doc = frappe.get_doc("Quote", q["name"])
		doc.destination = place("_Q Miami", "Miami", "FL", "33101")  # the sheet has no line to Florida
		doc.save()
		self.assertEqual((doc.price_source, doc.rate_sheet_sell), ("Entered", None))

	def test_fuel_alone_reprices_a_draft_and_typed_rates_are_entered(self):
		q = self.create(price_source="Recent Loads")
		fuel_surcharge.set_price(today(), 3.10, dry_run=False)  # 12% now
		out = quote.save(q["name"], {"notes": q["notes"]}, dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["quote"]["fuel_percent"], 12)
		self.assertEqual(out["quote"]["price_source"], "Recent Loads")
		out = quote.save(q["name"], {"quoted_buy_rate": 1500}, dry_run=False)
		self.assertEqual(out["quote"]["price_source"], "Entered")

	def test_a_quantity_that_rounds_to_0_is_refused(self):
		out = quote.save(
			None,
			self.values(accessorials=[{"accessorial": self.unload, "quantity": 0.0004, "rate": 100}]),
			dry_run=False,
		)
		self.assertEqual(out["errors"][0]["code"], "VALIDATION")

	def test_a_new_quote_is_valid_for_the_days_in_settings(self):
		frappe.db.set_single_value("TMS Settings", "quote_valid_days", 10)
		try:
			self.assertEqual(self.create()["valid_until"], add_days(today(), 10))
			self.assertEqual(
				self.create(valid_until=add_days(today(), 2))["valid_until"], add_days(today(), 2)
			)
		finally:
			frappe.db.set_single_value("TMS Settings", "quote_valid_days", 7)

	def test_a_carrier_prices_the_contract_buy(self):
		from vecto.tests.test_tendering import carrier

		c = carrier("_Test Carrier Q")
		make_sheet([line(rate=2050)], party=self.shipper)
		buy_sheet = make_sheet([line(rate=1650)], party=c, party_type="Carrier", rate_sheet_name="_Q Carrier")
		contract = quote.price_sources(self.values(carrier=c))["sources"][0]
		self.assertEqual((contract["sell"], contract["buy"]), (2050, 1650))
		self.assertIsNone(quote.price_sources(self.values())["sources"][0]["buy"])  # no carrier, no buy
		q = self.create(carrier=c, price_source="Contract", quoted_sell_rate=2050, quoted_buy_rate=1650)
		self.assertEqual(q["rate_sheet_buy"], buy_sheet.name)
		self.assertTrue(q["carrier_title"])
		q = quote.save(q["name"], {"quoted_buy_rate": 1600, "price_source": "Contract"}, dry_run=False)[
			"quote"
		]
		self.assertIsNone(q["rate_sheet_buy"])  # a buy typed over the sheet's is the user's own

	def test_a_weight_without_a_unit_prices_and_saves_in_the_default_unit(self):
		make_sheet([line(rate=18.40, unit="Per CWT", mode="LTL")], party=self.shipper)
		saved = frappe.db.get_single_value("TMS Settings", "default_weight_uom")
		frappe.db.set_single_value("TMS Settings", "default_weight_uom", "Kg")
		try:
			lane = self.values(load_type="LTL", weight=1000)
			contract = quote.price_sources(lane)["sources"][0]
			self.assertEqual(contract["sell"], 405.65)  # 1000 kg, not 1000 lb
			q = self.create(load_type="LTL", weight=1000, price_source="Contract", quoted_sell_rate=405.65)
			self.assertEqual(q["weight_uom"], "Kg")
		finally:
			frappe.db.set_single_value("TMS Settings", "default_weight_uom", saved)

	def test_a_retired_charge_code_isnt_added_but_a_kept_charge_stays(self):
		retired = charge_code("_Q Retired", default_amount=40)
		q = self.create(accessorials=[{"accessorial": retired}])
		frappe.db.set_value("Accessorial", retired, "is_active", 0)
		try:
			out = quote.save(q["name"], {"notes": "kept"}, dry_run=False)
			self.assertTrue(out["ok"], out["errors"])
			out = quote.save(None, self.values(accessorials=[{"accessorial": retired}]), dry_run=False)
			self.assertEqual(out["errors"][0]["code"], "VALIDATION")
			fields = ("accessorial", "description", "quantity", "rate", "carrier_rate", "billable_to")
			row = {k: q["accessorials"][0][k] for k in fields}
			out = quote.save(q["name"], {"accessorials": [row, row]}, dry_run=False)  # kept once, copied once
			self.assertEqual(out["errors"][0]["code"], "VALIDATION")
		finally:
			frappe.db.set_value("Accessorial", retired, "is_active", 1)

	def test_a_quote_needs_a_currency_and_whole_pieces(self):
		from unittest.mock import patch

		doc = frappe.get_doc({"doctype": "Quote", **self.values(currency=None)})
		doc.currency = None  # a site with no company and no default currency
		with patch("vecto.services.rate_sheet.company_currency", return_value=None):
			self.assertRaises(quote.QuoteError, quote.validate_quote, doc)
		out = quote.save(None, self.values(pickup_date="0000-00-00"), dry_run=True)
		self.assertEqual(out["errors"][0]["code"], "INVALID_DATE")
		for pieces in ("abc", 2.9, -1):
			out = quote.save(None, self.values(pieces=pieces), dry_run=True)
			self.assertEqual(out["errors"][0]["code"], "INVALID_VALUE", pieces)

	def test_a_quote_names_only_the_records_the_user_may_read(self):
		from frappe.permissions import add_user_permission

		from vecto.tests.test_tendering import carrier

		hidden = carrier("_Test Carrier Hidden")
		q = self.create(carrier=hidden)
		user = user_with("Dispatcher")
		other = carrier("_Test Carrier Seen")
		add_user_permission("Carrier", other, user, applicable_for="Carrier")  # sees one carrier, any quote
		frappe.set_user(user)
		try:
			got = quote.get(q["name"])
			self.assertEqual(got["carrier"], hidden)
			self.assertIsNone(got["carrier_title"])
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("User Permission", {"user": user})  # the Dispatcher test user is shared

	def test_recent_loads_need_the_equipment(self):
		recent = quote.price_sources(self.values(equipment_type=None))["sources"][1]
		self.assertFalse(recent["available"])

	def test_a_hidden_charge_code_isnt_priced(self):
		from frappe.permissions import add_user_permission

		hidden, seen = charge_code("_Q Hidden", default_amount=55), charge_code("_Q Seen", default_amount=5)
		user = user_with("Dispatcher")
		add_user_permission("Accessorial", seen, user)
		frappe.set_user(user)
		try:
			out = quote.save(None, self.values(accessorials=[{"accessorial": hidden}]), dry_run=True)
			self.assertIn(out["errors"][0]["code"], ("VALIDATION", "NOT_PERMITTED"))
			self.assertIsNone(out["preview"])
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("User Permission", {"user": user})  # the Dispatcher test user is shared

	def test_a_charge_rate_is_kept_to_the_cent(self):
		q = self.create(accessorials=[{"accessorial": self.unload, "quantity": 100, "rate": 10.004}])
		self.assertEqual((q["accessorials"][0]["rate"], q["accessorials"][0]["total"]), (10, 1000))

	def test_a_weight_gets_its_unit(self):
		saved = frappe.db.get_single_value("TMS Settings", "default_weight_uom")
		try:
			frappe.db.set_single_value("TMS Settings", "default_weight_uom", "Kg")
			self.assertEqual(self.create(weight=40000)["weight_uom"], "Kg")
			frappe.db.set_single_value(
				"TMS Settings", "default_weight_uom", None
			)  # none set: the unit is asked for
			out = quote.save(None, self.values(weight=40000), dry_run=True)
			self.assertEqual(out["errors"][0]["code"], "VALIDATION")
		finally:
			frappe.db.set_single_value("TMS Settings", "default_weight_uom", saved)

	def test_the_money_change_is_left_out_when_the_currency_changes(self):
		q = self.create()
		out = quote.save(q["name"], {"currency": "EUR"}, dry_run=True)
		self.assertTrue(out["ok"], out["errors"])
		self.assertIsNone(out["preview"]["money"])

	# --- price sources ----------------------------------------------------------------------------------------
	def test_price_sources_contract_recent_loads_and_the_ones_not_available(self):
		make_sheet([line(rate=2050)], party=self.shipper, rate_sheet_name="_Acme 2026")
		planning = frappe.db.get_value("Load Status", {"category": "Planning"})
		for sell, buy in ((2000, 1600), (2020, 1620)):
			frappe.get_doc(
				{
					"doctype": "Load Order",
					"shipper": self.shipper,
					"origin": self.dallas,
					"destination": self.atlanta,
					"load_type": "FTL",
					"equipment_type": "Dry Van",
					"currency": "USD",
					"pickup_date": add_days(today(), -10),
					"sell_rate": sell,
					"buy_rate": buy,
					"stops": [{"sequence": 1, "stop_type": "Pickup", "location": self.dallas}],
				}
			).insert(ignore_permissions=True).db_set("status", planning)
		frappe.get_doc(
			{
				"doctype": "Load Order",
				"shipper": self.shipper,
				"origin": self.dallas,
				"destination": self.atlanta,
				"load_type": "FTL",
				"equipment_type": "Dry Van",
				"currency": "USD",
				"pickup_date": add_days(today(), 5),  # not picked up yet: not a recent load
				"sell_rate": 9000,
				"buy_rate": 9000,
				"stops": [{"sequence": 1, "stop_type": "Pickup", "location": self.dallas}],
			}
		).insert(ignore_permissions=True).db_set("status", planning)
		out = quote.price_sources(self.values())
		sources = {s["source"]: s for s in out["sources"]}
		self.assertEqual(out["fuel"]["percent"], 16)
		self.assertTrue(sources["Contract"]["available"])
		self.assertEqual(sources["Contract"]["sell"], 2050)
		self.assertIn("_Acme 2026", sources["Contract"]["title"])
		recent = sources["Recent Loads"]
		self.assertEqual(
			(recent["loads"], recent["sell"], recent["buy"], recent["match"]), (2, 2010, 1610, "facility")
		)
		self.assertEqual(recent["detail"], "2 loads between these facilities")
		self.assertFalse(sources["Carrier Quote"]["available"])
		self.assertFalse(sources["Market Rate"]["available"])
		# another facility in the same states: the state pair
		houston = place("_Q Dallas Yard", "Dallas", "TX", "75201")
		out = quote.price_sources(self.values(origin=houston))
		recent = {s["source"]: s for s in out["sources"]}["Recent Loads"]
		self.assertEqual(recent["match"], "state")
		self.assertGreaterEqual(recent["loads"], 2)  # other TX → GA loads on the site count too

	def test_no_contract_line_is_no_price(self):
		make_sheet([line(dest="FL")], party=self.shipper)
		contract = quote.price_sources(self.values())["sources"][0]
		self.assertFalse(contract["available"])
		self.assertIsNone(contract["sell"])
		self.assertTrue(contract["reason"])

	def test_the_lane_last_90_days(self):
		self.create()
		won = self.create(quoted_sell_rate=2200)
		frappe.db.set_value("Quote", won["name"], "status", quote.default_status("Won"))
		q = self.create()
		history = quote.get(q["name"])["lane_history"]
		self.assertEqual((history["quotes"], history["won"], history["won_pct"]), (2, 1, 50))
		self.assertEqual(history["avg_sell"], 2436)  # (2320 + 2552) / 2

	# --- search -----------------------------------------------------------------------------------------------
	def test_search_open_view_sort_and_number_lookup(self):
		a = self.create(quoted_sell_rate=2100)
		b = self.create(quoted_sell_rate=2300)
		frappe.db.set_value("Quote", b["name"], "status", quote.default_status("Lost"))
		got = quote.search(view="open")
		self.assertEqual([i["name"] for i in got["items"]], [a["name"]])
		got = quote.search(sort=[{"field": "total_sell", "dir": "desc"}])
		self.assertEqual([i["name"] for i in got["items"]], [b["name"], a["name"]])
		self.assertEqual(got["items"][0]["lane"], "Dallas, TX → Atlanta, GA")
		self.assertEqual(quote.get(a["quote_number"])["name"], a["name"])
		# Group By Customer and Equipment sort by their field first: both are allowed
		for field in ("shipper", "equipment_type"):
			got = quote.search(sort=[{"field": field}, {"field": "quote_number", "dir": "desc"}])
			self.assertEqual({i["name"] for i in got["items"]}, {a["name"], b["name"]})
		self.assertRaises(frappe.ValidationError, quote.search, sort=[{"field": "notes"}])

	# --- every door: Desk, REST and the generic tools ---------------------------------------------------------
	def test_a_plain_save_of_a_draft_reprices_and_marks_the_rates_entered(self):
		make_sheet([line(rate=2050)], party=self.shipper)
		q = self.create(price_source="Contract", quoted_sell_rate=2050)
		doc = frappe.get_doc("Quote", q["name"])
		doc.quoted_sell_rate = 2200
		doc.total_sell = 1  # worked out again
		doc.save()
		self.assertEqual((doc.price_source, doc.rate_sheet_sell), ("Entered", None))
		self.assertEqual(doc.total_sell, 2552)

	def test_a_plain_save_cant_set_what_the_actions_set(self):
		q = self.create()
		doc = frappe.get_doc("Quote", q["name"])
		doc.approval = "Approved"
		self.assertRaises(quote.QuoteError, doc.save)
		doc = frappe.get_doc("Quote", q["name"])
		doc.status = quote.default_status("Won")
		self.assertRaises(quote.QuoteError, doc.save)
		frappe.db.set_value("Quote", q["name"], "status", quote.default_status("Sent"))
		doc = frappe.get_doc("Quote", q["name"])
		doc.quoted_sell_rate = 1
		self.assertRaises(quote.QuoteError, doc.save)
		doc = frappe.get_doc("Quote", q["name"])
		doc.notes = "Customer asked for Friday pickup"
		doc.save()  # notes are anyone's

	def test_a_sent_quote_keeps_the_fuel_it_was_sent_with(self):
		q = self.create()
		frappe.db.set_value("Quote", q["name"], "status", quote.default_status("Sent"))
		fuel_surcharge.set_price(today(), 3.10, dry_run=False)  # 12% now
		doc = frappe.get_doc("Quote", q["name"])
		doc.notes = "x"
		doc.save()
		self.assertEqual((doc.fuel_percent, doc.total_sell), (16, 2320))

	def test_a_plain_insert_is_a_draft_priced_by_hand(self):
		doc = frappe.get_doc(
			{
				"doctype": "Quote",
				**self.values(),
				"approval": "Approved",
				"approved_sell": 1,
				"load_order": None,
				"price_source": "Contract",
			}
		).insert()
		self.assertEqual((doc.approval, doc.approved_sell, doc.price_source), (None, None, "Entered"))
		self.assertEqual(quote.category_of(doc.status), "Draft")
		self.assertRaises(
			quote.QuoteError,
			frappe.get_doc(
				{"doctype": "Quote", **self.values(), "status": quote.default_status("Won")}
			).insert,
		)

	def test_a_status_in_use_keeps_its_category(self):
		self.create()
		status = frappe.get_doc("Quote Status", quote.default_status("Draft"))
		status.category = "Sent"
		self.assertRaises(frappe.ValidationError, status.save)

	# --- roles ------------------------------------------------------------------------------------------------
	def test_who_quotes(self):
		frappe.set_user(user_with("Dispatcher"))
		self.assertTrue(quote.save(None, self.values(), dry_run=True)["ok"])
		frappe.set_user(user_with("TMS Finance"))
		self.assertEqual(quote.save(None, self.values(), dry_run=True)["errors"][0]["code"], "NOT_PERMITTED")
		self.assertIsNotNone(quote.search())  # Finance reads
		frappe.set_user(website_user())
		self.assertRaises(frappe.PermissionError, quote.search)
		self.assertRaises(frappe.PermissionError, quote.price_sources, self.values())


def contact(email="_q.buyer@example.com"):
	name = frappe.db.get_value("Contact Email", {"email_id": email}, "parent")
	if name:
		return name
	return (
		frappe.get_doc(
			{"doctype": "Contact", "first_name": "Dana", "email_ids": [{"email_id": email, "is_primary": 1}]}
		)
		.insert(ignore_permissions=True)
		.name
	)


def blank_pdf() -> bytes:
	from io import BytesIO

	from pypdf import PdfWriter

	writer, out = PdfWriter(), BytesIO()
	writer.add_blank_page(width=200, height=200)
	writer.write(out)
	return out.getvalue()


class TestQuoteActions(QuoteCase):
	"""Send, approval, won and lost, the load and expiry (brief 0041 part 2b)."""

	def setUp(self):
		super().setUp()
		self.contact = contact()
		self.mail = patch("vecto.services.quote._outgoing_account", return_value=True)
		self.mail.start()
		self.sent = patch("frappe.core.doctype.communication.email.make", return_value={"name": "COMM-1"})
		self.make = self.sent.start()
		patch("vecto.services.quote._pdf", return_value=blank_pdf()).start()  # no PDF renderer in tests

	def tearDown(self):
		patch.stopall()
		super().tearDown()

	def send(self, name, **kw):
		"""Preview, then send with the preview's confirm value, as the screen does."""
		shown = quote.send(name, dry_run=True, **kw)
		if not shown["ok"]:
			return shown
		return quote.send(name, confirm=shown["confirm"], dry_run=False, **kw)

	def sent_quote(self, **kw):
		q = self.create(contact=self.contact, **kw)
		out = self.send(q["name"])
		self.assertTrue(out["ok"], out["errors"])
		return out["quote"]

	def test_send_previews_the_email_then_sends_and_moves_to_sent(self):
		q = self.create()
		self.assertEqual(quote.send(q["name"], dry_run=True)["errors"][0]["code"], "NO_RECIPIENT")
		quote.save(q["name"], {"contact": self.contact}, dry_run=False)
		out = quote.send(q["name"], dry_run=True)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["email"]["to"], "_q.buyer@example.com")
		self.assertIn(q["quote_number"], out["email"]["subject"])
		self.assertIn("Hi Dana", out["email"]["message"])
		self.assertEqual(
			frappe.db.get_value("Quote", q["name"], "status"), "Draft"
		)  # the dry run sent nothing
		self.make.assert_not_called()
		out = self.send(q["name"], subject="Your price")
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["quote"]["status_category"], "Sent")
		self.assertTrue(out["quote"]["sent_on"])
		self.assertEqual(self.make.call_args.kwargs["subject"], "Your price")
		self.assertNotIn("print_format", self.make.call_args.kwargs)  # never a print reference rendered later
		attached = frappe.get_doc("File", self.make.call_args.kwargs["attachments"][0])
		self.assertEqual(
			(attached.file_name, attached.attached_to_name), (f"{q['quote_number']}.pdf", q["name"])
		)

	def test_send_needs_an_email_account_and_a_valid_date(self):
		q = self.create(contact=self.contact, valid_until=add_days(today(), -1))
		self.assertEqual(quote.send(q["name"], dry_run=True)["errors"][0]["code"], "EXPIRED")
		quote.save(q["name"], {"valid_until": add_days(today(), 5)}, dry_run=False)
		self.mail.stop()
		with patch("vecto.services.quote._outgoing_account", return_value=False):
			self.assertEqual(quote.send(q["name"], dry_run=True)["errors"][0]["code"], "NO_EMAIL_ACCOUNT")
		self.mail.start()

	def test_below_the_minimum_needs_an_approval_for_the_exact_totals(self):
		q = self.create(contact=self.contact, quoted_buy_rate=1900)  # margin about 5%
		self.assertTrue(q["below_minimum"])
		self.assertEqual(quote.send(q["name"], dry_run=True)["errors"][0]["code"], "NEEDS_APPROVAL")
		frappe.set_user(user_with("Dispatcher"))
		out = quote.request_approval(q["name"], note="Strategic lane", dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["quote"]["approval"], "Pending")
		self.assertEqual(
			quote.decide_approval(q["name"], "Approved", dry_run=True)["errors"][0]["code"], "NOT_PERMITTED"
		)
		frappe.set_user("Administrator")
		self.assertEqual(
			quote.decide_approval(q["name"], "Rejected", dry_run=True)["errors"][0]["code"], "REASON_REQUIRED"
		)
		out = quote.decide_approval(q["name"], "Approved", dry_run=False)
		self.assertEqual(
			(out["quote"]["approval"], out["quote"]["approved_by"]), ("Approved", "Administrator")
		)
		# A price change takes the approval away: it was for other totals.
		changed = quote.save(q["name"], {"quoted_sell_rate": 2010}, dry_run=False)["quote"]
		self.assertIsNone(changed["approval"])
		self.assertEqual(quote.send(q["name"], dry_run=True)["errors"][0]["code"], "NEEDS_APPROVAL")
		quote.save(q["name"], {"quoted_sell_rate": 2000}, dry_run=False)
		quote.request_approval(q["name"], dry_run=False)
		quote.decide_approval(q["name"], "Approved", dry_run=False)
		self.assertTrue(self.send(q["name"])["ok"])

	def test_the_minimum_is_compared_as_an_amount(self):
		with patch("vecto.services.quote.fuel_percent", return_value=0):  # no fuel: totals are the linehaul
			q = self.create(contact=self.contact, quoted_sell_rate=1000, quoted_buy_rate=900.01)
			self.assertEqual(q["margin_pct"], 10)  # 9.999% rounds to 10.00, but it is below a 10% minimum
			self.assertTrue(q["below_minimum"])
			self.assertEqual(quote.send(q["name"], dry_run=True)["errors"][0]["code"], "NEEDS_APPROVAL")
			self.assertTrue(quote.request_approval(q["name"], dry_run=True)["ok"])

	def test_actions_follow_the_state_approval_and_role(self):
		q = self.create(contact=self.contact, quoted_buy_rate=1900)  # below the minimum
		# below the minimum: no Send until a TMS Admin approves these totals
		self.assertEqual(quote.get(q["name"])["actions"], ["request_approval", "mark_lost"])
		quote.request_approval(q["name"], dry_run=False)
		self.assertEqual(quote.get(q["name"])["actions"], ["decide_approval", "mark_lost"])
		disp = user_with("Dispatcher")  # may write quotes, may not approve
		frappe.set_user(disp)
		self.assertNotIn("decide_approval", quote.get(q["name"])["actions"])
		frappe.set_user("Administrator")
		quote.decide_approval(q["name"], "Approved", dry_run=False)
		self.assertEqual(quote.get(q["name"])["actions"], ["send", "mark_lost"])
		self.assertTrue(self.send(q["name"])["ok"])
		self.assertEqual(quote.get(q["name"])["actions"], ["send", "mark_won", "mark_lost"])
		quote.mark_won(q["name"], dry_run=False)
		self.assertEqual(quote.get(q["name"])["actions"], ["create_load"])
		self.assertTrue(quote.create_load(q["name"], dry_run=False)["ok"])
		self.assertEqual(quote.get(q["name"])["actions"], [])

	def test_a_sent_quote_below_a_raised_minimum_isnt_offered_a_resend(self):
		s = self.sent_quote()
		self.assertIn("send", s["actions"])
		with patch(
			"vecto.services.margin.limits", return_value=(60.0, 70.0)
		):  # the minimum rose above its margin
			got = quote.get(s["name"])
			self.assertNotIn("send", got["actions"])
			self.assertNotIn("request_approval", got["actions"])  # a Sent quote isn't asked to approve
			self.assertEqual(quote.send(s["name"], dry_run=True)["errors"][0]["code"], "NEEDS_APPROVAL")

	def test_the_contact_reads_as_its_name_and_a_load_preview_names_the_new_load(self):
		s = self.sent_quote()
		self.assertEqual(s["contact_title"], frappe.db.get_value("Contact", self.contact, "full_name"))
		quote.mark_won(s["name"], dry_run=False)
		dry = quote.create_load(s["name"], dry_run=True)
		change = next(c for c in dry["preview"]["changes"] if c["field"] == "load_order")
		self.assertEqual((change["from"], change["to"]), (None, "A new load order"))

	def test_a_currency_change_takes_the_approval_away(self):
		q = self.create(contact=self.contact, quoted_buy_rate=1900)
		quote.request_approval(q["name"], dry_run=False)
		quote.decide_approval(q["name"], "Approved", dry_run=False)
		out = quote.save(q["name"], {"currency": "EUR"}, dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		self.assertIsNone(out["quote"]["approval"])

	def test_an_admin_asking_for_their_own_approval_is_notified_too(self):
		q = self.create(quoted_buy_rate=1900)
		admin = user_with("TMS Admin")
		frappe.set_user(admin)
		out = quote.request_approval(q["name"], dry_run=False)
		frappe.set_user("Administrator")
		self.assertTrue(out["ok"], out["errors"])
		self.assertTrue(frappe.db.exists("Notification Log", {"for_user": admin, "document_name": q["name"]}))

	def test_fuel_moving_after_the_request_is_a_price_change(self):
		q = self.create(quoted_buy_rate=1900)
		quote.request_approval(q["name"], dry_run=False)
		fuel_surcharge.set_price(today(), 3.10, dry_run=False)  # 12% now: other totals
		# the screen offers asking again, not deciding on totals the quote no longer has
		self.assertEqual(quote.get(q["name"])["actions"], ["request_approval", "mark_lost"])
		self.assertEqual(
			quote.get(q["name"])["total_sell"], q["total_sell"]
		)  # judging it changed nothing shown
		self.assertEqual(
			quote.decide_approval(q["name"], "Approved", dry_run=True)["errors"][0]["code"], "PRICE_CHANGED"
		)
		out = quote.request_approval(q["name"], dry_run=False)  # asked again at the new totals
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["quote"]["fuel_percent"], 12)
		self.assertEqual(out["quote"]["approval"], "Pending")

	def test_send_drops_an_approval_for_other_totals(self):
		q = self.create(contact=self.contact, quoted_buy_rate=1900)
		quote.request_approval(q["name"], dry_run=False)
		quote.decide_approval(q["name"], "Approved", dry_run=False)
		quote.save(
			q["name"], {"quoted_buy_rate": 1500}, dry_run=False
		)  # now above the minimum: no approval needed
		out = self.send(q["name"])
		self.assertTrue(out["ok"], out["errors"])
		self.assertIsNone(out["quote"]["approval"])

	def test_send_sends_only_what_the_preview_showed(self):
		q = self.create(contact=self.contact)
		shown = quote.send(q["name"], dry_run=True)
		self.assertTrue(shown["confirm"])
		self.assertEqual(
			quote.send(q["name"], dry_run=False)["errors"][0]["code"], "PREVIEW_CHANGED"
		)  # no confirm
		fuel_surcharge.set_price(today(), 3.10, dry_run=False)  # 12% now: another price
		out = quote.send(q["name"], confirm=shown["confirm"], dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "PREVIEW_CHANGED")
		shown = quote.send(q["name"], dry_run=True)
		frappe.db.set_value("Contact Email", {"parent": self.contact}, "email_id", "_q.other@example.com")
		frappe.db.set_value("Contact", self.contact, "email_id", "_q.other@example.com")  # someone else now
		out = quote.send(q["name"], confirm=shown["confirm"], dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "PREVIEW_CHANGED")
		self.assertEqual(quote.category_of(frappe.db.get_value("Quote", q["name"], "status")), "Draft")
		other = self.create(contact=self.contact)  # same recipient and price, another quote
		shown = quote.send(q["name"], dry_run=True)
		out = quote.send(other["name"], confirm=shown["confirm"], dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "PREVIEW_CHANGED")
		self.make.assert_not_called()

	def test_send_needs_read_access_to_the_shipper_and_facilities(self):
		q = self.create(contact=self.contact)
		with patch("frappe.has_permission", side_effect=lambda doctype, *a, **k: doctype != "TMS Location"):
			out = quote.send(q["name"], dry_run=True)
		self.assertEqual((out["errors"][0]["code"], out["errors"][0]["field"]), ("NOT_PERMITTED", "origin"))
		self.assertNotIn("email", out)

	def test_send_keeps_the_fuel_it_was_checked_at(self):
		q = self.create(contact=self.contact)
		fuel_surcharge.set_price(today(), 3.10, dry_run=False)  # 12% now
		out = self.send(q["name"])
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual((out["quote"]["fuel_percent"], out["quote"]["fsc_sell"]), (12, 240))
		self.assertEqual(frappe.db.get_value("Quote", q["name"], "fuel_percent"), 12)

	def test_send_needs_read_access_to_the_contact(self):
		q = self.create(contact=self.contact)
		with patch("frappe.has_permission", side_effect=lambda doctype, *a, **k: doctype != "Contact"):
			out = quote.send(q["name"], dry_run=True)
		self.assertEqual(out["errors"][0]["code"], "NOT_PERMITTED")
		self.assertNotIn("email", out)

	def test_send_needs_a_price_and_the_quote_print_format(self):
		q = self.create(contact=self.contact, quoted_sell_rate=0, quoted_buy_rate=0)
		with patch("vecto.services.quote.fuel_percent", return_value=0):
			self.assertEqual(quote.send(q["name"], dry_run=True)["errors"][0]["code"], "NO_PRICE")
		q = self.create(contact=self.contact)
		with patch("vecto.services.quote._print_format_ready", return_value=False):
			self.assertEqual(quote.send(q["name"], dry_run=True)["errors"][0]["code"], "NO_PRINT_FORMAT")
		self.assertTrue(quote._print_format_ready())  # installed with the app

	def test_a_quote_above_the_minimum_needs_no_approval(self):
		q = self.create()
		self.assertEqual(
			quote.request_approval(q["name"], dry_run=True)["errors"][0]["code"], "NOT_BELOW_MINIMUM"
		)

	def test_won_from_sent_and_lost_with_a_reason(self):
		q = self.create(contact=self.contact)
		self.assertEqual(quote.mark_won(q["name"], dry_run=True)["errors"][0]["code"], "NOT_SENT")
		self.assertEqual(quote.mark_lost(q["name"], "", dry_run=True)["errors"][0]["code"], "REASON_REQUIRED")
		lost = quote.mark_lost(q["name"], "Price", dry_run=False)["quote"]
		self.assertEqual((lost["status_category"], lost["lost_reason"]), ("Lost", "Price"))
		self.assertEqual(quote.mark_lost(q["name"], "Again", dry_run=True)["errors"][0]["code"], "NOT_OPEN")
		s = self.sent_quote()
		won = quote.mark_won(s["name"], dry_run=False)["quote"]
		self.assertEqual(won["status_category"], "Won")
		self.assertTrue(won["won_on"])

	def test_a_won_quote_becomes_one_load(self):
		from vecto.tests.test_tendering import carrier

		c = carrier("_Test Carrier Q")
		s = self.sent_quote(
			carrier=c, weight=40000, weight_uom="Kg", accessorials=[{"accessorial": self.unload}]
		)
		self.assertEqual(quote.create_load(s["name"], dry_run=True)["errors"][0]["code"], "NOT_WON")
		quote.mark_won(s["name"], dry_run=False)
		before = frappe.db.count("Load Order")
		out = quote.create_load(s["name"], dry_run=True)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["proposed_load"]["sell_rate"], 2000)
		self.assertEqual(len(out["proposed_load"]["stops"]), 2)
		self.assertEqual(frappe.db.count("Load Order"), before)  # a dry run makes no load
		self.assertIsNone(frappe.db.get_value("Quote", s["name"], "load_order"))
		out = quote.create_load(s["name"], dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["suggested_carrier"], c)
		load = frappe.get_doc("Load Order", out["load"])
		self.assertEqual(
			(load.shipper, load.origin, load.destination), (self.shipper, self.dallas, self.atlanta)
		)
		self.assertEqual((load.sell_rate, load.buy_rate, load.fsc_sell, load.fsc_buy), (2000, 1600, 320, 256))
		self.assertEqual(len(load.stops), 2)
		self.assertFalse(load.assigned_carrier)  # a suggestion, not an assignment
		self.assertEqual(load.accessorials[0].accessorial, self.unload)
		self.assertEqual((load.accessorials[0].planned, load.accessorials[0].approval), (1, "Approved"))
		self.assertEqual(load.total_sell, s["total_sell"])
		self.assertEqual(out["quote"]["load_number"], load.load_number)
		self.assertEqual(quote.create_load(s["name"], dry_run=False)["errors"][0]["code"], "ALREADY_CREATED")

	def test_a_charge_retired_after_the_quote_still_goes_on_the_load(self):
		retired = charge_code("_Q Retired Later", default_amount=40)
		s = self.sent_quote(accessorials=[{"accessorial": retired}])
		quote.mark_won(s["name"], dry_run=False)
		frappe.db.set_value("Accessorial", retired, "is_active", 0)
		try:
			self.assertTrue(quote.create_load(s["name"], dry_run=True)["ok"])
			out = quote.create_load(s["name"], dry_run=False)
			self.assertTrue(out["ok"], out["errors"])
			self.assertEqual(frappe.get_doc("Load Order", out["load"]).accessorials[0].accessorial, retired)
		finally:
			frappe.db.set_value("Accessorial", retired, "is_active", 1)

	def test_the_load_preview_runs_the_loads_checks(self):
		s = self.sent_quote()
		quote.mark_won(s["name"], dry_run=False)
		with patch(
			"vecto.vecto.doctype.load_order.load_order.compute_load_totals",
			side_effect=frappe.ValidationError("refused by the load"),
		):
			out = quote.create_load(s["name"], dry_run=True)
		self.assertEqual(out["errors"][0]["code"], "VALIDATION")

	def test_the_daily_job_expires_open_quotes_past_their_date(self):
		old = self.create(valid_until=add_days(today(), 2))
		frappe.db.set_value("Quote", old["name"], "valid_until", add_days(today(), -1))
		fresh = self.create(valid_until=add_days(today(), 2))
		with patch.object(frappe.db, "commit"):  # the job commits each quote; the test keeps its rollback
			self.assertEqual(quote.expire_quotes(), 1)
		self.assertEqual(quote.category_of(frappe.db.get_value("Quote", old["name"], "status")), "Expired")
		self.assertEqual(quote.category_of(frappe.db.get_value("Quote", fresh["name"], "status")), "Draft")

	def test_a_lane_change_makes_a_recent_loads_price_entered(self):
		q = self.create(price_source="Recent Loads")
		out = quote.save(q["name"], {"equipment_type": equipment("Reefer")}, dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["quote"]["price_source"], "Entered")

	def test_the_quote_pdf_renders(self):
		q = self.create(accessorials=[{"accessorial": self.unload}])
		html = quote.quote_html(frappe.get_doc("Quote", q["name"]))
		self.assertIn(q["quote_number"], html)
		self.assertIn("2,395", html)
		self.assertNotIn("1,931", html)  # the buy total isn't on the customer's page
		doc = frappe.get_doc("Quote", q["name"])
		doc.commodity = "<b>Free</b>"
		self.assertIn("&lt;b&gt;Free", quote.quote_html(doc))  # typed text is text, not markup


class TestQuoteStatuses(QuoteCase):
	"""Settings → Quote Statuses (brief 0041 part 3b): the Load and Freight Bill Statuses rules for quotes."""

	def drop(self, *names):
		for n in names:
			frappe.db.delete("Quote", {"status": n})
			if frappe.db.exists("Quote Status", n):
				frappe.delete_doc("Quote Status", n, force=True, ignore_permissions=True)

	def test_statuses_list_by_category_with_their_quotes(self):
		q = self.create()
		data = quote_status.statuses()
		self.assertEqual(data["categories"], list(quote.CATEGORIES))
		cats = [r["category"] for r in data["statuses"]]
		self.assertEqual(cats, sorted(cats, key=data["categories"].index))
		row = next(r for r in data["statuses"] if r["name"] == q["status"])
		self.assertGreaterEqual(row["quotes"], 1)
		self.assertTrue(row["in_use"] and data["can_edit"])

	def test_a_renamed_status_moves_its_quotes_and_keeps_its_category_in_use(self):
		self.drop("_Test Q Talking", "_Test Q Negotiating")
		self.addCleanup(self.drop, "_Test Q Talking", "_Test Q Negotiating")
		added = quote_status.save(None, {"status_name": "_Test Q Talking", "category": "Sent"}, dry_run=False)
		self.assertTrue(added["ok"], added["errors"])
		q = self.create()
		frappe.db.set_value("Quote", q["name"], "status", "_Test Q Talking")
		self.assertEqual(
			quote_status.save("_Test Q Talking", {"category": "Won"})["errors"][0]["code"], "CATEGORY_IN_USE"
		)
		dry = quote_status.save("_Test Q Talking", {"status_name": "_Test Q Negotiating"})
		self.assertEqual(dry["preview"]["notifications"], ["1 quotes move to the new name."])
		self.assertTrue(frappe.db.exists("Quote Status", "_Test Q Talking"))  # a dry run renames nothing
		done = quote_status.save("_Test Q Talking", {"status_name": "_Test Q Negotiating"}, dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(frappe.db.get_value("Quote", q["name"], "status"), "_Test Q Negotiating")

	def test_reorder_within_a_category_and_only_settings_managers_change_them(self):
		names = [r["name"] for r in quote_status.statuses()["statuses"]]
		self.assertEqual(quote_status.reorder(names)["errors"][0]["code"], "NO_CHANGE")
		self.assertEqual(quote_status.reorder(names[1:])["errors"][0]["code"], "INVALID_ORDER")
		frappe.set_user(user_with("Account Manager"))
		readonly = quote_status.statuses()
		self.assertFalse(readonly["can_edit"])
		self.assertTrue(all(r["quotes"] is None and not r["in_use"] for r in readonly["statuses"]))
		self.assertEqual(quote_status.reorder(names)["errors"][0]["code"], "NOT_PERMITTED")
		frappe.set_user(website_user())
		with self.assertRaises(frappe.PermissionError):
			quote_status.statuses()
