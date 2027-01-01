# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Vecto AI suggested actions (brief 0051, boards 122 and 126): ready questions and changes for the chat, per page.

A TMS Admin edits them in Settings → Suggested Actions. Vecto's own actions ship in code (`DEFAULTS`), are added on
install and migrate when missing, and come back as shipped with Reset to Vecto Defaults; they are turned off, never
deleted. `{record}`, `{view}` and `{customer}` in a question are filled in by the browser from the page. A Change
action only asks: the chat still writes nothing without the person's confirm (ADR-0003).
"""

import hashlib
import re
from contextlib import contextmanager

import frappe
from frappe import _
from frappe.query_builder import DocType
from frappe.utils import cint, cstr, get_datetime
from frappe.utils.messages import clear_last_message

from vecto.services import settings
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.status import STATUS_CATEGORIES

DOCTYPE = "Vecto AI Suggested Action"
ANY = "any"
# The pages an action can show on: the SPA's route names (a Space page resolves to the same id), in Settings order.
PAGES = {
	"loads": "Loads List",
	"load": "Load Form",
	"quotes": "Quotes",
	"carriers": "Carriers List",
	"carrier": "Carrier Form",
	"customers": "Customers List",
	"customer": "Customer Form",
	"facilities": "Facilities List",
	"facility": "Facility Form",
	"freight-bills": "Freight Bills",
	"exceptions": "Exceptions",
	"claims": "Claims",
	"shipments": "Shipments",
	"home": "Home",
	ANY: "Any Page",
}
RECORD_PAGES = {"load", "carrier", "customer", "facility"}  # the pages the chat knows the record of
CUSTOMER_PAGES = {"load", "customer"}  # the pages that know a customer
PLACEHOLDERS = ("record", "view", "customer")
KINDS = ("Ask", "Change")
SENDS = ("Send", "Fill In")
FIELDS = ("label", "prompt", "page", "only_when", "kind", "send", "roles", "sort_order", "active")
_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")


def N_(text: str) -> str:
	"""Marks Vecto's own action text for translation (Frappe's extractor reads N_); it is translated when shown."""
	return text


def _d(key, page, label, prompt, kind="Ask", send="Send", only_when="", order=0):
	return {
		"key": key,
		"page": page,
		"label": label,
		"prompt": prompt,
		"kind": kind,
		"send": send,
		"only_when": only_when,
		"sort_order": order,
	}


# Vecto's own actions: today's welcome questions (brief 0049) and board 126's. Stable keys: Reset and migrate find
# them by key, never by label, which admins may change.
DEFAULTS = (
	_d(
		"home-uncovered",
		"home",
		N_("Uncovered pickups today"),
		N_("Which loads picking up today still have no carrier?"),
		order=1,
	),
	_d(
		"home-in-transit",
		"home",
		N_("Loads in transit"),
		N_("Show loads in transit and when they deliver."),
		order=2,
	),
	_d("home-attention", "home", N_("Needs attention"), N_("Which loads need attention right now?"), order=3),
	_d(
		"loads-exceptions",
		"loads",
		N_("Summarize exceptions"),
		N_("Summarize the exceptions in {view}."),
		order=1,
	),
	_d(
		"loads-missing-pod",
		"loads",
		N_("Loads missing a POD"),
		N_("Which delivered loads in {view} have no proof of delivery?"),
		order=2,
	),
	_d(
		"loads-find-carriers",
		"loads",
		N_("Find carriers for uncovered loads"),
		N_("Find three compliant carriers for each uncovered load in {view}."),
		order=3,
	),
	_d(
		"loads-price-lane",
		"loads",
		N_("Price a lane"),
		N_("Price a load from … to …, 40,000 lb dry van."),
		send="Fill In",
		order=4,
	),
	_d(
		"loads-check-call-texts",
		"loads",
		N_("Draft check-call texts"),
		N_("Draft check-call texts for loads in {view} with a missed check call."),
		order=5,
	),
	# The questions the Loads, Customers and Facilities pages offered before suggested actions, kept as defaults.
	_d(
		"loads-in-transit",
		"loads",
		N_("Loads in transit"),
		N_("Show loads in transit and when they deliver."),
		order=6,
	),
	_d(
		"loads-tomorrow-uncovered",
		"loads",
		N_("Uncovered pickups tomorrow"),
		N_("Which loads picking up tomorrow have no carrier?"),
		order=7,
	),
	_d("load-missing", "load", N_("What's missing"), N_("What's missing on {record}?"), order=1),
	_d(
		"load-carriers",
		"load",
		N_("Carriers that fit"),
		N_("Which carriers fit {record}, and at what rate?"),
		order=2,
	),
	_d(
		"load-tender",
		"load",
		N_("Tender to best match"),
		N_("Tender {record} to the best compliant carrier."),
		kind="Change",
		only_when="Planning",
		order=3,
	),
	_d(
		"load-dispatch",
		"load",
		N_("Move to Dispatched"),
		N_("Preview moving {record} to Dispatched."),
		kind="Change",
		only_when="Covered",
		order=4,
	),
	_d(
		"carriers-review",
		"carriers",
		N_("Needs compliance review"),
		N_("Which carriers need a compliance review?"),
		order=1,
	),
	_d(
		"carriers-insurance",
		"carriers",
		N_("Insurance ending soon"),
		N_("Whose insurance ends in the next 30 days?"),
		order=2,
	),
	_d("carriers-blocked", "carriers", N_("Blocked carriers"), N_("Show Blocked carriers and why."), order=3),
	_d("carrier-review", "carrier", N_("Why in review"), N_("Why is {record} in review?"), order=1),
	_d(
		"carrier-insurance",
		"carrier",
		N_("Insurance current"),
		N_("Is the insurance of {record} current?"),
		order=2,
	),
	_d(
		"carrier-compliance",
		"carrier",
		N_("Compliance changes"),
		N_("What changed in the compliance of {record}?"),
		order=3,
	),
	_d(
		"customers-credit",
		"customers",
		N_("Credit left"),
		N_("Find a customer and show the credit they have left."),
		send="Fill In",
		order=1,
	),
	_d(
		"customers-billed-in",
		"customers",
		N_("Customer billed in a city"),
		N_("Find the customer we bill in Dallas."),
		send="Fill In",
		order=2,
	),
	_d(
		"customers-from-signature",
		"customers",
		N_("New customer from a signature"),
		N_("Preview a new customer from this email signature."),
		kind="Change",
		send="Fill In",
		order=3,
	),
	_d(
		"customer-credit",
		"customer",
		N_("Credit left"),
		N_("How much credit does {customer} have left?"),
		order=1,
	),
	_d(
		"customer-open-loads", "customer", N_("Open loads"), N_("Show the open loads of {customer}."), order=2
	),
	_d(
		"customer-raise-credit",
		"customer",
		N_("Raise credit limit"),
		N_("Preview raising the credit limit of {customer}."),
		kind="Change",
		send="Fill In",
		order=3,
	),
	_d(
		"facilities-texas",
		"facilities",
		N_("Facilities by state"),
		N_("Find our facilities in Texas."),
		send="Fill In",
		order=1,
	),
	_d(
		"facilities-appointments",
		"facilities",
		N_("Appointment needed"),
		N_("Which facilities need an appointment for delivery?"),
		order=2,
	),
	_d(
		"facilities-from-address",
		"facilities",
		N_("New facility from an address"),
		N_("Preview a new facility from this address."),
		kind="Change",
		send="Fill In",
		order=3,
	),
	_d("facility-hours", "facility", N_("Open this week"), N_("When is {record} open this week?"), order=1),
	_d(
		"facility-wait",
		"facility",
		N_("Driver wait times"),
		N_("How long did drivers wait at {record} in the last 90 days?"),
		order=2,
	),
	_d(
		"facility-dock-notes",
		"facility",
		N_("Change dock notes"),
		N_("Preview changing the dock notes of {record}."),
		kind="Change",
		send="Fill In",
		order=3,
	),
)
_DEFAULT_KEYS = {d["key"] for d in DEFAULTS}
_SHIPPED = {d["key"]: d for d in DEFAULTS}


def _shown(r, field: str) -> str:
	"""A field of an action as the person reads it: Vecto's shipped wording in their language; an admin's own, or
	Vecto's once edited, exactly as written (it may match some other translated text)."""
	value = r.get(field)
	shipped = _SHIPPED.get(r.vecto_default)
	return _(value) if shipped and shipped[field] == value else value


