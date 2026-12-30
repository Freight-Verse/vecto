# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""TMS Settings tools (brief 0037): the Settings screen, REST, /api/v2/mcp and the chat. Thin adapters over
`services.settings`."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import settings


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def get() -> dict:
	"""READ: Vecto's company-wide settings: default company and currency, accounts and invoice line Items, fuel
	surcharge update, automation, margin band limits, Home thresholds, refresh interval, default weight unit, map
	style, which API keys are set, the document number formats with the next number of each, and Vecto AI's Intake
	Model with whether it reads documents.

	Use to answer "what's our default currency?", "what margin counts as Low?" or "what will the next load number
	be?". API keys are never returned: only whether each is set.

	Returns:
		{modified, can_edit, values: {default_company, default_currency, default_freight_income_account,
		default_carrier_cost_account, linehaul_item, fsc_item, accessorial_item, fsc_update_frequency (Daily, Weekly,
		Manual), auto_invoice_on_delivery, idempotency_retention_hours, margin_low_below, margin_good_from,
		credit_warning_percent, attention_pickup_hours, attention_uninvoiced_days, refresh_interval,
		default_weight_uom, map_style_url, intake_model (a Frappe Flow Model, or null), intake_reads_documents (bool:
		on sends email text and attachments to the model's provider)}, titles: {field: account or item name}, keys: {vecto_api_key, dat_api_key,
		truckstop_api_key, map_api_key: set (bool)}, number_formats: [{document_type (Load Order, Tender, Trip),
		prefix, digits, suffix, format (e.g. L-#####), next (e.g. L-00178)}], ai_models: [{name, model_id, provider,
		endpoint (host and path, no credentials; "" for the provider's own), destination}] (the Flow
		Models this user may pick as intake_model; null for those who can't change settings), intake_model_ready
		(bool: the saved intake_model is on, whoever may use it), intake_paused (why reading is on but reads
		nothing, such as a provider or endpoint changed since; null otherwise)}.
	"""
	return settings.overview()


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def update(
	changes: dict | str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: change Vecto's company-wide settings. TMS Admin or System Manager only.

	Call with dry_run=true first and show the field-by-field preview; after the user confirms, call again with
	dry_run=false and an idempotency_key. Never ask for an API key in chat: people add keys on the Settings screen.

	Args:
		changes: Any of the `values` fields of vecto.api.settings.get; API keys (vecto_api_key, dat_api_key,
			truckstop_api_key, map_api_key: a value sets or replaces the key, "" clears it); number_formats: [{document_type,
			prefix, digits (1-10), suffix}] (a prefix or suffix is required; {YYYY}, {YY} and {MM} become the date).
			Turning intake_reads_documents on also needs intake_destination: the `destination` of the Intake Model's
			entry in ai_models, after showing the user its provider and endpoint; if it changed since, nothing is
			written and DESTINATION_CHANGED is returned. Turning chat_sends_data on needs chat_destinations: every
			`destination` in settings.get's chat_destinations, after showing the user each provider, endpoint and its
			models; if they changed since, DESTINATION_CHANGED.
		modified: The `modified` value from vecto.api.settings.get. If the settings changed since, nothing is written and
			SETTINGS_CHANGED is returned.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, modified, settings (as get, after a commit), preview: {changes: [{doctype, name, field,
		from, to}], notifications}, errors}. Keys show only as Set, Not Set, Replaced or Cleared. Codes: NOT_PERMITTED,
		SETTINGS_CHANGED, FIELD_NOT_EDITABLE, INVALID_VALUE, INVALID_MARGIN_BANDS, INVALID_ROWS, LINK_NOT_FOUND,
		INVALID_OPTION, INVALID_CURRENCY, DESTINATION_CHANGED, NO_CHANGE, VALIDATION, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	if isinstance(changes, str):
		changes = frappe.parse_json(changes)
	return settings.update(changes, modified=modified, dry_run=sbool(dry_run))
