# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Settings → AI Models tools (brief 0050 part 1): connect a model provider and choose who uses which model. Thin
adapters over `services.ai_models`; TMS Admins only. Vecto AI never sees these (services.chat.OWN_PREFIX). Keys and
Base URLs are left out of the audit."""

from typing import Literal

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import ai_models

# A key is redacted by name anyway; a Base URL may carry a gateway's token in its path.
PRIVATE = ("api_key", "base_url")
Kind = Literal["anthropic", "openai", "openai_compatible"]


def _json(value):
	return frappe.parse_json(value) if isinstance(value, str) else value


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def providers() -> dict:
	"""READ: Settings → AI Models: the connected providers, every chat model and the chat defaults. TMS Admins only.

	Call it to show AI Models or before connecting a provider or changing a model. Keys are never returned: a
	provider shows `key_set` and `key_last4`.

	Returns:
		{providers: [{kind, label, api, provider, state (connected, no_key, off, not_set_up), key_set, key_last4,
		base_url, active_models, models}], models: [{name (the Flow Model), title, flow_title, provider,
		provider_label, kind, model_id, tag, note, roles (who can use; empty: TMS Admins only), default_for, enabled,
		reads_files, sort_order, ready, version}], defaults: {chat_model, chat_on_failure, chat_let_choose,
		chat_max_tool_calls}, on_failure_options, roles, chat_on, modified (TMS Settings')}.
	"""
	return ai_models.overview()


@frappe.whitelist(methods=["POST"])  # a read, but the key must stay out of the URL (secret_args)
@vecto_tool(read_only=True, private=PRIVATE, secret_args=True)
def test_provider(
	kind: Kind, api_key: str | None = None, base_url: str | None = None, model_ids: list | str | None = None
) -> dict:
	"""READ: Tests a provider's key (and Base URL) and lists the models it may use. Nothing is saved. TMS Admins only.

	Call it before connect, and from a connected provider's card (no key given: the saved key, only at the address
	it was saved with).

	Args:
		kind: anthropic, openai or openai_compatible.
		api_key: The key to test. Empty: the saved key.
		base_url: openai_compatible only: the server's https address, usually ending in /v1.
		model_ids: openai_compatible only: the Model IDs to use when the server has no /models list.

	Returns:
		{ok, models: [{model_id, title, tag (its saved tag, else a first guess), tools (whether it calls tools; null:
		not known), known (Vecto has it already)}], skipped (IDs Flow can't save), errors}. Codes: NOT_PERMITTED, MANAGED_ELSEWHERE, INVALID_VALUE, INVALID_BASE_URL, AI_AUTH (key
		refused or missing), AI_UNREACHABLE, AI_NO_MODEL_LIST (no /models: type the Model IDs), AI_NOT_OPENAI (not an OpenAI-style answer), AI_RATE_LIMIT, AI_FAILED.
	"""
	return ai_models.test_provider(kind, api_key=api_key, base_url=base_url, model_ids=_json(model_ids))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True, private=PRIVATE)
def connect(
	kind: Kind,
	models: list | str,
	api_key: str | None = None,
	base_url: str | None = None,
	default_model: str | None = None,
	destinations: list | str | None = None,
	version: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Connects a model provider for the whole company and turns the chosen models on. TMS Admins only.

	Call test_provider first. Call with dry_run=true and show the preview (provider, key, models, default, who can
	use, where chats go); after the admin confirms, call again with dry_run=false and an idempotency_key. New models
	are for TMS Admins until roles are added with save_model. With chat on, their provider becomes one chats may go
	to.

	Args:
		kind: anthropic, openai or openai_compatible.
		models: The models to turn on: [{model_id, title, tag (Best, Balanced or Fast)}], from test_provider.
		api_key: The key. Empty: keep the saved one (an openai_compatible key only at its saved address).
		base_url: openai_compatible only: the server's https address.
		default_model: One of the models' model_id: the default model for everyone.
		destinations: With dry_run=false and chat on: the preview's destinations. If where chats go changed since,
			nothing is saved (DESTINATIONS_CHANGED).
		version: Required with dry_run=false: the preview's version. If the provider changed since, nothing is
			saved (RECORD_CHANGED).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, destinations, version, errors}. Codes: NOT_PERMITTED,
		MANAGED_ELSEWHERE, INVALID_VALUE, INVALID_BASE_URL, NO_KEY, MODEL_KEY (a model with its own key would follow a
		moved Base URL), RECORD_CHANGED, DESTINATIONS_CHANGED, VALIDATION.
	"""
	return ai_models.connect(
		kind,
		api_key=api_key,
		base_url=base_url,
		models=_json(models),
		default_model=default_model,
		destinations=_json(destinations),
		version=version,
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save_model(
	name: str,
	values: dict | str,
	version: str | None = None,
	defaults_from: list | str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Changes a chat model: how it shows, who can use it and whether it's active. TMS Admins only.

	Making the model a role's default takes that role from the model that had it (the preview says so). Call with
	dry_run=true first and show the preview; after the admin confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		name: The Flow Model (a model's `name` from providers).
		values: Any of display_name, tag (Best, Balanced, Fast or empty), note, sort_order, reads_files,
			default_for (roles), roles (who can use; empty: TMS Admins only), enabled.
		version: The model's `version` from providers: refused if someone changed it since.
		defaults_from: With Default For and dry_run=false: the preview's defaults_from. If a role moved to another
			model since, nothing is saved (RECORD_CHANGED).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, errors}. Codes: NOT_PERMITTED, NOT_FOUND, RECORD_CHANGED, FIELD_NOT_EDITABLE,
		INVALID_VALUE, NO_CHANGE, VALIDATION.
	"""
	return ai_models.save_model(
		name,
		_json(values),
		version=version,
		defaults_from=_json(defaults_from),
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save_defaults(
	values: dict | str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Changes the chat defaults: default model, If a Provider Fails, Let People Choose a Model, Tool Calls per
	Answer. TMS Admins only.

	Call with dry_run=true first and show the preview; after the admin confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		values: Any of chat_model (a Flow Model), chat_on_failure ("Show the Problem" or "Try the Next Model"),
			chat_let_choose (0 or 1), chat_max_tool_calls (1 to 50), chat_daily_tokens (1,000 to 100,000,000: company
			tokens per person per day).
		modified: TMS Settings' `modified` from providers: refused if someone changed the settings since.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, modified, settings, preview, errors}. Codes: NOT_PERMITTED, FIELD_NOT_EDITABLE,
		INVALID_VALUE, SETTINGS_CHANGED, NO_CHANGE, VALIDATION.
	"""
	return ai_models.save_defaults(_json(values), modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save_personal_keys(
	values: dict | str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Turns personal keys on or off, picks the roles that may add them and what happens if a key fails. TMS
	Admins only.

	Call with dry_run=true first and show the preview: turning keys on agrees that chats with people's own keys go to
	Anthropic's and OpenAI's public endpoints. After the admin confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		values: Any of on (true or false), roles (role names; none: TMS Admins only), on_failure ("Show the Problem"
			or "Use the Company Default").
		modified: TMS Settings' `modified` from providers: refused if someone changed the settings since.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, errors}. Codes: NOT_PERMITTED, FIELD_NOT_EDITABLE, INVALID_VALUE,
		RECORD_CHANGED, NO_CHANGE, VALIDATION.
	"""
	return ai_models.save_personal_keys(_json(values), modified=modified, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True, private=PRIVATE)
def set_provider_key(
	kind: Kind,
	api_key: str | None = None,
	enabled: bool | str | None = None,
	version: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Adds or replaces a connected provider's key, or turns the provider on or off. TMS Admins only.

	Call with dry_run=true first and show the preview; after the admin confirms, call again with dry_run=false and an
	idempotency_key. The key is never shown again.

	Args:
		kind: anthropic, openai or openai_compatible.
		api_key: The new key. Empty: keep the saved one.
		enabled: Turn the provider on (true) or off (false). Empty: leave it.
		version: Required with dry_run=false: the preview's version. If the provider changed since (another
			address), nothing is saved (RECORD_CHANGED).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, version, errors}. Codes: NOT_PERMITTED, MANAGED_ELSEWHERE, INVALID_VALUE,
		NOT_FOUND, RECORD_CHANGED, NO_CHANGE, VALIDATION.
	"""
	return ai_models.set_provider_key(
		kind,
		api_key=api_key,
		enabled=None if enabled in (None, "") else sbool(enabled),
		version=version,
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def fetch_models(
	kind: Kind,
	model_ids: list[str] | str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Reads a connected provider's current model list and adds the models Vecto doesn't have, off. TMS Admins
	only.

	Call with dry_run=true first and show what would be added; after the admin confirms, call again with
	dry_run=false and an idempotency_key. Turn a model on with save_model.

	Args:
		kind: anthropic, openai or openai_compatible.
		model_ids: Required with dry_run=false: the preview's model_ids. If the provider's list changed since,
			nothing is added (MODELS_CHANGED).
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, added (titles), model_ids, errors}. Codes: NOT_PERMITTED, MANAGED_ELSEWHERE,
		INVALID_VALUE, NOT_FOUND, NO_CHANGE, MODELS_CHANGED, AI_AUTH, AI_UNREACHABLE, AI_NOT_OPENAI, AI_RATE_LIMIT, AI_FAILED.
	"""
	if isinstance(model_ids, str):
		model_ids = frappe.parse_json(model_ids)
	return ai_models.fetch_models(kind, model_ids=model_ids, dry_run=sbool(dry_run))
