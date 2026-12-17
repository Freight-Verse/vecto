# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Carriers (brief 0022): manual compliance, search, create and edit."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from vecto.api import carrier as carrier_api
from vecto.services import carrier
from vecto.tests.test_roles import user_with
from vecto.tests.test_tendering import make_compliant


def codes(state):
	return sorted(r["code"] for r in state["reasons"])


class TestCarrierCompliance(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("TMS Settings", "insurance_warning_days", 30)

	def tearDown(self):
		frappe.set_user("Administrator")

	def make(self, name, **values):
		doc = frappe.get_doc(
			{"doctype": "Carrier", "carrier_name": name, "status": "Active", **values}
		).insert()
		make_compliant(doc.name)
		return doc.name

	def test_a_new_carrier_needs_review_until_its_compliance_is_entered(self):
		bare = frappe.get_doc({"doctype": "Carrier", "carrier_name": "_Test Carrier CC0"}).insert().name
		state = carrier.compliance(bare)
		self.assertEqual(state["state"], "review")
		self.assertEqual(
			codes(state),
			[
				"AUTHORITY_NOT_ACTIVE",
				"DOCUMENT_MISSING",
				"DOCUMENT_MISSING",
				"INSURANCE_MISSING",
				"INSURANCE_MISSING",
			],
		)
		make_compliant(bare)
		self.assertEqual(carrier.compliance(bare)["state"], "compliant")

	def test_a_warning_window_that_was_never_saved_is_30_days(self):
		"""A site that migrated to the field has no stored value, which Frappe reads as 0."""
		name = self.make("_Test Carrier CC0b")
		frappe.db.delete("Singles", {"doctype": "TMS Settings", "field": "insurance_warning_days"})
		frappe.db.set_value("Carrier", name, "cargo_insurance_expiry", add_days(nowdate(), 30))
		self.assertEqual(carrier.compliance(name)["state"], "expiring")
		frappe.db.set_value("Carrier", name, "cargo_insurance_expiry", add_days(nowdate(), 31))
		self.assertEqual(carrier.compliance(name)["state"], "compliant")

	def test_insurance_and_documents_expiring_expired_and_the_warning_days(self):
		name = self.make("_Test Carrier CC1")
		frappe.db.set_value("Carrier", name, "cargo_insurance_expiry", add_days(nowdate(), 20))
		state = carrier.compliance(name)
		self.assertEqual((state["state"], codes(state)), ("expiring", ["INSURANCE_EXPIRING"]))
		self.assertEqual(state["insurance"]["cargo"]["days_left"], 20)
		frappe.db.set_single_value("TMS Settings", "insurance_warning_days", 10)
		self.assertEqual(carrier.compliance(name)["state"], "compliant")
		frappe.db.set_single_value(
			"TMS Settings", "insurance_warning_days", 0
		)  # no window, not the default 30
		frappe.db.set_value("Carrier", name, "cargo_insurance_expiry", add_days(nowdate(), 1))
		self.assertEqual(carrier.compliance(name)["state"], "compliant")
		frappe.db.set_value("Carrier", name, "cargo_insurance_expiry", add_days(nowdate(), -1))
		self.assertEqual(codes(carrier.compliance(name)), ["INSURANCE_EXPIRED"])

		frappe.db.set_value("Carrier", name, "cargo_insurance_expiry", add_days(nowdate(), 365))
		doc = frappe.get_doc("Carrier", name)
		doc.append(
			"documents",
			{
				"document_type": "Certificate of Insurance",
				"file": "/files/coi.pdf",
				"expiry_date": add_days(nowdate(), -3),
			},
		)
		doc.save()
		state = carrier.compliance(name)
		self.assertEqual((state["state"], codes(state)), ("review", ["DOCUMENT_EXPIRED"]))

	def test_status_authority_and_safety(self):
		name = self.make("_Test Carrier CC2")
		frappe.db.set_value(
			"Carrier", name, {"authority_status": "Revoked", "safety_rating": "Unsatisfactory"}
		)
		self.assertEqual(codes(carrier.compliance(name)), ["AUTHORITY_NOT_ACTIVE", "SAFETY_UNSATISFACTORY"])
		frappe.db.set_value("Carrier", name, {"authority_status": "Active", "safety_rating": "Satisfactory"})
		frappe.db.set_value("Carrier", name, "status", "Inactive")
		self.assertEqual(codes(carrier.compliance(name)), ["CARRIER_INACTIVE"])
		frappe.db.set_value("Carrier", name, "status", "Do Not Use")
		self.assertEqual(carrier.compliance(name)["state"], "blocked")

	def test_required_documents_follow_the_document_type_flags_not_names(self):
		name = self.make("_Test Carrier CC3")
		custom = frappe.get_doc(
			{
				"doctype": "Carrier Document Type",
				"document_type_name": "_Test Hazmat Permit",
				"is_required": 1,
			}
		).insert()
		state = carrier.compliance(name)
		self.assertEqual(state["state"], "review")
		self.assertIn("_Test Hazmat Permit isn't on file.", [r["message"] for r in state["reasons"]])
		frappe.db.set_value("Carrier Document Type", custom.name, "is_active", 0)
		self.assertEqual(carrier.compliance(name)["state"], "compliant")
		# Renaming a default keeps its rows and its flag.
		frappe.rename_doc("Carrier Document Type", "W-9", "_Test Taxpayer Form W-9", force=True)
		self.assertEqual(carrier.compliance(name)["state"], "compliant")


class TestCarrierSearchAndEdit(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_search_filters_and_sort(self):
		good = (
			frappe.get_doc(
				{
					"doctype": "Carrier",
					"carrier_name": "_Test Carrier SR Good",
					"city": "Dallas",
					"state": "TX",
				}
			)
			.insert()
			.name
		)
		make_compliant(good)
		frappe.get_doc({"doctype": "Carrier", "carrier_name": "_Test Carrier SR Bare"}).insert()
		found = carrier.search_carriers(
			query="_Test Carrier SR", sort=[{"field": "compliance", "dir": "asc"}]
		)
		self.assertEqual([i["compliance"] for i in found["items"]], ["compliant", "review"])
		self.assertEqual(found["items"][0]["home_base"], "Dallas, TX")
		only = carrier.search_carriers(query="_Test Carrier SR", compliance_state=["review"])
		self.assertEqual([i["carrier_name"] for i in only["items"]], ["_Test Carrier SR Bare"])
		self.assertEqual(carrier.search_carriers(query="_Test Carrier SR", compliance_state=[])["total"], 0)
		expired = carrier.search_carriers(query="_Test Carrier SR", insurance="expired")
		self.assertEqual([i["carrier_name"] for i in expired["items"]], ["_Test Carrier SR Bare"])
		self.assertEqual(carrier.search_carriers(query="_Test Carrier SR", home_base="Dallas")["total"], 1)
		with self.assertRaises(Exception):
			carrier.search_carriers(compliance_state=["fine"])

	def test_create_update_rows_and_restricted_fields(self):
		preview = carrier.create_carrier({"carrier_name": "_Test Carrier ED", "mc_number": "MC 1"})
		self.assertTrue(preview["ok"], preview["errors"])
		self.assertFalse(frappe.db.exists("Carrier", {"carrier_name": "_Test Carrier ED"}))
		done = carrier.create_carrier(
			{
				"carrier_name": "_Test Carrier ED",
				"equipment_types": [
					{"equipment_type": frappe.get_all("Equipment Type", pluck="name")[0], "units": 4}
				],
				"documents": [{"document_type": "W-9", "file": "/files/w9.pdf"}],
			},
			dry_run=False,
		)
		self.assertTrue(done["ok"], done["errors"])
		doc = frappe.get_doc("Carrier", done["carrier"])
		self.assertEqual((doc.equipment_types[0].units, doc.documents[0].document_type), (4, "W-9"))

		bad = carrier.update_carrier(doc.name, {"documents": [{"document_type": "_No Such Type"}]})
		self.assertEqual([e["code"] for e in bad["errors"]], ["LINK_NOT_FOUND"])
		stale = carrier.update_carrier(doc.name, {"city": "Tulsa"}, modified="2020-01-01 00:00:00")
		self.assertEqual([e["code"] for e in stale["errors"]], ["CARRIER_CHANGED"])

		frappe.set_user(user_with("Carrier Manager"))
		ok = carrier.update_carrier(doc.name, {"authority_status": "Active"}, dry_run=False)
		self.assertTrue(ok["ok"], ok["errors"])
		frappe.set_user(user_with("Dispatcher"))  # reads carriers, can't edit them
		with self.assertRaises(frappe.PermissionError):
			carrier.update_carrier(doc.name, {"city": "Waco"})
		got = carrier.get_carrier(doc.name)
		self.assertFalse(got["editable"] or got["can_edit_compliance"])

	def test_restricted_fields_refused_without_the_role(self):
		name = frappe.get_doc({"doctype": "Carrier", "carrier_name": "_Test Carrier RS"}).insert().name
		# Administrator may write carriers; here as someone who may write them but not their compliance.
		with patch.object(carrier, "can_edit_compliance", return_value=False):
			result = carrier.update_carrier(name, {"authority_status": "Active", "city": "Austin"})
			same = carrier.update_carrier(name, {"authority_status": "Not Checked", "city": "Austin"})
			with self.assertRaises(frappe.PermissionError):  # a direct save
				frappe.client.set_value("Carrier", name, "authority_status", "Active")
		self.assertEqual([e["code"] for e in result["errors"]], ["NOT_PERMITTED_FIELD"])
		self.assertTrue(same["ok"], same["errors"])  # sending the stored value back is fine

	def test_a_role_without_load_access_still_gets_the_carrier_screens(self):
		name = frappe.get_doc({"doctype": "Carrier", "carrier_name": "_Test Carrier CM"}).insert().name
		frappe.set_user(user_with("Carrier Manager"))
		real = frappe.has_permission
		# A site may keep carriers with a role that doesn't read loads.
		with patch.object(
			carrier.frappe,
			"has_permission",
			side_effect=lambda doctype, *a, **k: False if doctype == "Load Order" else real(doctype, *a, **k),
		):
			found = carrier.search_carriers(query="_Test Carrier CM")
			got = carrier.get_carrier(name)
		self.assertEqual((found["total"], found["items"][0]["loads_90d"]), (1, 0))
		self.assertEqual((got["recent_loads"], got["summary"]["top_lanes"]), ([], []))
		self.assertTrue(got["editable"] and got["can_edit_compliance"])

	def test_tools(self):
		name = frappe.get_doc({"doctype": "Carrier", "carrier_name": "_Test Carrier TL"}).insert().name
		self.assertEqual(carrier_api.compliance(name)["state"], "review")
		self.assertEqual(carrier_api.get(name)["carrier_name"], "_Test Carrier TL")
		self.assertEqual(carrier_api.search(query="_Test Carrier TL", compliance="[]")["total"], 0)
		self.assertTrue(carrier_api.update(name, '{"city": "Reno"}')["dry_run"])