@contextmanager
def _service_save():
	"""Marks the saves this service makes: only they may set `vecto_default`."""
	before = frappe.flags.vecto_ai_actions_save
	frappe.flags.vecto_ai_actions_save = True
	try:
		yield
	finally:
		frappe.flags.vecto_ai_actions_save = before


def placeholders(prompt: str) -> list[str]:
	return [m.strip() for m in _PLACEHOLDER.findall(cstr(prompt))]


def _problems(page: str, prompt: str, only_when: str | None) -> list[dict]:
	"""What's wrong with where an action shows and what it asks, as field errors."""
	errors = []
	if page not in PAGES:
		errors.append(
			_error("INVALID_OPTION", _("{0} isn't a page Vecto AI knows.").format(page or "—"), field="page")
		)
	used = placeholders(prompt)
	unknown = [p for p in used if p not in PLACEHOLDERS]
	if unknown:
		errors.append(
			_error(
				"UNKNOWN_PLACEHOLDER",
				_("{0} can't be filled in.").format(", ".join("{" + p + "}" for p in unknown)),
				_("Use {record}, {view} or {customer}."),
				field="prompt",
			)
		)
	elif page in PAGES and page != ANY:
		if "record" in used and page not in RECORD_PAGES:
			errors.append(
				_error(
					"PLACEHOLDER_NOT_ON_PAGE",
					_("{record} is only filled in on a load, carrier, customer or facility page."),
					_("Pick one of those pages, or Any Page."),
					field="prompt",
				)
			)
		if "customer" in used and page not in CUSTOMER_PAGES:
			errors.append(
				_error(
					"PLACEHOLDER_NOT_ON_PAGE",
					_("{customer} is only filled in on a load or customer page."),
					_("Pick one of those pages, or Any Page."),
					field="prompt",
				)
			)
	if only_when and page != "load":
		errors.append(
			_error(
				"ONLY_WHEN_NOT_ON_PAGE",
				_("Only When applies to the Load Form."),
				_("Clear Only When, or show the action on the Load Form."),
				field="only_when",
			)
		)
	if only_when and only_when not in STATUS_CATEGORIES:
		errors.append(
			_error("INVALID_OPTION", _("{0} isn't a status category.").format(only_when), field="only_when")
		)
	return errors


