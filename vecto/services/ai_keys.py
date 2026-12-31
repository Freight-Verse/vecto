# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Personal keys (brief 0050 part 2, boards 125, 132, 123): people add their own Anthropic or OpenAI key, and its
models show under My Models in the chat's picker.

- A key is one Vecto AI Personal Key per person and provider, readable only by that person: not TMS Admins, not System
  Managers (decision 3). It is never sent back: screens see its last four characters.
- A TMS Admin turns personal keys on and picks the roles that may add them; none picked: TMS Admins only. Turning them
  on is the admin's agreement that chats with own keys go to those providers' public endpoints (DECISION_LOG
  2026-12-31). Off, or a role lost: the keys stay but aren't used.
- A person's Start New Chats With is kept in their Vecto Layout for the chat (board 125).
"""

import frappe
from frappe import _
from frappe.utils import cint, cstr, now_datetime

from vecto.exceptions import VectoError
from vecto.integrations import llm
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly

DOCTYPE = "Vecto AI Personal Key"
ADMIN_ROLES = {"TMS Admin", "System Manager"}
KINDS = {"anthropic": "Anthropic", "openai": "OpenAI"}  # public endpoints only (brief 0050)
PREFIX = "own"  # a model from an own key is named own:<kind>:<model ID> in the picker and the chat
MAX_MODELS = 100
NAME_MAX = 140  # an own model's name, "own:<provider>:<model ID>", on conversations and messages
TITLE_MAX = 140
SAVEPOINT = "vecto_ai_keys"
ON_FAILURE = ("Show the Problem", "Use the Company Default")
LAYOUT_PAGE = "vecto-ai-chat"


# --- saving -------------------------------------------------------------------------------------------------------


def check_service_save(doc) -> None:
	"""Keys are saved and deleted only by this service: a plain save through Desk, REST or the generic tools is
	refused, so nobody writes another person's key."""
	if not doc.flags.get("vecto_ai_keys"):
		frappe.throw(_("Your own AI keys are changed only from My AI Models."), frappe.PermissionError)


def _save(doc, *, insert: bool = False):
	doc.flags.vecto_ai_keys = True
	# ignore_permissions: nobody may write keys by hand; this service checks the person and the policy (decision 3).
	if insert:
		return doc.insert(ignore_permissions=True)
	return doc.save(ignore_permissions=True)


def _delete(doc) -> None:
	doc.flags.vecto_ai_keys = True
	# The person's own key, checked above (decision 3). Permanently: a Deleted Document copy would show its owner,
	# provider, last four characters and models to System Managers.
	doc.delete(ignore_permissions=True, delete_permanently=True)


