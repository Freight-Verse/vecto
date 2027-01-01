# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Settings → AI Models (brief 0050 part 1): a TMS Admin connects a model provider and chooses who can use which model,
without opening Frappe's own Settings → Models.

- Models and keys stay Frappe Flow's (decision 2): Vecto writes Flow Provider and Flow Model, and keeps what Flow
  can't hold (display name, tag, note, order, default for roles) on a Vecto AI Model row per Flow Model.
- Flow lets only System Managers write its records; TMS Admins may connect a provider (board 179), so this service
  checks the role itself and writes them with ignore_permissions (DECISION_LOG 2026-12-31).
- A key is never sent back: screens see Set and its last four characters. A saved key is only ever sent to the
  address it was saved with.
"""

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_datetime

from vecto.exceptions import VectoError
from vecto.integrations import llm
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly

ADMIN_ROLES = {"TMS Admin", "System Manager"}
# The three providers Vecto connects (decision 1). Azure, Bedrock and Vertex come later.
KINDS = {
	"anthropic": {"label": "Anthropic", "route": "anthropic", "api": "Anthropic API"},
	"openai": {"label": "OpenAI", "route": "openai", "api": "OpenAI API"},
	"openai_compatible": {
		"label": "OpenAI-Compatible",
		"route": "custom_openai",
		"api": "OpenAI-compatible endpoint",
	},
}
TAGS = ("Best", "Balanced", "Fast")
# Roles that use Vecto in Desk, offered for Who Can Use and Default For (portal and API-only roles can't chat).
CHAT_ROLES = (
	"TMS Admin",
	"Dispatcher",
	"Carrier Manager",
	"TMS Finance",
	"Account Manager",
	"Tracking Rep",
	"Claims Manager",
)
MAX_MODELS = 50  # models one connect may turn on
MAX_FETCHED = 100  # new models one fetch may add
SAVEPOINT = "vecto_ai_models"
ON_FAILURE = ("Show the Problem", "Try the Next Model")
DEFAULT_FIELDS = (
	"chat_model",
	"chat_on_failure",
	"chat_let_choose",
	"chat_max_tool_calls",
	"chat_daily_tokens",
)


# --- who and what -----------------------------------------------------------------------------------------------


def can_manage(user: str | None = None) -> bool:
	"""TMS Admins and System Managers connect providers and choose models (proposal 1)."""
	user = user or frappe.session.user
	return user == "Administrator" or bool(ADMIN_ROLES & set(frappe.get_roles(user)))


def _not_permitted() -> dict:
	return _error(
		"NOT_PERMITTED",
		_("Only TMS Admins can connect a provider or change AI models."),
		_("Ask a TMS Admin."),
	)


def _bad(code: str, message: str, field: str | None = None, hint: str | None = None) -> VectoError:
	"""A VectoError that names the field it is about."""
	e = VectoError(code, message, hint)
	e.field = field
	return e


def _result(dry_run: bool) -> dict:
	return {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": []}


def _check_kind(kind: str) -> None:
	if kind not in KINDS:
		raise _bad(
			"INVALID_VALUE",
			_("Pick Anthropic, OpenAI or OpenAI-Compatible."),
			field="kind",
		)


def provider_name(kind: str) -> str:
	"""The Flow Provider a kind is saved as: Flow names a provider by its litellm prefix. An OpenAI-compatible server
	is `custom_openai` on Frappe 16.61; newer Flow names a server of one's own freely and sets its API instead."""
	if kind == "openai_compatible":
		return "openai_compatible" if _custom_api() else "custom_openai"
	return kind


def _custom_api() -> bool:
	return frappe.get_meta("Flow Provider").has_field("api")


def _kind_of(provider: str | None) -> str | None:
	return next((k for k in KINDS if provider and provider_name(k) == provider), None)


def _bare(model_id: str) -> str:
	"""A Flow Model ID without its provider prefix, as the provider names the model."""
	return cstr(model_id).split("/", 1)[-1]


def _last4(secret: str | None) -> str | None:
	return secret[-4:] if secret and len(secret) >= 8 else None


def _provider_key(name: str) -> str | None:
	if not frappe.db.exists("Flow Provider", name):
		return None
	# Read here only to show its last four characters or to test it at its own address; never returned.
	return frappe.get_doc("Flow Provider", name).get_password("api_key", raise_exception=False) or None


def _shown_url(url: str | None) -> str:
	"""A Base URL as screens and previews show it: scheme, host and port, with "/…" for a path (a gateway may carry a
	token in its path); never a user, password, path or query. Only for showing: compare with `_same_url`."""
	try:
		return llm._shown_endpoint(cstr(url))
	except ValueError:
		return ""


def _same_url(a: str | None, b: str | None) -> bool:
	"""Whether two Base URLs are the same address, path included: a saved key goes only to the address it was
	saved with."""
	return cstr(a).strip().rstrip("/") == cstr(b).strip().rstrip("/")


def _elsewhere(kind: str, base_url: str | None = None) -> bool:
	"""Anthropic or OpenAI set up in Frappe with a Base URL of its own (a gateway): Vecto doesn't manage that one, so
	its saved key never goes to the provider's public address."""
	if kind == "openai_compatible":
		return False
	if base_url is None:
		base_url = frappe.db.get_value("Flow Provider", provider_name(kind), "base_url")
	return bool(cstr(base_url).strip())


def _check_here(kind: str) -> None:
	if _elsewhere(kind):
		raise VectoError(
			"MANAGED_ELSEWHERE",
			_("{0} uses its own Base URL, set in Frappe's Settings → Models.").format(
				_(KINDS[kind]["label"])
			),
			_("Change it there, or clear its Base URL to manage it here."),
		)


def _flow_takes(name: str, model_id: str) -> bool:
	"""Whether Flow Model accepts `<provider>/<id>` (its own pattern): a server may list IDs it can't hold."""
	from frappe.flow.doctype.flow_model.flow_model import MODEL_ID_PATTERN

	return bool(MODEL_ID_PATTERN.match(f"{name}/{model_id}"))


def guess_tag(model_id: str) -> str:
	"""A first tag for a model found at a provider; the admin changes it."""
	name = _bare(model_id).lower()
	if any(w in name for w in ("haiku", "mini", "nano", "flash", "lite", "small")):
		return "Fast"
	if any(w in name for w in ("opus", "fable", "mythos", "-pro", "o3", "large")):
		return "Best"
	if any(w in name for w in ("sonnet", "gpt", "medium")):
		return "Balanced"
	return ""


# --- reading ----------------------------------------------------------------------------------------------------


