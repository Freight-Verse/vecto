# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""My AI Models tools (brief 0050 part 2, board 132): a person adds their own Anthropic or OpenAI key and picks which
of its models show under My Models. Thin adapters over `services.ai_keys`; each person sees and changes only their own
keys. Vecto AI never sees these (services.chat.OWN_PREFIX). Keys are left out of the audit."""

from typing import Literal

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import ai_keys

# Owner-only (decision 3): the key, and what it says about the person's keys, stay out of the AI Audit Log, which
# TMS Admins read.
PRIVATE = (
	"api_key",
	"keys",
	"models",
	"last_four",
	"model_ids",
	"choices",
	"default_model",
	"fallback",
)
# All of it withheld without its size: a size alone can tell Anthropic from OpenAI (a provider's name, a model's ID).
OPAQUE = ("kind", "provider_kind", *PRIVATE)
Kind = Literal["anthropic", "openai"]


def _json(value):
	return frappe.parse_json(value) if isinstance(value, str) else value


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, private=PRIVATE, opaque=OPAQUE)
def mine() -> dict:
	"""READ: The person's own AI keys and the models they can chat with (My AI Models).

	Use it to show My AI Models. Only the caller's own keys are returned; keys never are, only their last four
	characters.

	Returns:
		{can_add (personal keys are on for their role), kinds, keys: [{kind, label, last_four, last_tested, added,
		models: [{model_id, title, enabled}]}], company_models, choices (models a new chat may start with),
		defaults: {default_model, on_failure (set by the admin)}}.
	"""
	return ai_keys.mine()


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=True, private=PRIVATE, opaque=OPAQUE, secret_args=True)
def test(kind: Kind, api_key: str | None = None) -> dict:
	"""READ: Tests the person's own key and lists the models it offers. Saves nothing.

	Use it before save. POST, so the key stays out of URLs and logs. Without api_key, tests the saved key.

	Args:
		kind: anthropic or openai.
		api_key: The key to test. Empty: the saved one.

	Returns:
		{ok, models: [{model_id, title, company (the company already gives this person that model)}], errors}.
		Codes: NOT_PERMITTED, INVALID_VALUE, NO_KEY, AI_AUTH, AI_UNREACHABLE, AI_RATE_LIMIT, AI_FAILED.
	"""
	return ai_keys.test(kind, api_key=api_key)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True, private=PRIVATE, opaque=OPAQUE)
def save(
	kind: Kind,
	api_key: str | None = None,
	models: list | str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Adds or replaces the person's own key for a provider, or turns its models on and off.

	Call test first. Call with dry_run=true and show the preview (what the provider bills and receives); after the
	person confirms, call again with dry_run=false and an idempotency_key. A typed key is tested at the provider first:
	a refused key saves nothing.

	Args:
		kind: anthropic or openai.
		api_key: The key. Empty: keep the saved one.
		models: The Model IDs to show under My Models. Empty on a new key: all but those the company already gives.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, errors}. Codes: NOT_PERMITTED, INVALID_VALUE,
		NO_KEY, NO_CHANGE, RECORD_CHANGED (another save added this key meanwhile), VALIDATION, AI_AUTH, AI_UNREACHABLE, AI_RATE_LIMIT, AI_FAILED.
	"""
	return ai_keys.save(kind, api_key=api_key, models=_json(models), dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True, destructive=True, private=PRIVATE, opaque=OPAQUE)
def remove(kind: Kind, dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: Removes the person's own key for a provider; its models leave My Models. Chats it answered stay.

	Call with dry_run=true first and show the preview; after the person confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		kind: anthropic or openai.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, errors}. Codes: INVALID_VALUE, NOT_FOUND.
	"""
	return ai_keys.remove(kind, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True, private=PRIVATE, opaque=OPAQUE)
def save_defaults(
	default_model: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Sets the model the person's new chats start with (Start New Chats With).

	Call with dry_run=true first and show the preview; after the person confirms, call again with dry_run=false and an
	idempotency_key.

	Args:
		default_model: A model name from mine's choices (a company model, or own:<kind>:<model ID>). Empty: their
			role's default.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview, errors}. Codes: NOT_PERMITTED (choosing a model is off), MODEL_NOT_ALLOWED, NO_CHANGE.
	"""
	return ai_keys.save_defaults(default_model, dry_run=sbool(dry_run))
