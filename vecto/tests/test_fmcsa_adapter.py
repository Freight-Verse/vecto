# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""FMCSA QCMobile adapter (brief 0027): mapping, retries and the key, against recorded answers. No network."""

import json
import os
from unittest.mock import MagicMock, patch

import requests
from frappe.tests.utils import FrappeTestCase

from vecto.exceptions import VectoError
from vecto.integrations.compliance import fmcsa
from vecto.integrations.compliance.base import normalize

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "fmcsa")
KEY = "_test-web-key-1234"
ROUTES = {
	"/carriers/99000001": "carrier_active.json",
	"/carriers/99000002": "carrier_out_of_service.json",
	"/carriers/99000003": "carrier_conditional.json",
	"/carriers/docket-number/9900001": "docket_one.json",
	"/carriers/docket-number/9900002": "docket_two.json",
}


def fixture(name: str) -> dict:
	with open(os.path.join(FIXTURES, name)) as f:
		return json.load(f)


def response(
	status: int = 200, body: dict | None = None, content_type: str = "application/json"
) -> MagicMock:
	r = MagicMock(status_code=status, headers={"Content-Type": content_type})
	r.json.return_value = body
	return r


def fake_get(url, params=None, **kwargs):
	"""QCMobile as recorded: a known path answers its fixture, any other one has no carrier."""
	assert params == {"webKey": KEY}, params
	name = ROUTES.get(url.removeprefix(fmcsa.BASE_URL))
	return response(200, fixture(name) if name else fixture("not_found.json"))


