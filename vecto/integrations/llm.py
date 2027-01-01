# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Calls to an AI model set up in Frappe Flow (brief 0046, DECISION_LOG 2026-12-30).

Providers, keys and models are Frappe's own (Flow Provider, Flow Model, in Settings → Models); this module only sends
one request through litellm, which Frappe installs, and returns the answer as JSON. It never logs the request or the
answer: they carry email text and customer documents. Errors come back as `VectoError` codes without the key or the
provider's message, which can quote the request.
"""

import base64
import hashlib
import json
import time
from dataclasses import dataclass, field

import frappe
from frappe import _

from vecto.exceptions import VectoError

TIMEOUT_SECONDS = 120
NO_KEY = "no-key"
# Raised before any request is made: no call to audit.
BEFORE_CALL = frozenset({"AI_NOT_SET_UP", "AI_FILE_TYPE"})
# The litellm routes Intake reads through (brief 0046, decision 2): Anthropic, and OpenAI-compatible endpoints.
# custom_openai is Frappe's OpenAI-compatible provider.
ROUTES = frozenset({"anthropic", "openai", "custom_openai"})
# The environment variables each route reads for its endpoint when the request names none (litellm main.py).
ENDPOINT_VARIABLES = {
	"anthropic": ("ANTHROPIC_API_BASE", "ANTHROPIC_BASE_URL"),
	"openai": ("OPENAI_BASE_URL", "OPENAI_API_BASE"),
	"custom_openai": ("OPENAI_BASE_URL", "OPENAI_API_BASE"),
}
# Each hosted route's own endpoint, as a Base URL may write it out.
DEFAULT_ENDPOINTS = {
	"anthropic": frozenset({"https://api.anthropic.com", "https://api.anthropic.com/v1"}),
	"openai": frozenset({"https://api.openai.com", "https://api.openai.com/v1"}),
}
# Routes with no endpoint of their own: litellm would fall back to api.openai.com.
NEEDS_ENDPOINT = frozenset({"custom_openai"})
GENERATION_OPTIONS = frozenset(
	{
		"temperature",
		"top_p",
		"top_k",
		"seed",
		"reasoning_effort",
		"thinking",
		"frequency_penalty",
		"presence_penalty",
		# OpenRouter's provider preferences, such as {"zdr": true} for zero data retention, which Frappe documents for
		# Flow Models: they narrow what the agreed endpoint does with the request, they don't send it elsewhere.
		"provider",
	}
)
MAX_TOKENS = 4096
IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")
PDF_TYPE = "application/pdf"

# Matched by class name, as Frappe's own adapter does (frappe.studio.ai.llm): litellm's classes move between releases.
TIMEOUT_ERRORS = frozenset({"Timeout", "TimeoutError", "APITimeoutError", "ReadTimeout"})
AUTH_ERRORS = frozenset({"AuthenticationError", "PermissionDeniedError"})
LIMIT_ERRORS = frozenset({"RateLimitError"})
NOT_FOUND_ERRORS = frozenset({"NotFoundError"})


@dataclass
class Attachment:
	"""A file sent with the request: its type and bytes."""

	content_type: str
	data: bytes
	name: str = ""


@dataclass
class Answer:
	values: dict
	model: str
	input_tokens: int = 0
	output_tokens: int = 0
	duration_ms: int = 0
	extra: dict = field(default_factory=dict)


def model_ready(model: str | None) -> bool:
	"""Whether a Flow Model can be called: it exists and is on, isn't an embedding model, and its Flow Provider is
	on. The provider is the one the model links to, else the one Flow finds from the model ID; Flow itself skips a
	provider that is off but still calls the model with its own key."""
	if not model:
		return False
	row = frappe.db.get_value(
		"Flow Model", model, ["enabled", "embedding", "provider", "model_id"], as_dict=True
	)
	if not (row and row.enabled and not row.embedding):
		return False
	provider = row.provider or _inferred_provider(row.model_id)
	if provider and frappe.db.exists("Flow Provider", provider):
		return bool(frappe.db.get_value("Flow Provider", provider, "enabled"))
	return True


def _inferred_provider(model_id: str | None) -> str | None:
	"""The provider Flow resolves for a model ID with no provider link (frappe.flow.lib.model)."""
	try:
		import litellm

		return litellm.get_llm_provider(model_id)[1]
	except Exception:
		return (model_id or "").split("/", 1)[0] or None


def destination(model: str | None) -> str | None:
	"""A fingerprint of where a Flow Model's requests go, as the request itself is routed (the provider and the
	endpoint). Reading documents is agreed to for one destination (TMS Settings `intake_consent`); None when the model
	can't be routed."""
	if not model:
		return None
	try:
		model_id, api_base, _config = _route(model)
	except Exception:
		return None
	return _fingerprint(model_id, api_base)