def overview() -> dict:
	"""Settings → AI Models: {providers, models, defaults, roles, chat_on, modified}. TMS Admins only.

	A provider: {kind, label, api, provider, state (connected, no_key, off, not_set_up), key_last4, base_url,
	active_models, models}. A model: {name (the Flow Model), title, flow_title, provider, provider_label, kind,
	model_id, tag, note, roles, default_for, enabled, reads_files, sort_order, ready, version}."""
	if not can_manage():
		raise VectoError("NOT_PERMITTED", _("Only TMS Admins can see AI Models."), _("Ask a TMS Admin."))
	models = _models()
	cards = []
	for kind, spec in KINDS.items():
		name = provider_name(kind)
		row = frappe.db.get_value("Flow Provider", name, ["enabled", "base_url"], as_dict=True)
		key = _provider_key(name) if row else None
		mine = [m for m in models if m["provider"] == name]
		if not row:
			state = "not_set_up"
		elif _elsewhere(kind, row.base_url):
			state = "elsewhere"
		elif not cint(row.enabled):
			state = "off"
		elif kind == "openai_compatible":
			state = "connected" if row.base_url else "not_set_up"
		else:
			state = "connected" if key else "no_key"
		cards.append(
			{
				"kind": kind,
				"label": _(spec["label"]),
				"api": _(spec["api"]),
				"provider": name if row else None,
				"state": state,
				"key_set": bool(key),
				"key_last4": _last4(key),
				"base_url": _shown_url(row.base_url) if row else "",
				"active_models": sum(1 for m in mine if m["enabled"]),
				"models": len(mine),
			}
		)
	values = frappe.db.get_singles_dict("TMS Settings")
	meta = frappe.get_meta("TMS Settings")

	def setting(field):
		value = values.get(field)
		if value in (None, ""):
			value = meta.get_field(field).default
		return cint(value) if meta.get_field(field).fieldtype in ("Int", "Check") else value

	used = {r for m in models for r in (*m["roles"], *m["default_for"])}
	return {
		"providers": cards,
		"models": models,
		"defaults": {f: setting(f) for f in DEFAULT_FIELDS},
		"on_failure_options": list(ON_FAILURE),
		"roles": [*CHAT_ROLES, *sorted(used - set(CHAT_ROLES))],
		"chat_on": bool(cint(values.get("chat_sends_data"))),
		"personal": _personal(values),
		"modified": cstr(frappe.db.get_single_value("TMS Settings", "modified")),
	}


def _personal(values: dict) -> dict:
	"""Board 125's Personal Keys section: on, the roles that may add keys, If Your Key Fails, and how many people have
	a key (never whose)."""
	from vecto.services import ai_keys

	people = frappe.db.sql("select count(distinct person) from `tabVecto AI Personal Key`")[0][0]
	return {
		"on": bool(cint(values.get("personal_keys_on"))),
		"roles": ai_keys.key_roles(),
		"on_failure": values.get("personal_on_failure") or ai_keys.ON_FAILURE[0],
		"on_failure_options": list(ai_keys.ON_FAILURE),
		"people": cint(people),
	}


def save_personal_keys(values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Board 125's Personal Keys: Let People Add Their Own Keys (`on`), Roles That Can Add Keys (`roles`; none: TMS
	Admins only) and If Your Key Fails (`on_failure`). Turning keys on agrees that chats with own keys go to
	Anthropic's and OpenAI's public endpoints, as the preview says (DECISION_LOG 2026-12-31). Returns {ok, dry_run,
	replayed, preview, errors} (codes: NOT_PERMITTED, FIELD_NOT_EDITABLE, INVALID_VALUE, RECORD_CHANGED, NO_CHANGE,
	VALIDATION)."""
	from vecto.services import ai_keys

	result = _result(dry_run)
	if not can_manage():
		result["errors"] = [_not_permitted()]
		return result
	values = dict(values or {})
	extra = [f for f in values if f not in ("on", "roles", "on_failure")]
	if extra:
		result["errors"] = [
			_error("FIELD_NOT_EDITABLE", _("{0} can't be changed here.").format(extra[0]), field=extra[0])
		]
		return result
	try:
		roles = _roles_arg(values["roles"], "roles") if "roles" in values else None
	except VectoError as e:
		result["errors"] = [_error(e.code, e.message, field="roles")]
		return result
	if "on_failure" in values and values["on_failure"] not in ai_keys.ON_FAILURE:
		result["errors"] = [
			_error(
				"INVALID_VALUE",
				_("If Your Key Fails is {0} or {1}.").format(*ai_keys.ON_FAILURE),
				field="on_failure",
			)
		]
		return result
	doc = frappe.get_doc("TMS Settings")
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		result["errors"] = [
			_error(
				"RECORD_CHANGED", _("Someone changed Vecto AI settings since you opened them."), _("Reload.")
			)
		]
		return result
	was = _personal(frappe.db.get_singles_dict("TMS Settings"))
	changes, notes = [], []
	if "on" in values and bool(cint(values["on"])) != was["on"]:
		on = bool(cint(values["on"]))
		changes.append(
			field_change(
				"TMS Settings",
				"TMS Settings",
				"personal_keys_on",
				_("Off") if on else _("On"),
				_("On") if on else _("Off"),
			)
		)
		if on:
			notes.append(
				_(
					"Chats with people's own keys will be sent to Anthropic and OpenAI at their public endpoints "
					"(api.anthropic.com, api.openai.com): only what the person can see, per question. Their provider "
					"bills them."
				)
			)
		else:
			notes.append(_("Own keys stop being used at once. People keep their keys and can remove them."))
	if roles is not None and sorted(roles) != sorted(was["roles"]):
		changes.append(
			field_change(
				"TMS Settings",
				"TMS Settings",
				"personal_key_roles",
				", ".join(was["roles"]) or _("TMS Admins only"),
				", ".join(roles) or _("TMS Admins only"),
			)
		)
	if "on_failure" in values and values["on_failure"] != was["on_failure"]:
		changes.append(
			field_change(
				"TMS Settings", "TMS Settings", "personal_on_failure", was["on_failure"], values["on_failure"]
			)
		)
	if not changes:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	result["preview"] = preview(changes=changes, notifications=notes)
	mark = realtime_mark()
	frappe.db.savepoint(SAVEPOINT)
	try:
		from vecto.services.settings import _fill_defaults

		_fill_defaults(doc)  # a Single saves whole: settings never stored keep their defaults
		if "on" in values:
			doc.personal_keys_on = int(bool(cint(values["on"])))
		if roles is not None:
			doc.set("personal_key_roles", [{"role": r} for r in roles])
		if "on_failure" in values:
			doc.personal_on_failure = values["on_failure"]
		elif not doc.personal_on_failure:
			doc.personal_on_failure = ai_keys.ON_FAILURE[0]
		doc.save()
	except (frappe.ValidationError, VectoError) as e:
		rollback_quietly(SAVEPOINT, mark)
		frappe.clear_last_message()
		result.update(preview=None, errors=[_error("VALIDATION", cstr(getattr(e, "message", None) or e))])
		return result
	if dry_run:
		rollback_quietly(SAVEPOINT, mark)
	result["ok"] = True
	return result


def _models() -> list[dict]:
	"""Every Flow Model that can chat or could (not an embedding model), with its Vecto AI Model row, in the picker's
	order."""
	# get_all: Flow Model's own permission is for Flow Users; can_manage was checked by the caller.
	flows = frappe.get_all(
		"Flow Model",
		filters={"embedding": 0},
		fields=["name", "title", "enabled", "provider", "model_id", "modified"],
	)
	if not flows:
		return []
	names = [f.name for f in flows]
	rows = {
		r.flow_model: r
		for r in frappe.get_all(
			"Vecto AI Model",
			filters={"flow_model": ("in", names)},
			fields=[
				"name",
				"flow_model",
				"display_name",
				"tag",
				"note",
				"reads_files",
				"sort_order",
				"modified",
			],
		)
	}
	roles: dict[str, list] = {}
	for r in frappe.get_all(
		"Has Role",
		filters={"parenttype": "Flow Model", "parent": ("in", names)},
		fields=["parent", "role"],
		order_by="idx asc",
	):
		roles.setdefault(r.parent, []).append(r.role)
	defaults: dict[str, list] = {}
	if rows:
		for r in frappe.get_all(
			"Has Role",
			filters={"parenttype": "Vecto AI Model", "parent": ("in", [r.name for r in rows.values()])},
			fields=["parent", "role"],
			order_by="idx asc",
		):
			defaults.setdefault(r.parent, []).append(r.role)
	out = []
	for f in flows:
		row = rows.get(f.name)
		kind = _kind_of(f.provider)
		out.append(
			{
				"name": f.name,
				"title": (row.display_name if row else None) or f.title or f.name,
				"flow_title": f.title,
				"provider": f.provider,
				"provider_label": _(KINDS[kind]["label"]) if kind else cstr(f.provider),
				"kind": kind,
				"model_id": _bare(f.model_id),
				"tag": (row.tag if row else "") or "",
				"note": (row.note if row else "") or "",
				"roles": roles.get(f.name, []),
				"default_for": defaults.get(row.name, []) if row else [],
				"enabled": bool(cint(f.enabled)),
				"reads_files": bool(row and cint(row.reads_files)),
				"sort_order": cint(row.sort_order) if row else 0,
				"ready": bool(cint(f.enabled) and llm.model_ready(f.name) and llm.describe(f.name)),
				"version": _version(f.modified, row.modified if row else None),
			}
		)
	# Ordered rows first, then by title; ties by the Flow Model's name, so the order never moves on reload.
	out.sort(key=lambda m: (m["sort_order"] == 0, m["sort_order"], m["title"].lower(), m["name"]))
	return out


def _version(flow_modified, row_modified) -> str:
	"""What a screen sends back to save a model: both records' last change, so either changing is noticed."""
	return f"{cstr(get_datetime(flow_modified))}|{cstr(get_datetime(row_modified)) if row_modified else ''}"