class TestFmcsaAdapter(FrappeTestCase):
	def lookup(self, id_type, value, get=fake_get):
		with patch.object(fmcsa.requests, "get", side_effect=get) as spy:
			found = fmcsa.FmcsaQcMobile(KEY, 5).lookup(id_type, value)
		return found, spy

	def test_an_authorised_carrier_in_vecto_values(self):
		(c,), spy = self.lookup("dot", "99000001")
		self.assertEqual(spy.call_args.args[0], fmcsa.BASE_URL + "/carriers/99000001")
		self.assertEqual(spy.call_args.kwargs["timeout"], 5)
		self.assertEqual(
			(c.dot_number, c.legal_name, c.dba_name, c.city, c.state, c.zip_code, c.phone),
			(
				"99000001",
				"Test Fixture Prairie Freight LLC",
				"Prairie Line",
				"Springfield",
				"IL",
				"62701",
				"(217) 555-0100",
			),
		)
		self.assertEqual((c.authority_status, c.safety_rating), ("Active", "Satisfactory"))
		self.assertEqual((c.allowed_to_operate, c.out_of_service, c.out_of_service_date), (True, False, None))
		self.assertEqual((c.bipd_on_file, c.cargo_on_file), (1000000, 100000))
		self.assertIsNone(c.mc_number)

	def test_out_of_service_and_not_allowed_to_operate(self):
		(c,), _spy = self.lookup("dot", "99000002")
		self.assertEqual((c.authority_status, c.safety_rating), ("Inactive", "Unsatisfactory"))
		self.assertEqual(
			(c.allowed_to_operate, c.out_of_service, c.out_of_service_date), (False, True, "2026-11-30")
		)
		self.assertEqual((c.bipd_on_file, c.cargo_on_file), (0, 0))

	def test_every_authority_and_safety_code(self):
		for common, contract, expected in (
			("A", "N", "Active"),
			("N", "A", "Active"),
			("I", "N", "Inactive"),
			("N", "N", "Inactive"),
			(None, None, "Inactive"),
		):
			c = fmcsa.to_carrier(
				{"dotNumber": 1, "commonAuthorityStatus": common, "contractAuthorityStatus": contract}
			)
			self.assertEqual(c.authority_status, expected, (common, contract))
		for code, expected in (
			("S", "Satisfactory"),
			("C", "Conditional"),
			("U", "Unsatisfactory"),
			("s", "Satisfactory"),
			(None, "Not Rated"),
			("", "Not Rated"),
			("X", "Not Rated"),
		):
			self.assertEqual(fmcsa.to_carrier({"dotNumber": 1, "safetyRating": code}).safety_rating, expected)
		for code, expected in (("Y", True), ("N", False), ("y", True), (None, None)):
			self.assertEqual(
				fmcsa.to_carrier({"dotNumber": 1, "allowedToOperate": code}).allowed_to_operate, expected
			)

	def test_mc_lookup_returns_every_carrier_on_the_docket(self):
		(one,), spy = self.lookup("mc", "MC-9900001")
		self.assertEqual(spy.call_args.args[0], fmcsa.BASE_URL + "/carriers/docket-number/9900001")
		self.assertEqual((one.dot_number, one.mc_number), ("99000001", "9900001"))
		two, _spy = self.lookup("mc", "9900002")
		self.assertEqual([c.dot_number for c in two], ["99000001", "99000003"])

	def test_no_carrier(self):
		self.assertEqual(self.lookup("dot", "99000999")[0], [])
		self.assertEqual(self.lookup("dot", "99000999", get=lambda *a, **k: response(404))[0], [])

	def test_identifiers(self):
		for value, digits in (
			("MC-012345", "12345"),
			("mc 12345", "12345"),
			("MC#12345", "12345"),
			(" 12345 ", "12345"),
		):
			self.assertEqual(normalize("mc", value), digits)
		self.assertEqual(normalize("dot", "USDOT 99000001"), "99000001")
		for id_type, value in (("dot", ""), ("dot", "12a4"), ("dot", "123456789"), ("vin", "1")):
			with self.assertRaises(VectoError) as e:
				normalize(id_type, value)
			self.assertEqual(e.exception.code, "INVALID_IDENTIFIER")

	def test_a_timeout_or_5xx_is_retried_once(self):
		flaky = [requests.Timeout(f"https://x/?webKey={KEY}"), response(200, fixture("carrier_active.json"))]
		(c,), spy = self.lookup("dot", "99000001", get=MagicMock(side_effect=flaky))
		self.assertEqual((spy.call_count, c.dot_number), (2, "99000001"))
		_found, spy = self.lookup(
			"dot",
			"99000001",
			get=MagicMock(side_effect=[response(503), response(200, fixture("not_found.json"))]),
		)
		self.assertEqual(spy.call_count, 2)

		for failures, message in (
			([requests.Timeout(f"https://x/?webKey={KEY}")] * 2, "didn't answer"),
			([requests.ConnectionError(f"https://x/?webKey={KEY}")] * 2, "didn't answer"),
			([response(502), response(500)], "(500)"),
		):
			with (
				patch.object(fmcsa.requests, "get", side_effect=failures) as spy,
				self.assertRaises(VectoError) as e,
			):
				fmcsa.FmcsaQcMobile(KEY).lookup("dot", "99000001")
			self.assertEqual((spy.call_count, e.exception.code), (2, "REGISTRY_UNAVAILABLE"))
			self.assertIn(message, e.exception.message)
			self.assertKeyAbsent(e.exception)

	def test_a_4xx_is_not_retried(self):
		for status in (400, 401, 403, 429):
			with (
				patch.object(fmcsa.requests, "get", return_value=response(status)) as spy,
				self.assertRaises(VectoError) as e,
			):
				fmcsa.FmcsaQcMobile(KEY).lookup("dot", "99000001")
			self.assertEqual((spy.call_count, e.exception.code), (1, "REGISTRY_REJECTED"))
			self.assertKeyAbsent(e.exception)

	def test_a_blocked_network_is_not_blamed_on_the_key(self):
		"""Outside the US, FMCSA's edge answers 403 with a web page; a 403 in JSON is FMCSA's own refusal."""
		for content_type, says in (("text/html", "network"), ("application/json", "web key")):
			with (
				patch.object(fmcsa.requests, "get", return_value=response(403, content_type=content_type)),
				self.assertRaises(VectoError) as e,
			):
				fmcsa.FmcsaQcMobile(KEY).lookup("dot", "99000001")
			self.assertEqual(e.exception.code, "REGISTRY_REJECTED")
			self.assertIn(says, (e.exception.message + " " + (e.exception.hint or "")).lower())
			self.assertKeyAbsent(e.exception)

	def test_an_unreadable_answer(self):
		bad = response(200)
		bad.json.side_effect = ValueError(f"no json at ?webKey={KEY}")
		with patch.object(fmcsa.requests, "get", return_value=bad), self.assertRaises(VectoError) as e:
			fmcsa.FmcsaQcMobile(KEY).lookup("dot", "99000001")
		self.assertEqual(e.exception.code, "REGISTRY_UNAVAILABLE")
		self.assertKeyAbsent(e.exception)

	def test_the_key_is_not_in_the_mapped_carrier(self):
		(c,), _spy = self.lookup("dot", "99000001")
		self.assertNotIn(KEY, json.dumps(c.as_dict()) + json.dumps(c.raw))

	def assertKeyAbsent(self, e: VectoError):
		text = " ".join(
			str(x)
			for x in (e, e.message, e.hint, e.__cause__, e.__context__ if not e.__suppress_context__ else "")
		)
		self.assertNotIn(KEY, text)