def validate_action(doc) -> None:
	"""Every save, from the SPA, Desk, REST or the generic tools: a known page and placeholders, and
	`vecto_default` only as this service sets it (a plain save keeps the stored one)."""
	doc.label = cstr(doc.label).strip()
	doc.prompt = cstr(doc.prompt).strip()
	doc.page = cstr(doc.page).strip()
	if not frappe.flags.vecto_ai_actions_save:
		doc.vecto_default = (
			frappe.db.get_value(DOCTYPE, doc.name, "vecto_default") if not doc.is_new() else None
		) or None
	errors = _problems(doc.page, doc.prompt, doc.only_when)
	if errors:
		frappe.throw(errors[0]["message"], frappe.ValidationError)


def refuse_default_delete(doc) -> None:
	if doc.vecto_default and not frappe.flags.in_uninstall:
		frappe.throw(
			_("{0} is one of Vecto's own actions: turn it off instead.").format(doc.label),
			frappe.ValidationError,
		)


ROLE_TABLE = (
	"Vecto AI Suggested Action Role"  # not Has Role: disabling a role deletes its Has Role rows everywhere
)


def _roles_of(names: list[str]) -> dict[str, list[str]]:
	rows = frappe.get_all(
		ROLE_TABLE,
		filters={"parenttype": DOCTYPE, "parent": ["in", names or [""]]},
		fields=["parent", "role"],
		order_by="idx asc",
	)
	out: dict[str, list[str]] = {}
	for r in rows:
		out.setdefault(r.parent, []).append(r.role)
	return out


