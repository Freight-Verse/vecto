# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Reading TMS Settings."""

import frappe
from frappe.utils import cint


def int_setting(field: str, default: int) -> int:
	"""A TMS Settings number where 0 is a valid choice; `default` when it was never saved.

	frappe.db.get_single_value returns 0 for an unset Int, so it can't tell the two apart: look at what is stored.
	"""
	value = frappe.db.get_singles_dict("TMS Settings").get(field)
	return default if value in (None, "") else cint(value)


DEFAULT_MAP_STYLE = "https://tiles.openfreemap.org/styles/liberty"  # OpenFreeMap: OpenStreetMap data, no key


def map_style() -> dict:
	"""The map the SPA draws (brief 0035): {style_url, provider}. TMS Settings may name another MapLibre style; its
	`{key}` is replaced by the Map API Key. The key reaches the browser, as every map provider's browser key does."""
	url = (frappe.db.get_single_value("TMS Settings", "map_style_url") or "").strip()
	if not url:
		return {"style_url": DEFAULT_MAP_STYLE, "provider": "openfreemap"}
	if "{key}" in url:
		key = frappe.get_cached_doc("TMS Settings").get_password("map_api_key", raise_exception=False) or ""
		url = url.replace("{key}", key)
	return {"style_url": url, "provider": "custom"}