def describe(model: str | None) -> dict | None:
	"""Where a Flow Model's requests go, for people to see before they agree: {provider, endpoint, destination}.
	`endpoint` is the host and path without user, password or query (empty: the provider's own); `destination` is the
	fingerprint the agreement stores. None when the model can't be routed."""
	if not model:
		return None
	try:
		model_id, api_base, _config = _route(model)
	except Exception:
		return None
	try:
		endpoint = _shown_endpoint(api_base)
	except ValueError:
		return (
			None  # a malformed endpoint (a port that isn't a number): not a destination anyone can agree to
		)
	return {
		"provider": model_id.split("/", 1)[0],
		"endpoint": endpoint,
		"destination": _fingerprint(model_id, api_base),
	}


def _shown_endpoint(api_base: str | None) -> str:
	from urllib.parse import urlsplit

	if not (api_base or "").strip():
		return ""
	parts = urlsplit(api_base.strip())
	# Only the origin: a gateway may carry a token in its path. "/…" says there is one; the agreement keeps it whole.
	path = "/…" if parts.path.strip("/") else ""
	return f"{parts.scheme}://{parts.hostname or ''}{f':{parts.port}' if parts.port else ''}{path}"


def fingerprint(where: str) -> str:
	"""A one-way fingerprint of "provider|endpoint": an endpoint may carry a key in its user part or query, so the
	agreement never stores the URL itself."""
	return hashlib.sha256(where.encode()).hexdigest()


def _fingerprint(model_id: str, api_base: str | None) -> str:
	return fingerprint(f"{model_id.split('/', 1)[0]}|{(api_base or '').strip().rstrip('/')}")


def _route(model: str) -> tuple[str, str | None, dict]:
	"""The model ID and endpoint litellm is called with, and Flow's config for the model (its key, Extra Params)."""
	from frappe.flow.lib.model import model_config

	# The model is the company's, chosen in TMS Settings by a TMS Admin: the caller has already checked that the
	# user may use the feature, so the user's own read permission on Flow Model isn't asked for here.
	config = model_config(model, check_permission=False)
	model_id, api_base = _litellm_model(config), config.get("api_base")
	if model_id.split("/", 1)[0] not in ROUTES:
		# Decision 2: Anthropic and OpenAI-compatible models. Each litellm route reads its own server settings;
		# Vecto knows these two's, so it can tell where documents go.
		raise VectoError(
			"AI_NOT_SET_UP",
			_("The AI model {0} isn't an Anthropic or OpenAI-compatible model.").format(model),
			_("A TMS Admin picks an Anthropic or OpenAI-compatible Flow Model for Intake."),
		)
	if _server_reroutes(model_id):
		raise VectoError(
			"AI_NOT_SET_UP",
			_(
				"The server's litellm settings can send the AI model {0}'s requests elsewhere or log them."
			).format(model),
			_(
				"A System Manager removes litellm's model aliases, fallbacks and debug logging on this server."
			),
		)
	server = _server_endpoints(model_id)
	if len(server) > 1 or (api_base and server and server != {_clean(api_base)}):
		# litellm gives some providers' server settings precedence over the request's own: with two endpoints in
		# play, Vecto can't be sure which one gets the documents.
		raise VectoError(
			"AI_NOT_SET_UP",
			_("The AI model {0}'s endpoint is set in more than one place.").format(model),
			_("A System Manager sets it on the Flow Model only, not also in the server's litellm settings."),
		)
	api_base = api_base or (server.pop() if server else None)
	if config.get("api_key") and not _key_belongs_to(model, api_base):
		raise VectoError(
			"AI_NOT_SET_UP",
			_("The AI model {0} would send its provider's key to another endpoint.").format(model),
			_("A System Manager gives the Flow Model its own key for its Base URL in Settings → Models."),
		)
	if not api_base and model_id.split("/", 1)[0] in NEEDS_ENDPOINT:
		raise VectoError(
			"AI_NOT_SET_UP",
			_("The AI model {0} has no endpoint.").format(model),
			_("A System Manager sets its Base URL in Settings → Models."),
		)
	if not api_base and not config.get("api_key") and not _server_key(model_id):
		# A provider's own endpoint needs a key; only an endpoint of one's own may go without one.
		raise VectoError(
			"AI_NOT_SET_UP",
			_("The AI model {0} has no API key.").format(model),
			_("A System Manager adds the key to its provider in Settings → Models."),
		)
	return model_id, api_base, config


