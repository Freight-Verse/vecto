# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Search Everything (brief 0026): what is found, in which order, and for whom."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.exceptions import VectoError
from vecto.services import carrier, customer, global_search, load_query
from vecto.services.global_search import search_everything
from vecto.services.status import default_status
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_roles import user_with
from vecto.tests.test_tendering import make_compliant


class TestGlobalSearch(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")

	def customer(self, name, code=None):
		return (
			frappe.get_doc({"doctype": "Shipper", "shipper_name": name, "customer_code": code}).insert().name
		)

	def carrier(self, name, **values):
		return frappe.get_doc({"doctype": "Carrier", "carrier_name": name, **values}).insert().name

	def touched(self, doctype, name, when):
		frappe.db.set_value(doctype, name, "modified", when, update_modified=False)

	def group(self, query, kind, limit=5):
		return next((g for g in search_everything(query, limit)["groups"] if g["type"] == kind), None)

	def titles(self, query, kind, limit=5):
		return [i["title"] for i in (self.group(query, kind, limit) or {"items": []})["items"]]

	def test_each_field_finds_its_record(self):
		shipper = self.customer("Zqshipper Retail", "ZQCODE-7")
		haul = self.carrier("Zqcarrier Freight", mc_number="ZQ731552", dot_number="ZQ990011")
		place = frappe.get_doc(
			{"doctype": "TMS Location", "location_name": "Zqplace Yard", "location_type": "Warehouse"}
		).insert()
		load = make_load(po_number="ZQPO-1")
		frappe.db.set_value(
			"Load Order", load.name, {"shipper": shipper, "origin": place.name, "assigned_carrier": haul}
		)
		for text in (load.load_number, "zqpo-1", "Zqshipper", "Zqplace", "Zqcarrier"):
			self.assertIn(load.name, [i["id"] for i in self.group(text, "load")["items"]], text)
		for text in ("zqcarrier", "ZQ731552", "ZQ990011"):
			self.assertEqual([i["id"] for i in self.group(text, "carrier")["items"]], [haul], text)
		for text in ("zqshipper", "zqcode"):
			self.assertEqual([i["id"] for i in self.group(text, "customer")["items"]], [shipper], text)

		self.assertEqual(
			[g["type"] for g in search_everything("zq")["groups"]], ["load", "carrier", "customer"]
		)
		status = frappe.db.get_value("Load Order", load.name, "status")
		item = self.group("ZQPO-1", "load")["items"][0]
		self.assertEqual(
			(item["title"], item["subtitle"], item["note"], item["tone"]),
			(
				load.load_number,
				"Zqplace Yard → _Test Dest LC · Zqshipper Retail",
				status,
				(frappe.db.get_value("Load Status", status, "color") or "Gray").lower(),
			),
		)

	def test_carrier_and_customer_notes(self):
		haul = self.carrier("Zqnote Freight", mc_number="ZQ1")
		self.assertEqual(
			self.group("zqnote", "carrier")["items"][0],
			{"id": haul, "title": "Zqnote Freight", "subtitle": "MC ZQ1", "note": "review", "tone": "review"},
		)
		frappe.db.set_value("Carrier", haul, "status", "Active")
		make_compliant(haul)
		self.assertEqual(self.group("zqnote", "carrier")["items"][0]["note"], "compliant")

		shipper = self.customer("Zqnote Retail", "ZQN")
		notes = []
		for _i in range(3):
			notes.append(self.group("zqnote", "customer")["items"][0]["note"])
			load = make_load()
			frappe.db.set_value("Load Order", load.name, "shipper", shipper)
		self.assertEqual(notes, ["0 open loads", "1 open load", "2 open loads"])

	def test_best_matches_first_even_past_the_limit(self):
		names = ["Big Zqrank", "Zqrank South", "Zqrank"]  # contains, starts with, is
		for i, name in enumerate(names):
			self.touched("Shipper", self.customer(name), f"2031-01-0{i + 1}")
		for i in range(6):  # newer, but they only contain the text
			self.touched("Shipper", self.customer(f"New {i} Zqrank"), f"2031-02-0{i + 1}")
		self.assertEqual(self.titles("zqrank", "customer", 3), ["Zqrank", "Zqrank South", "New 5 Zqrank"])
		self.assertEqual(self.titles("zqrank", "customer", 1), ["Zqrank"])
		self.assertEqual(self.group("zqrank", "customer", 1)["total"], 9)

	def test_loads_matched_by_another_field_come_last(self):
		shipper = self.customer("Zqlast Retail")
		by_name, by_po = make_load(), make_load(po_number="77-ZQLAST")
		frappe.db.set_value("Load Order", by_name.name, "shipper", shipper)
		self.touched("Load Order", by_po.name, "2031-01-01")
		self.touched("Load Order", by_name.name, "2031-02-01")
		self.assertEqual(self.titles("zqlast", "load"), [by_po.load_number, by_name.load_number])
		exact = make_load(po_number="ZQLAST")
		self.touched("Load Order", exact.name, "2030-01-01")
		self.assertEqual(self.titles("zqlast", "load", 1), [exact.load_number])

	def test_wildcards_are_text_here_and_in_the_lists(self):
		for name in ("Zq_wild 10% Off", "ZqXwild 100 Off"):
			self.customer(name)
			self.carrier(name)
		for text in ("zq_wild", "10% off"):
			self.assertEqual(self.titles(text, "customer"), ["Zq_wild 10% Off"])
			self.assertEqual(self.titles(text, "carrier"), ["Zq_wild 10% Off"])
			self.assertEqual(customer.search_customers(query=text)["total"], 1)
			self.assertEqual(carrier.search_carriers(query=text)["total"], 1)

	def test_same_matches_as_each_list(self):
		shipper = self.customer("Zqsame Retail")
		self.carrier("Zqsame Freight")
		for _i in range(3):
			frappe.db.set_value("Load Order", make_load().name, "shipper", shipper)
		for text in ("zqsame", "_test"):
			lists = {
				"load": load_query.search_loads(query=text, limit=50),
				"carrier": carrier.search_carriers(query=text, limit=50),
				"customer": customer.search_customers(query=text, limit=50),
			}
			for kind, listed in lists.items():
				found = self.group(text, kind, 20)
				self.assertEqual(found["total"] if found else 0, listed["total"], (text, kind))
				if listed["total"] <= 20:
					ids = {i["id"] for i in found["items"]} if found else set()
					self.assertEqual(ids, {i["name"] for i in listed["items"]}, (text, kind))

	def test_query_and_limit_are_checked(self):
		for text in ("", " a ", None):
			with self.assertRaises(VectoError) as error:
				search_everything(text)
			self.assertEqual(error.exception.code, "QUERY_TOO_SHORT")
		for limit in (0, 21, -1):
			with self.assertRaises(VectoError) as error:
				search_everything("zq", limit)
			self.assertEqual(error.exception.code, "INVALID_LIMIT")
		self.assertEqual(search_everything("  zqnothing here  "), {"query": "zqnothing here", "groups": []})

	def test_only_types_the_user_may_read(self):
		self.customer("Zqperm Retail")
		self.carrier("Zqperm Freight")
		frappe.set_user(user_with("Dispatcher"))
		self.assertEqual([g["type"] for g in search_everything("zqperm")["groups"]], ["carrier", "customer"])
		real = frappe.has_permission
		with patch.object(
			global_search.frappe,
			"has_permission",
			side_effect=lambda dt, *a, **k: dt not in ("Carrier", "Load Order") and real(dt, *a, **k),
		):
			(group,) = search_everything("zqperm")["groups"]
		self.assertEqual((group["type"], group["items"][0]["note"]), ("customer", None))
		frappe.set_user(user_with("Desk User"))
		self.assertEqual(search_everything("zqperm")["groups"], [])

	def test_user_permissions_limit_items_and_total(self):
		mine, other = self.customer("Zqlimit Mine"), self.customer("Zqlimit Other")
		for shipper in (mine, other):
			frappe.db.set_value("Load Order", make_load().name, "shipper", shipper)
		user = user_with("Dispatcher")
		limit = frappe.get_doc(
			{"doctype": "User Permission", "user": user, "allow": "Shipper", "for_value": mine}
		).insert()

		def lift():
			frappe.set_user("Administrator")
			limit.delete()
			frappe.clear_cache(user=user)

		self.addCleanup(lift)
		frappe.set_user(user)
		found = {g["type"]: (len(g["items"]), g["total"]) for g in search_everything("zqlimit")["groups"]}
		self.assertEqual(found, {"load": (1, 1), "customer": (1, 1)})

	def test_the_number_of_queries_doesnt_grow_with_the_matches(self):
		def add():
			shipper = self.customer(f"Zqcount {frappe.generate_hash(length=6)}")
			self.carrier(f"Zqcount {frappe.generate_hash(length=6)}")
			frappe.db.set_value("Load Order", make_load().name, "shipper", shipper)

		def queries():
			with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
				search_everything("zqcount", 20)
			return sql.call_count

		add()
		add()
		queries()  # warms caches
		before = queries()
		for _i in range(4):
			add()
		self.assertEqual(queries(), before)

	def test_a_renamed_status_changes_only_the_label(self):
		load = make_load(po_number="ZQRENAME")
		status = default_status("Planning")
		frappe.db.set_value("Load Order", load.name, "status", status)
		before = self.group("ZQRENAME", "load")["items"][0]
		frappe.rename_doc("Load Status", status, "_Test Zq Renamed", force=True)
		after = self.group("ZQRENAME", "load")["items"][0]
		self.assertEqual(after, {**before, "note": "_Test Zq Renamed"})