def _open_load(record: str | None, user: str | None = None) -> tuple[str | None, str | None]:
	"""The open load's ID and status category, if the person may read it."""
	if not record:
		return None, None
	# A load page's address carries its number (L-00042) or its ID.
	name = frappe.db.get_value("Load Order", {"load_number": record}, "name") or frappe.db.get_value(
		"Load Order", record, "name"
	)
	if not name or not frappe.has_permission("Load Order", "read", name, user=user):
		return None, None
	status = frappe.db.get_value("Load Order", name, "status")
	return name, (frappe.db.get_value("Load Status", status, "category") if status else None)


def for_page(page: str | None, record: str | None = None, user: str | None = None) -> dict:
	"""The active actions for a page and the person's roles: {actions: [{name, label, prompt, kind, send}],
	can_manage}. An action whose placeholders the page can't fill, or whose Only When doesn't match the open load's
	status category, is left out."""
	from vecto.services.chat import _desk_user, _roles

	user = user or frappe.session.user
	if not _desk_user(user) or not frappe.has_permission(DOCTYPE, "read", user=user):
		frappe.throw(_("Suggested actions are for people who can use Vecto AI."), frappe.PermissionError)
	page = cstr(page).strip() or "home"
	rows = frappe.get_list(
		DOCTYPE,
		filters={"active": 1, "page": ["in", [page, ANY]]},
		fields=[
			"name",
			"label",
			"prompt",
			"page",
			"only_when",
			"kind",
			"send",
			"sort_order",
			"vecto_default",
		],
		order_by="sort_order asc, label asc",
		limit_page_length=0,
		user=user,
	)
	roles = _roles(user)
	allowed = _roles_of([r.name for r in rows])
	# With Only When actions, the load's ID goes back too, so the chat refreshes them when that load changes.
	load, category = (
		_open_load(record, user) if page == "load" and any(r.only_when for r in rows) else (None, None)
	)
	actions = []
	for r in rows:
		if allowed.get(r.name) and not set(allowed[r.name]) & roles:
			continue
		used = set(placeholders(r.prompt))
		if "record" in used and (page not in RECORD_PAGES or not record):
			continue
		if "customer" in used and (page not in CUSTOMER_PAGES or not record):
			continue
		if r.only_when and r.only_when != category:
			continue
		actions.append(
			(
				r.page != page,
				{
					"name": r.name,
					"label": _shown(r, "label"),
					"prompt": _shown(r, "prompt"),
					"kind": r.kind,
					"send": r.send,
				},
			)
		)
	# The page's own actions first, then those for any page, each in their order (a stable sort keeps it).
	actions = [a for _later, a in sorted(actions, key=lambda x: x[0])]
	# {view} is the page's name, also on a record page, where the browser knows only the record's title.
	view = _(PAGES[page]) if page in PAGES and page != ANY else None
	return {"actions": actions, "can_manage": settings.can_manage(user), "load": load, "view": view}


def _not_permitted() -> dict:
	return _error("NOT_PERMITTED", _("You can't change suggested actions."), _("Ask a TMS Admin."))


def get_permission_query_conditions(user: str | None = None) -> str:
	"""Direct reads (Desk, REST, the generic tools) follow the chat's rule: TMS Admins see every action, everyone else
	only active ones for their roles (an action with no roles is for everyone)."""
	from vecto.services.chat import _roles

	user = user or frappe.session.user
	if settings.can_manage(user):
		return ""
	action, role = DocType(DOCTYPE), DocType(ROLE_TABLE)
	restricted = frappe.qb.from_(role).select(role.parent).where(role.parenttype == DOCTYPE)
	mine = restricted.where(role.role.isin(sorted(_roles(user))))
	condition = (action.active == 1) & (action.name.notin(restricted) | action.name.isin(mine))
	# Query Builder escapes the values; Frappe's hook takes the condition as SQL text.
	return f"({condition.get_sql(quote_char='`', with_namespace=True)})"


def has_permission(doc, ptype: str = "read", user: str | None = None) -> bool:
	"""One action read directly: the same rule as the list (get_permission_query_conditions)."""
	from vecto.services.chat import _roles

	user = user or frappe.session.user
	if settings.can_manage(user):
		return True
	if ptype != "read" or not cint(doc.get("active")):
		return False
	roles = {r.role for r in doc.get("roles") or []}
	return not roles or bool(roles & _roles(user))