def _server_key(model_id: str) -> bool:
	"""Whether the server has its own key for the route (litellm reads these when the request sends none)."""
	import os

	import litellm

	route = model_id.split("/", 1)[0]
	names = {"anthropic": ("ANTHROPIC_API_KEY",), "openai": ("OPENAI_API_KEY",)}.get(route, ())
	held = {"anthropic": litellm.anthropic_key, "openai": litellm.openai_key}.get(route)
	return bool(litellm.api_key or held or any(os.environ.get(n) for n in names))


def _key_belongs_to(model: str, api_base: str | None) -> bool:
	"""Whether the key Flow gives `model` was set up for `api_base`: the model's own key goes to any endpoint, its
	provider's only to the provider's own (its Base URL, or the provider's default when it has none)."""
	doc = frappe.get_doc("Flow Model", model)
	if doc.get_password("api_key", raise_exception=False):
		return True
	provider = doc.provider or _inferred_provider(doc.model_id)
	provider_base = frappe.db.get_value("Flow Provider", provider, "base_url") if provider else None
	route = doc.model_id.split("/", 1)[0]

	def where(
		url: str | None,
	) -> str:  # the provider's default endpoint, written out or not, is the same place
		url = _clean(url or "")
		return "" if url in DEFAULT_ENDPOINTS.get(route, ()) else url

	return where(api_base) == where(provider_base)


def _litellm_model(config: dict) -> str:
	"""The litellm model name for a Flow Model's config. Newer Flow names a provider of one's own by its API
	(`api`: chat_completions is OpenAI-compatible, anthropic_messages is Anthropic's); 16.61's names it
	custom_openai. Anything else keeps its prefix, which ROUTES then accepts or refuses (Grove's gateway too)."""
	name = config["model"].split("/", 1)[-1]
	return {"chat_completions": f"custom_openai/{name}", "anthropic_messages": f"anthropic/{name}"}.get(
		config.get("api") or "", config["model"]
	)


def _server_reroutes(model_id: str) -> bool:
	"""Whether litellm's server-wide settings could send a request for `model_id` to another model: an alias for it,
	or fallbacks (tried when a call fails)."""
	import litellm

	if litellm.global_disable_no_log_param:
		return True  # litellm's logging would then see the documents (the request asks for no-log)
	if _debugging_on():
		return True  # litellm's debug log prints the whole request, the email and attachments included
	if [c for c in litellm.input_callback if c != "cache"]:
		# Input callbacks get the request before no-log is looked at. litellm's own cache adds "cache", which each
		# request turns off (no-cache, no-store).
		return True
	aliases = litellm.model_alias_map or {}
	bare = model_id.split("/", 1)[-1]
	if model_id in aliases or bare in aliases:
		return True
	return any(
		getattr(litellm, n, None)
		for n in ("model_fallbacks", "fallbacks", "context_window_fallbacks", "content_policy_fallbacks")
	)


