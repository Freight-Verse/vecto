# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Claims (brief 0044): amounts, deadlines, the rules before and after filing, filing by email, payments, the
decision, every door and permissions."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, nowdate

from vecto.services import claim_status, claims
from vecto.services.status import default_status as load_status
from vecto.tests.test_load_lifecycle import make_load
from vecto.tests.test_quote import blank_pdf
from vecto.tests.test_roles import user_with
from vecto.tests.test_spa_page import website_user

LINES = [
	{
		"kind": "Product",
		"description": "4 pallets x 180 cases",
		"amount": 4816.80,
		"source": "Invoice INV-55120",
	},
	{
		"kind": "Salvage",
		"description": "Salvage of refused pallets",
		"amount": 600,
		"source": "Salvage quote",
	},
	{"kind": "Freight", "description": "Freight on the damaged part", "amount": 120, "claimed": 0},
]


def codes(result: dict) -> list[str]:
	return [e["code"] for e in result["errors"]]


class ClaimCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("claims_test")
		self.carrier = frappe.get_doc(
			{
				"doctype": "Carrier",
				"carrier_name": "_Test Carrier CL",
				"status": "Active",
				"email": "claims@carrier.example",
				"cargo_insurance_amount": 100000,
			}
		).insert(ignore_permissions=True)
		self.load = self.make_load()
		self.other = frappe.get_doc(
			{"doctype": "Carrier", "carrier_name": "_Test Carrier CL 2", "status": "Active"}
		).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="claims_test")
		for role in ("Claims Manager", "Dispatcher", "TMS Finance", "Tracking Rep"):
			frappe.clear_cache(user=user_with(role))

	def make_load(self, category="Delivered", delivered="2026-03-31", currency="USD"):
		doc = make_load()
		frappe.db.set_value(
			"Load Order",
			doc.name,
			{
				"status": load_status(category),
				"assigned_carrier": self.carrier.name,
				"delivery_date": delivered,
				"currency": currency,
			},
		)
		return frappe.get_doc("Load Order", doc.name)

	def open(self, lines=LINES, **values):
		out = claims.save(
			None, {"load": self.load.name, "claim_type": "Damage", "lines": lines, **values}, dry_run=False
		)
		self.assertTrue(out["ok"], out["errors"])
		return out["claim"]

	def doc(self, claim):
		return frappe.get_doc("Claim", claim["name"])