def can_edit() -> bool:
	return settings.can_manage() and bool(frappe.has_permission(DOCTYPE, "write"))


def overview() -> dict:
	"""Every action for Settings → Suggested Actions (TMS Admins): {actions: [{name, label, prompt, page, only_when,
	kind, send, roles, sort_order, active, vecto_default, modified}], pages: [{id, label}], versions: {page: version},
	categories, kinds, sends, placeholders, roles, can_edit}. A page's version is what a reorder previews against."""
	if not settings.can_manage():
		frappe.throw(_("Suggested actions are managed by TMS Admins."), frappe.PermissionError)
	rows = frappe.get_list(
		DOCTYPE,
		fields=["name", "modified", "vecto_default", *[f for f in FIELDS if f != "roles"]],
		order_by="sort_order asc, label asc",
		limit_page_length=0,
	)
	roles = _roles_of([r.name for r in rows])
	from vecto.services.ai_usage import OFFICE_ROLES

	return {
		"actions": [
			{
				**r,
				"active": cint(r.active),
				"sort_order": cint(r.sort_order),
				"only_when": r.only_when or None,
				"vecto_default": bool(r.vecto_default),
				"roles": roles.get(r.name, []),
				"modified": cstr(r.modified),
			}
			for r in rows
		],
		"pages": [{"id": k, "label": _(v)} for k, v in PAGES.items()],
		"versions": {k: _version([r for r in rows if r.page == k]) for k in PAGES},
		"categories": list(STATUS_CATEGORIES),
		"kinds": list(KINDS),
		"sends": list(SENDS),
		"placeholders": list(PLACEHOLDERS),
		# Office roles, plus any other an action already uses (set in Desk), so the editor shows every role it has.
		"roles": sorted({*OFFICE_ROLES, *(r for used in roles.values() for r in used)}),
		"can_edit": can_edit(),
	}