def _debugging_on() -> bool:
	"""Whether litellm's debug logging is on (`set_verbose`, or its logger at DEBUG): no-log doesn't stop it."""
	import logging

	import litellm
	from litellm._logging import verbose_logger

	return bool(litellm.set_verbose) or verbose_logger.isEnabledFor(logging.DEBUG)


def _server_endpoints(model_id: str) -> set[str]:
	"""Endpoints litellm takes from the server for this route when the request names none: `litellm.api_base`, then
	the route's own environment variables (ENDPOINT_VARIABLES, as litellm's main.py reads them)."""
	import os

	import litellm

	names = ENDPOINT_VARIABLES.get(model_id.split("/", 1)[0], ())
	found = [litellm.api_base, *(os.environ.get(n) for n in names)]
	return {_clean(v) for v in found if v and str(v).strip()}


def _clean(url: str) -> str:
	return str(url).strip().rstrip("/")


def complete_json(
	model: str,
	system: str,
	text: str,
	schema: dict,
	*,
	attachments: list[Attachment] | None = None,
	schema_name: str = "answer",
	agreed: str | None = None,
) -> Answer:
	"""One request to a Flow Model: `system` instructions, then a user turn with `text` and the attachments; the
	answer must be a JSON object matching `schema`. The caller checks the user's permission to use the feature;
	this checks only that the model can be called and, with `agreed`, that the route the request takes is the one agreed
	to (resolved once, for both the check and the call). Raises VectoError: AI_NOT_SET_UP, AI_FILE_TYPE, AI_TIMEOUT,
	AI_AUTH, AI_RATE_LIMIT, AI_MODEL_NOT_FOUND, AI_FAILED, AI_BAD_ANSWER."""
	if not model_ready(model):
		raise VectoError(
			"AI_NOT_SET_UP",
			_("The AI model {0} isn't available.").format(model or "''"),
			_("A System Manager turns it on in Settings → Models, or a TMS Admin picks another one."),
		)
	try:
		model_id, api_base, config = _route(model)
	except Exception:
		# A provider turned off, a missing Grove key: Flow's message names Frappe's screens, not Vecto's codes.
		raise VectoError(
			"AI_NOT_SET_UP",
			_("The AI model {0} can't be used: its provider isn't set up.").format(model),
			_("A System Manager checks the provider in Settings → Models."),
		) from None
	if agreed is not None and _fingerprint(model_id, api_base) != agreed:
		raise VectoError(
			"AI_NOT_SET_UP",
			_("The AI model {0}'s provider or endpoint changed since reading was turned on.").format(model),
			_("A TMS Admin turns Intake Reads Documents off and on again for it."),
		)
	content = [{"type": "text", "text": text}, *(_part(a) for a in attachments or ())]
	params = {
		# Only generation options from the Flow Model's Extra Params: an endpoint, key or fallback model there would
		# send documents somewhere reading wasn't agreed to, and request fields would change what's asked.
		**{k: v for k, v in (config.get("model_params") or {}).items() if k in GENERATION_OPTIONS},
		"model": model_id,
		"messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
		# A custom endpoint with no key of its own gets a placeholder: without one litellm would send the server's
		# own provider key (OPENAI_API_KEY…) to it.
		"api_key": config.get("api_key") or (NO_KEY if api_base else None),
		"api_base": api_base,
		"timeout": TIMEOUT_SECONDS,
		"max_tokens": MAX_TOKENS,
		"num_retries": 0,  # one call, one audit row: a retry could send the document twice
		"response_format": {
			"type": "json_schema",
			"json_schema": {"name": schema_name, "schema": schema, "strict": True},
		},
		"stream": False,
		# No litellm logging callbacks: they'd see the email and attachments, which Vecto's audit leaves out.
		"no-log": True,
		# Nor litellm's response cache, if the server has one: the answer quotes the documents.
		"cache": {"no-cache": True, "no-store": True},
	}
	started = time.monotonic()
	try:
		import litellm

		response = litellm.completion(**{k: v for k, v in params.items() if v is not None})
	except Exception as e:
		raise _error_for(e) from None
	duration_ms = int((time.monotonic() - started) * 1000)
	usage = getattr(response, "usage", None)
	raw = (response.choices[0].message.content or "") if response.choices else ""
	try:
		values = json.loads(raw)
	except ValueError:
		values = None  # truncated or not JSON at all
	answer = Answer(
		values=values if isinstance(values, dict) else {},
		model=model,
		input_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
		output_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
		duration_ms=duration_ms,
	)
	if not isinstance(values, dict):
		error = VectoError(
			"AI_BAD_ANSWER",
			_("The AI model's answer couldn't be read."),
			_("Try again, or pick a model that supports structured answers."),
		)
		error.answer = answer  # the call was made, and may be billed: the audit keeps its token counts
		raise error
	return answer


