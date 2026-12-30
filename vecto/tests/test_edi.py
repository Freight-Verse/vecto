# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""EDI (brief 0047): the X12 reader and writer, 204 → Shipment Order, the 990, 214 and 210, 997s both ways, the
connector's outbox, every door and permissions."""

import json
import re
from datetime import datetime
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services import edi
from vecto.services import shipment_order as so
from vecto.services.status import default_status as load_status
from vecto.tests.test_load_lifecycle import ensure
from vecto.tests.test_roles import user_with
from vecto.tests.test_spa_page import website_user
from vecto.vecto_edi import x12
from vecto.vecto_edi.x12 import s204, s997

SHIPPER = "_Test Northgate EDI"
EQUIPMENT = "_Test Reefer EDI"
PLACES = (
	("_Test Northgate DC EDI", "1800 W 43rd St", "Chicago", "IL", "60609"),
	("_Test Fresh Mart 12 EDI", "4120 American Way", "Memphis", "TN", "38118"),
	("_Test Fresh Mart 31 EDI", "2700 Nolensville Pike", "Nashville", "TN", "37211"),
	("_Test Fresh Mart 44 EDI", "1600 Montclair Rd", "Birmingham", "AL", "35210"),
)


def codes(result: dict) -> list[str]:
	return [e["code"] for e in result["errors"]]


def stop_body(seq, reason, place, date, time, weight=40000, pieces=22, zip_code=None, name=None, unit="L"):
	n, street, city, state, z = place
	return [
		["S5", seq, reason, weight, unit, pieces, "PL"],
		["L11", f"REF-{seq}", "QN"],
		["G62", "37" if reason == "LD" else "53", date, "Y", time],
		["N1", "SH" if reason == "LD" else "CN", name or n],
		["N3", street],
		["N4", city, state, zip_code or z],
	]


def bad_count(raw: str) -> str:
	"""The SE segment count off by one."""
	return re.sub(r"SE\*(\d+)\*", lambda m: f"SE*{int(m.group(1)) - 1}*", raw)


def tender(
	isa=4471,
	shipment="NG-4471",
	purpose="00",
	zip2=None,
	place3=None,
	sender="NORTHGATEFDS",
	weights=None,
	usage="Production",
	unit2="L",
):
	weights = weights or (40000, 36000, 44000)
	body = [
		["B2", "", "YCLG", "", shipment, "", "PP"],
		*([["B2A", purpose]] if purpose else []),
		["L11", "NG-77120", "PO"],
		["AT8", "G", "L", sum(weights), 66],
		*stop_body(1, "LD", PLACES[0], "20270121", "0600", weight=sum(weights), pieces=66),
		*stop_body(2, "UL", PLACES[1], "20270122", "0800", weight=weights[0], zip_code=zip2, unit=unit2),
		*stop_body(3, "UL", place3 or PLACES[2], "20270122", "1300", weight=weights[1]),
		*stop_body(4, "UL", PLACES[3], "20270123", "0700", weight=weights[2]),
	]
	return x12.envelope(
		sender=("ZZ", sender),
		receiver=("ZZ", "YOURCOLOG"),
		gs_sender=sender,
		gs_receiver="YOURCOLOG",
		usage=usage,
		isa_control=isa,
		gs_control=isa,
		set_id="204",
		transactions=[(1, body)],
		now=datetime(2026, 12, 14, 8, 12),
	)


def ack(isa, group_control, st_control, code="A", fid="GF", ak9=True):
	body = [
		["AK1", fid, group_control],
		["AK2", "990", st_control],
		["AK5", code],
		*([["AK9", code, 1, 1, 1 if code == "A" else 0]] if ak9 else []),
	]
	return x12.envelope(
		sender=("ZZ", "NORTHGATEFDS"),
		receiver=("ZZ", "YOURCOLOG"),
		gs_sender="NORTHGATEFDS",
		gs_receiver="YOURCOLOG",
		usage="Production",
		isa_control=isa,
		gs_control=isa,
		set_id="997",
		transactions=[(1, body)],
		now=datetime(2026, 12, 14, 9, 0),
	)


class TestX12(FrappeTestCase):
	def test_reads_any_delimiters_and_checks_the_envelope(self):
		raw = tender().replace("*", "|").replace("~", "\n").replace(">", ":")
		ic = x12.parse(raw)
		self.assertEqual((ic.element_sep, ic.terminator), ("|", "\n"))
		self.assertEqual(ic.errors, [])
		self.assertEqual(ic.sender, ("ZZ", "NORTHGATEFDS"))
		data = s204.read(ic.groups[0].transactions[0])
		self.assertEqual(data["shipment_id"], "NG-4471")
		self.assertEqual(data["po"], "NG-77120")
		self.assertEqual(
			[s["stop_type"] for s in data["stops"]], ["Pickup", "Delivery", "Delivery", "Delivery"]
		)
		self.assertEqual(data["stops"][1]["start"], "2027-01-22 08:00:00")
		self.assertEqual(data["stops"][1]["reference"], "REF-2")

	def test_counts_and_controls_are_checked(self):
		raw = bad_count(tender()).replace("IEA*1*000004471", "IEA*1*000004470")
		found = {e["code"] for e in x12.parse(raw).errors}
		self.assertEqual(found, {"SE_COUNT", "ISA_CONTROL"})
		self.assertIn("MISSING_IEA", {e["code"] for e in x12.parse(raw.split("IEA")[0]).errors})
		with self.assertRaises(x12.X12Error):
			x12.parse("ST*204*0001~")

	def test_writes_values_without_delimiters(self):
		self.assertEqual(x12.segment("N1", "CN", "A*B~C>D", "", ""), "N1*CN*A B C D~")

	def test_997_accepts_or_rejects_each_set(self):
		ic = x12.parse(tender())
		body = s997.build(ic.groups[0], {"0001"})
		self.assertEqual(body[1:3], [["AK2", "204", "0001"], ["AK5", "R"]])
		self.assertEqual(body[-1], ["AK9", "R", 1, 1, 0])


class EDICase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("edi_test")
		frappe.db.set_single_value(
			"TMS Settings",
			{
				"edi_isa_qualifier": "ZZ",
				"edi_isa_id": "YOURCOLOG",
				"edi_gs_id": "YOURCOLOG",
				"edi_scac": "YCLG",
				"default_weight_uom": "Pound",
			},
		)
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		self.shipper = ensure("Shipper", SHIPPER, {"shipper_name": SHIPPER}).name
		ensure("Equipment Type", EQUIPMENT, {"equipment_name": EQUIPMENT})
		self.places = [self.place(*p) for p in PLACES]
		for row in frappe.get_all("EDI Partner", filters={"isa_id": "NORTHGATEFDS"}, pluck="name"):
			frappe.delete_doc("EDI Partner", row, force=True, ignore_permissions=True)
		self.partner = frappe.get_doc(
			{
				"doctype": "EDI Partner",
				"partner_name": "_Test Northgate EDI",
				"shipper": self.shipper,
				"isa_qualifier": "ZZ",
				"isa_id": "NORTHGATEFDS",
				"gs_id": "NORTHGATEFDS",
				"default_equipment": EQUIPMENT,
				"sends_214": 1,
				"sends_210": 1,
			}
		).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="edi_test")
		frappe.clear_document_cache("TMS Settings", "TMS Settings")

	def place(self, name, street, city, state, zip_code):
		return ensure(
			"TMS Location",
			name,
			{
				"location_name": name,
				"location_type": "Customer",
				"address_line_1": street,
				"city": city,
				"state": state,
				"zip_code": zip_code,
			},
		).name

	def receive(self, raw, user="Administrator"):
		frappe.set_user(user)
		try:
			return edi.receive(raw, dry_run=False)
		finally:
			frappe.set_user("Administrator")

	def out(self, x12_set, **filters):
		return frappe.get_all(
			"EDI Message",
			filters={"direction": "Out", "x12_set": x12_set, "partner": self.partner.name, **filters},
			fields=["name", "status", "raw", "replies_to", "gs_control", "st_control", "load_order"],
			order_by="creation asc",
		)