class TestClaims(ClaimCase):
	def test_opening_takes_the_load_and_works_out_the_amounts(self):
		c = self.open()
		self.assertRegex(c["claim_number"], r"^CL-\d{4}$")
		self.assertEqual(c["status_category"], "Collecting Evidence")
		self.assertEqual(
			(c["carrier"], c["shipper"], c["currency"]), (self.carrier.name, self.load.shipper, "USD")
		)
		self.assertEqual((c["responsible_party"], c["responsible_carrier"]), ("Carrier", self.carrier.name))
		self.assertEqual(c["file_to"], "claims@carrier.example")
		# Freight isn't claimed here; salvage comes off.
		self.assertEqual(
			(c["claimed_amount"], c["salvage_amount"], c["freight_amount"], c["net_claim"]),
			(4816.8, 600, 0, 4216.8),
		)
		self.assertEqual(c["insurance_limit"], 100000)
		self.assertFalse(c["over_insurance"])
		self.assertEqual(c["deadlines"]["file_by"], "2026-12-31")  # 9 months after delivery, at a month end
		self.assertEqual(c["next_deadline"], "2026-12-31")
		self.assertEqual(c["actions"], ["save", "file"])

	def test_a_dry_run_writes_nothing(self):
		before = frappe.db.count("Claim")
		out = claims.save(None, {"load": self.load.name, "lines": LINES}, dry_run=True)
		self.assertTrue(out["ok"])
		self.assertIsNone(out["claim"]["claim_number"])
		self.assertEqual(frappe.db.count("Claim"), before)

	def test_a_claim_needs_cargo_that_moved(self):
		self.load = self.make_load("Covered")
		out = claims.save(None, {"load": self.load.name}, dry_run=True)
		self.assertEqual(codes(out), ["VALIDATION"])
		self.assertEqual(codes(claims.save(None, {"load": "nope"}, dry_run=True)), ["NOT_FOUND"])

	def test_bad_values_are_refused_by_field(self):
		out = claims.save(
			None,
			{
				"load": self.load.name,
				"claim_type": "Theft",
				"lines": [{"description": "", "amount": -1}],
				"x": 1,
			},
			dry_run=True,
		)
		self.assertEqual(sorted(codes(out)), ["INVALID", "INVALID", "INVALID", "UNKNOWN_FIELD"])

	def test_above_the_cargo_insurance_is_a_warning(self):
		big = [{"kind": "Product", "description": "All", "amount": 150000}]
		with patch("vecto.services.rate_sheet.company_currency", return_value="USD"):
			out = claims.save(None, {"load": self.load.name, "lines": big}, dry_run=True)
			self.assertTrue(out["ok"])
			self.assertEqual(len(out["warnings"]), 1)
			self.assertEqual(out["claim"]["insurance_currency"], "USD")
			# A claim in another currency isn't compared: Vecto never converts.
			self.load = self.make_load(currency="EUR")
			out = claims.save(None, {"load": self.load.name, "lines": big}, dry_run=True)
			self.assertEqual(out["warnings"], [])
			self.assertFalse(out["claim"]["over_insurance"])

	def test_the_insurance_limit_needs_carrier_read(self):
		c = self.open()
		user = user_with("Claims Manager")
		frappe.get_doc(
			{"doctype": "User Permission", "user": user, "allow": "Carrier", "for_value": self.other.name}
		).insert(ignore_permissions=True)
		try:
			frappe.set_user(user)
			got = claims.shape(self.doc(c))
			self.assertIsNone(got["insurance_limit"])
			self.assertFalse(got["over_insurance"])
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("User Permission", {"user": user})

	def test_the_print_format_renders_without_the_service(self):
		import json
		import os

		c = self.open()
		# The shipped template, with only `doc`, as Frappe's Print view renders it.
		path = os.path.join(
			os.path.dirname(claims.__file__), "..", "vecto_claims/print_format/claim/claim.json"
		)
		with open(path) as f:
			html = json.load(f)["html"]
		page = frappe.render_template(html, {"doc": self.doc(c)})
		self.assertIn(c["claim_number"], page)
		self.assertIn(self.load.load_number, page)
		# The format migrate stored renders too (frappe.get_print needs built assets, which CI doesn't have).
		stored = frappe.db.get_value("Print Format", "Claim", "html")
		self.assertIn(c["claim_number"], frappe.render_template(stored, {"doc": self.doc(c)}))
		# A load still on its way shows its delivery as due, not done.
		frappe.db.set_value("Load Order", self.load.name, "delivery_date", "2027-01-15")
		moving = frappe.get_all("Load Status", filters={"category": "In Transit"}, pluck="name", limit=1)[0]
		frappe.db.set_value("Load Order", self.load.name, "status", moving)
		page = frappe.render_template(html, {"doc": self.doc(c)})
		self.assertIn("Delivery Due", page)
		self.assertNotIn(">Delivered<", page)

	def test_who_pays_only_names_a_carrier_when_the_carrier_is_responsible(self):
		c = self.open()
		out = claims.save(
			c["name"], {"responsible_party": "Shipper", "why": "Shipper load and count"}, dry_run=False
		)
		self.assertTrue(out["ok"], out["errors"])
		self.assertIsNone(out["claim"]["responsible_carrier"])

	def test_record_changed_and_no_change(self):
		c = self.open()
		self.assertEqual(
			codes(claims.save(c["name"], {"notes": "x"}, modified="2020-01-01 00:00:00", dry_run=True)),
			["RECORD_CHANGED"],
		)
		self.assertEqual(codes(claims.save(c["name"], {"claim_type": "Damage"}, dry_run=True)), ["NO_CHANGE"])

	def test_a_deadline_refresh_reads_each_claim_again(self):
		c = self.open()
		stale = frappe.get_all(
			"Claim",
			filters={"name": c["name"]},
			fields=["name", "load", "status", "filed_on", "acknowledged_on", "decided_on", "next_deadline"],
		)
		stale[0].next_deadline = None  # as listed before a settings change moved it
		# Settled after the refresh listed it: the locked read sees that and leaves no deadline.
		frappe.db.set_value(
			"Claim", c["name"], {"status": claims.default_status("Settled"), "next_deadline": None}
		)
		real = frappe.get_all
		calls = iter([stale])

		def listed(doctype, *a, **kw):
			return next(calls) if doctype == "Claim" else real(doctype, *a, **kw)

		with patch("vecto.services.claims.frappe.get_all", side_effect=listed):
			claims.refresh_deadlines(self.load.name)
		self.assertIsNone(frappe.db.get_value("Claim", c["name"], "next_deadline"))

	def test_deadlines_follow_the_settings_and_the_delivery_date(self):
		c = self.open()
		frappe.db.set_single_value("TMS Settings", "claim_file_within_months", 9)
		settings = frappe.get_single("TMS Settings")
		settings.claim_file_within_months = 6
		settings.save(ignore_permissions=True)
		self.assertEqual(str(self.doc(c).next_deadline), "2026-09-30")
		# A Delivered load's dates are locked in Vecto; the hook runs on whichever save changes it.
		frappe.db.set_value("Load Order", self.load.name, "delivery_date", "2026-04-10")
		self.assertEqual(claims.refresh_deadlines(self.load.name), 1)
		self.assertEqual(str(self.doc(c).next_deadline), "2026-10-10")

	def test_a_turned_off_status_isnt_picked_but_claims_keep_it(self):
		c = self.open()
		review = claims.default_status("Under Review")
		extra = frappe.get_doc(
			{
				"doctype": "Claim Status",
				"status_name": "_Waiting CL",
				"category": "Under Review",
				"is_active": 0,
			}
		).insert(ignore_permissions=True)
		self.assertEqual(codes(claims.save(c["name"], {"status": extra.name}, dry_run=True)), ["VALIDATION"])
		self.assertTrue(claims.save(c["name"], {"status": review}, dry_run=False)["ok"])

	def test_a_desk_save_of_settings_keeps_the_claim_periods_in_range(self):
		settings = frappe.get_single("TMS Settings")
		settings.claim_acknowledge_within_days = 0
		with self.assertRaises(claims.ClaimError):
			settings.save(ignore_permissions=True)

	def test_the_status_moves_only_between_the_before_filing_statuses_on_save(self):
		c = self.open()
		review = claims.default_status("Under Review")
		self.assertTrue(claims.save(c["name"], {"status": review}, dry_run=False)["ok"])
		self.assertEqual(
			codes(claims.save(c["name"], {"status": claims.default_status("Settled")}, dry_run=True)),
			["INVALID"],
		)