@dataclass
class ToolCall:
	id: str
	name: str
	arguments: str  # JSON text, as the model wrote it


@dataclass
class ChatTurn:
	"""One model reply in a chat: its text, the tools it asked for, its token counts and why it stopped."""

	text: str = ""
	tool_calls: list[ToolCall] = field(default_factory=list)
	# None until the provider sends usage: a reported 0 stays 0, a missing count is estimated by the caller.
	input_tokens: int | None = None
	output_tokens: int | None = None
	finish_reason: str | None = None
	stopped: bool = False  # the person pressed Stop while it streamed


def chat_turn(
	model: str,
	messages: list[dict],
	*,
	tools: list[dict] | None = None,
	max_tokens: int = MAX_TOKENS,
	agreed: set[str] | frozenset[str] = frozenset(),
	on_text=None,
	should_stop=None,
	own: tuple[str, str, str] | None = None,
) -> ChatTurn:
	"""One streamed request to a Flow Model in a chat (brief 0049): OpenAI-style `messages` and `tools`. `on_text`
	gets each piece of text as it arrives; `should_stop()` is asked between pieces. The request goes only to a
	destination in `agreed` (TMS Settings `chat_consent`). Never logged or cached. Raises VectoError: AI_NOT_SET_UP,
	AI_TIMEOUT, AI_AUTH, AI_RATE_LIMIT, AI_MODEL_NOT_FOUND, AI_FAILED.

	`own`: (route, model ID, key) for a model from a person's own key (brief 0050): sent to the provider's public
	endpoint with that key, never through a Flow Model; `model` is then only its name in messages."""
	if own:
		model_id, api_base, config = _own_route(*own)
	else:
		model_id, api_base, config = _company_route(model)
	if _fingerprint(model_id, api_base) not in agreed:
		raise VectoError(
			"AI_NOT_SET_UP",
			_("The AI model {0}'s provider or endpoint isn't one chat was turned on for.").format(model),
			_("A TMS Admin turns Chat Sends Data to the Provider off and on again in Vecto Settings."),
		)
	return _stream(model_id, api_base, config, messages, tools, max_tokens, on_text, should_stop)


OWN_ROUTES = frozenset({"anthropic", "openai"})


def own_destination(route: str) -> str:
	"""The agreement fingerprint of a provider's public endpoint, where own keys go."""
	return fingerprint(f"{route}|")


def _own_route(route: str, model_id: str, api_key: str) -> tuple[str, str | None, dict]:
	if route not in OWN_ROUTES or not model_id or not api_key:
		raise VectoError(
			"AI_NOT_SET_UP", _("Your own key can't be used for this model."), _("Add the key again.")
		)
	full = f"{route}/{model_id}"
	if _server_reroutes(full) or _server_endpoints(full):
		# The server's litellm settings would send the person's key or the chat somewhere other than the provider.
		raise VectoError(
			"AI_NOT_SET_UP",
			_("This server's AI settings would send your key's requests elsewhere."),
			_(
				"A System Manager removes litellm's endpoint, alias, fallback and debug settings on this server."
			),
		)
	return full, None, {"api_key": api_key}