class TestReceive(EDICase):
	def test_a_clean_204_creates_the_order_and_a_997(self):
		dry = edi.receive(tender(), dry_run=True)
		self.assertTrue(dry["ok"])
		self.assertFalse(frappe.db.exists("EDI Message", {"partner": self.partner.name}))
		out = self.receive(tender())
		self.assertTrue(out["ok"], out["errors"])
		msg = frappe.get_doc("EDI Message", out["messages"][0]["name"])
		self.assertEqual(msg.status, "Needs Response")
		self.assertTrue(msg.due_at)
		self.assertEqual(msg.ack_status, "997 queued")
		order = frappe.get_doc("Shipment Order", msg.shipment_order)
		self.assertEqual(order.source, "EDI 204")
		self.assertEqual(order.shipper, self.shipper)
		self.assertEqual(order.customer_po, "NG-77120")
		self.assertEqual(order.equipment_type, EQUIPMENT)
		self.assertEqual([s.location for s in order.stops], self.places)
		self.assertEqual(order.stops[1].reference, "REF-2")
		checks = {c["name"]: c["ok"] for c in json.loads(msg.checks)}
		self.assertEqual(checks, {"envelope": True, "addresses": True, "duplicate": True, "required": True})
		refs = {r["key"]: r["ref"] for r in json.loads(msg.parsed)}
		self.assertEqual((refs["po"], refs["stop_2"]), ("L11", "S5 2"))
		(acknowledgement,) = self.out("997")
		self.assertEqual(acknowledgement.status, "Queued")
		self.assertIn("AK5*A~", acknowledgement.raw)
		self.assertIn("ISA*00*", acknowledgement.raw)

	def test_the_same_interchange_again_creates_nothing(self):
		first = self.receive(tender())
		again = self.receive(tender())
		self.assertTrue(again["duplicate"])
		self.assertEqual(again["messages"][0]["name"], first["messages"][0]["name"])
		self.assertEqual(frappe.db.count("Shipment Order", {"shipper": self.shipper}), 1)
		self.assertEqual(len(self.out("997")), 1)

	def test_an_unknown_facility_waits_in_error_and_reprocess_finishes_it(self):
		nowhere = ("_Test Nowhere EDI", "9 Nowhere Rd", "Nashville", "TN", "37211")
		out = self.receive(tender(place3=nowhere, isa=4472))
		msg = frappe.get_doc("EDI Message", out["messages"][0]["name"])
		self.assertEqual(msg.status, "Error")
		self.assertFalse(msg.shipment_order)
		self.assertIn("no facility named _Test Nowhere EDI", msg.error)
		# The syntax was fine: the 997 accepts it (board 93).
		self.assertIn("AK5*A~", self.out("997")[0].raw)
		self.assertEqual(codes(edi.reprocess(msg.name, dry_run=False)), [])
		self.assertEqual(frappe.db.get_value("EDI Message", msg.name, "status"), "Error")
		self.place(*nowhere)
		done = edi.reprocess(msg.name, dry_run=False)
		self.assertTrue(done["ok"])
		self.assertEqual(done["message"]["status"], "Needs Response")
		self.assertTrue(frappe.db.get_value("EDI Message", msg.name, "shipment_order"))

	def test_search_by_name_covers_more_than_twenty_partners(self):
		msg = self.receive(tender(isa=8600, shipment="NG-8600"))["messages"][0]["name"]
		# The test partner is the oldest of 21 whose names match: the last one a 20-row page would drop.
		frappe.db.set_value("EDI Partner", self.partner.name, "partner_name", "_Test Zeta EDI 00")
		frappe.db.set_value(
			"EDI Partner",
			self.partner.name,
			{"creation": "2000-01-01 00:00:00", "modified": "2000-01-01 00:00:00"},
			update_modified=False,
		)
		for n in range(1, 21):
			frappe.get_doc(
				{
					"doctype": "EDI Partner",
					"partner_name": f"_Test Zeta EDI {n:02d}",
					"shipper": self.shipper,
					"isa_qualifier": "ZZ",
					"isa_id": f"ZETA{n:02d}EDI",
					"gs_id": f"ZETA{n:02d}EDI",
				}
			).insert(ignore_permissions=True)
		found = edi.search(view="all", query="Zeta EDI", limit=50)
		self.assertIn(msg, [r["name"] for r in found["items"]])

	def test_reprocess_previews_what_it_does_to_the_order(self):
		nowhere = ("_Test Nowhere Two EDI", "9 Nowhere Rd", "Nashville", "TN", "37211")
		first = self.receive(tender(place3=nowhere, isa=4474))["messages"][0]["name"]
		self.place(*nowhere)
		made = edi.reprocess(first, dry_run=True)
		self.assertIn("Makes Shipment Order", made["preview"]["notifications"][0])
		self.assertTrue(edi.reprocess(first, dry_run=False)["ok"])
		order = frappe.db.get_value("EDI Message", first, "shipment_order")
		number = frappe.db.get_value("Shipment Order", order, "shipment_number")
		# A cancel that stopped at a check: reading it again cancels that order, and the preview says so.
		elsewhere = ("_Test Nowhere Three EDI", "8 Nowhere Rd", "Nashville", "TN", "37211")
		cancel = self.receive(tender(place3=elsewhere, isa=4475, purpose="01"))["messages"][0]["name"]
		self.assertEqual(frappe.db.get_value("EDI Message", cancel, "status"), "Error")
		self.place(*elsewhere)
		got = edi.reprocess(cancel, dry_run=True)
		self.assertEqual(codes(got), [])
		self.assertEqual(
			got["preview"]["notifications"], [f"Cancels Shipment Order {number}. A cancel needs no 990."]
		)
		# A message's own transaction: get says which ST it is.
		self.assertEqual(edi.get(first)["st_control"], "0001")

	def test_an_invalid_zip_is_an_error(self):
		out = self.receive(tender(zip2="3811", isa=4473))
		msg = frappe.get_doc("EDI Message", out["messages"][0]["name"])
		self.assertEqual(msg.status, "Error")
		self.assertIn('ZIP "3811"', msg.error)

	def test_a_broken_envelope_is_rejected_in_the_997(self):
		raw = bad_count(tender(isa=4474))
		out = self.receive(raw)
		self.assertEqual(out["messages"][0]["status"], "Error")
		self.assertIn("AK5*R~", self.out("997")[0].raw)

	def test_refusals(self):
		self.assertEqual(codes(edi.receive("hello", dry_run=False)), ["INVALID"])
		self.assertEqual(codes(edi.receive(tender(sender="SOMEONEELSE"), dry_run=False)), ["UNKNOWN_PARTNER"])
		frappe.db.set_single_value("TMS Settings", "edi_isa_id", "")
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		self.assertEqual(codes(edi.receive(tender(), dry_run=False)), ["NOT_SET_UP"])

	def test_a_change_updates_the_order_and_a_cancel_cancels_it(self):
		first = self.receive(tender())
		order = first["messages"][0]["shipment_order"]
		changed = self.receive(tender(isa=4480, purpose="04", weights=(30000, 36000, 44000)))
		self.assertEqual(changed["messages"][0]["status"], "Needs Response")
		self.assertEqual(changed["messages"][0]["shipment_order"], order)
		self.assertEqual(frappe.get_doc("Shipment Order", order).stops[1].weight, 30000)
		self.receive(tender(isa=4481, purpose="01"))
		self.assertEqual(so.category_of(frappe.db.get_value("Shipment Order", order, "status")), "Cancelled")

	def test_a_second_original_for_the_same_shipment_is_a_duplicate(self):
		self.receive(tender())
		out = self.receive(tender(isa=4490))
		msg = frappe.get_doc("EDI Message", out["messages"][0]["name"])
		self.assertEqual(msg.status, "Error")
		self.assertEqual(frappe.db.count("Shipment Order", {"shipper": self.shipper}), 1)