def picker_rows() -> dict:
	"""For the chat: each Flow Model's display name, tag, note, order and Reads Files, and the roles each is the
	default for: {flow_model: {title, tag, note, sort_order, reads_files, default_for}}. Not permission-checked: the chat filters by who may
	use each model."""
	rows = frappe.get_all(
		"Vecto AI Model",
		fields=["name", "flow_model", "display_name", "tag", "note", "sort_order", "reads_files"],
	)
	defaults: dict[str, set] = {}
	if rows:
		for r in frappe.get_all(
			"Has Role",
			filters={"parenttype": "Vecto AI Model", "parent": ("in", [r.name for r in rows])},
			fields=["parent", "role"],
		):
			defaults.setdefault(r.parent, set()).add(r.role)
	return {
		r.flow_model: {
			"title": r.display_name or None,
			"tag": r.tag or "",
			"note": r.note or "",
			"sort_order": cint(r.sort_order),
			"reads_files": bool(cint(r.reads_files)),
			"default_for": defaults.get(r.name, set()),
		}
		for r in rows
	}


# --- testing a provider -----------------------------------------------------------------------------------------


def _typed_key(api_key: str | None) -> str | None:
	"""The key typed, or None. A key of only asterisks is Frappe's placeholder for "keep the saved one", which would
	leave the old key in place (even at a new address): refused."""
	key = cstr(api_key).strip() or None
	if key and set(key) == {"*"}:
		raise _bad("INVALID_VALUE", _("Paste the real key."), field="api_key")
	return key


def _key_and_url(kind: str, api_key: str | None, base_url: str | None) -> tuple[str | None, str | None, bool]:
	"""The key and address a test or connect uses: the one typed, else the saved key, but only at the address it was
	saved with (a saved key never goes to a new address). Returns (key, base_url, saved_key_used)."""
	_check_here(kind)
	name = provider_name(kind)
	key = _typed_key(api_key)
	if kind == "openai_compatible" and not cstr(base_url).strip() and not key:
		# No address given: the saved one (screens only see it without its path).
		base_url = frappe.db.get_value("Flow Provider", name, "base_url")
	url = llm.endpoint_url(base_url) if kind == "openai_compatible" else None
	if key:
		return key, url, False
	saved_url = (
		frappe.db.get_value("Flow Provider", name, "base_url") if kind == "openai_compatible" else None
	)
	if kind == "openai_compatible" and not _same_url(saved_url, url):
		return None, url, False  # no saved key, or one saved for another address
	saved = _provider_key(name)
	return saved, url, bool(saved)


def test_provider(
	kind: str,
	api_key: str | None = None,
	base_url: str | None = None,
	model_ids: list[str] | None = None,
) -> dict:
	"""Asks the provider which models this key may use. Nothing is saved. Returns {ok, models: [{model_id, title,
	tag, tools, known (a Flow Model already has it)}], errors} (codes: NOT_PERMITTED, MANAGED_ELSEWHERE, INVALID_VALUE,
	INVALID_BASE_URL, AI_AUTH, AI_UNREACHABLE, AI_NOT_OPENAI, AI_RATE_LIMIT, AI_FAILED)."""
	out = {"ok": False, "models": [], "errors": []}
	if not can_manage():
		out["errors"] = [_not_permitted()]
		return out
	try:
		_check_kind(kind)
		ids = _model_ids(model_ids)
		key, url, _saved = _key_and_url(kind, api_key, base_url)
		try:
			found = llm.list_models(KINDS[kind]["route"], key, url)
		except VectoError as e:
			# A server with no model list still works when the admin typed its Model IDs (board 183).
			if not (ids and e.code == "AI_NO_MODEL_LIST" and kind == "openai_compatible"):
				raise
			found = []
	except VectoError as e:
		out["errors"] = [_error(e.code, e.message, e.hint, field=getattr(e, "field", None))]
		return out
	if ids:
		titles = {m["model_id"]: m["title"] for m in found}
		found = [{"model_id": i, "title": titles.get(i, i)} for i in ids]
	known = _known(kind)
	saved_tags = dict(
		frappe.get_all(
			"Vecto AI Model",
			filters={"flow_model": ("in", list(known.values()) or [""])},
			fields=["flow_model", "tag"],
			as_list=True,
		)
	)
	tools = kind != "openai_compatible" or None  # Anthropic's and OpenAI's chat models call tools

	def tag_of(model_id):
		# A model Vecto has keeps the tag an admin gave it; a new one gets a first guess.
		return saved_tags.get(known[model_id]) or "" if model_id in known else guess_tag(model_id)

	name = provider_name(kind)
	out["skipped"] = [m["model_id"] for m in found if not _flow_takes(name, m["model_id"])][:50]
	found = [m for m in found if _flow_takes(name, m["model_id"])]
	out["models"] = [
		{**m, "tag": tag_of(m["model_id"]), "tools": tools, "known": m["model_id"] in known}
		for m in found[:500]
	]
	out["ok"] = True
	return out