def _company_route(model: str) -> tuple[str, str | None, dict]:
	if not model_ready(model):
		raise VectoError(
			"AI_NOT_SET_UP",
			_("The AI model {0} isn't available.").format(model or "''"),
			_("A System Manager turns it on in Settings → Models, or a TMS Admin picks another one."),
		)
	try:
		model_id, api_base, config = _route(model)
	except VectoError:
		raise
	except Exception:
		raise VectoError(
			"AI_NOT_SET_UP",
			_("The AI model {0} can't be used: its provider isn't set up.").format(model),
			_("A System Manager checks the provider in Settings → Models."),
		) from None
	return model_id, api_base, config


def _stream(model_id, api_base, config, messages, tools, max_tokens, on_text, should_stop) -> ChatTurn:
	params = {
		**{k: v for k, v in (config.get("model_params") or {}).items() if k in GENERATION_OPTIONS},
		"model": model_id,
		"messages": messages,
		"tools": tools or None,
		"api_key": config.get("api_key") or (NO_KEY if api_base else None),
		"api_base": api_base,
		"timeout": TIMEOUT_SECONDS,
		"max_tokens": max_tokens,
		"num_retries": 0,
		"stream": True,
		"stream_options": {"include_usage": True},
		"no-log": True,
		"cache": {"no-cache": True, "no-store": True},
	}
	turn = ChatTurn()
	calls: dict[int, dict] = {}
	try:
		import litellm

		stream = litellm.completion(**{k: v for k, v in params.items() if v is not None})
		for chunk in stream:
			usage = getattr(chunk, "usage", None)
			if usage:
				# A count may come in its own chunk: keep each one the provider sent (a 0 too), never unset one.
				prompt, completion = (getattr(usage, k, None) for k in ("prompt_tokens", "completion_tokens"))
				if prompt is not None:
					turn.input_tokens = int(prompt)
				if completion is not None:
					turn.output_tokens = int(completion)
			for choice in getattr(chunk, "choices", None) or ():
				delta = getattr(choice, "delta", None)
				if getattr(choice, "finish_reason", None):
					turn.finish_reason = choice.finish_reason
				if not delta:
					continue
				if getattr(delta, "content", None):
					turn.text += delta.content
					if on_text:
						on_text(delta.content)
				for call in getattr(delta, "tool_calls", None) or ():
					slot = calls.setdefault(
						int(getattr(call, "index", 0) or 0), {"id": "", "name": "", "arguments": ""}
					)
					slot["id"] = getattr(call, "id", None) or slot["id"]
					fn = getattr(call, "function", None)
					if fn is not None:
						slot["name"] = getattr(fn, "name", None) or slot["name"]
						slot["arguments"] += getattr(fn, "arguments", None) or ""
			if should_stop and should_stop():
				turn.stopped = True
				break
	except VectoError:
		raise
	except Exception as e:
		error = _error_for(e)
		# What the provider wrote before it failed (text and tool-call arguments), so the caller can count it.
		# The counts the provider sent before it failed, if any.
		error.usage = (turn.input_tokens, turn.output_tokens)
		error.partial_chars = len(turn.text) + sum(
			len(c["name"]) + len(c["arguments"]) for c in calls.values()
		)
		raise error from None
	turn.tool_calls = [
		ToolCall(c["id"] or f"call_{i}", c["name"], c["arguments"])
		for i, c in sorted(calls.items())
		if c["name"]
	]
	return turn


def check_attachment(attachment: Attachment) -> None:
	"""Raises AI_FILE_TYPE for a file the model can't read (before any call is made)."""
	if attachment.content_type != PDF_TYPE and attachment.content_type not in IMAGE_TYPES:
		raise VectoError(
			"AI_FILE_TYPE",
			_("{0} can't be read by the AI model.").format(attachment.name or attachment.content_type),
			_("PDFs and images (PNG, JPEG, GIF, WebP) are read; other files are filed by hand."),
		)


