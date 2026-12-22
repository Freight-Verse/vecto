# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Margin bands (brief 0033)."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services import margin


class TestMarginBands(FrappeTestCase):
	def setUp(self):
		stored = frappe.db.get_singles_dict("TMS Settings")
		self.addCleanup(
			lambda: [
				frappe.db.set_single_value("TMS Settings", f, stored.get(f))
				for f in ("margin_low_below", "margin_good_from")
			]
		)

	def set(self, low, good):
		frappe.db.set_single_value("TMS Settings", {"margin_low_below": low, "margin_good_from": good})

	def test_bands_at_and_around_the_limits(self):
		self.set(10, 15)
		self.assertEqual(
			[margin.band(p, 1000) for p in (-5, 9.99, 10, 14.99, 15, 40)],
			["low", "low", "fair", "fair", "good", "good"],
		)

	def test_no_sell_rate_or_no_margin_has_no_band(self):
		self.assertIsNone(margin.band(20, 0))
		self.assertIsNone(margin.band(None, 1000))

	def test_changing_a_limit_changes_the_band_and_unset_uses_the_defaults(self):
		self.set(20, 30)
		self.assertEqual(margin.band(15, 1000), "low")
		self.set(None, None)
		self.assertEqual(margin.limits(), (10.0, 15.0))
		self.set(0, 0)  # a stored 0 is a real choice: everything not negative is Good
		self.assertEqual((margin.band(0, 1000), margin.band(-1, 1000)), ("good", "low"))

	def test_low_above_good_is_refused(self):
		doc = frappe.get_single("TMS Settings")
		doc.margin_low_below, doc.margin_good_from = 20, 10
		with self.assertRaisesRegex(frappe.ValidationError, "can't be higher"):
			doc.validate()
