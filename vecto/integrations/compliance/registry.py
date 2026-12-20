# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Which adapter serves a Compliance Region (ADR-0005). A new region adds an adapter here and nothing else."""

import frappe
from frappe import _

from vecto.exceptions import VectoError
from vecto.integrations.compliance import fmcsa
from vecto.integrations.compliance.base import Provider, normalize, registry_error

PROVIDERS = {"FMCSA QCMobile": fmcsa.FmcsaQcMobile}


def region_for(id_type: str) -> frappe._dict | None:
	"""The region whose provider takes this identifier (USDOT and MC: the US), enabled or not."""
	# Configuration read on the user's behalf: the check is permitted by the caller, the region holds no user data.
	for region in frappe.get_all(
		"Compliance Region",
		filters={"provider": ["in", list(PROVIDERS)]},
		fields=[
			"name",
			"region_name",
			"regulator",
			"provider",
			"enabled",
			"freshness_hours",
			"timeout_seconds",
			"require_fresh_check",
		],
		order_by="region_code asc",
	):
		if id_type in PROVIDERS[region.provider].id_types:
			return region
	return None


def is_configured(region) -> bool:
	return bool(region and region.enabled and _key(region.name))


def public_url(region, dot_number) -> str | None:
	"""The regulator's public page for a carrier, or None without a USDOT number."""
	if not (region and dot_number):
		return None
	try:
		return PROVIDERS[region.provider].public_url(normalize("dot", dot_number))
	except VectoError:
		return None  # a malformed number on the carrier: no link


def provider(region) -> Provider:
	"""The region's adapter; REGION_NOT_CONFIGURED when it's off or has no key."""
	key = _key(region.name) if region and region.enabled else None
	if not key:
		raise registry_error(
			"REGION_NOT_CONFIGURED",
			_("Registry checks aren't set up for {0}.").format(
				region.region_name if region else _("this carrier")
			),
			_("A TMS Admin enables the Compliance Region and enters its web key."),
		)
	return PROVIDERS[region.provider](key, region.timeout_seconds)


def _key(region_name: str) -> str | None:
	from frappe.utils.password import get_decrypted_password

	return get_decrypted_password("Compliance Region", region_name, "web_key", raise_exception=False)