def sniff_type(data: bytes) -> str | None:
	"""The type a file's first bytes say it is (not its name): PDF, PNG, JPEG, GIF or WebP; None for anything else."""
	head = bytes(data[:16])
	if head.startswith(b"%PDF-"):
		return PDF_TYPE
	if head.startswith(b"\x89PNG\r\n\x1a\n"):
		return "image/png"
	if head.startswith(b"\xff\xd8\xff"):
		return "image/jpeg"
	if head[:6] in (b"GIF87a", b"GIF89a"):
		return "image/gif"
	if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
		return "image/webp"
	return None


def file_part(attachment: Attachment) -> dict:
	"""A file as a part of a chat message's content (brief 0051): what _part sends with a complete_json request."""
	return _part(attachment)


def _part(attachment: Attachment) -> dict:
	check_attachment(attachment)
	data = base64.b64encode(attachment.data).decode("ascii")
	if attachment.content_type == PDF_TYPE:
		return {"type": "file", "file": {"file_data": f"data:{PDF_TYPE};base64,{data}"}}
	return {"type": "image_url", "image_url": {"url": f"data:{attachment.content_type};base64,{data}"}}


def _error_for(e: Exception) -> VectoError:
	"""A VectoError for a failed call. The provider's own message is left out: it can quote the request."""
	names = {cls.__name__ for cls in type(e).__mro__}
	if names & TIMEOUT_ERRORS:
		return VectoError("AI_TIMEOUT", _("The AI model didn't answer in time."), _("Try again later."))
	if names & AUTH_ERRORS:
		return VectoError(
			"AI_AUTH",
			_("The AI provider refused the key."),
			_("A System Manager checks the provider's key in Settings → Models."),
		)
	if names & LIMIT_ERRORS:
		return VectoError(
			"AI_RATE_LIMIT",
			_("The AI provider is busy or the usage limit was reached."),
			_("Try again later."),
		)
	if names & NOT_FOUND_ERRORS:
		return VectoError(
			"AI_MODEL_NOT_FOUND",
			_("The AI provider doesn't know this model."),
			_("A System Manager checks the Model ID in Settings → Models."),
		)
	return VectoError("AI_FAILED", _("The AI model couldn't be reached."), _("Try again later."))


# --- a provider's model list (brief 0050) -------------------------------------------------------------------------

LIST_TIMEOUT_SECONDS = 10
LIST_MAX_BYTES = 2_000_000
LIST_URLS = {
	"anthropic": "https://api.anthropic.com/v1/models?limit=1000",
	"openai": "https://api.openai.com/v1/models",
}
# OpenAI lists every model it has; these aren't chat models.
NOT_CHAT = (
	"embedding",
	"tts",
	"whisper",
	"dall-e",
	"audio",
	"realtime",
	"transcribe",
	"image",
	"moderation",
	"search",
	"davinci",
	"babbage",
	"sora",
)


def endpoint_url(base_url: str | None) -> str:
	"""An OpenAI-compatible Base URL as Vecto stores it: https, a host, no user, password, query or fragment (a key
	there would be stored and shown), no trailing slash. Raises VectoError INVALID_BASE_URL."""
	from urllib.parse import urlsplit

	url = str(base_url or "").strip()
	try:
		parts = urlsplit(url)
		parts.port  # a port that isn't a number raises here
	except ValueError:
		parts = None
	if (
		not parts
		or parts.scheme != "https"
		or not parts.hostname
		or parts.username
		or parts.password
		or parts.query
		or parts.fragment
	):
		raise VectoError(
			"INVALID_BASE_URL",
			_("The Base URL must be an https address with no user, password or query, such as {0}.").format(
				"https://llm.example.com/v1"
			),
			_("Check the address your server answers on."),
		)
	return url.rstrip("/")


