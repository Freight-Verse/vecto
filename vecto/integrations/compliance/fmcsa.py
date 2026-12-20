# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""FMCSA QCMobile (US): lookup by USDOT or MC number (ADR-0005, brief 0027).

FMCSA's field names and codes stay in this file. The webKey goes only into the request: it is never logged, never
put in an error message and never stored (requests' own errors carry the URL, so they're never passed on).
"""

import requests
from frappe import _
from frappe.utils import flt

from vecto.integrations.compliance.base import RegistryCarrier, normalize, registry_error

BASE_URL = "https://mobile.fmcsa.dot.gov/qc/services"
SAFETY = {"S": "Satisfactory", "C": "Conditional", "U": "Unsatisfactory"}
UNAVAILABLE_HINT = "Try again in a few minutes. FMCSA's service may be down."


SAFER_URL = "https://safer.fmcsa.dot.gov/query.asp?searchtype=ANY&query_type=queryCarrierSnapshot&query_param=USDOT&query_string={0}"


class FmcsaQcMobile:
	id_types = ("dot", "mc")

	@staticmethod
	def public_url(dot_number: str) -> str:
		"""FMCSA's SAFER company snapshot, for people to read."""
		return SAFER_URL.format(dot_number)

	def __init__(self, web_key: str, timeout: int = 10):
		self.web_key = web_key
		self.timeout = timeout or 10

	def lookup(self, id_type: str, value: str) -> list[RegistryCarrier]:
		number = normalize(id_type, value)
		path = f"/carriers/{number}" if id_type == "dot" else f"/carriers/docket-number/{number}"
		content = (self._get(path) or {}).get("content")
		items = [content] if isinstance(content, dict) else content or []
		mc = number if id_type == "mc" else None
		return [to_carrier(c, mc) for c in (item.get("carrier") for item in items if item) if c]

	def _get(self, path: str) -> dict | None:
		"""GET with one retry on a timeout, a lost connection or a 5xx; a 404 is no match."""
		for attempt in (1, 2):
			try:
				response = requests.get(
					BASE_URL + path,
					params={"webKey": self.web_key},
					headers={"Accept": "application/json"},
					timeout=self.timeout,
				)
			except requests.Timeout, requests.ConnectionError:
				if attempt == 2:
					raise registry_error(
						"REGISTRY_UNAVAILABLE", _("FMCSA didn't answer in time."), _(UNAVAILABLE_HINT)
					) from None
				continue
			if response.status_code >= 500:
				if attempt == 2:
					raise registry_error(
						"REGISTRY_UNAVAILABLE",
						_("FMCSA answered with an error ({0}).").format(response.status_code),
						_(UNAVAILABLE_HINT),
					)
				continue
			if response.status_code == 404:
				return None
			if response.status_code == 403 and "json" not in (response.headers.get("Content-Type") or ""):
				# FMCSA's edge (Akamai, AWS) answers a web page, before reading the key, to many networks outside the US.
				raise registry_error(
					"REGISTRY_REJECTED",
					_("FMCSA refused this server's network (403)."),
					_(
						"FMCSA blocks many networks outside the US. Run Vecto on a US network or route its calls through one."
					),
				)
			if response.status_code >= 400:
				raise registry_error(
					"REGISTRY_REJECTED",
					_("FMCSA refused the request ({0}).").format(response.status_code),
					_("Check the web key on the Compliance Region."),
				)
			try:
				return response.json()
			except ValueError:
				raise registry_error(
					"REGISTRY_UNAVAILABLE", _("FMCSA sent an answer Vecto can't read."), _(UNAVAILABLE_HINT)
				) from None
		return None


def to_carrier(c: dict, mc_number: str | None = None) -> RegistryCarrier:
	"""One QCMobile `carrier` object in Vecto's values."""
	authorities = {c.get("commonAuthorityStatus"), c.get("contractAuthorityStatus")}
	allowed = {"Y": True, "N": False}.get(str(c.get("allowedToOperate") or "").upper())
	return RegistryCarrier(
		dot_number=str(c.get("dotNumber") or ""),
		legal_name=c.get("legalName"),
		dba_name=c.get("dbaName"),
		mc_number=mc_number,
		phone=c.get("telephone"),
		address_line_1=c.get("phyStreet"),
		city=c.get("phyCity"),
		state=c.get("phyState"),
		zip_code=c.get("phyZipcode"),
		country=c.get("phyCountry"),
		allowed_to_operate=allowed,
		authority_status="Active" if "A" in authorities else "Inactive",
		safety_rating=SAFETY.get(str(c.get("safetyRating") or "").upper(), "Not Rated"),
		out_of_service=bool(c.get("oosDate")),
		out_of_service_date=c.get("oosDate") or None,
		# QCMobile gives coverage on file in thousands of dollars.
		bipd_on_file=flt(c.get("bipdInsuranceOnFile")) * 1000 if c.get("bipdInsuranceOnFile") else None,
		cargo_on_file=flt(c.get("cargoInsuranceOnFile")) * 1000 if c.get("cargoInsuranceOnFile") else None,
		raw=c,
	)