def two_groups(raw: str) -> str:
	"""The interchange's functional group twice, the second with group control 9001."""
	segs = raw.replace("~\n", "~").split("~")
	start = next(i for i, s in enumerate(segs) if s.startswith("GS*"))
	end = next(i for i, s in enumerate(segs) if s.startswith("GE*"))
	second = [s for s in segs[start : end + 1]]
	gs = second[0].split("*")
	gs[6] = "9001"
	second[0] = "*".join(gs)
	second[-1] = second[-1].rsplit("*", 1)[0] + "*9001"
	out = segs[: end + 1] + second + segs[end + 1 :]
	return "~".join(out).replace("IEA*1*", "IEA*2*")


def twice_in_group(raw: str) -> str:
	"""The group's transaction set twice, with the same ST control."""
	segs = raw.replace("~\n", "~").split("~")
	start = next(i for i, s in enumerate(segs) if s.startswith("ST*"))
	end = next(i for i, s in enumerate(segs) if s.startswith("SE*"))
	ge = next(i for i, s in enumerate(segs) if s.startswith("GE*"))
	out = segs[:ge] + segs[start : end + 1] + ["GE*2*" + segs[ge].split("*")[2]] + segs[ge + 1 :]
	return "~".join(out)


class TestEnvelopeDetails(FrappeTestCase):
	def test_padded_trailer_counts_are_numbers(self):
		raw = re.sub(r"SE\*(\d+)\*", lambda m: f"SE*{int(m.group(1)):06d}*", tender())
		raw = raw.replace("GE*1*", "GE*0001*").replace("IEA*1*", "IEA*00001*")
		self.assertEqual(x12.parse(raw).errors, [])

	def test_g62_times_with_seconds_and_bad_times(self):
		ok = s204.read(x12.parse(tender().replace("*Y*0800~", "*Y*080015~")).groups[0].transactions[0])
		self.assertEqual(ok["stops"][1]["start"], "2027-01-22 08:00:15")
		self.assertFalse(ok["problems"])
		bad = s204.read(x12.parse(tender().replace("*Y*0800~", "*Y*25AA~")).groups[0].transactions[0])
		self.assertTrue(any("G62" in p["message"] for p in bad["problems"]))

	def test_at8_totals_go_to_a_single_delivery_or_wait(self):
		one = {
			"weight": 1200,
			"weight_unit": "Pound",
			"pieces": 4,
			"stops": [{"stop_type": "Pickup"}, {"stop_type": "Delivery"}],
		}
		self.assertEqual(edi._allocate_totals(one), [])
		self.assertEqual((one["stops"][1]["weight"], one["stops"][1]["pieces"]), (1200, 4))
		two = {
			"weight": 1200,
			"weight_unit": "Pound",
			"pieces": None,
			"stops": [{"stop_type": "Pickup"}, {"stop_type": "Delivery"}, {"stop_type": "Delivery"}],
		}
		self.assertEqual([p["field"] for p in edi._allocate_totals(two)], ["weight"])
		short = {
			"weight": 40000,
			"weight_unit": "Pound",
			"pieces": None,
			"stops": [{"stop_type": "Delivery", "weight": 10000}, {"stop_type": "Delivery"}],
		}
		(problem,) = edi._allocate_totals(short)
		self.assertIn("add up to 10000", problem["message"])

	def test_a_stops_own_at8_gives_its_weight(self):
		body = [
			["B2", "", "YCLG", "", "NG-9", "", "PP"],
			["B2A", "00"],
			["S5", 1, "LD"],
			["G62", "37", "20270121", "Y", "0600"],
			["S5", 2, "UL"],
			["AT8", "G", "K", 500, 3],
			["G62", "38", "20270122", "Y", "0800"],
		]
		raw = x12.envelope(
			sender=("ZZ", "A"),
			receiver=("ZZ", "B"),
			gs_sender="A",
			gs_receiver="B",
			usage="Production",
			isa_control=1,
			gs_control=1,
			set_id="204",
			transactions=[(1, body)],
			now=datetime(2026, 12, 14, 8, 0),
		)
		data = s204.read(x12.parse(raw).groups[0].transactions[0])
		self.assertEqual(data["stops"][1]["weight"], 500)
		self.assertEqual((data["stops"][1]["weight_unit"], data["stops"][1]["pieces"]), ("Kg", 3))
		self.assertIsNone(data["weight"])

	def test_the_order_unit_comes_from_the_weighed_stops(self):
		data = {
			"weight": None,
			"weight_unit": "",
			"stops": [
				{"stop_type": "Pickup", "weight": None, "weight_unit": "Pound"},
				{"stop_type": "Delivery", "weight": 500, "weight_unit": "Kg"},
			],
		}
		self.assertEqual(edi._weight_problems(data), [])
		self.assertEqual(edi._tender_unit(data), "Kg")

	def test_a_set_in_the_wrong_group_is_an_envelope_error(self):
		raw = tender().replace("GS*SM*", "GS*FA*")
		self.assertIn("GROUP_MISMATCH", {e["code"] for e in x12.parse(raw).errors})

	def test_g62_times_in_another_zone_or_an_unknown_code(self):
		zoned = s204.read(x12.parse(tender().replace("*Y*0800~", "*Y*1400*UT~")).groups[0].transactions[0])
		stop = zoned["stops"][1]
		self.assertEqual(
			(stop["start"], stop["start_zone"], stop["end_zone"]), ("2027-01-22 14:00:00", "UTC", "UTC")
		)
		odd = s204.read(x12.parse(tender().replace("*Y*0800~", "*Y*0800*ZZ~")).groups[0].transactions[0])
		self.assertTrue(any("G62" in p["message"] for p in odd["problems"]))

	def test_an_impossible_date_is_a_problem_not_a_crash(self):
		data = s204.read(
			x12.parse(tender().replace("*20270122*Y*0800~", "*20270230*Y*0800*ET~")).groups[0].transactions[0]
		)
		self.assertTrue(any("G62" in p["message"] for p in data["problems"]))

	def test_g62_qualifiers_set_the_window(self):
		raw = tender().replace(
			"G62*53*20270122*Y*0800~",
			"G62*54*20270122*Y*1200~G62*64*20261220*Y*0900~G62*53*20270122*Y*0800~",
		)
		stop = s204.read(x12.parse(raw).groups[0].transactions[0])["stops"][1]
		self.assertEqual((stop["start"], stop["end"]), ("2027-01-22 08:00:00", "2027-01-22 12:00:00"))
		reversed_ = tender().replace(
			"G62*53*20270122*Y*0800~", "G62*53*20270122*Y*1200~G62*54*20270122*Y*0800~"
		)
		problems = s204.read(x12.parse(reversed_).groups[0].transactions[0])["problems"]
		self.assertTrue(any("ends before it starts" in p["message"] for p in problems))

	def test_the_997_names_the_set_it_answers(self):
		ic = x12.parse(ack(1, "7", "0001"))
		self.assertEqual(s997.read(ic.groups[0].transactions[0])["set_ids"], {"0001": "990"})

	def test_a_unit_without_its_uom_waits(self):
		data = {"weight": 10, "weight_unit": "_Test No UOM EDI", "stops": []}
		self.assertIn("isn't set up as a UOM", edi._weight_problems(data)[0]["message"])

	def test_the_210_weight_unit_is_l3_12(self):
		from vecto.vecto_edi.x12 import s210

		body = s210.build(
			scac="YCLG",
			invoice="SINV-1",
			shipment_id="NG-1",
			payment="PP",
			date="2027-01-25",
			total=100,
			currency="USD",
			po="",
			bill_to="X",
			lines=[{"description": "Line haul", "amount": 100}],
			weight=1000,
			weight_unit="Pound",
		)
		l3 = next(seg for seg in body if seg[0] == "L3")
		self.assertEqual((l3[11], l3[12]), ("", "L"))


