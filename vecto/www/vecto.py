# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Serves the Vecto SPA at /vecto/* (brief 0008). The built page is vecto/www/vecto.html (from `frontend/`)."""

from urllib.parse import quote

import frappe
import frappe.translate

import vecto
from vecto.mcp import registry
from vecto.services import compliance_check, customer, settings, ui_reports
from vecto.services.access import can_use_vecto

no_cache = 1
DEFAULT_REFRESH_INTERVAL = 60
MIN_REFRESH_INTERVAL = 15


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=" + quote(frappe.request.path)
		raise frappe.Redirect
	is_desk_user = frappe.get_cached_value("User", frappe.session.user, "user_type") == "System User"
	# Until the setup wizard is finished there is no company or currency to work with. Desk sends people on to the
	# wizard (or the one an app provides), so a new site's first login goes there instead of a half-set-up Vecto.
	if is_desk_user and not frappe.is_setup_complete():
		frappe.local.flags.redirect_location = "/desk"
		raise frappe.Redirect
	# The Default App sends everyone here after login, whatever they can read (brief 0025). Only the app's own address
	# moves on; a deeper link explains that there is no access.
	request = getattr(frappe.local, "request", None)
	if request and request.path.rstrip("/") == "/vecto" and not can_use_vecto():
		frappe.local.flags.redirect_location = "/desk" if is_desk_user else "/me"
		raise frappe.Redirect
	if not is_desk_user:
		raise frappe.PermissionError(frappe._("Vecto is for Desk users. Portals come later."))
	csrf_token = frappe.sessions.get_csrf_token()
	frappe.db.commit()  # nosemgrep: a new CSRF token must be stored before the page uses it
	# Each key becomes a window global in the built page (frappe-ui jinjaBootData).
	context.boot = {"csrf_token": csrf_token, "vecto_boot": get_boot()}
	return context


def get_boot() -> dict:
	"""What the SPA needs before its first call. No business data."""
	user = frappe.session.user
	return {
		"user": user,
		"full_name": frappe.utils.get_fullname(user),
		"roles": frappe.get_roles(user),
		"site_name": frappe.local.site,
		"vecto_version": vecto.__version__,
		# Brief 0039: the deployed SPA build; an open page compares it with its own to offer a reload.
		"build": ui_reports.build_id(),
		"date_format": frappe.db.get_default("date_format") or "yyyy-mm-dd",
		"time_format": frappe.db.get_default("time_format") or "HH:mm:ss",
		# Server datetimes carry no offset: the SPA reads them in this zone, whatever the browser's.
		"time_zone": frappe.utils.get_system_timezone(),
		"currency": frappe.db.get_default("currency"),
		# New Load labels its weight in this unit (brief 0016).
		"default_weight_uom": frappe.db.get_single_value("TMS Settings", "default_weight_uom"),
		"can_create_load": bool(frappe.has_permission("Load Order", "create")),
		# Customers (brief 0021): who may add customers, and who may set their credit limit and payment terms.
		"can_create_customer": bool(frappe.has_permission("Shipper", "create")),
		"can_edit_credit": customer.can_edit_credit(),
		# Carriers (brief 0022): who may add carriers.
		"can_create_carrier": bool(frappe.has_permission("Carrier", "create")),
		# FMCSA (brief 0027): New Carrier shows Look Up only when the registry is set up and the user may use it.
		"carrier_lookup": compliance_check.lookup_available(),
		# Facilities (brief 0035): the map style; OpenFreeMap unless TMS Settings names another provider.
		"map": settings.map_style(),
		# Until chat ships, the assistant panel says how to reach Vecto from an AI client (ADR-0007).
		"assistant": {
			"mcp_enabled": bool(frappe.db.get_single_value("System Settings", "enable_mcp")),
			# Clients sign in with OAuth when Dynamic Client Registration is on (docs/CONNECT_AI_CLIENT.md §2).
			"oauth_registration": bool(
				frappe.db.get_single_value("OAuth Settings", "enable_dynamic_client_registration")
			),
			**registry.tool_counts(),
		},
		"can_create_facility": bool(frappe.has_permission("TMS Location", "create")),
		# ADR-0010: the Space the sidebar and pages come from (one standard Space today).
		"default_space": "vecto",
		# Configurable vocabulary comes from the DocTypes, never fixed lists in the SPA (AGENTS §4).
		"load_types": _options("Load Order", "load_type"),
		"stop_types": _options("Load Stop Detail", "stop_type"),
		"location_types": _options("TMS Location", "location_type"),
		"appointment_rules": {
			"delivery": _options("TMS Location", "delivery_appointments"),
			"pickup": _options("TMS Location", "pickup_appointments"),
		},
		"number_format": frappe.db.get_default("number_format") or "#,###.##",
		# Every SPA label goes through __(): this is the user's language plus Desk's Translation records, so a
		# label can be translated or renamed without a code change.
		"lang": frappe.local.lang,
		"translations": frappe.translate.get_all_translations(frappe.local.lang),
		# Workspace menu (brief 0011): one site is one workspace.
		"company": frappe.defaults.get_user_default("Company")
		or frappe.db.get_single_value("Global Defaults", "default_company"),
		"member_count": frappe.db.count(
			"User",
			{"enabled": 1, "user_type": "System User", "name": ["not in", ["Administrator", "Guest"]]},
		),
		# Realtime refresh (brief 0031): on a dev server the realtime server has its own port, as Desk does; in
		# production it is behind the same origin. The interval is for polling when realtime is unavailable.
		"socketio_port": frappe.conf.socketio_port if frappe._dev_server else None,
		"refresh_interval": refresh_interval(),
	}


def refresh_interval() -> int:
	"""Seconds between reads when realtime is down: TMS Settings, 60 when empty, never below 15."""
	value = frappe.db.get_single_value("TMS Settings", "refresh_interval")
	return max(MIN_REFRESH_INTERVAL, value or DEFAULT_REFRESH_INTERVAL)


def _options(doctype: str, fieldname: str) -> list[str]:
	"""A Select field's configured options, as set in the DocType or Customize Form."""
	df = frappe.get_meta(doctype).get_field(fieldname)
	return [o for o in (df.options or "").split("\n") if o] if df else []