class TestFiling(ClaimCase):
	def setUp(self):
		super().setUp()
		patch("vecto.services.claims._outgoing_account", return_value=True).start()
		self.sent = patch("frappe.core.doctype.communication.email.make", return_value={"name": "COMM-1"})
		self.make = self.sent.start()
		patch("vecto.services.claims._pdf", return_value=blank_pdf()).start()  # no PDF renderer in tests
		self.queued = patch("vecto.services.claims._queued", return_value=True)
		self.queued.start()

	def tearDown(self):
		patch.stopall()
		super().tearDown()

	def file(self, name, **kw):
		shown = claims.file(name, dry_run=True, **kw)
		self.assertTrue(shown["ok"], shown["errors"])
		return claims.file(name, confirm=shown["confirm"], dry_run=False, **kw)

	def photo(self, claim, name="bol.txt"):
		return frappe.get_doc(
			{
				"doctype": "File",
				"file_name": name,
				"attached_to_doctype": "Claim",
				"attached_to_name": claim["name"],
				"content": b"BOL 448120",
				"is_private": 1,
			}
		).insert(ignore_permissions=True)

	def test_file_emails_the_form_and_attachments_and_only_then_files(self):
		c = self.open()
		photo = self.photo(c)
		shown = claims.file(c["name"], attachments=[photo.name], dry_run=True)
		self.assertEqual(shown["email"]["to"], "claims@carrier.example")
		self.assertEqual(shown["email"]["attachments"], [f"{c['claim_number']}.pdf", photo.file_name])
		self.make.assert_not_called()
		self.assertEqual(self.doc(c).filed_on, None)
		out = claims.file(c["name"], attachments=[photo.name], confirm=shown["confirm"], dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		self.make.assert_called_once()
		self.assertEqual(self.make.call_args.kwargs["recipients"], "claims@carrier.example")
		self.assertEqual(len(self.make.call_args.kwargs["attachments"]), 2)
		form = self.make.call_args.kwargs["attachments"][0]
		self.assertEqual(
			form["fname"], f"{c['claim_number']}.pdf"
		)  # on the email, not one of the claim's files
		self.assertEqual([f["name"] for f in claims.claim_files(c["name"])], [photo.name])
		claim = out["claim"]
		self.assertEqual(claim["status_category"], "Filed")
		today = getdate(nowdate())
		self.assertEqual(claim["deadlines"]["acknowledge_by"], str(add_days(today, 30)))
		self.assertEqual(claim["next_deadline"], str(add_days(today, 30)))
		self.assertEqual(claim["actions"], ["save", "record_payment", "settle", "deny"])
		self.assertEqual([p["done"] for p in claim["progress"]], [True, True, True, False, False])

	def test_a_failed_send_leaves_the_claim_unfiled(self):
		c = self.open()
		self.make.side_effect = frappe.ValidationError("SMTP down")
		out = self.file(c["name"])
		self.assertEqual(codes(out), ["VALIDATION"])
		self.assertEqual(claims.category_of(self.doc(c).status), "Collecting Evidence")

	def test_filing_without_attachments_doesnt_count_as_evidence(self):
		c = self.open()
		claim = self.file(c["name"])["claim"]
		self.assertEqual([p["done"] for p in claim["progress"]][:3], [True, False, True])
		self.assertEqual(claim["attachments"], [])

	def test_the_next_deadline_is_the_earliest_carrier_answer_due(self):
		c = self.open()
		frappe.db.set_single_value(
			"TMS Settings", "claim_decide_within_days", 15
		)  # shorter than acknowledging
		claim = self.file(c["name"])["claim"]
		self.assertEqual(claim["next_deadline"], str(add_days(getdate(nowdate()), 15)))

	def test_an_email_that_wasnt_queued_leaves_the_claim_unfiled(self):
		c = self.open()
		with patch("vecto.services.claims._queued", return_value=False):
			out = self.file(c["name"])
		self.assertEqual(codes(out), ["VALIDATION"])
		self.assertEqual(claims.category_of(self.doc(c).status), "Collecting Evidence")
		self.assertIsNone(self.doc(c).filed_on)

	def test_the_carrier_left_out_of_the_email_leaves_the_claim_unfiled(self):
		c = self.open()
		self.make.return_value = {"name": "COMM-1", "emails_not_sent_to": "Claims@Carrier.example"}
		self.assertEqual(codes(self.file(c["name"])), ["VALIDATION"])
		self.assertIsNone(self.doc(c).filed_on)
		for two in ("a@carrier.example, b@carrier.example", "a@carrier.example;b@carrier.example"):
			self.assertEqual(codes(claims.save(c["name"], {"file_to": two}, dry_run=True)), ["VALIDATION"])

	def test_queued_reads_the_email_queue(self):
		self.queued.stop()
		self.assertFalse(claims._queued(None))
		self.assertFalse(claims._queued("no such communication"))
		self.queued.start()

	def test_a_replaced_attachment_needs_a_new_preview(self):
		c = self.open()
		photo = self.photo(c)
		shown = claims.file(c["name"], attachments=[photo.name], dry_run=True)
		frappe.db.set_value("File", photo.name, "content_hash", "another")  # replaced in place
		out = claims.file(c["name"], attachments=[photo.name], confirm=shown["confirm"], dry_run=False)
		self.assertEqual(codes(out), ["PREVIEW_CHANGED"])
		shown = claims.file(c["name"], attachments=[photo.name], dry_run=True)
		frappe.db.set_value("File", photo.name, "file_url", "https://example.com/other.txt")  # a link moved
		out = claims.file(c["name"], attachments=[photo.name], confirm=shown["confirm"], dry_run=False)
		self.assertEqual(codes(out), ["PREVIEW_CHANGED"])
		self.make.assert_not_called()

	def test_file_needs_a_preview_that_still_holds(self):
		c = self.open()
		shown = claims.file(c["name"], dry_run=True)
		claims.save(c["name"], {"lines": LINES[:1]}, dry_run=False)
		out = claims.file(c["name"], confirm=shown["confirm"], dry_run=False)
		self.assertEqual(codes(out), ["PREVIEW_CHANGED"])
		self.make.assert_not_called()

	def test_another_responsible_party_needs_a_why_before_filing(self):
		c = self.open(responsible_party="Shipper")
		self.assertEqual(codes(claims.file(c["name"], dry_run=True)), ["NO_WHY"])
		claims.save(c["name"], {"why": "Shipper load and count"}, dry_run=False)
		self.assertTrue(claims.file(c["name"], dry_run=True)["ok"])

	def test_file_refusals(self):
		c = self.open(lines=[])
		self.assertEqual(codes(claims.file(c["name"], dry_run=True)), ["NO_AMOUNT"])
		c = self.open(file_to="")
		frappe.db.set_value("Claim", c["name"], "file_to", None)
		self.assertEqual(codes(claims.file(c["name"], dry_run=True)), ["NO_RECIPIENT"])
		c = self.open()
		self.assertEqual(
			codes(claims.file(c["name"], attachments=["nope"], dry_run=True)), ["BAD_ATTACHMENT"]
		)
		with patch("vecto.services.claims._outgoing_account", return_value=False):
			self.assertEqual(codes(claims.file(c["name"], dry_run=True)), ["NO_EMAIL_ACCOUNT"])
		self.assertTrue(self.file(c["name"])["ok"])
		self.assertEqual(codes(claims.file(c["name"], dry_run=True)), ["NOT_FILEABLE"])

	def test_after_filing_lines_and_details_stay_and_dates_change(self):
		c = self.open()
		self.file(c["name"])
		self.assertEqual(codes(claims.save(c["name"], {"lines": []}, dry_run=True)), ["NOT_EDITABLE"])
		self.assertEqual(codes(claims.save(c["name"], {"why": "x"}, dry_run=True)), ["NOT_EDITABLE"])
		out = claims.save(c["name"], {"acknowledged_on": nowdate()}, dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		today = getdate(nowdate())
		self.assertEqual(out["claim"]["next_deadline"], str(add_days(today, 120)))
		self.assertEqual(
			codes(claims.save(c["name"], {"acknowledged_on": "0000-00-00"}, dry_run=True)), ["VALIDATION"]
		)
		later = add_days(today, 3)
		self.assertEqual(
			codes(claims.save(c["name"], {"decided_on": str(later)}, dry_run=True)), ["VALIDATION"]
		)
		before = add_days(today, -5)
		self.assertEqual(
			codes(claims.save(c["name"], {"decided_on": str(before)}, dry_run=True)), ["VALIDATION"]
		)

	def test_payments_settle_deny_and_reopen(self):
		c = self.open()
		self.assertEqual(codes(claims.record_payment(c["name"], amount=10, dry_run=True)), ["NOT_FILED"])
		self.file(c["name"])
		self.assertEqual(codes(claims.record_payment(c["name"], amount=0, dry_run=True)), ["INVALID"])
		self.assertEqual(
			codes(
				claims.record_payment(c["name"], amount=5, paid_on=str(add_days(nowdate(), 1)), dry_run=True)
			),
			["INVALID"],
		)
		for bad in ("0000-00-00", "not a date"):
			self.assertEqual(
				codes(claims.record_payment(c["name"], amount=5, paid_on=bad, dry_run=True)), ["INVALID"]
			)
		out = claims.record_payment(c["name"], amount=4000, reference="CHK 1", dry_run=False)
		self.assertTrue(out["ok"], out["errors"])
		self.assertEqual(out["claim"]["paid_amount"], 4000)
		over = claims.record_payment(c["name"], amount=500, payer="Insurer", dry_run=True)
		self.assertEqual(len(over["warnings"]), 1)
		settled = claims.settle(c["name"], dry_run=False)
		self.assertTrue(settled["ok"])
		self.assertEqual(len(settled["warnings"]), 1)  # paid less than the net claim
		self.assertEqual(settled["claim"]["status_category"], "Settled")
		self.assertIsNone(settled["claim"]["next_deadline"])
		self.assertEqual(settled["claim"]["actions"], [])

		d = self.open()
		self.file(d["name"])
		self.assertEqual(codes(claims.deny(d["name"], reason=" ", dry_run=True)), ["NO_REASON"])
		denied = claims.deny(d["name"], reason="Shipper load and count", dry_run=False)
		self.assertEqual(denied["claim"]["status_category"], "Denied")
		self.assertEqual(denied["claim"]["actions"], ["reopen"])
		self.assertEqual(codes(claims.reopen(c["name"], dry_run=True)), ["NOT_DENIED"])
		back = claims.reopen(d["name"], dry_run=False)
		self.assertEqual(back["claim"]["status_category"], "Under Review")
		self.assertIsNone(back["claim"]["filed_on"])
		self.assertEqual(back["claim"]["next_deadline"], "2026-12-31")


class TestEveryDoor(ClaimCase):
	def test_a_plain_save_keeps_service_owned_fields(self):
		c = self.open()
		doc = self.doc(c)
		doc.what_happened = "Edited in Desk"
		doc.save()
		doc.reload()
		doc.filed_on = "2026-05-01 10:00:00"
		with self.assertRaises(claims.ClaimError):
			doc.save()
		doc.reload()
		doc.status = claims.default_status("Filed")
		with self.assertRaises(claims.ClaimError):
			doc.save()
		doc.reload()
		doc.append("payments", {"paid_on": nowdate(), "amount": 10, "payer": "Carrier"})
		with self.assertRaises(claims.ClaimError):
			doc.save()

	def test_a_plain_save_after_filing_refuses_lines(self):
		c = self.open()
		frappe.db.set_value("Claim", c["name"], "status", claims.default_status("Filed"))
		doc = self.doc(c)
		doc.lines[0].amount = 1
		with self.assertRaises(claims.ClaimError):
			doc.save()
		doc.reload()
		doc.acknowledged_on = nowdate()
		doc.save()  # the carrier's dates may change after filing

	def test_a_plain_insert_starts_before_filing_with_the_loads_values(self):
		doc = frappe.get_doc(
			{
				"doctype": "Claim",
				"load": self.load.name,
				"claim_type": "Loss",
				"carrier": self.other.name,
				"filed_on": "2026-05-01 10:00:00",
				"payments": [{"paid_on": nowdate(), "amount": 10, "payer": "Carrier"}],
				"lines": [{"kind": "Product", "description": "All", "amount": 100}],
			}
		).insert()
		self.assertEqual(claims.category_of(doc.status), "Collecting Evidence")
		self.assertEqual(doc.carrier, self.carrier.name)
		self.assertIsNone(doc.filed_on)
		self.assertEqual(doc.payments, [])
		self.assertEqual(doc.net_claim, 100)
		with self.assertRaises(claims.ClaimError):
			frappe.get_doc(
				{"doctype": "Claim", "load": self.load.name, "status": claims.default_status("Filed")}
			).insert()


class TestPermissions(ClaimCase):
	def test_who_may_do_what(self):
		c = self.open()
		frappe.set_user(user_with("Dispatcher"))  # opens and reads, doesn't change or file
		self.assertTrue(claims.save(None, {"load": self.load.name}, dry_run=True)["ok"])
		self.assertEqual(claims.get(c["name"])["actions"], [])
		self.assertEqual(codes(claims.save(c["name"], {"notes": "x"}, dry_run=True)), ["NOT_PERMITTED"])
		self.assertEqual(codes(claims.file(c["name"], dry_run=True)), ["NOT_PERMITTED"])
		frappe.set_user(user_with("TMS Finance"))  # reads only
		self.assertEqual(claims.get(c["name"])["claim_number"], c["claim_number"])
		self.assertEqual(codes(claims.save(None, {"load": self.load.name}, dry_run=True)), ["NOT_PERMITTED"])
		frappe.set_user(user_with("Claims Manager"))
		self.assertEqual(claims.get(c["name"])["actions"], ["save", "file"])
		frappe.set_user(user_with("Tracking Rep"))
		with self.assertRaises(frappe.PermissionError):
			claims.get(c["name"])
		frappe.set_user("Administrator")
		web = website_user()
		# A share would give Frappe's own reads to them without a role: claims aren't shared with Website Users.
		with self.assertRaises(claims.ClaimError):
			frappe.share.add("Claim", c["name"], web, read=1, flags={"ignore_share_permission": True})
		with self.assertRaises(claims.ClaimError):
			frappe.share.add("Claim", c["name"], everyone=1, read=1, flags={"ignore_share_permission": True})
		frappe.share.add(
			"Claim", c["name"], user_with("Dispatcher"), read=1, flags={"ignore_share_permission": True}
		)
		frappe.set_user(web)
		with self.assertRaises(frappe.PermissionError):
			claims.search()
		with self.assertRaises(frappe.PermissionError):
			claims.get(c["name"])
		self.assertEqual(codes(claims.save(c["name"], {"notes": "x"}, dry_run=True)), ["NOT_PERMITTED"])
		with patch(
			"vecto.services.claims.frappe.has_permission", return_value=True
		):  # as if shared some other way
			with self.assertRaises(frappe.PermissionError):
				claims.get(c["name"])

	def test_a_claim_shared_for_writing_doesnt_make_a_dispatcher_a_claims_manager(self):
		c = self.open()
		user = user_with("Dispatcher")
		frappe.share.add("Claim", c["name"], user, write=1, flags={"ignore_share_permission": True})
		frappe.set_user(user)
		self.assertEqual(claims.get(c["name"])["actions"], [])
		self.assertEqual(codes(claims.file(c["name"], dry_run=True)), ["NOT_PERMITTED"])
		self.assertEqual(codes(claims.save(c["name"], {"notes": "x"}, dry_run=True)), ["NOT_PERMITTED"])

	def test_hidden_carriers_and_loads_stay_hidden(self):
		real = frappe.has_permission

		def no_carrier(doctype, *a, **kw):  # a user who may read the load but not its carrier
			return False if doctype == "Carrier" else real(doctype, *a, **kw)

		frappe.set_user(user_with("Dispatcher"))
		try:
			with patch("vecto.services.claims.frappe.has_permission", side_effect=no_carrier):
				out = claims.save(None, {"load": self.load.name}, dry_run=True)
			self.assertTrue(out["ok"], out["errors"])
			self.assertIsNone(out["claim"]["file_to"])  # the hidden carrier's email isn't copied
		finally:
			frappe.set_user("Administrator")
		c = self.open()
		user = user_with("Claims Manager")
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user,
				"allow": "Load Order",
				"for_value": self.make_load().name,
			}
		).insert(ignore_permissions=True)
		try:
			frappe.set_user(user)
			with patch("vecto.services.claims._outgoing_account", return_value=True):
				self.assertEqual(codes(claims.file(c["name"], dry_run=True)), ["NOT_PERMITTED"])
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("User Permission", {"user": user})

	def test_a_desk_edit_of_a_shared_claim_needs_a_claims_manager(self):
		c = self.open()
		user = user_with("Dispatcher")
		frappe.share.add("Claim", c["name"], user, write=1, flags={"ignore_share_permission": True})
		frappe.set_user(user)
		doc = frappe.get_doc("Claim", c["name"])
		doc.why = "Edited by a Dispatcher"
		with self.assertRaises(frappe.PermissionError):
			doc.save()

	def test_the_claim_form_leaves_out_records_the_reader_cant_open(self):
		import json
		import os

		c = self.open()
		path = os.path.join(
			os.path.dirname(claims.__file__), "..", "vecto_claims/print_format/claim/claim.json"
		)
		with open(path) as f:
			html = json.load(f)["html"]
		user = user_with("Claims Manager")
		frappe.get_doc(
			{"doctype": "User Permission", "user": user, "allow": "Carrier", "for_value": self.other.name}
		).insert(ignore_permissions=True)
		try:
			frappe.set_user(user)
			page = frappe.render_template(html, {"doc": self.doc(c)})
			self.assertNotIn("_Test Carrier CL<", page)
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("User Permission", {"user": user})

	def test_search_by_text_skips_records_the_reader_cant_open(self):
		c = self.open()
		real = frappe.has_permission

		def no_carriers(doctype, *a, **kw):
			return False if doctype == "Carrier" else real(doctype, *a, **kw)

		with patch("vecto.services.claims.frappe.has_permission", side_effect=no_carriers):
			found = claims.search(query=c["claim_number"])
		self.assertIn(c["name"], [i["name"] for i in found["items"]])

	def test_malformed_lines_are_invalid_not_a_crash(self):
		c = self.open()
		for lines in (["damaged pallet"], "damaged pallet", [{"description": "x", "amount": 1}, 5]):
			self.assertEqual(codes(claims.save(c["name"], {"lines": lines}, dry_run=True)), ["INVALID"])

	def test_search_orders_by_the_next_deadline_and_finds_by_text(self):
		late = self.open()
		self.load = self.make_load(delivered="2026-01-15")
		soon = self.open()
		got = claims.search(view="open")
		names = [i["name"] for i in got["items"]]
		self.assertLess(names.index(soon["name"]), names.index(late["name"]))
		listed = {i["name"] for i in claims.search(category="Collecting Evidence")["items"]}
		self.assertLessEqual({late["name"], soon["name"]}, listed)
		self.assertEqual(claims.search(category="Filed")["items"], [])
		found = claims.search(query=late["claim_number"])
		self.assertEqual([i["name"] for i in found["items"]], [late["name"]])
		self.assertEqual(found["items"][0]["carrier_title"], "_Test Carrier CL")


class TestClaimStatuses(ClaimCase):
	def test_statuses_list_counts_claims(self):
		self.open()
		got = claim_status.statuses()
		self.assertEqual(got["categories"], list(claims.CATEGORIES))
		first = next(s for s in got["statuses"] if s["category"] == "Collecting Evidence")
		self.assertGreaterEqual(first["claims"], 1)
		self.assertTrue(first["in_use"])

	def test_a_status_in_use_keeps_its_category(self):
		c = self.open()
		status = frappe.get_doc("Claim Status", self.doc(c).status)
		status.category = "Settled"
		status.is_default_for_category = 0
		with self.assertRaises(frappe.ValidationError):
			status.save()
