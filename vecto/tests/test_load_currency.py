# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load currency (brief 0018 part a, G6): default, lock, per-currency totals, tools."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.api import load as load_api
from vecto.services.load_edit import create_load, update_load
from vecto.services.status import default_status
from vecto.tests.test_load_lifecycle import ensure, make_load


class TestLoadCurrency(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.site = frappe.db.get_default("currency")
		cls.foreign = "EUR" if cls.site != "EUR" else "GBP"
		frappe.db.set_value("Currency", cls.foreign, "enabled", 1)
		customer = ensure(
			"Customer",
			"_Test Customer CUR",
			{
				"customer_name": "_Test Customer CUR",
				"customer_type": "Company",
				"default_currency": cls.foreign,
			},
		)
		cls.shipper = ensure(
			"Shipper",
			"_Test Shipper CUR",
			{"shipper_name": "_Test Shipper CUR", "erpnext_customer": customer.name},
		).name

	def setUp(self):
		frappe.set_user("Administrator")

	def test_defaults_to_site_then_customer(self):
		self.assertEqual(make_load(po_number="_TCUR-1").currency, self.site)
		self.assertEqual(make_load(po_number="_TCUR-2", shipper=self.shipper).currency, self.foreign)

	def test_create_previews_the_default_and_takes_an_explicit_one(self):
		base = {
			"shipper": self.shipper,
			"origin": make_load().origin,
			"destination": make_load().destination,
		}
		preview = create_load(base)
		self.assertTrue(preview["ok"], preview["errors"])
		changes = {c["field"]: c["to"] for c in preview["preview"]["changes"]}
		self.assertEqual(changes["currency"], self.foreign)
		done = create_load({**base, "currency": self.site}, dry_run=False)
		self.assertEqual(frappe.db.get_value("Load Order", done["load"], "currency"), self.site)
		bad = create_load({**base, "currency": "XXX"})
		self.assertEqual(bad["errors"][0]["code"], "INVALID_CURRENCY")

	def test_currency_locked_from_dispatched(self):
		load = make_load(po_number="_TCUR-L")
		self.assertTrue(update_load(load.name, {"currency": self.foreign})["ok"])
		frappe.db.set_value("Load Order", load.name, "status", default_status("Dispatched"))
		result = update_load(load.name, {"currency": self.foreign})
		self.assertEqual(result["errors"][0]["code"], "LOAD_NOT_EDITABLE")

	def test_summary_totals_per_currency_never_converted(self):
		make_load(po_number="_TCUR-S1", sell_rate=1000)
		make_load(po_number="_TCUR-S2", sell_rate=500)
		make_load(po_number="_TCUR-S3", sell_rate=700, shipper=self.shipper)
		out = load_api.summary(query="_TCUR-S", group_by="load_type")
		total = out["total"]
		self.assertIsNone(total["currency"])
		self.assertIsNone(total["total_sell"])
		self.assertEqual(
			{c["currency"]: (c["count"], c["total_sell"]) for c in total["by_currency"]},
			{self.site: (2, 1500), self.foreign: (1, 700)},
		)
		one = load_api.summary(query="_TCUR-S", group_by="shipper")
		mine = next(g for g in one["groups"] if g["key"] == self.shipper)
		self.assertEqual((mine["currency"], mine["total_sell"]), (self.foreign, 700))

	def test_get_and_search_carry_the_currency(self):
		load = make_load(po_number="_TCUR-G", shipper=self.shipper)
		self.assertEqual(load_api.get(load.name)["currency"], self.foreign)
		row = load_api.search(query="_TCUR-G")["items"][0]
		self.assertEqual(row["currency"], self.foreign)

	def test_last_offer_only_from_the_same_currency(self):
		from vecto.services import tendering
		from vecto.tests.test_tendering import carrier

		c = carrier("_Test Carrier CUR2")
		eur = make_load(po_number="_TCUR-O1", shipper=self.shipper, sell_rate=900)
		tendering.create_tender(eur.name, c, 800, dry_run=False)
		usd = make_load(po_number="_TCUR-O2", sell_rate=1000)
		option = next(o for o in tendering.carrier_options(usd.name) if o["carrier"] == c)
		self.assertIsNone(option["last_offer"])

	def test_tender_takes_the_load_currency(self):
		from vecto.services import tendering
		from vecto.tests.test_tendering import carrier

		load = make_load(po_number="_TCUR-T", shipper=self.shipper, sell_rate=900)
		t = tendering.create_tender(load.name, carrier("_Test Carrier CUR"), 800, dry_run=False)["tender"]
		self.assertEqual(frappe.db.get_value("Tender", t, "currency"), self.foreign)