def _result(dry_run: bool, **extra) -> dict:
	return {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": [], **extra}


def _clean(values: dict) -> tuple[dict, list[dict]]:
	values = dict(values or {})
	errors = [
		_error("FIELD_NOT_EDITABLE", _("{0} can't be set here.").format(k), field=k)
		for k in values
		if k not in FIELDS
	]
	out = {}
	for k in FIELDS:
		if k not in values:
			continue
		v = values[k]
		if k == "roles":
			# Only a list of names: anything else (false, "", [" "], [null]) read as no roles would open the action
			# to everyone. An empty list is the one way to say "everyone who can chat".
			if not isinstance(v, list | tuple) or not all(isinstance(r, str) and r.strip() for r in v):
				errors.append(
					_error("INVALID_OPTION", _("Roles must be a list of role names."), field="roles")
				)
				continue
			v = [r.strip() for r in v]
			unknown = [r for r in v if not frappe.db.exists("Role", r)]
			if unknown:
				errors.append(
					_error("INVALID_OPTION", _("No role {0}.").format(", ".join(unknown)), field="roles")
				)
			v = sorted(set(v))
		elif k in ("sort_order", "active"):
			v = cint(v)
		elif k == "only_when":
			v = cstr(v).strip() or None
		else:
			v = cstr(v).strip()
		if k == "kind" and v not in KINDS:
			errors.append(_error("INVALID_OPTION", _("Kind is Ask or Change."), field="kind"))
		if k == "send" and v not in SENDS:
			errors.append(_error("INVALID_OPTION", _("When Clicked is Send or Fill In."), field="send"))
		if k in ("label", "prompt", "page") and not v:
			errors.append(_error("REQUIRED", _("{0} is required.").format(_(k.title())), field=k))
		out[k] = v
	return out, errors


def _current(doc) -> dict:
	return {
		**{k: doc.get(k) for k in FIELDS if k != "roles"},
		"only_when": doc.get("only_when") or None,
		"roles": sorted(r.role for r in doc.get("roles") or []),
	}


def _apply(doc, values: dict) -> list[dict]:
	"""Sets the changed values on `doc` and returns their changes."""
	before = _current(doc) if not doc.is_new() else {}
	diff = []
	for k, v in values.items():
		was = before.get(k) if before else None
		if before and (cint(was) == v if k in ("sort_order", "active") else (was or None) == (v or None)):
			continue
		diff.append(field_change(DOCTYPE, doc.name if before else None, k, was, v))
		if k == "roles":
			doc.set("roles", [{"role": r} for r in v])
		else:
			doc.set(k, v)
	return diff


def _commit(doc, result: dict, savepoint: str, dry_run: bool) -> bool:
	mark = realtime_mark()
	frappe.db.savepoint(savepoint)
	try:
		with _service_save():
			doc.insert() if doc.is_new() else doc.save()
	except frappe.ValidationError as e:
		rollback_quietly(savepoint, mark)
		clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The action couldn't be saved."))]
		return False
	if dry_run:
		rollback_quietly(savepoint, mark)
	return True


def save(action: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Add an action (`action` empty) or change one, preview first. Returns {ok, dry_run, replayed, action,
	modified, preview, errors}."""
	result = _result(dry_run, action=action or None, modified=None)
	if not (settings.can_manage() and frappe.has_permission(DOCTYPE, "write" if action else "create")):
		result["errors"] = [_not_permitted()]
		return result
	if action and not frappe.db.exists(DOCTYPE, action):
		result["errors"] = [_error("NOT_FOUND", _("Suggested action {0} not found.").format(action))]
		return result
	doc = frappe.get_doc(DOCTYPE, action) if action else frappe.new_doc(DOCTYPE)
	if action:
		result["modified"] = cstr(doc.modified)
		if modified and get_datetime(modified) != get_datetime(doc.modified):
			result["errors"] = [
				_error(
					"RECORD_CHANGED",
					_("{0} was changed by someone else after you opened it.").format(doc.label),
					_("Reload Suggested Actions, then make your change again."),
				)
			]
			return result
	values, errors = _clean(values)
	if not action:
		# A new action is created with every value (ADR rule: a create sends every value): the form's defaults.
		values = {"kind": "Ask", "send": "Send", "active": 1, "roles": [], **values}
		for k in ("label", "prompt", "page"):
			if k not in values:
				errors.append(_error("REQUIRED", _("{0} is required.").format(_(k.title())), field=k))
		if "sort_order" not in values:
			top = frappe.get_all(
				DOCTYPE, filters={"page": values.get("page")}, fields=[{"MAX": "sort_order", "as": "top"}]
			)
			values["sort_order"] = cint(top[0].top if top else 0) + 1
		# The confirm sends back the place its preview showed (the form pins it), not one worked out again.
		result["sort_order"] = cint(values["sort_order"])
	if errors:
		result["errors"] = errors
		return result
	merged = {**(_current(doc) if action else {}), **values}
	errors = _problems(merged.get("page"), merged.get("prompt"), merged.get("only_when"))
	if errors:
		result["errors"] = errors
		return result
	diff = _apply(doc, values)
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	result["preview"] = preview(
		changes=diff, notifications=[_("People see the change the next time they open the chat.")]
	)
	if not _commit(doc, result, "ai_actions_save", dry_run):
		return result
	result["ok"] = True
	if not dry_run:
		result.update(action=doc.name, modified=cstr(frappe.db.get_value(DOCTYPE, doc.name, "modified")))
	return result


def reorder(page: str, order: list[str], *, version: str | None = None, dry_run: bool = True) -> dict:
	"""Put a page's actions in a new order. `order` names every action of that page once (not those for Any Page).
	Returns {ok, dry_run, replayed, changed, version, preview, errors}. A confirm passes the preview's version: if
	another admin changed the page's actions since (an order, an edit), nothing moves (RECORD_CHANGED)."""
	result = _result(dry_run, changed=[])
	if not can_edit():
		result["errors"] = [_not_permitted()]
		return result
	page = cstr(page).strip()
	if page not in PAGES:
		result["errors"] = [
			_error("INVALID_OPTION", _("{0} isn't a page Vecto AI knows.").format(page), field="page")
		]
		return result
	names = frappe.get_all(DOCTYPE, filters={"page": page}, pluck="name", limit_page_length=0)
	rows = _locked(names, ["name", "sort_order", "modified"], lock=not dry_run)
	result["version"] = _version(rows)
	# The preview checks the version the editor loaded (overview), the confirm the one its preview returned: an
	# order made on an older list never undoes another admin's newer one.
	if (not dry_run or version) and version != result["version"]:
		result["errors"] = [
			_error(
				"RECORD_CHANGED",
				_("This page's actions changed since you loaded them."),
				_("Reload Suggested Actions, then order them again."),
			)
		]
		return result
	order = [cstr(n) for n in (order or [])]
	if len(order) != len(set(order)) or set(order) != {r.name for r in rows}:
		result["errors"] = [
			_error(
				"INVALID_ORDER",
				_("The order must name every action of this page once."),
				_("Reload Suggested Actions: one may have been added or moved since."),
				field="order",
			)
		]
		return result
	at = {r.name: cint(r.sort_order) for r in rows}
	changed = [(n, at[n], i + 1) for i, n in enumerate(order) if at[n] != i + 1]
	if not changed:
		result["errors"] = [_error("NO_CHANGE", _("The order is the same."))]
		return result
	result["changed"] = [n for n, _was, _now in changed]
	result["preview"] = preview(
		changes=[field_change(DOCTYPE, n, "sort_order", was, now) for n, was, now in changed],
		notifications=[_("The chat shows this page's actions in the new order.")],
	)
	mark = realtime_mark()
	frappe.db.savepoint("ai_actions_reorder")
	try:
		with _service_save():
			for n, _was, now in changed:
				doc = frappe.get_doc(DOCTYPE, n)
				doc.sort_order = now
				doc.save()
	except frappe.ValidationError as e:
		rollback_quietly("ai_actions_reorder", mark)
		clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The order couldn't be saved."))]
		return result
	if dry_run:
		rollback_quietly("ai_actions_reorder", mark)
	result["ok"] = True
	return result


def delete(action: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Delete an admin's own action. Vecto's own are turned off instead (VECTO_DEFAULT). Returns the action's
	`modified`; a confirm that passes the preview's is refused (RECORD_CHANGED) if the action changed since."""
	result = _result(dry_run, action=action, modified=None)
	if not (settings.can_manage() and frappe.has_permission(DOCTYPE, "delete")):
		result["errors"] = [_not_permitted()]
		return result
	# A confirm locks the row before comparing `modified`, and keeps the lock through the delete.
	row = frappe.db.get_value(
		DOCTYPE, action, ["name", "label", "vecto_default", "modified"], as_dict=True, for_update=not dry_run
	)
	if not row:
		result["errors"] = [_error("NOT_FOUND", _("Suggested action {0} not found.").format(action))]
		return result
	result["modified"] = cstr(row.modified)
	if modified and get_datetime(modified) != get_datetime(row.modified):
		result["errors"] = [
			_error(
				"RECORD_CHANGED",
				_("Someone changed {0} since you opened it.").format(row.label),
				_("Reload and check it before deleting."),
			)
		]
		return result
	if row.vecto_default:
		result["errors"] = [
			_error(
				"VECTO_DEFAULT",
				_("{0} is one of Vecto's own actions.").format(row.label),
				_("Turn it off instead; Reset to Vecto Defaults brings it back."),
			)
		]
		return result
	result["preview"] = preview(changes=[field_change(DOCTYPE, row.name, "deleted", row.label, None)])
	# A preview never runs the delete: Frappe queues the cleanup of its links (versions, comments, shares) for after
	# the commit, which a savepoint rollback doesn't undo, so a cancelled delete would still lose them.
	if dry_run:
		result["ok"] = True
		return result
	mark = realtime_mark()
	frappe.db.savepoint("ai_actions_delete")
	try:
		frappe.delete_doc(DOCTYPE, row.name)
	except frappe.ValidationError as e:
		rollback_quietly("ai_actions_delete", mark)
		clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The action couldn't be deleted."))]
		return result
	result["ok"] = True
	return result


def _shipped(default: dict) -> dict:
	return {
		"label": default["label"],
		"prompt": default["prompt"],
		"page": default["page"],
		"only_when": default["only_when"] or None,
		"kind": default["kind"],
		"send": default["send"],
		"roles": [],
		"sort_order": default["sort_order"],
		"active": 1,
	}


def _defaults_by_key() -> dict[str, str]:
	return dict(
		frappe.get_all(
			DOCTYPE,
			filters={"vecto_default": ["in", list(_DEFAULT_KEYS)]},
			fields=["vecto_default", "name"],
			as_list=True,
		)
	)


def _locked(names: list[str], fields: list[str], lock: bool) -> list:
	"""The rows by name; on a confirm each is locked first (by primary key, in one order), so the check against the
	preview and the write that follows see the same rows: another admin's save waits instead of slipping between."""
	if not lock:
		return frappe.get_all(
			DOCTYPE, filters={"name": ("in", names or [""])}, fields=fields, limit_page_length=0
		)
	# The values come from the locking reads themselves: MariaDB's REPEATABLE READ would give a plain read after the
	# lock this transaction's first snapshot, missing an edit committed while the confirm waited.
	rows = (
		frappe.db.get_value(DOCTYPE, name, fields, as_dict=True, for_update=True) for name in sorted(names)
	)
	return [r for r in rows if r]


def _version(rows) -> str:
	return hashlib.sha256("|".join(sorted(f"{r.name}@{r.modified}" for r in rows)).encode()).hexdigest()[:16]


def _defaults_version(lock: bool = False) -> str:
	"""Vecto's actions as they stand, as one value: Reset's confirm must match what its preview read."""
	names = frappe.get_all(DOCTYPE, filters={"vecto_default": ("is", "set")}, pluck="name")
	return _version(_locked(names, ["name", "modified"], lock))


def reset_defaults(*, version: str | None = None, dry_run: bool = True) -> dict:
	"""Put every Vecto default back as shipped, adding any missing; admins' own actions stay. Returns {ok, dry_run,
	replayed, changed, version, preview, errors}. A confirm passes the preview's version: if another admin changed
	one of Vecto's actions since, nothing is reset (RECORD_CHANGED)."""
	result = _result(dry_run, changed=[])
	if not can_edit():
		result["errors"] = [_not_permitted()]
		return result
	result["version"] = _defaults_version(lock=not dry_run)
	if not dry_run and version != result["version"]:
		result["errors"] = [
			_error("RECORD_CHANGED", _("Vecto's actions changed since the preview."), _("Preview again."))
		]
		return result
	have = _defaults_by_key()
	mark = realtime_mark()
	frappe.db.savepoint("ai_actions_reset")
	diff = []
	try:
		with _service_save():
			for default in DEFAULTS:
				name = have.get(default["key"])
				doc = frappe.get_doc(DOCTYPE, name) if name else frappe.new_doc(DOCTYPE)
				if not name:
					doc.vecto_default = default["key"]
				changes = _apply(doc, _shipped(default))
				if not changes:
					continue
				diff.extend(
					changes if name else [field_change(DOCTYPE, None, "added", None, default["label"])]
				)
				doc.insert() if not name else doc.save()
				result["changed"].append(doc.name)
	except frappe.ValidationError as e:
		rollback_quietly("ai_actions_reset", mark)
		clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The defaults couldn't be restored."))]
		return result
	if not diff:
		rollback_quietly("ai_actions_reset", mark)
		result["errors"] = [_error("NO_CHANGE", _("Vecto's actions are already as shipped."))]
		return result
	result["preview"] = preview(changes=diff, notifications=[_("Your own actions stay as they are.")])
	if dry_run:
		rollback_quietly("ai_actions_reset", mark)
		result["changed"] = []
	result["ok"] = True
	return result


def ensure_defaults() -> None:
	"""On install and migrate: add each Vecto default that's missing. An existing one, edited or turned off, stays."""
	if not frappe.db.table_exists(DOCTYPE):
		return
	have = _defaults_by_key()
	with _service_save():
		for default in DEFAULTS:
			if default["key"] in have:
				continue
			doc = frappe.new_doc(DOCTYPE)
			doc.vecto_default = default["key"]
			_apply(doc, _shipped(default))
			doc.insert()