def _result(dry_run: bool) -> dict:
	return {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": []}


# --- who may ------------------------------------------------------------------------------------------------------


def key_roles() -> list[str]:
	"""Roles That Can Add Keys, as stored now."""
	return frappe.get_all(
		"Has Role",
		filters={"parenttype": "TMS Settings", "parentfield": "personal_key_roles"},
		pluck="role",
		order_by="idx asc",
	)


def may_add(user: str | None = None, values: dict | None = None) -> bool:
	"""Whether this person may add and use own keys now: personal keys on, a desk user, and one of the roles that may
	(none picked: TMS Admins only)."""
	from vecto.services.chat import _desk_user, _roles

	user = user or frappe.session.user
	values = values if values is not None else frappe.db.get_singles_dict("TMS Settings")
	if not cint(values.get("personal_keys_on")) or not _desk_user(user):
		return False
	roles = _roles(user) | (ADMIN_ROLES if user == "Administrator" else set())
	allowed = set(key_roles())
	return bool(roles & allowed) if allowed else bool(roles & ADMIN_ROLES)


def _not_permitted() -> dict:
	return _error(
		"NOT_PERMITTED",
		_("You may not add your own AI keys."),
		_("A TMS Admin turns on personal keys for your role in Settings → AI Models."),
	)


# --- names --------------------------------------------------------------------------------------------------------


def own_name(kind: str, model_id: str) -> str:
	return f"{PREFIX}:{kind}:{model_id}"


def parse(name: str | None) -> tuple[str, str] | None:
	"""(kind, model ID) of an own model's name, or None for a company model."""
	parts = cstr(name).split(":", 2)
	if len(parts) == 3 and parts[0] == PREFIX and parts[1] in KINDS and parts[2]:
		return parts[1], parts[2]
	return None


def _key_name(user: str, kind: str) -> str | None:
	return frappe.db.get_value(DOCTYPE, {"person": user, "provider_kind": kind})


def _keys(user: str, for_update: bool = False) -> list:
	names = frappe.get_all(DOCTYPE, filters={"person": user}, pluck="name", order_by="provider_kind asc")
	return [frappe.get_doc(DOCTYPE, n, for_update=for_update) for n in names]


# --- what the chat uses -------------------------------------------------------------------------------------------


def own_models(user: str, values: dict | None = None) -> list[dict]:
	"""The models this person's own keys turn on, as picker entries (group My Models), when they may use them."""
	if not may_add(user, values):
		return []
	out = []
	for doc in _keys(user):
		for row in doc.models:
			if cint(row.enabled):
				out.append(
					{
						"name": own_name(doc.provider_kind, row.model_id),
						"title": row.title or row.model_id,
						"provider": _(KINDS[doc.provider_kind]),
						"tag": "",
						"note": _("Your key"),
						"own": True,
					}
				)
	return out


def credentials(user: str, name: str) -> tuple[str, str, str]:
	"""(route, model ID, key) for an own model the person may use now. Raises VectoError NOT_SET_UP."""
	parsed = parse(name)
	doc_name = parsed and may_add(user) and _key_name(user, parsed[0])
	if doc_name:
		doc = frappe.get_doc(DOCTYPE, doc_name)
		row = next((r for r in doc.models if r.model_id == parsed[1] and cint(r.enabled)), None)
		key = doc.get_password("api_key", raise_exception=False)
		if row and key:
			return parsed[0], parsed[1], key
	raise VectoError(
		"NOT_SET_UP",
		_("Your own key for this model can't be used now."),
		_("Check My AI Models, or pick a company model."),
	)


def own_destinations() -> set[str]:
	"""Where own keys send chats: the two providers' public endpoints (the admin's switch agreed to them)."""
	return {llm.own_destination(k) for k in KINDS}


def saved_default(user: str) -> str | None:
	"""The person's Start New Chats With. An own model's is on their own key's model row, which only they read and only
	this service saves; a company model's is in their Vecto Layout for the chat. An own model named in a layout is
	ignored: TMS Admins can edit layouts, and must not pick what bills a person's key."""
	from vecto.services.layout import _row, layout_key

	for doc in _keys(user):
		for r in doc.models:
			if cint(r.is_default):
				return own_name(doc.provider_kind, r.model_id)
	row = _row(
		layout_key("User", user, LAYOUT_PAGE)
	)  # only the person's own row: no role or app layout sets it
	chat = (row["layout"].get("chat") if row else None) or {}
	value = (cstr(chat.get("default_model")) or None) if isinstance(chat, dict) else None
	return None if value and parse(value) else value


# --- the person's screen (board 132) ------------------------------------------------------------------------------


def mine() -> dict:
	"""My AI Models: {can_add, kinds, keys: [{kind, label, last_four, last_tested, added, models: [{model_id, title,
	enabled, company}]}], company_models, unavailable (company models their roles don't allow), choices (models a new
	chat may start with), defaults: {default_model, on_failure}}."""
	from vecto.services.chat import state

	user = frappe.session.user
	values = frappe.db.get_singles_dict("TMS Settings")
	now = state(user)
	saved = saved_default(user)
	company = [m for m in now["models"] if not m.get("own")]
	given = _company_ids(user)
	keys = []
	for doc in _keys(user):
		keys.append(
			{
				"kind": doc.provider_kind,
				"label": _(KINDS[doc.provider_kind]),
				"last_four": doc.last_four or "",
				"last_tested": cstr(doc.last_tested) or None,
				"added": cstr(doc.creation),
				"models": [
					{
						"model_id": r.model_id,
						"title": r.title or r.model_id,
						"enabled": bool(cint(r.enabled)),
						"company": r.model_id in given,  # the company already gives them this one
					}
					for r in doc.models
				],
			}
		)
	return {
		"can_add": may_add(user, values),
		"kinds": [{"kind": k, "label": _(v)} for k, v in KINDS.items()],
		"keys": keys,
		"company_models": company,
		"unavailable": [{"title": m["title"], "roles": m["roles"]} for m in now["unavailable"]],
		"choices": now["models"],
		"defaults": {
			# What they saved, while they may still use it; None means their role's default (`role_default`).
			"default_model": saved if any(m["name"] == saved for m in now["models"]) else None,
			"role_default": now["company_default"],
			# What answers when nothing is saved: the role's default, or with none, the first of their own models.
			"fallback": now["company_default"]
			or next((m["name"] for m in now["models"] if m.get("own")), None),
			"choose": now[
				"choose"
			],  # off: everyone starts with their role's default, and it can't be changed
			"on_failure": values.get("personal_on_failure") or ON_FAILURE[0],
		},
	}


def _company_ids(user: str) -> set[str]:
	"""Model IDs (without their route) of the company models this person may use: an own key's copy of one is off at
	first (board 132: "your company already gives you this one")."""
	from vecto.services.chat import models_for

	names = [m["name"] for m in models_for(user)]
	if not names:
		return set()
	ids = frappe.get_all("Flow Model", filters={"name": ("in", names)}, pluck="model_id")
	return {cstr(i).split("/", 1)[-1] for i in ids if i}


def _check_kind(kind: str) -> None:
	if kind not in KINDS:
		e = VectoError("INVALID_VALUE", _("Pick Anthropic or OpenAI."))
		e.field = "kind"
		raise e


def _typed(api_key: str | None) -> str | None:
	from vecto.services.ai_models import _typed_key

	return _typed_key(api_key)


def _listed(kind: str, key: str) -> list[dict]:
	"""The models the provider offers this key that can chat ([{model_id, title}]): raises the provider's problem, in
	words that don't name the provider (the AI Audit Log keeps error messages, and which provider is the person's)."""
	try:
		listed = llm.list_models(kind, key)
	except VectoError as e:
		neutral = {
			"AI_AUTH": _("The provider refused the key."),
			"AI_UNREACHABLE": _("Vecto couldn't reach the provider."),
			"AI_RATE_LIMIT": _("The provider is busy."),
		}
		raise VectoError(
			e.code, neutral.get(e.code, _("The provider couldn't list the key's models.")), e.hint
		) from None
	# Only models whose own name fits where chats keep it (Data, 140): a longer one could be saved but never asked.
	fits = [
		{**m, "title": cstr(m.get("title")).strip()[:TITLE_MAX] or m["model_id"][:TITLE_MAX]}
		for m in listed
		if m.get("model_id") and len(own_name(kind, m["model_id"])) <= NAME_MAX
	]
	return fits[:MAX_MODELS]


def test(kind: str, *, api_key: str | None = None) -> dict:
	"""Tests a key (the one typed, else the saved one) and lists its models; saves nothing. Returns {ok, models:
	[{model_id, title, company}], errors} (codes: NOT_PERMITTED, INVALID_VALUE, NO_KEY and the provider's AI_*)."""
	out = {"ok": False, "models": [], "errors": []}
	user = frappe.session.user
	if not may_add(user):
		out["errors"] = [_not_permitted()]
		return out
	try:
		_check_kind(kind)
		key = _typed(api_key)
		if not key:
			name = _key_name(user, kind)
			key = name and frappe.get_doc(DOCTYPE, name).get_password("api_key", raise_exception=False)
		if not key:
			out["errors"] = [_error("NO_KEY", _("Paste your key."), field="api_key")]
			return out
		listed = _listed(kind, key)
	except VectoError as e:
		out["errors"] = [_error(e.code, e.message, e.hint, field=getattr(e, "field", None) or "api_key")]
		return out
	company = _company_ids(user)
	out["models"] = [{**m, "company": m["model_id"] in company} for m in listed]
	out["ok"] = True
	return out


def _model_ids(models) -> list[str] | None:
	if models is None:
		return None
	if not isinstance(models, list) or not all(isinstance(m, str) for m in models):
		e = VectoError("INVALID_VALUE", _("models is a list of Model IDs."))
		e.field = "models"
		raise e
	return list(dict.fromkeys(m.strip() for m in models if m.strip()))


def save(
	kind: str,
	*,
	api_key: str | None = None,
	models: list | None = None,
	dry_run: bool = True,
) -> dict:
	"""Adds the person's own key for a provider, replaces it, or turns its models on and off (board 132). A typed key
	is tested at the provider first, and its models listed again; `models`: the Model IDs to turn on (none given on a
	new key: all but the ones the company already gives them). Returns {ok, dry_run, replayed, preview, errors}
	(codes: NOT_PERMITTED, INVALID_VALUE, NO_KEY, NO_CHANGE, VALIDATION and the provider's AI_*)."""
	result = _result(dry_run)
	user = frappe.session.user
	if not may_add(user):
		result["errors"] = [_not_permitted()]
		return result
	try:
		_check_kind(kind)
		key = _typed(api_key)
		chosen = _model_ids(models)
	except VectoError as e:
		result["errors"] = [_error(e.code, e.message, e.hint, field=getattr(e, "field", None) or "api_key")]
		return result
	name = _key_name(user, kind)
	if not name and not key:
		result["errors"] = [_error("NO_KEY", _("Paste your key."), field="api_key")]
		return result
	label = _(KINDS[kind])
	doc = frappe.get_doc(DOCTYPE, name, for_update=True) if name else frappe.new_doc(DOCTYPE)
	was = {r.model_id: (r.title, bool(cint(r.enabled))) for r in doc.get("models") or []}
	defaults = {r.model_id for r in doc.get("models") or [] if cint(r.is_default)}
	if key:
		try:
			listed = _listed(kind, key)
		except VectoError as e:
			result["errors"] = [_error(e.code, e.message, e.hint, field="api_key")]
			return result
		offered = {m["model_id"]: m.get("title") or m["model_id"] for m in listed}
	else:
		offered = {m: t for m, (t, _on) in was.items()}
	if chosen is None:
		company = _company_ids(user) if not name or key else set()
		on = {m for m in offered if (was[m][1] if m in was else m not in company)}
	else:
		unknown = [m for m in chosen if m not in offered]
		if unknown:
			result["errors"] = [
				_error(
					"INVALID_VALUE",
					# Not named: the AI Audit Log keeps error messages, and these are the person's own.
					_("Your key doesn't offer 1 of these models.")
					if len(unknown) == 1
					else _("Your key doesn't offer {0} of these models.").format(len(unknown)),
					_("Test the key and pick from its models."),
					field="models",
				)
			]
			return result
		on = set(chosen)
	changes = []
	if not name:
		changes.append(field_change(DOCTYPE, None, "provider_kind", None, label))
	if key:
		changes.append(
			field_change(
				DOCTYPE, name, "api_key", _("Set") if name else None, _("Replaced") if name else _("Set")
			)
		)
	# Every model on now, also one a replacement key no longer offers: the preview shows it going.
	before = {m for m, (_t, enabled) in was.items() if enabled}
	if on != before or set(offered) != set(was):  # by Model ID: two models may share a title
		known = {**{m: t for m, (t, _on) in was.items()}, **offered}
		titles = list(known.values())

		def shown(ids):  # a title two of the key's models share shows its Model ID too
			return sorted(f"{known[m]} ({m})" if titles.count(known[m]) > 1 else known[m] for m in ids)

		changes.append(
			field_change(
				DOCTYPE, name, "models", ", ".join(shown(before)) or None, ", ".join(shown(on)) or _("None")
			)
		)
	if not changes:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	# The notes don't name the provider: the audit and the replay record keep them, and TMS Admins read both.
	notes = [
		_("The provider bills your account for chats with these models, not the company's."),
		_(
			"What you ask, including company loads and customers, goes to the provider. Permissions, previews and "
			"the audit log stay the same; your admin sees the token count, never the key."
		),
	]
	result["preview"] = preview(changes=changes, notifications=notes)
	mark = realtime_mark()
	frappe.db.savepoint(SAVEPOINT)
	try:
		doc.update({"person": user, "provider_kind": kind})
		if key:
			doc.api_key = key
			doc.last_four = key[-4:]
			doc.last_tested = now_datetime()
		doc.set(
			"models",
			[
				# Start New Chats With stays on a model that's still on.
				{
					"model_id": m,
					"title": t,
					"enabled": int(m in on),
					"is_default": int(m in on and m in defaults),
				}
				for m, t in offered.items()
			],
		)
		_save(doc, insert=not name)
	except frappe.UniqueValidationError:  # another save added this provider's key meanwhile (the unique key)
		rollback_quietly(SAVEPOINT, mark)
		frappe.clear_last_message()
		result.update(
			preview=None,
			errors=[
				_error(
					"RECORD_CHANGED",
					_("You added this key meanwhile."),
					_("Reload, then change that key."),
				)
			],
		)
		return result
	except frappe.ValidationError, VectoError:
		rollback_quietly(SAVEPOINT, mark)
		frappe.clear_last_message()
		# Not Frappe's own words: a field-length error quotes the value, a model of the person's key (the AI Audit
		# Log keeps error messages).
		result.update(preview=None, errors=[_error("VALIDATION", _("The key couldn't be saved."))])
		return result
	if dry_run:
		rollback_quietly(SAVEPOINT, mark)
	result["ok"] = True
	return result


def remove(kind: str, *, dry_run: bool = True) -> dict:
	"""Removes the person's own key for a provider: the record goes, and its models leave My Models. Chats it answered
	stay. Returns {ok, dry_run, replayed, preview, errors} (codes: INVALID_VALUE, NOT_FOUND)."""
	result = _result(dry_run)
	user = frappe.session.user
	try:
		_check_kind(kind)
	except VectoError as e:
		result["errors"] = [_error(e.code, e.message, field="kind")]
		return result
	name = _key_name(user, kind)  # anyone may remove their own key, even after losing the role
	if not name:
		result["errors"] = [_error("NOT_FOUND", _("You have no key for that provider."))]
		return result
	doc = frappe.get_doc(DOCTYPE, name)
	on = sum(1 for r in doc.models if cint(r.enabled))
	# A count, not the titles: the AI Audit Log keeps the preview's notes, and TMS Admins read it.
	result["preview"] = preview(
		changes=[field_change(DOCTYPE, name, "api_key", _("Set"), _("Removed"))],
		notifications=[
			_("1 model leaves My Models.") if on == 1 else _("{0} models leave My Models.").format(on)
		]
		if on
		else [],
	)
	mark = realtime_mark()
	frappe.db.savepoint(SAVEPOINT)
	_delete(doc)
	if dry_run:
		rollback_quietly(SAVEPOINT, mark)
	result["ok"] = True
	return result


def save_defaults(default_model: str | None, *, dry_run: bool = True) -> dict:
	"""The person's Start New Chats With (board 132): a model they may chat with now, or empty for their role's
	default. Kept in their Vecto Layout for the chat. Returns {ok, dry_run, replayed, preview, errors} (codes:
	MODEL_NOT_ALLOWED, NO_CHANGE)."""
	from vecto.services import layout
	from vecto.services.chat import state

	result = _result(dry_run)
	user = frappe.session.user
	default_model = cstr(default_model).strip() or None
	now = state(user)
	if not now["choose"]:
		result["errors"] = [
			_error(
				"NOT_PERMITTED",
				_("Everyone starts new chats with their role's default."),
				_("A TMS Admin turns on Let People Choose a Model in Settings → AI Models."),
				field="default_model",
			)
		]
		return result
	if default_model and not any(m["name"] == default_model for m in now["models"]):
		result["errors"] = [
			_error(
				"MODEL_NOT_ALLOWED",
				# An own model isn't named: the AI Audit Log keeps error messages.
				_("You may not chat with that model.")
				if parse(default_model)
				else _("You may not chat with {0}.").format(default_model),
				_("Pick one of your models."),
				field="default_model",
			)
		]
		return result
	was = saved_default(user)
	if was == default_model:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result

	titles = [m["title"] for m in now["models"] if not m.get("own")]  # a title shared among company models
	own_titles = [m["title"] for m in now["models"] if m.get("own")]

	def title(name):
		# Says whose key pays: a company and an own model may share a title (an own model's ID is withheld).
		if not name:
			return _("Your role's default")
		m = next((m for m in now["models"] if m["name"] == name), None)
		shown = (m or {}).get("title") or name
		if parse(name):
			if own_titles.count(shown) > 1:  # two of their own models share it: the Model ID tells them apart
				shown = f"{shown} ({parse(name)[1]})"
			return _("{0} (your key)").format(shown)
		return f"{shown} ({name})" if titles.count(shown) > 1 else shown

	result["preview"] = preview(
		changes=[
			field_change(
				"Vecto Layout", None, "default_model", title(was) if was else None, title(default_model)
			)
		]
	)
	if not dry_run:
		# One default change at a time for this person, across their keys and their layout: two at once could each
		# set a flag on another key's row. Their User row is the lock (by primary key); the keys are read again under it.
		frappe.db.get_value("User", user, "name", for_update=True)
		own = parse(default_model) if default_model else None
		for doc in _keys(
			user, for_update=True
		):  # an own model's default is on its row; every other row's is cleared
			flags = {
				r.name: int(bool(own) and doc.provider_kind == own[0] and r.model_id == own[1])
				for r in doc.models
			}
			if any(cint(r.is_default) != flags[r.name] for r in doc.models):
				for r in doc.models:
					r.is_default = flags[r.name]
				_save(doc)
		# The person's own layout row, as saved_default reads it: not the one merged with the app's and their
		# role's, which could already say this model (nothing would be saved) and would be copied into their row.
		row = layout._row(layout.layout_key("User", user, LAYOUT_PAGE))
		current = {**((row or {}).get("layout") or {}), "version": layout.LAYOUT_VERSION}
		chat = dict(current.get("chat") or {})
		layout_value = None if own else default_model
		if chat.get("default_model") != layout_value:
			chat["default_model"] = layout_value
			layout.save_user_layout(LAYOUT_PAGE, {**current, "chat": chat})
	result["ok"] = True
	return result