class TestReceiveChecks(EDICase):
	def test_isa15_must_be_p_or_t(self):
		raw = tender().replace("*0*P*>~", "*0*I*>~")
		self.assertEqual(codes(edi.receive(raw, dry_run=False)), ["WRONG_USAGE"])

	def test_the_same_st_control_twice_in_a_group_is_refused(self):
		out = edi.receive(twice_in_group(tender(isa=4900)), dry_run=False)
		self.assertEqual(codes(out), ["INVALID"])
		self.assertFalse(frappe.db.exists("EDI Message", {"partner": self.partner.name}))

	def test_reprocess_checks_the_partner_again(self):
		nowhere = ("_Test Nowhere 2 EDI", "9 Nowhere Rd", "Nashville", "TN", "37211")
		name = self.receive(tender(place3=nowhere, isa=4910))["messages"][0]["name"]
		self.place(*nowhere)
		frappe.db.set_value("EDI Partner", self.partner.name, "usage", "Test")
		self.assertEqual(codes(edi.reprocess(name, dry_run=False)), ["WRONG_USAGE"])
		frappe.db.set_value("EDI Partner", self.partner.name, {"usage": "Production", "is_active": 0})
		self.assertEqual(codes(edi.reprocess(name, dry_run=False)), ["NOT_SET_UP"])
		self.assertFalse(frappe.db.get_value("EDI Message", name, "shipment_order"))

	def test_a_test_partners_204_is_answered_but_makes_no_order(self):
		frappe.db.set_value("EDI Partner", self.partner.name, "usage", "Test")
		self.partner.reload()
		out = self.receive(tender(usage="Test", isa=7000))
		msg = out["messages"][0]
		self.assertEqual(msg["status"], "Needs Response")
		self.assertFalse(msg["shipment_order"])
		self.assertFalse(frappe.db.exists("Shipment Order", {"shipper": self.shipper}))
		self.assertTrue(edi.respond(msg["name"], accept=False, reason="Test", dry_run=False)["ok"])
		(answer,) = self.out("990")
		self.assertIn("*T*>~", answer.raw)  # the answer is marked test too
		self.receive(tender(usage="Test", isa=7001, purpose="01"))
		self.assertFalse(frappe.db.exists("Shipment Order", {"shipper": self.shipper}))

	def test_reprocess_says_a_test_tender_still_waits_for_its_990(self):
		frappe.db.set_value("EDI Partner", self.partner.name, "usage", "Test")
		self.partner.reload()
		nowhere = ("_Test Nowhere Test EDI", "7 Nowhere Rd", "Nashville", "TN", "37211")
		name = self.receive(tender(usage="Test", place3=nowhere, isa=7010))["messages"][0]["name"]
		self.assertEqual(frappe.db.get_value("EDI Message", name, "status"), "Error")
		self.place(*nowhere)
		got = edi.reprocess(name, dry_run=True)
		self.assertEqual(got["message"]["status"], "Needs Response")
		self.assertEqual(
			got["preview"]["notifications"],
			["A test tender: no Shipment Order is made or changed; the 204 then waits for a test 990."],
		)

	def test_a_test_interchange_never_reaches_a_production_partner(self):
		out = edi.receive(tender(usage="Test"), dry_run=False)
		self.assertEqual(codes(out), ["WRONG_USAGE"])
		self.assertFalse(frappe.db.exists("EDI Message", {"partner": self.partner.name}))

	def test_the_receiver_qualifier_counts(self):
		frappe.db.set_single_value("TMS Settings", "edi_isa_qualifier", "01")
		frappe.clear_document_cache("TMS Settings", "TMS Settings")
		self.assertEqual(codes(edi.receive(tender(), dry_run=True)), ["NOT_FOR_US"])

	def test_an_unknown_stop_weight_unit_waits(self):
		out = self.receive(tender(unit2="X"))
		msg = frappe.get_doc("EDI Message", out["messages"][0]["name"])
		self.assertEqual(msg.status, "Error")
		self.assertIn("weight unit X", msg.error)

	def test_the_interchange_is_stored_once(self):
		out = self.receive(two_groups(tender(isa=4930)))
		first, second = (frappe.get_doc("EDI Message", m["name"]) for m in out["messages"])
		self.assertTrue(first.raw)
		self.assertFalse(second.raw)
		self.assertEqual(edi.get(second.name)["raw"], first.raw)

	def test_a_204_in_an_ack_group_creates_nothing(self):
		out = self.receive(tender(isa=4940).replace("GS*SM*", "GS*FA*"))
		self.assertEqual(out["messages"][0]["status"], "Error")
		self.assertFalse(frappe.db.exists("Shipment Order", {"shipper": self.shipper}))

	def test_a_utc_appointment_is_saved_on_the_facilitys_clock(self):
		frappe.db.set_value("TMS Location", self.places[1], "time_zone", "America/Chicago")
		out = self.receive(tender(isa=4950).replace("*Y*0800~", "*Y*1400*UT~"))
		order = frappe.get_doc("Shipment Order", out["messages"][0]["shipment_order"])
		stop = order.stops[1]
		from vecto.services.time_zones import to_local

		# 14:00 UTC is 08:00 in Chicago in January.
		self.assertEqual(str(to_local(stop.window_start, "America/Chicago"))[:16], "2027-01-22 08:00")

	def test_a_204_without_b2a_creates_nothing(self):
		out = self.receive(tender(purpose=None))
		self.assertEqual(out["messages"][0]["status"], "Error")
		self.assertFalse(frappe.db.exists("Shipment Order", {"shipper": self.shipper}))

	def test_one_message_holds_each_tender(self):
		self.receive(tender())
		other = frappe.get_doc(
			{"doctype": "EDI Message", "partner": self.partner.name, "direction": "In", "x12_set": "204"}
		)
		other.shipment_id = "NG-4471"
		edi._save(other)
		outcome = edi._claim_tender(other, self.partner)
		self.assertFalse(outcome["ok"])
		self.assertIsNone(other.tender_key)

	def test_an_older_change_isnt_reprocessed_over_a_newer_one(self):
		self.receive(tender())
		nowhere = ("_Test Nowhere 3 EDI", "9 Nowhere Rd", "Nashville", "TN", "37211")
		old = self.receive(tender(isa=4920, purpose="04", place3=nowhere))["messages"][0]["name"]
		self.assertEqual(frappe.db.get_value("EDI Message", old, "status"), "Error")
		self.receive(tender(isa=4921, purpose="04", weights=(30000, 36000, 44000)))
		self.place(*nowhere)
		self.assertEqual(codes(edi.reprocess(old, dry_run=False)), ["STALE"])

	def test_an_unknown_purpose_creates_nothing(self):
		out = self.receive(tender(purpose="99"))
		self.assertEqual(out["messages"][0]["status"], "Error")
		self.assertFalse(frappe.db.exists("Shipment Order", {"shipper": self.shipper}))

	def test_weights_in_two_units_wait_in_error(self):
		out = self.receive(tender(unit2="K"))
		msg = frappe.get_doc("EDI Message", out["messages"][0]["name"])
		self.assertEqual(msg.status, "Error")
		self.assertIn("more than one unit", msg.error)

	def test_a_canadian_postal_code_matches_with_or_without_its_space(self):
		toronto = self.place("_Test Toronto EDI", "100 King St W", "Toronto", "ON", "M5V 3A8")
		stops = [{"sequence": 1, "zip": "M5V3A8", "name": "_Test Toronto EDI", "street": ""}]
		matched, count = edi._match_stops(stops, self.partner)
		self.assertEqual((matched[0].get("location"), count), (toronto, 1))

	def test_sets_vecto_doesnt_read_are_kept_once(self):
		raw = x12.envelope(
			sender=("ZZ", "NORTHGATEFDS"),
			receiver=("ZZ", "YOURCOLOG"),
			gs_sender="NORTHGATEFDS",
			gs_receiver="YOURCOLOG",
			usage="Production",
			isa_control=4700,
			gs_control=4700,
			set_id="990",
			transactions=[(1, [["B1", "XXXX", "1", "20261214", "A"]])],
			now=datetime(2026, 12, 14, 9, 0),
		)
		first = self.receive(raw)
		self.assertEqual(first["messages"][0]["status"], "Error")
		self.assertTrue(self.receive(raw)["duplicate"])
		(only,) = self.out("997")
		self.assertIn("AK5*R~", only.raw)

	def test_a_997_marks_only_the_group_it_answers(self):
		out = self.receive(two_groups(tender(isa=4800)))
		first, second = (frappe.get_doc("EDI Message", m["name"]) for m in out["messages"])
		self.assertEqual((first.gs_control, second.gs_control), ("4800", "9001"))
		acks = self.out("997")
		self.assertEqual(len(acks), 2)
		edi.mark_sent(next(a.name for a in acks if a.replies_to == first.name), dry_run=False)
		self.assertEqual(frappe.db.get_value("EDI Message", first.name, "ack_status"), "997 sent")
		self.assertEqual(frappe.db.get_value("EDI Message", second.name, "ack_status"), "997 queued")


