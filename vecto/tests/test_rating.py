# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Rate sheets, zones, the fuel surcharge and the lane lookup (brief 0041, part 1)."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from vecto.services import fuel_surcharge, rate_sheet, rating
from vecto.tests.test_load_lifecycle import ensure
from vecto.tests.test_roles import user_with
from vecto.tests.test_spa_page import website_user
from vecto.tests.test_tendering import carrier

DALLAS = {"zip": "75247", "state": "TX"}
ATLANTA = {"zip": "30308", "state": "GA"}


def shipper(name="_Test Shipper RS"):
	return ensure("Shipper", name, {"shipper_name": name}).name


def equipment(name="Dry Van"):
	return ensure("Equipment Type", name, {"equipment_name": name}).name


def line(origin_type="State", origin="TX", dest_type="State", dest="GA", rate=2000, unit="Flat", **kw):
	return {
		"origin_type": origin_type,
		"origin_value": origin,
		"destination_type": dest_type,
		"destination_value": dest,
		"equipment_type": kw.pop("equipment_type", equipment()),
		"mode": kw.pop("mode", "FTL"),
		"base_rate": rate,
		"rate_unit": unit,
		**kw,
	}


def make_sheet(lines=None, active=True, party=None, party_type="Customer", start=None, end=None, **kw):
	doc = frappe.get_doc(
		{
			"doctype": "Rate Sheet",
			"rate_sheet_name": kw.pop("rate_sheet_name", "_Test Sheet"),
			"party_type": party_type,
			"shipper": party if party_type == "Customer" else None,
			"carrier": party if party_type == "Carrier" else None,
			"currency": kw.pop("currency", "USD"),
			"effective_date": start or add_days(today(), -30),
			"expiry_date": end,
			"lines": lines if lines is not None else [line()],
		}
	).insert()
	if active:
		doc.is_active = 1
		doc.save()
	return doc


def clean_rating():
	for dt in ("Rate Sheet", "FSC Table", "Diesel Price", "Rate Zone"):
		frappe.db.delete(dt)
	frappe.db.delete("Rate Line Detail")
	frappe.db.delete("FSC Line Detail")


