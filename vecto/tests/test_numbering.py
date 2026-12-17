# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

from uuid import UUID

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services import load_query, numbering
from vecto.services.load import resolve_load
from vecto.tests.test_load_lifecycle import make_load


class TestNumbering(FrappeTestCase):
	def tearDown(self):
		settings = frappe.get_single("TMS Settings")
		settings.number_formats = []
		settings.save(ignore_permissions=True)

	def test_new_id_is_time_ordered_uuid7(self):
		first, second = numbering.new_id(), numbering.new_id()
		self.assertEqual(UUID(first).version, 7)
		self.assertLess(first, second)

	def test_render(self):
		fmt = {"prefix": "ACME-{YYYY}-", "digits": 4, "suffix": "/{MM}-{YY}"}
		self.assertEqual(numbering.render(fmt, 42, today="2026-12-12"), "ACME-2026-0042/12-26")
		self.assertEqual(numbering.render({"prefix": "", "digits": 1, "suffix": ""}, 12345), "12345")

	def test_default_and_configured_formats(self):
		self.assertEqual(numbering.number_format("Load Order"), {"prefix": "L-", "digits": 5, "suffix": ""})
		settings = frappe.get_single("TMS Settings")
		settings.append(
			"number_formats", {"document_type": "Load Order", "prefix": "LD", "digits": 7, "suffix": "-US"}
		)
		settings.save(ignore_permissions=True)
		number = numbering.next_number("Load Order")
		self.assertTrue(number.startswith("LD") and number.endswith("-US"))
		self.assertEqual(len(number), 2 + 7 + 3)

	def test_numbers_increase_and_never_repeat(self):
		numbers = [numbering.next_number("Tender") for _ in range(5)]
		values = [int(n.removeprefix("T-")) for n in numbers]
		self.assertEqual(values, sorted(values))
		self.assertEqual(len(set(numbers)), 5)

	def test_records_get_uuid_ids_and_numbers(self):
		load = make_load()
		self.assertEqual(UUID(load.name).version, 7)
		self.assertTrue(load.load_number.startswith("L-"))
		self.assertEqual(frappe.get_meta("Load Order").title_field, "load_number")
		self.assertEqual(resolve_load(load.load_number), load.name)
		self.assertEqual(resolve_load(load.name), load.name)

	def test_duplicate_master_names_are_allowed(self):
		a = frappe.get_doc(
			{"doctype": "Carrier", "carrier_name": "_Test Same Name", "status": "Active"}
		).insert()
		b = frappe.get_doc(
			{"doctype": "Carrier", "carrier_name": "_Test Same Name", "status": "Active"}
		).insert()
		self.assertNotEqual(a.name, b.name)

	def test_search_by_number_and_by_names(self):
		load = make_load(po_number=f"PO{frappe.generate_hash(length=6)}")
		by_number = load_query.search_loads(query=load.load_number)["items"]
		self.assertEqual([i["name"] for i in by_number], [load.name])
		item = by_number[0]
		self.assertEqual(item["load_number"], load.load_number)
		self.assertEqual(item["shipper_title"], "_Test Shipper LC")
		self.assertEqual(item["origin_title"], "_Test Origin LC")
		by_shipper = load_query.search_loads(query="_Test Shipper LC", limit=50)["items"]
		self.assertIn(load.name, [i["name"] for i in by_shipper])