def _model_ids(value) -> list[str]:
	if value in (None, "", []):
		return []
	if isinstance(value, str):
		value = [v for v in value.replace(",", "\n").splitlines()]
	if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
		raise _bad("INVALID_VALUE", _("Model IDs are a list of text."), field="model_ids")
	ids = list(dict.fromkeys(v.strip() for v in value if v.strip()))
	if len(ids) > MAX_MODELS:
		raise _bad("INVALID_VALUE", _("At most {0} Model IDs.").format(MAX_MODELS), field="model_ids")
	return ids


def _models_of(name: str, fields: list[str], **filters) -> list:
	"""A provider's Flow Models: linked to it, or with no link and a model ID Flow resolves to it."""
	fields = list({"name", "model_id", "provider", "creation", *fields})
	linked = frappe.get_all(
		"Flow Model", filters={"provider": name, **filters}, fields=fields, order_by="creation asc"
	)
	unlinked = frappe.get_all(
		"Flow Model",
		filters={"provider": ("is", "not set"), "model_id": ("like", f"{name}/%"), **filters},
		fields=fields,
		order_by="creation asc",
	)
	rows = linked + [r for r in unlinked if llm._inferred_provider(r.model_id) == name]
	return sorted(rows, key=lambda r: (r.creation, r.name))


def _known(kind: str) -> dict[str, str]:
	"""The provider's models Vecto already has: {bare model ID: Flow Model} (the oldest for an ID)."""
	known: dict[str, str] = {}
	for r in _models_of(provider_name(kind), [], embedding=0):
		known.setdefault(_bare(r.model_id), r.name)
	return known


# --- connecting -------------------------------------------------------------------------------------------------