class TestRating(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		clean_rating()
		self.shipper = shipper()

	def tearDown(self):
		frappe.set_user("Administrator")

	# --- matching ---------------------------------------------------------------------------------------------
	def test_a_zip_line_wins_over_a_state_line_and_a_state_line_over_a_zone_line(self):
		frappe.get_doc({"doctype": "Rate Zone", "zone_name": "_South", "states": "GA, AL"}).insert()
		sheet = make_sheet(
			[
				line("Zone", "_South", "Zone", "_South", rate=900),
				line("State", "TX", "Zone", "_South", rate=1500),
				line(rate=2000),
				line("Zip", "75247", "Zip", "30308", rate=2100),
			],
			party=self.shipper,
		)
		best, steps = rating.best_line(rating.sheet_lines(sheet.name), DALLAS, ATLANTA, "Dry Van", "FTL")
		self.assertEqual(best.base_rate, 2100)
		self.assertEqual([s["state"] for s in steps], ["matched", "not_used", "not_checked"])
		best, steps = rating.best_line(
			rating.sheet_lines(sheet.name), {"zip": "75001", "state": "TX"}, ATLANTA, "Dry Van", "FTL"
		)
		self.assertEqual(best.base_rate, 2000)  # state → state beats state → zone
		self.assertEqual([s["state"] for s in steps], ["no_line", "matched", "not_checked"])

	def test_equipment_and_mode_must_match(self):
		make_sheet([line()], party=self.shipper)
		out = rating.rate_lane(DALLAS, ATLANTA, equipment_type=equipment("Reefer"), shipper=self.shipper)
		self.assertFalse(out["sell"]["matched"])
		self.assertIsNone(out["sell"]["total"])  # no match is no price, never 0

	def test_per_mile_needs_miles_and_a_minimum_raises_a_low_linehaul(self):
		make_sheet([line(rate=2.15, unit="Per Mile", min_charge=950)], party=self.shipper)
		out = rating.rate_lane(DALLAS, ATLANTA, equipment_type="Dry Van", shipper=self.shipper)
		self.assertEqual(out["sell"]["needs"], "miles")
		self.assertIsNone(out["sell"]["linehaul"])
		out = rating.rate_lane(DALLAS, ATLANTA, equipment_type="Dry Van", shipper=self.shipper, miles=300)
		self.assertEqual(out["sell"]["linehaul"], 950)  # 645 < 950
		self.assertTrue(out["sell"]["min_applied"])
		out = rating.rate_lane(DALLAS, ATLANTA, equipment_type="Dry Van", shipper=self.shipper, miles=800)
		self.assertEqual(out["sell"]["linehaul"], 1720)

	def test_per_cwt_prices_per_hundred_pounds(self):
		make_sheet([line(rate=18.40, unit="Per CWT", mode="LTL")], party=self.shipper)
		out = rating.rate_lane(
			DALLAS, ATLANTA, equipment_type="Dry Van", mode="LTL", shipper=self.shipper, weight=2000
		)
		self.assertEqual(out["sell"]["linehaul"], 368)
		out = rating.rate_lane(
			DALLAS,
			ATLANTA,
			equipment_type="Dry Van",
			mode="LTL",
			shipper=self.shipper,
			weight=1000,
			weight_uom="Kg",
		)
		self.assertEqual(out["sell"]["linehaul"], 405.65)

	def test_the_general_tariff_prices_a_customer_with_no_sheet(self):
		make_sheet([line(rate=2500)], party=None, rate_sheet_name="_Tariff")
		out = rating.rate_lane(
			DALLAS, ATLANTA, equipment_type="Dry Van", shipper=shipper("_Test Shipper RS2")
		)
		self.assertEqual(out["sell"]["linehaul"], 2500)

	def test_a_draft_or_expired_sheet_prices_nothing(self):
		make_sheet(party=self.shipper, active=False)
		self.assertIsNone(
			rating.rate_lane(DALLAS, ATLANTA, equipment_type="Dry Van", shipper=self.shipper)["sell"]["sheet"]
		)
		make_sheet(
			party=self.shipper,
			start=add_days(today(), -60),
			end=add_days(today(), -1),
			rate_sheet_name="_Old",
		)
		self.assertIsNone(
			rating.rate_lane(DALLAS, ATLANTA, equipment_type="Dry Van", shipper=self.shipper)["sell"]["sheet"]
		)

	def test_a_sheet_in_another_currency_is_skipped_with_a_reason(self):
		make_sheet(party=self.shipper)
		side = rating.rate_lane(
			DALLAS, ATLANTA, equipment_type="Dry Van", shipper=self.shipper, currency="EUR"
		)["sell"]
		self.assertFalse(side["matched"])
		self.assertIn("USD", side["reason"])

	def test_carrier_side(self):
		c = carrier("_Test Carrier RS")
		make_sheet([line(rate=1600)], party=c, party_type="Carrier")
		out = rating.rate_lane(DALLAS, ATLANTA, equipment_type="Dry Van", shipper=self.shipper, carrier=c)
		self.assertEqual(out["buy"]["linehaul"], 1600)

	# --- fuel -------------------------------------------------------------------------------------------------
	def fsc(self):
		fuel_surcharge.save_table(
			None,
			{
				"table_name": "_DOE",
				"rows": [
					{"diesel_price_low": 3.00, "diesel_price_high": 3.19, "surcharge_rate": 12},
					{"diesel_price_low": 3.20, "diesel_price_high": 3.39, "surcharge_rate": 13.5},
					{"diesel_price_low": 3.60, "diesel_price_high": 3.79, "surcharge_rate": 16},
				],
			},
			activate=True,
			dry_run=False,
		)

	def test_fuel_is_the_active_tables_percent_for_the_latest_price(self):
		self.fsc()
		fuel_surcharge.set_price(add_days(today(), -14), 3.10, dry_run=False)
		fuel_surcharge.set_price(add_days(today(), -7), 3.71, dry_run=False)
		make_sheet(party=self.shipper)
		side = rating.rate_lane(DALLAS, ATLANTA, equipment_type="Dry Van", shipper=self.shipper)["sell"]
		self.assertEqual(side["fuel_percent"], 16)
		self.assertEqual(side["fuel"], 320)
		self.assertEqual(side["total"], 2320)
		# a date before the latest price uses the price in force then
		side = rating.rate_lane(
			DALLAS, ATLANTA, equipment_type="Dry Van", shipper=self.shipper, on_date=add_days(today(), -10)
		)["sell"]
		self.assertEqual(side["fuel_percent"], 12)

	def test_an_inactive_table_can_be_opened_by_name(self):
		self.fsc()
		saved = fuel_surcharge.save_table(
			None,
			{
				"table_name": "_Spare",
				"rows": [{"diesel_price_low": 3, "diesel_price_high": 4, "surcharge_rate": 10}],
			},
			activate=False,
			dry_run=False,
		)
		self.assertEqual(fuel_surcharge.get()["table"]["table_name"], "_DOE")  # the active one by default
		got = fuel_surcharge.get(table=saved["table"])
		self.assertEqual((got["table"]["table_name"], got["table"]["is_active"]), ("_Spare", 0))
		self.assertEqual(len(got["table"]["rows"]), 1)
		self.assertFalse(any(r["current"] for r in got["table"]["rows"]))  # only the active table prices now
		self.assertRaises(frappe.DoesNotExistError, fuel_surcharge.get, table="no-such-table")

	def test_a_price_in_a_gap_stays_in_the_lower_row_and_one_above_the_table_has_no_percent(self):
		rows = [
			{"idx": 1, "diesel_price_low": 3.00, "diesel_price_high": 3.19, "surcharge_rate": 12},
			{"idx": 2, "diesel_price_low": 3.20, "diesel_price_high": 3.39, "surcharge_rate": 13.5},
		]
		self.assertEqual(rating.fsc_row(rows, 3.195)["idx"], 1)
		self.assertEqual(rating.fsc_row(rows, 3.20)["idx"], 2)
		self.assertIsNone(rating.fsc_row(rows, 3.40))
		self.assertIsNone(rating.fsc_row(rows, 2.99))

	def test_activating_a_table_turns_the_other_off(self):
		self.fsc()
		first = frappe.db.get_value("FSC Table", {"is_active": 1}, "name")
		out = fuel_surcharge.save_table(
			None,
			{
				"table_name": "_Two",
				"rows": [{"diesel_price_low": 3, "diesel_price_high": 4, "surcharge_rate": 10}],
			},
			activate=True,
			dry_run=True,
		)
		self.assertTrue(out["ok"], out["errors"])
		self.assertIn(first, [c["name"] for c in out["preview"]["changes"]])
		self.assertEqual(frappe.db.count("FSC Table", {"is_active": 1}), 1)  # the dry run changed nothing
		fuel_surcharge.save_table(
			None,
			{
				"table_name": "_Two",
				"rows": [{"diesel_price_low": 3, "diesel_price_high": 4, "surcharge_rate": 10}],
			},
			activate=True,
			dry_run=False,
		)
		self.assertEqual(frappe.db.get_all("FSC Table", {"is_active": 1}, pluck="table_name"), ["_Two"])

	def test_a_second_active_table_saved_directly_is_refused(self):
		self.fsc()
		doc = frappe.get_doc(
			{
				"doctype": "FSC Table",
				"table_name": "_Desk",
				"lines": [{"diesel_price_low": 1, "diesel_price_high": 2, "surcharge_rate": 1}],
			}
		).insert()
		doc.is_active = 1
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_overlapping_rows_are_refused(self):
		out = fuel_surcharge.save_table(
			None,
			{
				"table_name": "_Bad",
				"rows": [
					{"diesel_price_low": 3.00, "diesel_price_high": 3.30, "surcharge_rate": 12},
					{"diesel_price_low": 3.20, "diesel_price_high": 3.39, "surcharge_rate": 13},
				],
			},
		)
		self.assertFalse(out["ok"])
		self.assertIn("overlap", out["errors"][0]["message"])

	# --- sheets: rules on every save --------------------------------------------------------------------------
	def test_a_new_sheet_is_a_draft_and_activation_needs_a_line(self):
		out = rate_sheet.save(
			None,
			{
				"rate_sheet_name": "_New",
				"party_type": "Customer",
				"shipper": self.shipper,
				"currency": "USD",
				"effective_date": today(),
			},
			dry_run=False,
		)
		self.assertTrue(out["ok"], out["errors"])
		self.assertTrue(out["rate_sheet_number"].startswith("RS-"))
		self.assertEqual(frappe.db.get_value("Rate Sheet", out["rate_sheet"], "rate_type"), "Customer Sell")
		res = rate_sheet.activate(out["rate_sheet"])
		self.assertEqual(res["errors"][0]["code"], "NO_LINES")
		self.assertRaises(
			frappe.ValidationError,
			frappe.get_doc(
				{
					"doctype": "Rate Sheet",
					"rate_sheet_name": "_X",
					"party_type": "Customer",
					"currency": "USD",
					"effective_date": today(),
					"is_active": 1,
					"lines": [line()],
				}
			).insert,
		)

	def test_the_preview_of_a_new_sheet_uses_no_number(self):
		before = frappe.db.count("Rate Sheet")
		out = rate_sheet.save(
			None,
			{
				"rate_sheet_name": "_New",
				"party_type": "Customer",
				"currency": "USD",
				"effective_date": today(),
			},
		)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(frappe.db.count("Rate Sheet"), before)
		self.assertIsNone(out["rate_sheet"])

	def test_two_active_sheets_of_a_party_cant_overlap(self):
		make_sheet(party=self.shipper, start=add_days(today(), -30), end=add_days(today(), 30))
		draft = make_sheet(
			party=self.shipper, active=False, start=add_days(today(), 10), rate_sheet_name="_Next"
		)
		res = rate_sheet.activate(draft.name)
		self.assertEqual(res["errors"][0]["code"], "OVERLAPS_ACTIVE")
		dates = rate_sheet.set_dates(draft.name, add_days(today(), 31))
		self.assertTrue(dates["ok"], dates["errors"])
		rate_sheet.set_dates(draft.name, add_days(today(), 31), dry_run=False)
		self.assertTrue(rate_sheet.activate(draft.name, dry_run=False)["ok"])
		# a plain save can't make them overlap either
		doc = frappe.get_doc("Rate Sheet", draft.name)
		doc.effective_date = today()
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_edit_dates_overlapping_a_draft_warns_and_saves(self):
		active = make_sheet(party=self.shipper, start=add_days(today(), -30), end=add_days(today(), 30))
		make_sheet(party=self.shipper, active=False, start=add_days(today(), 60), rate_sheet_name="_Draft")
		out = rate_sheet.set_dates(active.name, add_days(today(), -30), add_days(today(), 90))
		self.assertTrue(out["ok"], out["errors"])
		self.assertTrue(any("can't be activated" in n for n in out["notes"]))
		self.assertEqual(len(out["others"]), 1)

	def test_one_line_per_lane_equipment_and_mode(self):
		sheet = make_sheet(party=self.shipper)
		out = rate_sheet.save_line(sheet.name, None, line(rate=2200))
		self.assertEqual(out["errors"][0]["code"], "DUPLICATE_LINE")
		self.assertIn("1", out["errors"][0]["message"])
		sheet.reload()
		sheet.append("lines", line(origin="tx", rate=5))  # same lane typed in lower case, saved directly
		self.assertRaises(frappe.ValidationError, sheet.save)

	def test_line_values_are_checked_as_typed(self):
		sheet = make_sheet(party=self.shipper)
		out = rate_sheet.save_line(
			sheet.name, None, line("Zip", "7524", "State", "Georgia", rate=0, unit="Flat", min_charge=100)
		)
		fields = {e["field"] for e in out["errors"]}
		self.assertEqual(fields, {"origin_value", "destination_value", "base_rate", "min_charge"})

	def test_add_line_previews_then_saves_and_says_when_it_takes_over(self):
		ensure(
			"TMS Location",
			"_Test Dallas RS",
			{
				"location_name": "_Test Dallas RS",
				"location_type": "Warehouse",
				"state": "TX",
				"zip_code": "75247",
			},
		)
		ensure(
			"TMS Location",
			"_Test Atlanta RS",
			{
				"location_name": "_Test Atlanta RS",
				"location_type": "Customer",
				"state": "GA",
				"zip_code": "30308",
			},
		)
		sheet = make_sheet(party=self.shipper)
		out = rate_sheet.save_line(sheet.name, None, line("Zip", "75247", "Zip", "30308", rate=2100))
		self.assertTrue(out["ok"], out["errors"])
		self.assertTrue(any("instead of line 1" in n for n in out["notes"]))
		self.assertEqual(len(frappe.get_doc("Rate Sheet", sheet.name).lines), 1)
		out = rate_sheet.save_line(
			sheet.name, None, line("Zip", "75247", "Zip", "30308", rate=2100), dry_run=False
		)
		self.assertTrue(out["ok"])
		self.assertEqual(out["line_idx"], 2)
		self.assertEqual(rate_sheet.get(sheet.name)["history"][0]["text"][:4], "Line")

	def test_edit_and_remove_line(self):
		sheet = make_sheet(
			[line(), line(dest="TN", rate=2.15, unit="Per Mile", min_charge=950)], party=self.shipper
		)
		row = sheet.lines[1].name
		out = rate_sheet.save_line(
			sheet.name, row, line(dest="TN", rate=2.20, unit="Per Mile", min_charge=950), dry_run=False
		)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(frappe.db.get_value("Rate Line Detail", row, "base_rate"), 2.2)
		self.assertEqual(rate_sheet.remove_line(sheet.name, row, dry_run=False)["ok"], True)
		only = frappe.get_doc("Rate Sheet", sheet.name).lines[0].name
		self.assertEqual(rate_sheet.remove_line(sheet.name, only)["errors"][0]["code"], "NO_LINES")

	def test_stale_edits_are_refused(self):
		sheet = make_sheet(party=self.shipper)
		out = rate_sheet.save(sheet.name, {"rate_sheet_name": "_R"}, modified="2020-01-01 00:00:00")
		self.assertEqual(out["errors"][0]["code"], "RECORD_CHANGED")

	def test_copy_makes_a_draft_with_the_lines(self):
		sheet = make_sheet([line(), line(dest="TN")], party=self.shipper, end=add_days(today(), 30))
		out = rate_sheet.copy(sheet.name, dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		doc = frappe.get_doc("Rate Sheet", out["rate_sheet"])
		self.assertEqual(
			(doc.is_active, len(doc.lines), str(doc.effective_date)), (0, 2, add_days(today(), 31))
		)

	def test_a_zone_in_use_keeps_its_name(self):
		zone = frappe.get_doc({"doctype": "Rate Zone", "zone_name": "_TT", "states": "tx ok"}).insert()
		self.assertEqual(zone.states, "TX, OK")
		make_sheet([line("Zone", "_TT", "State", "GA")], party=self.shipper)
		zone.zone_name = "_Other"
		self.assertRaises(frappe.ValidationError, zone.save)

	# --- import -----------------------------------------------------------------------------------------------
	def upload(self, text, name="_rates.csv"):
		return (
			frappe.get_doc({"doctype": "File", "file_name": name, "content": text.encode(), "is_private": 1})
			.insert()
			.file_url
		)

	def test_import_previews_each_row_then_adds_and_updates(self):
		sheet = make_sheet(
			[line(), line(dest="TN", rate=2.15, unit="Per Mile", min_charge=950)], party=self.shipper
		)
		url = self.upload(
			"Origin Type,Origin,Destination Type,Destination,Equipment,Mode,Base Rate,Unit,Min Charge\n"
			'State,TX,State,GA,Dry Van,FTL,"$2,050.00",Flat,\n'
			"State,TX,State,TN,Dry Van,FTL,2.15,Per Mile,950\n"
			"State,TX,State,FL,Dry Van,FTL,2.40,Per Mile,1100\n"
			"State,TX,State,FL,Dry Van,FTL,2.50,Per Mile,1100\n"
			"Zip,7702,State,LA,Dry Van,FTL,1450,Flat,\n"
		)
		out = rate_sheet.import_lines(sheet.name, url)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["counts"], {"new": 1, "update": 1, "same": 1, "error": 2})
		self.assertEqual(out["rows"][0]["kind"], "error")  # errors first
		update = next(r for r in out["rows"] if r["kind"] == "update")
		self.assertEqual((update["line_idx"], update["old_rate"], update["base_rate"]), (1, 2000, 2050))
		self.assertEqual(len(frappe.get_doc("Rate Sheet", sheet.name).lines), 2)
		rate_sheet.import_lines(sheet.name, url, dry_run=False)
		doc = frappe.get_doc("Rate Sheet", sheet.name)
		self.assertEqual(len(doc.lines), 3)
		self.assertEqual(doc.lines[0].base_rate, 2050)

	def test_import_replace_removes_and_names_the_lines_not_in_the_file(self):
		sheet = make_sheet([line(), line(dest="TN")], party=self.shipper)
		url = self.upload(
			"Origin Type,Origin,Destination Type,Destination,Equipment,Base Rate,Unit\nState,TX,State,GA,Dry Van,2000,Flat\n"
		)
		out = rate_sheet.import_lines(sheet.name, url, mode="replace")
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual([r["idx"] for r in out["removed"]], [2])
		rate_sheet.import_lines(sheet.name, url, mode="replace", dry_run=False)
		self.assertEqual(len(frappe.get_doc("Rate Sheet", sheet.name).lines), 1)

	def test_replace_with_error_rows_is_refused_so_no_lane_is_removed_by_mistake(self):
		sheet = make_sheet([line(), line(dest="TN")], party=self.shipper)
		url = self.upload(
			"Origin Type,Origin,Destination Type,Destination,Equipment,Base Rate,Unit\n"
			"State,TX,State,GA,Dry Van,2000,Flat\n"
			"State,TX,State,TN,Dry Van,0,Flat\n"
		)
		out = rate_sheet.import_lines(sheet.name, url, mode="replace", dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "ROWS_WITH_ERRORS")
		self.assertEqual(len(frappe.get_doc("Rate Sheet", sheet.name).lines), 2)

	def test_equipment_is_never_a_wildcard_and_negative_quantities_dont_price(self):
		make_sheet([line(rate=2.15, unit="Per Mile")], party=self.shipper)
		side = rating.rate_lane(DALLAS, ATLANTA, shipper=self.shipper, miles=500)["sell"]
		self.assertEqual((side["matched"], side["needs"]), (False, "equipment"))
		side = rating.rate_lane(DALLAS, ATLANTA, equipment_type="Dry Van", shipper=self.shipper, miles=-500)[
			"sell"
		]
		self.assertEqual((side["matched"], side["needs"]), (False, "miles"))

	def test_a_zone_in_use_cant_be_deleted(self):
		zone = frappe.get_doc({"doctype": "Rate Zone", "zone_name": "_Used", "states": "TX"}).insert()
		make_sheet([line("Zone", "_Used", "State", "GA")], party=self.shipper)
		self.assertRaises(frappe.ValidationError, zone.delete)

	def test_a_sheet_the_user_cant_read_prices_nothing_for_them(self):
		c = carrier("_Test Carrier RS Hidden")
		hidden = make_sheet([line(rate=1600)], party=c, party_type="Carrier", rate_sheet_name="_Hidden")
		shown = make_sheet(party=self.shipper)
		user = user_with("Dispatcher")
		frappe.get_doc(
			{"doctype": "User Permission", "user": user, "allow": "Rate Sheet", "for_value": shown.name}
		).insert(ignore_permissions=True)
		try:
			frappe.set_user(user)
			out = rate_sheet.test_lane(shown.name, DALLAS, ATLANTA, equipment_type="Dry Van", carrier=c)
			self.assertFalse(out["carrier_side"]["matched"])
			self.assertIsNone(out["carrier_side"]["linehaul"])
			self.assertIsNone(out["carrier_side"]["sheet"])
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("User Permission", {"user": user})
		self.assertTrue(hidden.name)

	def test_general_tariff_usage_counts_a_customer_whose_own_sheet_starts_later(self):
		tariff = make_sheet(party=None, rate_sheet_name="_Tariff")
		make_sheet(party=self.shipper, start=add_days(today(), 30), rate_sheet_name="_Later")
		dallas = ensure(
			"TMS Location",
			"_Test Dallas RS",
			{
				"location_name": "_Test Dallas RS",
				"location_type": "Warehouse",
				"state": "TX",
				"zip_code": "75247",
			},
		)
		atlanta = ensure(
			"TMS Location",
			"_Test Atlanta RS",
			{
				"location_name": "_Test Atlanta RS",
				"location_type": "Customer",
				"state": "GA",
				"zip_code": "30308",
			},
		)
		before = rate_sheet.used_counts(tariff).get(tariff.lines[0].name, 0)
		load = frappe.get_doc(
			{
				"doctype": "Load Order",
				"shipper": self.shipper,
				"origin": dallas.name,
				"destination": atlanta.name,
				"equipment_type": "Dry Van",
				"load_type": "FTL",
				"pickup_date": add_days(today(), -5),
				"stops": [{"sequence": 1, "stop_type": "Pickup", "location": dallas.name}],
			}
		).insert(ignore_permissions=True)
		self.assertEqual(rate_sheet.used_counts(tariff).get(tariff.lines[0].name, 0), before + 1)
		self.assertTrue(load.name)

	def test_a_header_only_file_replaces_nothing(self):
		sheet = make_sheet([line()], party=self.shipper, active=False)
		url = self.upload("Origin Type,Origin,Destination Type,Destination,Equipment,Base Rate,Unit\n")
		out = rate_sheet.import_lines(sheet.name, url, mode="replace", dry_run=False)
		self.assertEqual(out["errors"][0]["code"], "INVALID_FILE")
		self.assertEqual(len(frappe.get_doc("Rate Sheet", sheet.name).lines), 1)

	def test_a_table_not_yet_in_effect_sets_no_surcharge(self):
		fuel_surcharge.save_table(
			None,
			{
				"table_name": "_Next",
				"effective_date": add_days(today(), 30),
				"rows": [{"diesel_price_low": 3, "diesel_price_high": 4, "surcharge_rate": 15}],
			},
			activate=True,
			dry_run=False,
		)
		fuel_surcharge.set_price(today(), 3.5, dry_run=False)
		self.assertIsNone(rating.fuel_now()["percent"])
		self.assertEqual(rating.fuel_now(add_days(today(), 30))["percent"], 15)

	def test_a_carrier_sheet_counts_its_carriers_loads(self):
		c = carrier("_Test Carrier RS Used")
		sheet = make_sheet([line(rate=1600)], party=c, party_type="Carrier", rate_sheet_name="_Used")
		dallas = ensure(
			"TMS Location",
			"_Test Dallas RS",
			{
				"location_name": "_Test Dallas RS",
				"location_type": "Warehouse",
				"state": "TX",
				"zip_code": "75247",
			},
		)
		atlanta = ensure(
			"TMS Location",
			"_Test Atlanta RS",
			{
				"location_name": "_Test Atlanta RS",
				"location_type": "Customer",
				"state": "GA",
				"zip_code": "30308",
			},
		)
		load = frappe.get_doc(
			{
				"doctype": "Load Order",
				"shipper": self.shipper,
				"origin": dallas.name,
				"destination": atlanta.name,
				"equipment_type": "Dry Van",
				"load_type": "FTL",
				"pickup_date": add_days(today(), -3),
				"stops": [{"sequence": 1, "stop_type": "Pickup", "location": dallas.name}],
			}
		).insert(ignore_permissions=True)
		frappe.db.set_value("Load Order", load.name, "assigned_carrier", c)
		self.assertEqual(rate_sheet.get(sheet.name)["lines"][0]["used"], 1)

	def test_a_diesel_price_needs_a_real_date(self):
		for day in ("", "not-a-date"):
			self.assertEqual(fuel_surcharge.set_price(day, 3.5)["errors"][0]["code"], "INVALID_VALUE")

	def test_a_rate_that_rounds_to_zero_is_no_price(self):
		make_sheet([line(rate=0.10, unit="Per CWT", mode="LTL")], party=self.shipper)
		side = rating.rate_lane(
			DALLAS, ATLANTA, equipment_type="Dry Van", mode="LTL", shipper=self.shipper, weight=1
		)["sell"]
		self.assertEqual((side["matched"], side["total"], side["needs"]), (False, None, "quantity"))

	def test_malformed_amounts_and_row_numbers_after_a_blank_row(self):
		self.assertIsNone(rate_sheet.money("2,50"))
		self.assertIsNone(rate_sheet.money("1$20"))
		self.assertEqual(rate_sheet.money("$2,100.00"), 2100)
		sheet = make_sheet(party=self.shipper)
		url = self.upload(
			"Origin Type,Origin,Destination Type,Destination,Equipment,Base Rate,Unit\n"
			"State,TX,State,TN,Dry Van,2000,Flat\n"
			",,,,,,\n"
			'State,TX,State,FL,Dry Van,"2,50",Flat\n'
		)
		out = rate_sheet.import_lines(sheet.name, url)
		self.assertEqual([(r["row"], r["kind"]) for r in out["rows"]], [(4, "error"), (2, "new")])

	def test_a_blank_shipper_is_the_general_tariff_for_the_overlap_check(self):
		first = make_sheet(party=None, rate_sheet_name="_Tariff A")
		frappe.db.set_value("Rate Sheet", first.name, "shipper", "")  # as an older Desk save can leave it
		second = make_sheet(party=None, active=False, rate_sheet_name="_Tariff B")
		self.assertEqual(rate_sheet.activate(second.name)["errors"][0]["code"], "OVERLAPS_ACTIVE")

	def test_a_new_sheet_defaults_to_the_company_currency_and_shows_rates_in_its_own(self):
		from unittest.mock import patch

		from vecto.tests.test_billing import ensure_company

		company = ensure_company()  # USD; CI sites have no default company
		with patch("erpnext.get_default_company", return_value=company):
			self.assertEqual(rate_sheet.company_currency(), "USD")
			out = rate_sheet.save(
				None,
				{"rate_sheet_name": "_NoCurrency", "party_type": "Customer", "effective_date": today()},
				dry_run=False,
			)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(frappe.db.get_value("Rate Sheet", out["rate_sheet"], "currency"), "USD")
		eur = make_sheet(party=self.shipper, currency="EUR", active=False, rate_sheet_name="_EUR")
		res = rate_sheet.save_line(eur.name, None, line(dest="TN", rate=1500), dry_run=False)
		self.assertIn("€", rate_sheet.get(eur.name)["history"][0]["text"])
		self.assertTrue(res["ok"])

	def test_a_sheet_link_keeps_a_number_with_a_slash_in_one_segment(self):
		from vecto.services.rate_sheet import sheet_url

		self.assertEqual(sheet_url("RS/2026/0001"), "/vecto/rate-sheets/RS%2F2026%2F0001")
		self.assertEqual(sheet_url("RS-0805"), "/vecto/rate-sheets/RS-0805")

	def test_search_sorts_and_keeps_the_sheets_pricing_today_in_the_active_view(self):
		make_sheet(party=self.shipper, rate_sheet_name="_B Active", end=add_days(today(), 365))
		make_sheet(party=self.shipper, active=False, rate_sheet_name="_A Draft", start=add_days(today(), 400))
		got = rate_sheet.search(sort=[{"field": "rate_sheet_name", "dir": "asc"}])
		self.assertEqual([i["rate_sheet_name"] for i in got["items"]], ["_A Draft", "_B Active"])
		make_sheet(
			party=self.shipper,
			rate_sheet_name="_C Later",
			start=add_days(today(), 800),
			end=add_days(today(), 900),
		)  # activated ahead of its start: not pricing today
		got = rate_sheet.search(view="active")
		self.assertEqual([i["rate_sheet_name"] for i in got["items"]], ["_B Active"])
		self.assertRaises(frappe.ValidationError, rate_sheet.search, sort=[{"field": "party"}])

	def test_steps_report_every_level_that_matched_on_a_tie(self):
		frappe.get_doc({"doctype": "Rate Zone", "zone_name": "_SouthTie", "states": "GA"}).insert()
		sheet = make_sheet(
			[line(rate=2000), line("Zip", "75247", "Zone", "_SouthTie", rate=1900)], party=self.shipper
		)
		best, steps = rating.best_line(rating.sheet_lines(sheet.name), DALLAS, ATLANTA, "Dry Van", "FTL")
		self.assertEqual(best.base_rate, 2000)  # both score 4: the earlier line wins
		self.assertEqual([s["state"] for s in steps], ["not_used", "matched", "not_checked"])

	def test_a_sentinel_expiry_is_refused_not_cleared(self):
		sheet = make_sheet(party=self.shipper, end=add_days(today(), 30))
		out = rate_sheet.set_dates(sheet.name, sheet.effective_date, "0000-00-00")
		self.assertEqual(out["errors"][0]["code"], "INVALID_DATE")

	def test_import_needs_the_columns(self):
		sheet = make_sheet(party=self.shipper)
		url = self.upload("Origin,Destination\nTX,GA\n")
		self.assertEqual(rate_sheet.import_lines(sheet.name, url)["errors"][0]["code"], "MISSING_COLUMNS")

	# --- permissions ------------------------------------------------------------------------------------------
	def test_a_dispatcher_reads_but_cant_edit_and_a_website_user_reads_nothing(self):
		sheet = make_sheet(party=self.shipper)
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual(rate_sheet.get(sheet.name)["can_edit"], False)
		self.assertEqual(
			rate_sheet.save_line(sheet.name, None, line(dest="TN"))["errors"][0]["code"], "NOT_PERMITTED"
		)
		self.assertEqual(fuel_surcharge.set_price(today(), 3.5)["errors"][0]["code"], "NOT_PERMITTED")
		frappe.set_user(user_with("Account Manager"))
		self.assertTrue(rate_sheet.save_line(sheet.name, None, line(dest="TN"))["ok"])
		frappe.set_user(website_user())
		self.assertRaises(frappe.PermissionError, rate_sheet.search)
		self.assertRaises(frappe.PermissionError, rating.rate_lane, DALLAS, ATLANTA)
		self.assertRaises(frappe.PermissionError, fuel_surcharge.get)

	def test_lane_test_and_used_counts(self):
		sheet = make_sheet(party=self.shipper)
		out = rate_sheet.test_lane(sheet.name, DALLAS, ATLANTA, equipment_type="Dry Van")
		self.assertTrue(out["matched"])
		self.assertEqual(out["total"], 2000)  # no fuel table: linehaul only
		out = rate_sheet.test_lane(sheet.name, DALLAS, {"zip": None, "state": "FL"}, equipment_type="Dry Van")
		self.assertFalse(out["matched"])
		self.assertIsNone(out["total"])