def list_models(route: str, api_key: str | None = None, base_url: str | None = None) -> list[dict]:
	"""The models a provider offers this key: [{model_id, title}]. One GET to the provider's model list (Anthropic's
	and OpenAI's own, or `base_url`/models for an OpenAI-compatible server), with a short timeout, no redirects (the
	key goes to that address only) and nothing logged. Raises VectoError: INVALID_BASE_URL, AI_AUTH (key refused or
	missing), AI_UNREACHABLE, AI_NO_MODEL_LIST (a compatible server without /models), AI_NOT_OPENAI (not an OpenAI-style answer),
	AI_RATE_LIMIT, AI_FAILED."""
	import requests

	if route not in ROUTES:
		raise VectoError("AI_NOT_SET_UP", _("Vecto can't connect this provider."))
	if route in NEEDS_ENDPOINT:
		url = endpoint_url(base_url) + "/models"
		shown = _shown_endpoint(endpoint_url(base_url))  # a path may carry a token: never in a message
	else:
		url, shown = LIST_URLS[route], LIST_URLS[route].split("/v1")[0]
		if not api_key:
			raise VectoError(
				"AI_AUTH", _("Add the API key."), _("Paste the key from your provider's console.")
			)
	headers = {"Accept": "application/json"}
	if route == "anthropic":
		headers.update({"x-api-key": api_key, "anthropic-version": "2023-06-01"})
	elif api_key:
		headers["Authorization"] = f"Bearer {api_key}"
	try:
		with requests.get(
			url, headers=headers, timeout=LIST_TIMEOUT_SECONDS, allow_redirects=False, stream=True
		) as response:
			status = response.status_code
			body = b""
			if 200 <= status < 300:
				for piece in response.iter_content(65536):
					body += piece
					if len(body) > LIST_MAX_BYTES:
						raise VectoError(
							"AI_NOT_OPENAI",
							_("{0} sent back more than a model list.").format(shown),
							_("Check the Base URL."),
						)
	except VectoError:
		raise
	except requests.Timeout:
		raise VectoError(
			"AI_UNREACHABLE",
			_("{0} didn't answer in {1} seconds.").format(shown, LIST_TIMEOUT_SECONDS),
			_("Check that the server running Vecto can reach it."),
		) from None
	except Exception:
		raise VectoError(
			"AI_UNREACHABLE",
			_("Vecto couldn't reach {0}.").format(shown),
			_("Check the address and that the server running Vecto can reach it."),
		) from None
	if status in (401, 403):
		raise VectoError(
			"AI_AUTH",
			_("{0} refused the key.").format(shown),
			_("Check the key, or create a new one in your provider's console."),
		)
	if status == 429:
		raise VectoError("AI_RATE_LIMIT", _("{0} is busy.").format(shown), _("Try again in a minute."))
	if 300 <= status < 400:
		raise VectoError(
			"AI_NOT_OPENAI",
			_("{0} sent Vecto somewhere else.").format(shown),
			_("Use the address the server answers on, without redirects."),
		)
	if status in (404, 405) and route in NEEDS_ENDPOINT:
		raise VectoError(
			"AI_NO_MODEL_LIST",
			_("{0} has no /models list.").format(shown),
			_("Check the Base URL (it usually ends in /v1), or type the Model IDs."),
		)
	if status >= 400:
		raise VectoError(
			"AI_FAILED", _("{0} answered with an error ({1}).").format(shown, status), _("Try again later.")
		)
	try:
		data = json.loads(body)
		rows = data["data"]
		if not isinstance(rows, list):
			raise ValueError("not a list")
		found = [
			{"model_id": str(r["id"]), "title": str(r.get("display_name") or r["id"])}
			for r in rows
			if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"].strip()
		]
	except Exception:
		raise VectoError(
			"AI_NOT_OPENAI",
			_("{0} didn't answer like an OpenAI-style server.").format(shown),
			_("The server must support /v1/models and /v1/chat/completions."),
		) from None
	if route == "openai":
		found = [m for m in found if not any(w in m["model_id"].lower() for w in NOT_CHAT)]
	return found