class TestRespond(EDICase):
	def setUp(self):
		super().setUp()
		self.msg = self.receive(tender())["messages"][0]["name"]

	def test_accept_queues_one_990(self):
		dry = edi.respond(self.msg, accept=True, dry_run=True)
		self.assertTrue(dry["ok"])
		self.assertIn("B1*YCLG*NG-4471*", dry["x12"])
		self.assertFalse(self.out("990"))
		done = edi.respond(self.msg, accept=True, dry_run=False)
		self.assertTrue(done["ok"])
		(answer,) = self.out("990")
		self.assertIn("*A~", answer.raw.split("B1*")[1])
		self.assertEqual(answer.replies_to, self.msg)
		self.assertEqual(frappe.db.get_value("EDI Message", self.msg, "status"), "Parsed")
		self.assertEqual(codes(edi.respond(self.msg, accept=True, dry_run=False)), ["NOT_OPEN"])

	def test_decline_needs_a_reason_and_cancels_the_order(self):
		self.assertEqual(codes(edi.respond(self.msg, accept=False, dry_run=True)), ["REASON_REQUIRED"])
		order = frappe.db.get_value("EDI Message", self.msg, "shipment_order")
		done = edi.respond(self.msg, accept=False, reason="No trucks that week", dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.assertEqual(so.category_of(frappe.db.get_value("Shipment Order", order, "status")), "Cancelled")
		(answer,) = self.out("990")
		self.assertIn("K1*No trucks that week~", answer.raw)

	def test_a_dry_run_decline_cancels_nothing(self):
		order = frappe.db.get_value("EDI Message", self.msg, "shipment_order")
		edi.respond(self.msg, accept=False, reason="No trucks", dry_run=True)
		self.assertEqual(so.category_of(frappe.db.get_value("Shipment Order", order, "status")), "Received")

	def test_the_partners_997_closes_our_990(self):
		edi.respond(self.msg, accept=True, dry_run=False)
		(answer,) = self.out("990")
		self.assertTrue(edi.mark_sent(answer.name, dry_run=False)["ok"])
		self.receive(ack(5001, answer.gs_control, answer.st_control))
		self.assertEqual(frappe.db.get_value("EDI Message", answer.name, "status"), "Acknowledged")
		self.assertEqual(len(self.out("997")), 1)  # a 997 isn't acknowledged

	def test_a_997_for_another_set_or_transaction_changes_nothing(self):
		edi.respond(self.msg, accept=True, dry_run=False)
		(answer,) = self.out("990")
		edi.mark_sent(answer.name, dry_run=False)
		wrong_set = self.receive(ack(5003, answer.gs_control, answer.st_control, code="R", fid="QM"))
		self.assertEqual(wrong_set["messages"][0]["status"], "Error")
		other_tx = self.receive(ack(5004, answer.gs_control, "9999", code="R"))
		self.assertEqual(other_tx["messages"][0]["status"], "Error")
		self.assertEqual(frappe.db.get_value("EDI Message", answer.name, "status"), "Sent")

	def test_a_change_or_cancel_closes_the_earlier_tender(self):
		changed = self.receive(tender(isa=4482, purpose="04"))["messages"][0]["name"]
		self.assertEqual(codes(edi.respond(self.msg, accept=True, dry_run=True)), ["NOT_OPEN"])
		self.receive(tender(isa=4483, purpose="01"))
		self.assertEqual(codes(edi.respond(changed, accept=True, dry_run=True)), ["NOT_OPEN"])

	def test_no_answer_once_the_order_is_cancelled_in_vecto(self):
		order = frappe.db.get_value("EDI Message", self.msg, "shipment_order")
		self.assertTrue(so.cancel(order, reason="Customer called", dry_run=False)["ok"])
		self.assertEqual(codes(edi.respond(self.msg, accept=True, dry_run=True)), ["NOT_OPEN"])

	def test_a_997_doesnt_close_a_message_not_yet_sent(self):
		edi.respond(self.msg, accept=True, dry_run=False)
		(answer,) = self.out("990")
		out = self.receive(ack(5006, answer.gs_control, answer.st_control))
		self.assertEqual(out["messages"][0]["status"], "Received")
		self.assertEqual(frappe.db.get_value("EDI Message", answer.name, "status"), "Queued")

	def test_an_answer_checks_the_partner_again(self):
		frappe.db.set_value("EDI Partner", self.partner.name, "usage", "Test")
		self.assertEqual(codes(edi.respond(self.msg, accept=True, dry_run=True)), ["WRONG_USAGE"])
		frappe.db.set_value(
			"EDI Partner", self.partner.name, {"usage": "Production", "isa_id": "SOMEONEELSE"}
		)
		self.assertEqual(
			codes(edi.respond(self.msg, accept=False, reason="x", dry_run=False)), ["NOT_SET_UP"]
		)
		self.assertFalse(self.out("990"))

	def test_an_ak2_without_ak5_changes_nothing(self):
		edi.respond(self.msg, accept=True, dry_run=False)
		(answer,) = self.out("990")
		edi.mark_sent(answer.name, dry_run=False)
		body = [["AK1", "GF", answer.gs_control], ["AK2", "990", "9999"], ["AK9", "A", 1, 1, 1]]
		raw = x12.envelope(
			sender=("ZZ", "NORTHGATEFDS"),
			receiver=("ZZ", "YOURCOLOG"),
			gs_sender="NORTHGATEFDS",
			gs_receiver="YOURCOLOG",
			usage="Production",
			isa_control=5200,
			gs_control=5200,
			set_id="997",
			transactions=[(1, body)],
			now=datetime(2026, 12, 14, 9, 0),
		)
		self.assertEqual(self.receive(raw)["messages"][0]["status"], "Error")
		self.assertEqual(frappe.db.get_value("EDI Message", answer.name, "status"), "Sent")

	def test_a_997_before_mark_sent_waits_and_then_applies(self):
		edi.respond(self.msg, accept=True, dry_run=False)
		(answer,) = self.out("990")
		early = self.receive(ack(5300, answer.gs_control, answer.st_control))["messages"][0]["name"]
		self.assertEqual(frappe.db.get_value("EDI Message", early, "status"), "Received")
		edi.mark_sent(answer.name, dry_run=False)
		self.assertEqual(frappe.db.get_value("EDI Message", answer.name, "status"), "Acknowledged")
		self.assertEqual(frappe.db.get_value("EDI Message", early, "status"), "Parsed")

	def test_the_system_step_keeps_the_callers_request(self):
		frappe.local.form_dict = frappe._dict(marker="kept")
		with edi._as_system():
			self.assertEqual(frappe.session.user, "Administrator")
		self.assertEqual(frappe.local.form_dict.get("marker"), "kept")

	def test_a_997_without_ak9_changes_nothing(self):
		edi.respond(self.msg, accept=True, dry_run=False)
		(answer,) = self.out("990")
		edi.mark_sent(answer.name, dry_run=False)
		out = self.receive(ack(5005, answer.gs_control, answer.st_control, ak9=False))
		self.assertEqual(out["messages"][0]["status"], "Error")
		self.assertEqual(frappe.db.get_value("EDI Message", answer.name, "status"), "Sent")

	def test_a_rejecting_997_marks_it_rejected(self):
		edi.respond(self.msg, accept=True, dry_run=False)
		(answer,) = self.out("990")
		edi.mark_sent(answer.name, dry_run=False)
		self.receive(ack(5002, answer.gs_control, answer.st_control, code="R"))
		self.assertEqual(frappe.db.get_value("EDI Message", answer.name, "status"), "Rejected")


class TestOutbound(EDICase):
	def setUp(self):
		super().setUp()
		msg = self.receive(tender())["messages"][0]
		self.order = msg["shipment_order"]
		plan = so.split(self.order, mode="per_delivery", dry_run=True)
		self.assertTrue(plan["ok"], plan["errors"])
		done = so.split(self.order, mode="per_delivery", confirm=plan["confirm"], dry_run=False)
		self.assertTrue(done["ok"], done["errors"])
		self.load = frappe.get_all(
			"Load Order", filters={"shipment_order": self.order}, pluck="name", order_by="creation"
		)[0]
		# Events are logged from dispatch to delivery.
		frappe.db.set_value("Load Order", self.load, "status", load_status("In Transit"))

	def test_an_arrival_at_a_delivery_queues_a_214(self):
		stop = next(s for s in frappe.get_doc("Load Order", self.load).stops if s.stop_type == "Delivery")
		frappe.get_doc(
			{
				"doctype": "Load Event",
				"load_order": self.load,
				"event_type": "Arrival",
				"stop": stop.name,
				"event_time": "2026-12-22 08:05:00",
				"location_text": "Memphis, TN",
			}
		).insert(ignore_permissions=True)
		(status,) = self.out("214")
		self.assertEqual(status.load_order, self.load)
		self.assertIn("AT7*X1*NS***", status.raw)
		self.assertIn("MS1*Memphis*TN~", status.raw)
		self.assertIn("L11*REF-2*QN~", status.raw)

	def test_the_214_reference_follows_the_visit_not_the_place(self):
		order = frappe.get_doc("Shipment Order", self.order)
		delivery = next(s for s in order.stops if s.load == self.load)
		self.assertEqual(
			edi._order_stop_reference(
				self.order, self.load, frappe._dict(sequence=2, location=delivery.location)
			),
			"REF-2",
		)
		# The same facility visited again later in the load: its own visit's reference.
		later = next(s for s in order.stops if s.stop_type == "Delivery" and s.load != self.load)
		frappe.db.set_value(
			"Shipment Order Stop", later.name, {"load": self.load, "location": delivery.location}
		)
		self.assertEqual(
			edi._order_stop_reference(
				self.order, self.load, frappe._dict(sequence=3, location=delivery.location)
			),
			later.reference,
		)
		self.assertEqual(
			edi._order_stop_reference(
				self.order, self.load, frappe._dict(sequence=2, location=self.places[0])
			),
			"",
		)

	def test_the_210_uses_the_latest_tenders_payment(self):
		later = frappe.get_doc(
			{
				"doctype": "EDI Message",
				"partner": self.partner.name,
				"direction": "In",
				"x12_set": "204",
				"status": "Parsed",
				"shipment_id": "NG-4471",
				"shipment_order": self.order,
				"parsed": json.dumps([{"key": "payment", "value": "CC"}]),
				"raw": tender(isa=6000),
				"isa_control": "000006000",
			}
		)
		edi._save(later)
		frappe.db.set_value(
			"EDI Message", later.name, "creation", "2099-01-01 00:00:00", update_modified=False
		)
		invoice = frappe._dict(
			name="_TEST-SINV-EDI3",
			vecto_load_order=self.load,
			posting_date="2027-01-25",
			grand_total=100,
			currency="USD",
			customer=self.shipper,
			customer_name=SHIPPER,
			items=[frappe._dict(description="Line haul", item_name="Freight", amount=100)],
		)
		with patch.object(edi, "_outbound") as outbound:
			edi._queue_210(invoice)
		body = outbound.call_args[0][2]
		self.assertEqual(next(seg for seg in body if seg[0] == "B3")[4], "CC")

	def test_a_utc_time_in_the_repeated_hour_still_makes_an_order(self):
		frappe.db.set_value("TMS Location", self.places[1], "time_zone", "America/Chicago")
		raw = tender(isa=8300, shipment="NG-8300").replace("*20270122*Y*0800~", "*20271107*Y*0630*UT~")
		self.assertIn("0630*UT", raw)
		out = self.receive(raw)
		msg = out["messages"][0]
		self.assertTrue(msg["shipment_order"], frappe.db.get_value("EDI Message", msg["name"], "error"))
		from vecto.services.time_zones import to_system

		stop = frappe.get_doc("Shipment Order", msg["shipment_order"]).stops[1]
		# 06:30 UTC is 01:30 CDT, the first of the two 01:30s that night: stored as that moment.
		self.assertEqual(stop.window_start, to_system("2027-11-07 06:30:00+00:00", "America/Chicago"))

	def test_a_regional_time_in_the_clock_change_is_a_problem(self):
		frappe.db.set_value("TMS Location", self.places[1], "time_zone", "America/Chicago")
		raw = tender(isa=8400, shipment="NG-8400").replace("*20270122*Y*0800~", "*20271107*Y*0130*CT~")
		msg = self.receive(raw)["messages"][0]
		self.assertEqual(msg["status"], "Error")
		self.assertIn("happens twice or never", frappe.db.get_value("EDI Message", msg["name"], "error"))

	def test_pickup_quantities_go_to_the_one_delivery(self):
		data = {
			"weight": None,
			"pieces": None,
			"weight_unit": "",
			"stops": [
				{"stop_type": "Pickup", "weight": 40000.0, "pieces": 22.0, "weight_unit": "LB"},
				{"stop_type": "Delivery", "weight": None, "pieces": None, "weight_unit": ""},
			],
		}
		self.assertEqual(edi._allocate_totals(data), [])
		self.assertEqual((data["stops"][1]["weight"], data["stops"][1]["pieces"]), (40000.0, 22.0))
		self.assertEqual(data["stops"][1]["weight_unit"], "LB")
		data["stops"][1].update(weight=None, pieces=None)
		data["stops"].append({"stop_type": "Delivery", "weight": None, "pieces": None, "weight_unit": ""})
		self.assertEqual(len(edi._allocate_totals(data)), 2)  # two deliveries, no shares: weight and pieces

	def test_a_cancelled_invoice_keeps_its_210_unsent(self):
		invoice = frappe._dict(name="_TEST-SINV-EDI2")
		msg = frappe.get_doc(
			{
				"doctype": "EDI Message",
				"partner": self.partner.name,
				"direction": "Out",
				"x12_set": "210",
				"status": "Queued",
			}
		)
		edi._save(msg)
		frappe.db.set_value("EDI Message", msg.name, "sales_invoice", invoice.name, update_modified=False)
		edi.on_sales_invoice_cancel(invoice)
		self.assertEqual(frappe.db.get_value("EDI Message", msg.name, "status"), "Error")
		self.assertNotIn(msg.name, [m["name"] for m in edi.outbox(dry_run=True)["messages"]])

	def test_a_997_for_another_set_id_changes_nothing(self):
		frappe.get_doc(
			{
				"doctype": "Load Event",
				"load_order": self.load,
				"event_type": "Check Call",
				"event_time": "2026-12-22 09:05:00",
				"location_text": "Memphis, TN",
			}
		).insert(ignore_permissions=True)
		(status,) = self.out("214")
		edi.mark_sent(status.name, dry_run=False)
		body = [
			["AK1", "QM", status.gs_control],
			["AK2", "210", status.st_control],
			["AK5", "R"],
			["AK9", "R", 1, 1, 0],
		]
		raw = x12.envelope(
			sender=("ZZ", "NORTHGATEFDS"),
			receiver=("ZZ", "YOURCOLOG"),
			gs_sender="NORTHGATEFDS",
			gs_receiver="YOURCOLOG",
			usage="Production",
			isa_control=5100,
			gs_control=5100,
			set_id="997",
			transactions=[(1, body)],
			now=datetime(2026, 12, 14, 9, 0),
		)
		self.assertEqual(self.receive(raw)["messages"][0]["status"], "Error")
		self.assertEqual(frappe.db.get_value("EDI Message", status.name, "status"), "Sent")

	def test_no_214_to_a_partner_whose_id_changed(self):
		frappe.db.set_value("EDI Partner", self.partner.name, "isa_id", "NEWID")
		frappe.get_doc(
			{
				"doctype": "Load Event",
				"load_order": self.load,
				"event_type": "Check Call",
				"event_time": "2026-12-22 09:05:00",
				"location_text": "Memphis, TN",
			}
		).insert(ignore_permissions=True)
		(status,) = self.out("214")
		self.assertEqual(status.status, "Error")
		self.assertFalse(status.raw)

	def test_no_214_without_a_code_or_when_the_partner_doesnt_want_them(self):
		frappe.get_doc(
			{
				"doctype": "Load Event",
				"load_order": self.load,
				"event_type": "Note",
				"event_time": "2026-12-22 08:05:00",
				"location_text": "Memphis, TN",
			}
		).insert(ignore_permissions=True)
		self.assertFalse(self.out("214"))
		frappe.db.set_value("EDI Partner", self.partner.name, "sends_214", 0)
		frappe.get_doc(
			{
				"doctype": "Load Event",
				"load_order": self.load,
				"event_type": "Check Call",
				"event_time": "2026-12-22 09:05:00",
				"location_text": "Memphis, TN",
			}
		).insert(ignore_permissions=True)
		self.assertFalse(self.out("214"))

	def test_a_submitted_invoice_queues_a_210(self):
		invoice = frappe._dict(
			name="_TEST-SINV-EDI",
			vecto_load_order=self.load,
			posting_date="2027-01-25",
			grand_total=2512.5,
			currency="USD",
			customer=self.shipper,
			customer_name=SHIPPER,
			items=[frappe._dict(description="Line haul", item_name="Freight", amount=2512.5)],
		)
		# A real Sales Invoice needs the whole ERPNext setup; the 210 itself is what's checked here.
		with patch.object(edi, "_outbound") as outbound:
			edi._queue_210(invoice)
		(partner, set_id, body), links = outbound.call_args
		self.assertEqual((partner.name, set_id), (self.partner.name, "210"))
		self.assertEqual(links["sales_invoice"], "_TEST-SINV-EDI")
		raw = "".join(x12.segment(*seg) for seg in body)
		self.assertIn("B3**_TEST-SINV-EDI*NG-4471*PP**20270125*251250", raw)
		self.assertIn("C3*USD~", raw)
		self.assertIn("L1*1***251250", raw)
		frappe.db.set_value("EDI Partner", self.partner.name, "sends_210", 0)
		with patch.object(edi, "_outbound") as outbound:
			edi._queue_210(invoice)
		outbound.assert_not_called()


class TestConnectorAndPermissions(EDICase):
	def setUp(self):
		super().setUp()
		self.connector = user_with("EDI Connector")
		self.dispatcher = user_with("Dispatcher")

	def test_the_connector_posts_and_works_the_outbox_only(self):
		out = self.receive(tender(), user=self.connector)
		self.assertTrue(out["ok"], out["errors"])
		frappe.set_user(self.connector)
		box = edi.outbox()["messages"]
		self.assertEqual([m["x12_set"] for m in box], ["997"])
		self.assertEqual(
			codes(edi.respond(out["messages"][0]["name"], accept=True, dry_run=True)), ["NOT_PERMITTED"]
		)
		failed = edi.mark_failed(box[0]["name"], error="Partner offline", dry_run=False)
		self.assertEqual(failed["message"]["status"], "Queued")
		self.assertEqual(frappe.db.get_value("EDI Message", box[0]["name"], "attempts"), 1)
		self.assertTrue(edi.mark_sent(box[0]["name"], dry_run=False)["ok"])
		again = edi.mark_sent(box[0]["name"], dry_run=False)
		self.assertTrue(again["ok"])
		self.assertEqual(again["preview"]["changes"], [])
		frappe.set_user("Administrator")
		self.assertEqual(
			frappe.db.get_value("EDI Message", out["messages"][0]["name"], "ack_status"), "997 sent"
		)

	def test_reprocess_checks_the_users_permission_on_the_message(self):
		bad = self.receive(tender(zip2="3811", isa=8100))["messages"][0]["name"]
		other = frappe.get_doc(
			{
				"doctype": "EDI Partner",
				"partner_name": "_Test Other EDI",
				"shipper": self.shipper,
				"isa_qualifier": "ZZ",
				"isa_id": "OTHERPARTNER",
				"is_active": 0,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": self.dispatcher,
				"allow": "EDI Partner",
				"for_value": other.name,
			}
		).insert(ignore_permissions=True)
		frappe.set_user(self.dispatcher)
		try:
			self.assertEqual(codes(edi.reprocess(bad, dry_run=True)), ["NOT_PERMITTED"])
		finally:
			frappe.set_user("Administrator")

	def test_the_audit_keeps_no_x12(self):
		from vecto.api import edi as api
		from vecto.mcp import registry

		raw = tender(isa=8200)
		with patch.object(registry, "_audit") as audit:
			api.receive(raw=raw, dry_run=True)
			api.receive(raw=raw, dry_run=False, idempotency_key="edi-audit-8200")
			name = frappe.get_all("EDI Message", filters={"isa_control": "000008200"}, pluck="name", limit=1)[
				0
			]
			api.get(name)
		for call in audit.call_args_list:
			row = call.args[0]
			self.assertNotIn("ISA*", row["args"] + (row["result_summary"] or ""))
			self.assertNotIn("NG-4471", row["args"])

	def test_a_tender_without_a_route_is_a_problem_but_a_cancel_needs_none(self):
		def read(raw):
			return s204.read(x12.parse(raw).groups[0].transactions[0])["problems"]

		def no_stops(raw):
			body = raw.split("~")
			kept, skip = [], False
			for seg in body:
				tag = seg.strip().split("*")[0]
				if tag == "S5":
					skip = True
				elif tag in ("L3", "SE"):
					skip = False
				if not skip:
					kept.append(seg)
			return "~".join(kept)

		def recount(raw):
			segs = [x for x in raw.split("~") if x.strip()]
			st = next(i for i, x in enumerate(segs) if x.strip().startswith("ST*"))
			se = next(i for i, x in enumerate(segs) if x.strip().startswith("SE*"))
			parts = segs[se].strip().split("*")
			parts[1] = str(se - st + 1)
			segs[se] = "*".join(parts)
			return "~".join(segs) + "~"

		empty = recount(no_stops(tender()))
		self.assertTrue(any("one pickup and one delivery" in p["message"] for p in read(empty)), read(empty))
		cancel = recount(no_stops(tender(purpose="01")))
		self.assertFalse(any("one pickup and one delivery" in p["message"] for p in read(cancel)))

	def test_a_number_that_isnt_one_is_a_problem(self):
		raw = re.sub(r"S5\*2\*(\w+)\*[\d.]+\*", r"S5*2*\1*12X*", tender(), count=1)
		self.assertIn("12X", raw)
		data = s204.read(x12.parse(raw).groups[0].transactions[0])
		self.assertTrue(any("isn't a number" in p["message"] for p in data["problems"]), data["problems"])

	def test_one_active_partner_per_isa_id_in_the_database(self):
		other = frappe.get_doc(
			{
				"doctype": "EDI Partner",
				"partner_name": "_Test Twin EDI",
				"shipper": self.shipper,
				"isa_qualifier": "ZZ",
				"isa_id": "TWINID",
				"is_active": 0,
			}
		).insert(ignore_permissions=True)
		# The check in validate is skipped here on purpose: the key alone must refuse a second active one.
		with self.assertRaises(Exception) as caught:
			frappe.db.set_value(
				"EDI Partner", other.name, {"isa_id": "NORTHGATEFDS", "identity_key": "ZZ:NORTHGATEFDS"}
			)
		self.assertTrue(frappe.db.is_unique_key_violation(caught.exception))

	def test_a_claim_hands_each_message_to_one_connector(self):
		self.receive(tender())
		frappe.set_user(self.connector)
		first = edi.outbox(dry_run=False)
		self.assertEqual([m["x12_set"] for m in first["messages"]], ["997"])
		self.assertTrue(first["lease"])
		self.assertEqual(edi.outbox(dry_run=False)["messages"], [])  # a second poll gets nothing
		self.assertEqual(edi.outbox(dry_run=True)["messages"], [])
		name = first["messages"][0]["name"]
		late = edi.mark_failed(name, error="Partner offline", dry_run=False)
		self.assertEqual(codes(late), ["LEASE_TAKEN"])  # only the claim's own poll reports it
		self.assertEqual(codes(edi.mark_sent(name, lease="someone-else", dry_run=True)), ["LEASE_TAKEN"])
		edi.mark_failed(name, error="Partner offline", lease=first["lease"], dry_run=False)
		self.assertEqual(edi.outbox(dry_run=False)["messages"], [])  # it waits before the next try
		frappe.db.set_value("EDI Message", name, "leased_until", "2000-01-01 00:00:00", update_modified=False)
		self.assertEqual(len(edi.outbox(dry_run=False)["messages"]), 1)

	def test_the_outbox_gives_the_envelopes_own_recipient(self):
		self.receive(tender())
		frappe.db.set_value("EDI Partner", self.partner.name, "isa_id", "NEWID")
		(message,) = edi.outbox(dry_run=True)["messages"]
		self.assertEqual((message["isa_qualifier"], message["isa_id"]), ("ZZ", "NORTHGATEFDS"))

	def test_search_pages_sorts_and_finds_a_partner_by_name(self):
		self.receive(tender(isa=8500, shipment="NG-8500"))
		self.receive(tender(isa=8501, shipment="NG-8501"))
		# The shared list's contract: a total, a cursor and a sort.
		first = edi.search(view="all", limit=1, sort=[{"field": "message_number", "dir": "asc"}])
		self.assertEqual(len(first["items"]), 1)
		self.assertGreaterEqual(first["total"], 1)
		if first["has_more"]:
			second = edi.search(
				view="all",
				limit=1,
				cursor=first["next_cursor"],
				sort=[{"field": "message_number", "dir": "asc"}],
			)
			self.assertLess(first["items"][0]["message_number"], second["items"][0]["message_number"])
		with self.assertRaises(frappe.ValidationError):
			edi.search(view="all", sort=[{"field": "raw"}])
		for bad in (["status"], {"field": "status"}):
			with self.assertRaises(frappe.ValidationError):
				edi.search(view="all", sort=bad)
		# Partner sorts by the name the list shows, not the partner's ID.
		other = frappe.get_doc(
			{
				"doctype": "EDI Partner",
				"partner_name": "_Test Aardvark Foods EDI",
				"shipper": self.shipper,
				"isa_qualifier": "ZZ",
				"isa_id": "AARDVARKEDI",
				"gs_id": "AARDVARKEDI",
			}
		).insert(ignore_permissions=True)
		# Made after Northgate, so its ID sorts after it; its name sorts first.
		self.assertGreater(other.name, self.partner.name)
		newest = edi.search(view="all", query="NG-8501")["items"][0]
		frappe.db.set_value("EDI Message", newest["name"], "partner", other.name, update_modified=False)
		# "Test" finds both test partners by name and leaves the site's other partners out.
		rows = edi.search(view="all", query="Test", sort=[{"field": "partner", "dir": "asc"}], limit=50)[
			"items"
		]
		names = [r["partner_name"] for r in rows]
		self.assertEqual(names[0], "_Test Aardvark Foods EDI")
		self.assertEqual(set(names[1:]), {"_Test Northgate EDI"})
		named = edi.search(view="all", query="Northgate")
		self.assertTrue(named["items"])

	def test_a_dispatcher_answers_but_cant_post_or_manage_partners(self):
		frappe.set_user(self.dispatcher)
		self.assertEqual(codes(edi.receive(tender(), dry_run=True)), ["NOT_PERMITTED"])
		self.assertEqual(
			codes(edi.partner_save(None, {"partner_name": "x"}, dry_run=True)), ["NOT_PERMITTED"]
		)
		self.assertTrue(edi.search(view="all")["items"] is not None)
		self.assertEqual(codes(edi.outbox(dry_run=True)), ["NOT_PERMITTED"])

	def test_a_website_user_reads_nothing(self):
		frappe.set_user(website_user())
		with self.assertRaises(frappe.PermissionError):
			edi.search(view="all")

	def test_messages_change_only_through_edi(self):
		name = self.receive(tender())["messages"][0]["name"]
		doc = frappe.get_doc("EDI Message", name)
		doc.status = "Parsed"
		with self.assertRaises(frappe.PermissionError):
			doc.save(ignore_permissions=True)

	def test_partners_are_unique_per_isa_id(self):
		dry = edi.partner_save(
			None,
			{
				"partner_name": "_Test Copy EDI",
				"shipper": self.shipper,
				"isa_qualifier": "zz",
				"isa_id": "northgatefds",
			},
			dry_run=True,
		)
		self.assertEqual(codes(dry), ["VALIDATION"])
		ok = edi.partner_save(
			None,
			{
				"partner_name": "_Test Metro EDI",
				"shipper": self.shipper,
				"isa_qualifier": "02",
				"isa_id": "metrobev",
			},
			dry_run=False,
		)
		self.assertTrue(ok["ok"], ok["errors"])
		self.assertEqual(ok["partner"]["isa_id"], "METROBEV")