def connect(
	kind: str,
	*,
	api_key: str | None = None,
	base_url: str | None = None,
	models: list | None = None,
	default_model: str | None = None,
	destinations: list[str] | None = None,
	version: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Connects a provider for the whole company (boards 179, 184): saves its key (and Base URL), turns the chosen
	models on, and makes one the default for everyone if asked. New models are for TMS Admins until roles are added.

	`models`: [{model_id, title?, tag?}]. `default_model`: one of their model IDs. Returns {ok, dry_run, replayed,
	preview, destinations (with chat on: what Confirm agrees to), version (the provider's), errors}: Confirm sends
	destinations and version back (codes: NOT_PERMITTED, MANAGED_ELSEWHERE, INVALID_VALUE, INVALID_BASE_URL, NO_KEY,
	MODEL_KEY, RECORD_CHANGED, DESTINATIONS_CHANGED, VALIDATION)."""
	result = {**_result(dry_run), "destinations": [], "version": None}
	if not can_manage():
		result["errors"] = [_not_permitted()]
		return result
	try:
		_check_kind(kind)
		chosen = _chosen(models)
		key, url, saved_used = _key_and_url(kind, api_key, base_url)
	except VectoError as e:
		result["errors"] = [_error(e.code, e.message, e.hint, field=getattr(e, "field", None))]
		return result
	if not key and kind != "openai_compatible":
		result["errors"] = [
			_error(
				"NO_KEY", _("Add the API key."), _("Paste the key and test the connection."), field="api_key"
			)
		]
		return result
	ids = [m["model_id"] for m in chosen]
	if default_model and default_model not in ids:
		result["errors"] = [
			_error(
				"INVALID_VALUE",
				_("The default model must be one of the models you turn on."),
				field="default_model",
			)
		]
		return result
	spec, name = KINDS[kind], provider_name(kind)
	existing = frappe.db.get_value("Flow Provider", name, ["enabled", "base_url", "modified"], as_dict=True)
	# Confirm applies to the provider and models the preview saw ("new" when there was none): one another admin
	# changed since (an address, a key, a model's access or tag) is refused, so nothing changes unseen.
	result["version"] = _connect_version(name, existing)
	if not dry_run and version != result["version"]:
		result["errors"] = [
			_error(
				"RECORD_CHANGED",
				_("{0} changed since the preview.").format(_(spec["label"])),
				_("Preview again."),
			)
		]
		return result
	# A key or address nobody tested here is checked at the provider before it's saved, so a refused key never
	# replaces a working one (a compatible server without a model list still connects: board 183).
	if (api_key or "").strip() or (kind == "openai_compatible" and not saved_used and url):
		try:
			llm.list_models(spec["route"], key, url)
		except VectoError as e:
			if not (kind == "openai_compatible" and e.code == "AI_NO_MODEL_LIST"):
				result["errors"] = [
					_error(e.code, e.message, e.hint, field=getattr(e, "field", None) or "api_key")
				]
				return result
	had_key = bool(_provider_key(name)) if existing else False
	values = frappe.db.get_singles_dict("TMS Settings")
	chat_on = bool(cint(values.get("chat_sends_data")))
	mark = realtime_mark()
	frappe.db.savepoint(SAVEPOINT)
	try:
		changes, notes, made = _write_connect(kind, name, key, url, saved_used, chosen, existing, had_key)
		if default_model:
			flow = made[default_model]
			before = values.get("chat_model")
			if before != flow:
				changes.append(
					field_change(
						"TMS Settings",
						"TMS Settings",
						"chat_model",
						_model_title(before) if before else None,
						_model_title(flow),
					)
				)
		sent_to = _save_settings(
			default_model and made[default_model], list(made.values()) if chat_on else []
		)
		agreed = sorted(w["destination"] for w in sent_to)
		if destinations is not None and not (
			isinstance(destinations, list) and all(isinstance(d, str) for d in destinations)
		):
			raise _bad("INVALID_VALUE", _("destinations must be a list."), field="destinations")
		# Confirm agrees only to the destinations its preview named: an endpoint changed in between is refused.
		if not dry_run and agreed and sorted(destinations or []) != agreed:
			raise _bad(
				"DESTINATIONS_CHANGED",
				_("Where these models send chats changed since the preview."),
				hint=_("Preview again and check where chats will go."),
			)
		result["destinations"] = agreed
	except (frappe.ValidationError, VectoError) as e:
		rollback_quietly(SAVEPOINT, mark)
		frappe.clear_last_message()
		code = getattr(e, "code", None) or "VALIDATION"
		result["errors"] = [
			_error(
				code,
				cstr(getattr(e, "message", None) or e),
				getattr(e, "hint", None),
				field=getattr(e, "field", None),
			)
		]
		return result
	if chat_on:
		# Each destination the agreement adds, as the request is routed (a model may have its own endpoint).
		for where in sent_to:
			notes.append(
				_(
					"Chats with these models will be sent to {0} at {1}: only what the person can see, per question."
				).format(where["provider"], where["endpoint"] or _("its public API"))
			)
	else:
		notes.append(
			_("Nothing is sent to {0} until chat is turned on in Vecto Settings.").format(_(spec["label"]))
		)
	result["preview"] = preview(changes=changes, notifications=notes)
	if dry_run:
		rollback_quietly(SAVEPOINT, mark)
	result["ok"] = True
	return result


def _chosen(models) -> list[dict]:
	if isinstance(models, str):
		models = json.loads(models or "[]")
	if not isinstance(models, list) or not models:
		raise _bad("INVALID_VALUE", _("Turn on at least one model."), field="models")
	if len(models) > MAX_MODELS:
		raise _bad("INVALID_VALUE", _("At most {0} models.").format(MAX_MODELS), field="models")
	out, seen = [], set()
	for m in models:
		m = {"model_id": m} if isinstance(m, str) else m
		if not isinstance(m, dict) or not cstr(m.get("model_id")).strip():
			raise _bad("INVALID_VALUE", _("Each model needs its Model ID."), field="models")
		model_id = cstr(m["model_id"]).strip()
		# No "tag": Vecto guesses one (or keeps the saved one); "" is the admin's No Tag.
		tag = cstr(m["tag"]).strip() if "tag" in m and m["tag"] is not None else None
		if tag and tag not in TAGS:
			raise _bad("INVALID_VALUE", _("A tag is Best, Balanced or Fast."), field="models")
		if model_id in seen:
			continue
		seen.add(model_id)
		out.append({"model_id": model_id, "title": cstr(m.get("title")).strip()[:140], "tag": tag})
	return out


def _write_connect(kind, name, key, url, saved_used, chosen, existing, had_key):
	"""Saves the provider and turns its models on, inside the caller's savepoint. Returns (changes, notes, made:
	{model_id: Flow Model})."""
	spec = KINDS[kind]
	changes, notes = [], []
	provider = frappe.get_doc("Flow Provider", name) if existing else frappe.new_doc("Flow Provider")
	if not existing:
		provider.provider = name
	if kind == "openai_compatible" and _custom_api():
		provider.api = "chat_completions"
	moved = kind == "openai_compatible" and existing and not _same_url(existing.base_url, url)
	if moved:
		_check_model_keys(name)
	provider.enabled = 1
	if kind == "openai_compatible":
		provider.base_url = url
	if key and not saved_used:
		provider.api_key = key
	elif moved:
		provider.api_key = None  # a key saved for the old address never goes to the new one
	changes.append(
		field_change(
			"Flow Provider",
			name,
			"provider",
			None if not existing else (_("On") if cint(existing.enabled) else _("Off")),
			_("{0} · Connected").format(_(spec["label"])),
		)
	)
	if kind == "openai_compatible" and (not existing or moved):
		changes.append(
			field_change(
				"Flow Provider",
				name,
				"base_url",
				_shown_url(existing.base_url) if existing else None,
				_shown_url(url),
			)
		)
	key_after = bool(key) if (key and not saved_used) or moved else had_key
	if (key and not saved_used) or (had_key and moved):
		changes.append(
			field_change(
				"Flow Provider",
				name,
				"api_key",
				_("Set") if had_key else _("Not Set"),
				(_("Replaced") if had_key else _("Set (Hidden)")) if key_after else _("Cleared"),
			)
		)
	_flow_save(provider)
	known = _known(kind)
	made, turned_on = {}, []
	admins_only, kept = [], []
	next_order = _next_order()
	for m in chosen:
		flow_name = known.get(m["model_id"])
		if flow_name:
			flow = frappe.get_doc("Flow Model", flow_name)
			roles = [r.role for r in flow.get("roles") or []]
			if roles:
				# Turned on again with the roles it already had: they can use it at once.
				kept.append(
					_("{0} keeps who can use it: {1}.").format(_model_title(flow.name), ", ".join(roles))
				)
			else:
				admins_only.append(flow.name)
			if not cint(flow.enabled):
				flow.enabled = 1
				_flow_save(flow)
				turned_on.append(_model_title(flow.name))
		else:
			flow = frappe.new_doc("Flow Model")
			flow.update(
				{
					"title": _free_title(m["title"] or m["model_id"], _(spec["label"])),
					"enabled": 1,
					"embedding": 0,
					"provider": name,
					"model_id": f"{name}/{m['model_id']}",
				}
			)
			_flow_save(flow, insert=True)
			turned_on.append(flow.title)
			admins_only.append(flow.name)
		made[m["model_id"]] = flow.name
		if not frappe.db.exists("Vecto AI Model", {"flow_model": flow.name}):
			row = frappe.new_doc("Vecto AI Model")
			row.update(
				{
					"flow_model": flow.name,
					"tag": guess_tag(m["model_id"]) if m["tag"] is None else m["tag"],
					"sort_order": next_order,
				}
			)
			next_order += 10
			row.insert(ignore_permissions=True)  # can_manage was checked; TMS Admins may write these anyway
		elif m["tag"] is not None:
			row = frappe.get_doc("Vecto AI Model", {"flow_model": flow.name})
			if (row.tag or "") != m["tag"]:
				changes.append(field_change("Vecto AI Model", row.name, "tag", row.tag or None, m["tag"]))
				row.tag = m["tag"]
				row.save(ignore_permissions=True)
	if moved:
		# Models left out of this connect would follow the provider to the new address: they're turned off until an
		# admin turns them on again, so nothing goes there that the preview didn't name.
		chosen_names = set(made.values())
		left = [
			r
			for r in _models_of(name, ["enabled", "base_url"])
			if cint(r.enabled) and r.name not in chosen_names and not cstr(r.base_url).strip()
		]
		for r in left:
			doc = frappe.get_doc("Flow Model", r.name)
			doc.enabled = 0
			_flow_save(doc)
		if left:
			changes.append(
				field_change(
					"Flow Model",
					None,
					"enabled",
					_("On"),
					_("Off (they would move to the new address): {0}").format(
						", ".join(_model_title(r.name) for r in left)
					),
				)
			)
	if turned_on:
		changes.append(
			field_change(
				"Flow Model",
				None,
				"enabled",
				None,
				_("{0}: {1}").format(len(turned_on), ", ".join(turned_on)),
			)
		)
	else:
		notes.append(_("Every model you chose is on already."))
	if admins_only:
		notes.append(_("Only TMS Admins can use these models until you allow more roles in AI Models."))
	notes.extend(kept)
	return changes, notes, made


def _check_model_keys(provider: str) -> None:
	"""A model with a key of its own and no Base URL follows its provider's address: moving the provider would send
	that key to the new server. Refused until the model has its own address or a new key."""
	if not frappe.get_meta("Flow Model").has_field("api_key"):
		return
	held = []
	for row in _models_of(provider, ["base_url"]):
		if cstr(row.base_url).strip():
			continue
		if frappe.get_doc("Flow Model", row.name).get_password("api_key", raise_exception=False):
			held.append(row.name)
	if held:
		raise _bad(
			"MODEL_KEY",
			_("{0} have keys of their own that would go to the new address.").format(", ".join(held[:5])),
			hint=_(
				"In Frappe's Settings → Models, give them their own Base URL or clear their keys, then connect again."
			),
			field="base_url",
		)


def _flow_save(doc, *, insert: bool = False) -> None:
	# ignore_permissions: Flow lets only System Managers write its providers and models; TMS Admins may connect a
	# provider (brief 0050, proposal 1; DECISION_LOG 2026-12-31). can_manage() was checked by every caller.
	if insert:
		doc.insert(ignore_permissions=True)
	else:
		doc.save(ignore_permissions=True)


def _free_title(title: str, label: str) -> str:
	"""A Flow Model title no other model has (Flow names models by title)."""
	title = cstr(title).strip()[:120] or label
	if title.lower().startswith("own:"):
		title = title[4:].strip() or label  # "own:…" names an own key's model (brief 0050)
	if not frappe.db.exists("Flow Model", title):
		return title
	candidate = f"{title} ({label})"
	n = 2
	while frappe.db.exists("Flow Model", candidate):
		candidate = f"{title} ({label} {n})"
		n += 1
	return candidate


def _next_order() -> int:
	top = frappe.db.sql("select max(sort_order) from `tabVecto AI Model`")
	return (cint(top[0][0]) if top else 0) + 10


def _model_title(flow_model: str | None) -> str | None:
	if not flow_model:
		return None
	shown = frappe.db.get_value("Vecto AI Model", {"flow_model": flow_model}, "display_name")
	return shown or frappe.db.get_value("Flow Model", flow_model, "title") or flow_model


def _save_settings(chat_model: str | None, new_models: list[str]) -> list[dict]:
	"""Inside the caller's savepoint: makes `chat_model` the default, and, with chat on, agrees to the new models'
	destinations. Returns those destinations ({provider, endpoint, destination}, one each), for the preview to name
	every one it agrees to."""
	if not chat_model and not new_models:
		return []
	from vecto.services.settings import _fill_defaults

	doc = frappe.get_doc("TMS Settings")
	_fill_defaults(doc)
	if chat_model:
		doc.chat_model = chat_model
	seen: dict[str, dict] = {}
	for m in new_models:
		w = llm.describe(m) if llm.model_ready(m) else None
		if w and w["destination"] not in seen:
			seen[w["destination"]] = w
	doc.flags.chat_add_destinations = list(seen)
	doc.save(ignore_permissions=True)  # can_manage was checked; TMS Admins write TMS Settings anyway
	frappe.clear_document_cache("TMS Settings", "TMS Settings")
	return list(seen.values())


# --- a model's settings -----------------------------------------------------------------------------------------

MODEL_FIELDS = ("display_name", "tag", "note", "sort_order", "reads_files", "default_for", "roles", "enabled")


def save_model(
	name: str,
	values: dict,
	*,
	version: str | None = None,
	defaults_from: list[str] | None = None,
	dry_run: bool = True,
) -> dict:
	"""Changes how a model shows and who can use it (board 125's side form): display name, tag, note, order, Reads
	Images and PDFs, Default For (roles), Who Can Use (roles; none: TMS Admins only) and Active. A role is the
	default for one model: making it this one's takes it from the other. Returns {ok, dry_run, replayed, preview,
	defaults_from (with Default For: the models its roles move from; Confirm sends it back), errors} (codes:
	NOT_PERMITTED, NOT_FOUND, RECORD_CHANGED, FIELD_NOT_EDITABLE, INVALID_VALUE, NO_CHANGE, VALIDATION)."""
	result = _result(dry_run)
	if not can_manage():
		result["errors"] = [_not_permitted()]
		return result
	if not frappe.db.exists("Flow Model", name) or cint(frappe.db.get_value("Flow Model", name, "embedding")):
		result["errors"] = [_error("NOT_FOUND", _("No chat model {0}.").format(name), field="name")]
		return result
	values = dict(values or {})
	errors = _check_model_values(values)
	if errors:
		result["errors"] = errors
		return result
	flow = frappe.get_doc("Flow Model", name)
	row_name = frappe.db.get_value("Vecto AI Model", {"flow_model": name})
	row = frappe.get_doc("Vecto AI Model", row_name) if row_name else frappe.new_doc("Vecto AI Model")
	if version and version != _version(flow.modified, row.modified if row_name else None):
		result["errors"] = [
			_error(
				"RECORD_CHANGED",
				_("Someone changed this model since you opened it."),
				_("Reload AI Models and make your change again."),
			)
		]
		return result
	changes, notes = [], []
	flow_changed = False
	shown = row.display_name or flow.title
	for field in ("display_name", "tag", "note"):
		if field in values and cstr(values[field]).strip() != cstr(row.get(field)):
			changes.append(
				field_change(
					"Vecto AI Model",
					shown,
					field,
					row.get(field) or None,
					cstr(values[field]).strip() or None,
				)
			)
			row.set(field, cstr(values[field]).strip())
	for field in ("sort_order", "reads_files"):
		if field in values and cint(values[field]) != cint(row.get(field)):
			changes.append(
				field_change("Vecto AI Model", shown, field, cint(row.get(field)), cint(values[field]))
			)
			row.set(field, cint(values[field]))
	if "default_for" in values:
		now = [r.role for r in row.default_for]
		after = list(dict.fromkeys(values["default_for"]))
		if set(now) != set(after):
			changes.append(
				field_change(
					"Vecto AI Model", shown, "default_for", ", ".join(now) or None, ", ".join(after) or None
				)
			)
			row.set("default_for", [{"role": r} for r in after])
	if "roles" in values:
		now = [r.role for r in flow.roles]
		after = list(dict.fromkeys(values["roles"]))
		if set(now) != set(after):
			changes.append(
				field_change(
					"Flow Model",
					shown,
					"roles",
					", ".join(now) or _("TMS Admins only"),
					", ".join(after) or _("TMS Admins only"),
				)
			)
			flow.set("roles", [{"role": r} for r in after])
			flow_changed = True
	if "enabled" in values and cint(values["enabled"]) != cint(flow.enabled):
		changes.append(
			field_change(
				"Flow Model", shown, "enabled", bool(cint(flow.enabled)), bool(cint(values["enabled"]))
			)
		)
		flow.enabled = cint(values["enabled"])
		flow_changed = True
		if not flow.enabled and frappe.db.get_single_value("TMS Settings", "chat_model") == name:
			notes.append(
				_("This is the default model: chats start with the next active model until you pick another.")
			)
	if not changes:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	# A role's default must be a model that role may use, or its people silently get another one.
	may = {r.role for r in flow.get("roles") or []}
	defaults = (
		values["default_for"] if "default_for" in values else [r.role for r in row.get("default_for") or []]
	)
	cannot = [r for r in defaults if not ((r in may or "Desk User" in may) if may else r in ADMIN_ROLES)]
	if cannot:
		result["errors"] = [
			_error(
				"INVALID_VALUE",
				_("{0} can't use this model, so it can't be their default.").format(", ".join(cannot)),
				_("Add them to Who Can Use first."),
				field="default_for",
			)
		]
		return result
	if "default_for" in values:
		# The other models these roles move from, as the preview named them: Confirm sends them back, and a role that
		# moved to another model in between needs a fresh preview.
		result["defaults_from"] = _holders(name, values["default_for"])
		if not dry_run and sorted(defaults_from or []) != result["defaults_from"]:
			result["errors"] = [
				_error(
					"RECORD_CHANGED",
					_("Another model became a default for these roles since the preview."),
					_("Preview again."),
					field="default_for",
				)
			]
			return result
	mark = realtime_mark()
	frappe.db.savepoint(SAVEPOINT)
	try:
		if "default_for" in values:
			notes += _take_defaults(name, values["default_for"])
		if flow_changed:
			_flow_save(flow)
		if not row_name:
			row.flow_model = name
			row.sort_order = row.sort_order or _next_order()
			row.insert(ignore_permissions=True)  # can_manage was checked
		else:
			row.save(ignore_permissions=True)
	except (frappe.ValidationError, VectoError) as e:
		rollback_quietly(SAVEPOINT, mark)
		frappe.clear_last_message()
		result["errors"] = [
			_error(getattr(e, "code", None) or "VALIDATION", cstr(getattr(e, "message", None) or e))
		]
		return result
	result["preview"] = preview(changes=changes, notifications=notes)
	if dry_run:
		rollback_quietly(SAVEPOINT, mark)
	result["ok"] = True
	return result


def _roles_arg(value, field: str) -> list[str]:
	"""A list of existing role names, without repeats. Raises VectoError INVALID_VALUE."""
	if not isinstance(value, list) or not all(isinstance(r, str) for r in value):
		raise _bad("INVALID_VALUE", _("Roles are a list of role names."), field=field)
	if any(not frappe.db.exists("Role", r) for r in value):
		raise _bad("INVALID_VALUE", _("No such role."), field=field)
	return list(dict.fromkeys(value))


def _check_model_values(values: dict) -> list[dict]:
	errors = []
	for field, value in values.items():
		if field not in MODEL_FIELDS:
			errors.append(
				_error("FIELD_NOT_EDITABLE", _("{0} can't be changed here.").format(field), field=field)
			)
		elif field == "tag" and cstr(value).strip() and cstr(value).strip() not in TAGS:
			errors.append(_error("INVALID_VALUE", _("A tag is Best, Balanced or Fast."), field=field))
		elif field in ("default_for", "roles"):
			if not isinstance(value, list) or not all(isinstance(r, str) for r in value):
				errors.append(_error("INVALID_VALUE", _("Roles are a list of role names."), field=field))
			elif any(not frappe.db.exists("Role", r) for r in value):
				errors.append(_error("INVALID_VALUE", _("No such role."), field=field))
		elif field in ("display_name", "note") and len(cstr(value)) > 140:
			errors.append(_error("INVALID_VALUE", _("At most 140 characters."), field=field))
		elif field == "sort_order" and not (0 <= cint(value) <= 100000):
			errors.append(_error("INVALID_VALUE", _("The order is from 0 to 100,000."), field=field))
	return errors


def _connect_version(name: str, existing) -> str:
	"""The provider's, its models' and the company default's state as one value: Confirm must match what the preview
	read, so a default another admin picked meanwhile isn't overwritten unseen."""
	default = cstr(frappe.db.get_single_value("TMS Settings", "chat_model"))
	if not existing:
		return hashlib.sha256(f"new|{default}".encode()).hexdigest()[:16]
	models = _models_of(name, ["modified"])
	rows = frappe.get_all(
		"Vecto AI Model",
		filters={"flow_model": ("in", [m.name for m in models] or [""])},
		fields=["name", "modified"],
	)
	parts = [default, str(existing.modified), *sorted(f"{r.name}@{r.modified}" for r in [*models, *rows])]
	return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def _holders(model: str, roles: list[str]) -> list[str]:
	"""Which other models hold these roles as their default now: ["role|Vecto AI Model", …], sorted."""
	if not roles:
		return []
	held = frappe.get_all(
		"Has Role",
		filters={"parenttype": "Vecto AI Model", "parentfield": "default_for", "role": ("in", roles)},
		fields=["parent", "role"],
	)
	mine = frappe.db.get_value("Vecto AI Model", {"flow_model": model}, "name")
	return sorted(f"{h.role}|{h.parent}" for h in held if h.parent != mine)


def _take_defaults(model: str, roles: list[str]) -> list[str]:
	"""Takes these roles from any other model's Default For (a role has one default). Returns what the preview says."""
	notes = []
	if not roles:
		return notes
	held = frappe.get_all(
		"Has Role",
		filters={"parenttype": "Vecto AI Model", "role": ("in", roles)},
		fields=["parent", "role"],
	)
	for parent in sorted({h.parent for h in held}):
		other = frappe.get_doc("Vecto AI Model", parent)
		if other.flow_model == model:
			continue
		taken = [r.role for r in other.default_for if r.role in roles]
		other.set("default_for", [r for r in other.default_for if r.role not in roles])
		other.save(ignore_permissions=True)  # can_manage was checked
		notes.append(
			_("{0} is no longer the default for {1}.").format(
				_model_title(other.flow_model), ", ".join(taken)
			)
		)
	return notes


def validate_model_row(doc) -> None:
	"""Vecto AI Model, on every save (Desk and REST too): a chat model, and a role is the default for one model."""
	if cint(frappe.db.get_value("Flow Model", doc.flow_model, "embedding")):
		frappe.throw(_("{0} is an embedding model, not a chat model.").format(doc.flow_model))
	roles = [r.role for r in doc.default_for]
	if len(roles) != len(set(roles)):
		frappe.throw(_("A role is listed twice under Default For."))
	if not roles:
		return
	# Two admins giving one role to two models at once: TMS Settings' rows are the shared lock, taken first, and the
	# check reads what the other committed while this one waited (a locking read, not the transaction's snapshot).
	frappe.db.get_singles_dict("TMS Settings", for_update=True)
	held = frappe.qb.DocType("Has Role")
	clash = (
		frappe.qb.from_(held)
		.select(held.parent, held.role)
		.where(held.parenttype == "Vecto AI Model")
		.where(held.parentfield == "default_for")
		.where(held.role.isin(roles))
		.where(held.parent != (doc.name or ""))
		.limit(1)
		.for_update()
		.run(as_dict=True)
	)
	if clash:
		other = frappe.db.get_value("Vecto AI Model", clash[0].parent, "flow_model")
		frappe.throw(
			_("{0} is already the default model for {1}.").format(_model_title(other), clash[0].role),
			title=_("One Default per Role"),
		)


# --- chat defaults ------------------------------------------------------------------------------------------------


def save_defaults(values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Chat Defaults on AI Models: the default model, If a Provider Fails, Let People Choose a Model and Tool Calls
	per Answer. Through Vecto Settings' own update, so its checks and preview apply."""
	from vecto.services import settings

	values = dict(values or {})
	extra = [f for f in values if f not in DEFAULT_FIELDS]
	if extra:
		result = _result(dry_run)
		result["errors"] = [
			_error("FIELD_NOT_EDITABLE", _("{0} can't be changed here.").format(extra[0]), field=extra[0])
		]
		return result
	if "chat_on_failure" in values and values["chat_on_failure"] not in ON_FAILURE:
		result = _result(dry_run)
		result["errors"] = [
			_error(
				"INVALID_VALUE",
				_("If a Provider Fails is {0} or {1}.").format(*ON_FAILURE),
				field="chat_on_failure",
			)
		]
		return result
	if not can_manage():
		result = _result(dry_run)
		result["errors"] = [_not_permitted()]
		return result
	return settings.update(values, modified=modified, dry_run=dry_run)


# --- a provider's key and models ----------------------------------------------------------------------------------


def set_provider_key(
	kind: str,
	*,
	api_key: str | None = None,
	enabled: bool | None = None,
	version: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Adds or replaces a connected provider's key, or turns the provider on or off (board 125's cards). An empty key
	leaves the saved one. Returns {ok, dry_run, replayed, preview, errors} (codes: NOT_PERMITTED, MANAGED_ELSEWHERE, INVALID_VALUE,
	NOT_FOUND, RECORD_CHANGED, NO_CHANGE, VALIDATION). Confirm sends back the preview's `version`."""
	result = _result(dry_run)
	if not can_manage():
		result["errors"] = [_not_permitted()]
		return result
	try:
		_check_kind(kind)
	except VectoError as e:
		result["errors"] = [_error(e.code, e.message, field="kind")]
		return result
	try:
		_check_here(kind)
	except VectoError as e:
		result["errors"] = [_error(e.code, e.message, e.hint)]
		return result
	name = provider_name(kind)
	if not frappe.db.exists("Flow Provider", name):
		result["errors"] = [
			_error(
				"NOT_FOUND", _("{0} isn't connected.").format(_(KINDS[kind]["label"])), _("Connect it first.")
			)
		]
		return result
	try:
		key = _typed_key(api_key) or ""
	except VectoError as e:
		result["errors"] = [_error(e.code, e.message, e.hint, field="api_key")]
		return result
	doc = frappe.get_doc("Flow Provider", name)
	result["version"] = str(doc.modified)
	# Confirm saves the key at the address the preview had: a provider changed in between is refused.
	if not dry_run and (not version or get_datetime(version) != get_datetime(doc.modified)):
		result["errors"] = [
			_error(
				"RECORD_CHANGED",
				_("{0} changed since the preview.").format(_(KINDS[kind]["label"])),
				_("Preview again."),
			)
		]
		return result
	had = bool(doc.get_password("api_key", raise_exception=False))
	changes = []
	if key:
		# A key that the provider refuses never replaces a working one: tested at the saved address first.
		try:
			llm.list_models(KINDS[kind]["route"], key, doc.base_url if kind == "openai_compatible" else None)
		except VectoError as e:
			if not (kind == "openai_compatible" and e.code == "AI_NO_MODEL_LIST"):
				result["errors"] = [_error(e.code, e.message, e.hint, field="api_key")]
				return result
		changes.append(
			field_change(
				"Flow Provider",
				name,
				"api_key",
				_("Set") if had else _("Not Set"),
				_("Replaced") if had else _("Set (Hidden)"),
			)
		)
		doc.api_key = key
	if enabled is not None and cint(enabled) != cint(doc.enabled):
		changes.append(
			field_change("Flow Provider", name, "enabled", bool(cint(doc.enabled)), bool(cint(enabled)))
		)
		doc.enabled = cint(enabled)
	if not changes:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	notes = []
	if enabled is not None and not cint(enabled):
		notes.append(_("Nobody can chat with {0}'s models while it's off.").format(_(KINDS[kind]["label"])))
	mark = realtime_mark()
	frappe.db.savepoint(SAVEPOINT)
	try:
		_flow_save(doc)
	except frappe.ValidationError as e:
		rollback_quietly(SAVEPOINT, mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e))]
		return result
	result["preview"] = preview(changes=changes, notifications=notes)
	if dry_run:
		rollback_quietly(SAVEPOINT, mark)
	result["ok"] = True
	return result


def fetch_models(kind: str, *, model_ids: list[str] | None = None, dry_run: bool = True) -> dict:
	"""Reads a connected provider's current model list with its saved key and adds the models Vecto doesn't have yet,
	off (board 125: new models need no code change). `model_ids`: the preview's, sent with Confirm, so a list that
	changed in between adds nothing. Returns {ok, dry_run, replayed, preview, added, model_ids, errors} (codes:
	NOT_PERMITTED, MANAGED_ELSEWHERE, INVALID_VALUE, NOT_FOUND, NO_CHANGE, MODELS_CHANGED, and the provider's: AI_AUTH, AI_UNREACHABLE, AI_NOT_OPENAI,
	AI_RATE_LIMIT, AI_FAILED)."""
	result = {**_result(dry_run), "added": [], "model_ids": []}
	if not can_manage():
		result["errors"] = [_not_permitted()]
		return result
	try:
		_check_kind(kind)
		if model_ids is not None and not (
			isinstance(model_ids, list) and all(isinstance(i, str) for i in model_ids)
		):
			raise _bad("INVALID_VALUE", _("model_ids must be a list of model IDs."), field="model_ids")
		name = provider_name(kind)
		if not frappe.db.exists("Flow Provider", name):
			raise VectoError(
				"NOT_FOUND", _("{0} isn't connected.").format(_(KINDS[kind]["label"])), _("Connect it first.")
			)
		_check_here(kind)
		url = frappe.db.get_value("Flow Provider", name, "base_url") if kind == "openai_compatible" else None
		found = llm.list_models(KINDS[kind]["route"], _provider_key(name), url)
	except VectoError as e:
		result["errors"] = [_error(e.code, e.message, e.hint, field=getattr(e, "field", None))]
		return result
	known = _known(kind)
	skipped = [m["model_id"] for m in found if not _flow_takes(name, m["model_id"])]
	new = [m for m in found if m["model_id"] not in known and _flow_takes(name, m["model_id"])][:MAX_FETCHED]
	if not new:
		result["errors"] = [
			_error("NO_CHANGE", _("Vecto has every model {0} offers.").format(_(KINDS[kind]["label"])))
		]
		return result
	ids = [m["model_id"] for m in new]
	if not dry_run and (model_ids is None or sorted(model_ids) != sorted(ids)):
		# The provider's list changed since the preview: confirm adds only what the admin saw.
		result["errors"] = [
			_error(
				"MODELS_CHANGED",
				_("{0}'s model list changed since the preview.").format(_(KINDS[kind]["label"])),
				_("Fetch the models again."),
			)
		]
		return result
	result["model_ids"] = ids
	mark = realtime_mark()
	frappe.db.savepoint(SAVEPOINT)
	order = _next_order()
	try:
		for m in new:
			flow = frappe.new_doc("Flow Model")
			flow.update(
				{
					"title": _free_title(m["title"], _(KINDS[kind]["label"])),
					"enabled": 0,
					"embedding": 0,
					"provider": name,
					"model_id": f"{name}/{m['model_id']}",
				}
			)
			_flow_save(flow, insert=True)
			row = frappe.new_doc("Vecto AI Model")
			row.update({"flow_model": flow.name, "tag": guess_tag(m["model_id"]), "sort_order": order})
			order += 10
			row.insert(ignore_permissions=True)  # can_manage was checked
			result["added"].append(flow.title)
	except frappe.ValidationError as e:
		rollback_quietly(SAVEPOINT, mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e))]
		result["added"] = []
		return result
	result["preview"] = preview(
		changes=[
			field_change(
				"Flow Model",
				None,
				"enabled",
				None,
				_("{0} added, off: {1}").format(len(new), ", ".join(result["added"])),
			)
		],
		notifications=[
			_("Turn a model on in Models People Can Choose before anyone can use it."),
			*(
				[
					_("Left out, as their IDs can't be saved: {0}.").format(
						", ".join(skipped[:10]) + ("…" if len(skipped) > 10 else "")
					)
				]
				if skipped
				else []
			),
		],
	)
	if dry_run:
		rollback_quietly(SAVEPOINT, mark)
	result["ok"] = True
	return result
