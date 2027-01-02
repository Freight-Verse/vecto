"""Vecto AI usage (brief 0050, part 3): token counts by period, key, model and person, and Ask for More.

Counts come from the tokens each answer records (Vecto AI Message `input_tokens`, `output_tokens`, `key_kind`), in the
site's time zone. TMS Admins see everyone (board 134); each person sees their own (board 133). A person's own-key
models and provider stay theirs (DECISION_LOG 2026-12-31): admins see own-key tokens as one total per person.
"""

import frappe
from frappe import _
from frappe.desk.doctype.notification_log.notification_log import make_notification_logs
from frappe.desk.doctype.notification_settings.notification_settings import is_notifications_enabled
from frappe.query_builder.functions import Count
from frappe.utils import (
	add_days,
	cint,
	cstr,
	get_datetime,
	get_first_day,
	get_fullname,
	getdate,
	now_datetime,
	time_diff_in_seconds,
)

from vecto.exceptions import VectoError
from vecto.install import TMS_ROLES
from vecto.services import ai_keys, ai_models, chat
from vecto.services.load_edit import _error
from vecto.services.preview import preview

PERIODS = ("today", "last_7_days", "last_30_days", "this_month")
KEYS = ("all", "company", "personal")
# People who may use Vecto AI: the office roles (not portal, EDI or automation users).
OFFICE_ROLES = [
	r for r in TMS_ROLES if r not in ("TMS Customer", "TMS Carrier Portal", "EDI Connector", "Vecto Agent")
]
MAX_PEOPLE = 50  # By Person rows; the rest are summed as "others"
MAX_CONVERSATIONS = 5
ASK_LINK = "/vecto/settings/ai-usage"


def _start(period: str):
	today = getdate()
	return {
		"today": today,
		"last_7_days": add_days(today, -6),
		"last_30_days": add_days(today, -29),
		"this_month": get_first_day(today),
	}[period]


def _check(period: str, keys: str) -> None:
	if period not in PERIODS:
		raise VectoError("INVALID_VALUE", _("Period is one of {0}.").format(", ".join(PERIODS)))
	if keys not in KEYS:
		raise VectoError("INVALID_VALUE", _("Keys is one of {0}.").format(", ".join(KEYS)))


def _rows(start, *, person: str | None, keys: str) -> list:
	"""Usage since `start` grouped by person, model, key and day, from Vecto AI Usage (kept when a chat is deleted).
	Read at the service level: the rules are here (an admin sees everyone, a person only themselves)."""
	conditions = ["day >= %(start)s"]
	values = {"start": start}
	if person:
		conditions.append("person = %(person)s")
		values["person"] = person
		# A scheduled job's tokens are the company's, not its person's (brief 0053): only the admin page shows them.
		conditions.append("key_kind != 'Job'")
	if keys != "all":
		conditions.append("key_kind IN %(kinds)s")
		values["kinds"] = ("Personal",) if keys == "personal" else ("Company", "Job")
	return frappe.db.sql(
		f"""
		SELECT person, model, own_model, key_kind, day,
			SUM(COALESCE(input_tokens, 0) + COALESCE(output_tokens, 0)) AS tokens, COUNT(DISTINCT answer) AS answers
		FROM `tabVecto AI Usage`
		WHERE {" AND ".join(conditions)}
		GROUP BY person, model, own_model, key_kind, day
		""",  # the conditions are fixed strings; every value is a parameter
		values,
		as_dict=True,
	)


def _answers(start, *, person: str | None, keys: str) -> int:
	"""Answers since `start`: one that used two keys (an own key, then the company's) counts once."""
	usage = frappe.qb.DocType("Vecto AI Usage")
	where = usage.day >= start
	if person:
		where &= (usage.person == person) & (usage.key_kind != "Job")
	if keys != "all":
		where &= usage.key_kind.isin(["Personal"] if keys == "personal" else ["Company", "Job"])
	got = frappe.qb.from_(usage).select(Count(usage.answer).distinct()).where(where).run()
	return cint(got[0][0]) if got else 0


def _company_titles(names: set) -> dict:
	"""What people read for each company model: its Vecto AI Model name, else Flow Model's title."""
	names = {n for n in names if n}
	if not names:
		return {}
	titles = {
		r.name: r.title or r.name
		for r in frappe.get_all("Flow Model", filters={"name": ("in", list(names))}, fields=["name", "title"])
	}
	for r in frappe.get_all(
		"Vecto AI Model", filters={"flow_model": ("in", list(names))}, fields=["flow_model", "display_name"]
	):
		if r.display_name:
			titles[r.flow_model] = r.display_name
	return {n: titles.get(n, n) for n in names}


def _own_titles(user: str) -> dict:
	"""A person's own models by name ("own:<provider>:<id>"): the titles their key saved."""
	out = {}
	for doc in ai_keys._keys(user):
		for r in doc.models:
			out[ai_keys.own_name(doc.provider_kind, r.model_id)] = r.title or r.model_id
	return out


def _main_role(roles: set) -> str | None:
	return next((r for r in OFFICE_ROLES if r in roles), None)


def _people_total(used: set) -> int:
	"""Who could use Vecto AI: enabled desk users (chat is for them), and anyone who used it in the period, so the
	tile never reads "3 of 2"."""
	desk = frappe.get_all(
		"User", filters={"enabled": 1, "user_type": "System User", "name": ("!=", "Guest")}, pluck="name"
	)
	return len(set(desk) | used)


def summary(period: str = "this_month", keys: str = "all", everyone: bool = False) -> dict:
	"""Token use since the start of `period`. `everyone` (TMS Admins): all people (board 134); else the caller's own
	(board 133), with today's company tokens against the daily limit, changes confirmed and their largest chats.
	Returns {period, start, keys, everyone, tiles, per_day, by_model, by_person (everyone only), me (own only)}."""
	_check(period, keys)
	user = frappe.session.user
	if not chat._desk_user(user):
		raise frappe.PermissionError(_("AI usage is for people who use Vecto."))
	if everyone and not ai_models.can_manage(user):
		raise frappe.PermissionError(_("Only a TMS Admin sees everyone's AI usage."))
	start = _start(period)
	rows = _rows(start, person=None if everyone else user, keys=keys)
	company = [r for r in rows if r.key_kind in ("Company", "Job")]
	personal = [r for r in rows if r.key_kind == "Personal"]
	jobs = [r for r in rows if r.key_kind == "Job"]
	tokens = sum(cint(r.tokens) for r in rows)
	titles = _company_titles({r.model for r in company})

	days, day = {}, start
	while day <= getdate():
		days[day] = 0
		day = add_days(day, 1)
	for r in rows:
		days[getdate(r.day)] = days.get(getdate(r.day), 0) + cint(r.tokens)

	by_model: dict = {}
	own_titles = {} if everyone else _own_titles(user)
	for r in rows:
		if r.key_kind == "Company":
			key, title = ("Company", r.model), titles.get(r.model) or r.model or _("Unknown")
		elif r.key_kind == "Job":
			model = titles.get(r.model) or r.model or _("Unknown")
			key, title = ("Job", r.model), _("{0} · Scheduled Job").format(model)
		elif everyone:
			key, title = ("Personal", None), _("Own keys")  # whose provider and models stay theirs
		else:
			key, title = ("Personal", r.own_model), own_titles.get(r.own_model) or _("A removed model")
		entry = by_model.setdefault(key, {"title": title, "key_kind": key[0], "tokens": 0, "answers": 0})
		entry["tokens"] += cint(r.tokens)
		entry["answers"] += cint(r.answers)
	models = sorted(by_model.values(), key=lambda m: (-m["tokens"], m["title"]))
	for m in models:
		m["share"] = round(m["tokens"] * 100 / tokens, 1) if tokens else 0

	out = {
		"period": period,
		"start": str(start),
		"keys": keys,
		"everyone": bool(everyone),
		"tiles": {
			"tokens": tokens,
			"answers": _answers(start, person=None if everyone else user, keys=keys),
			"people": len({r.person for r in rows if r.key_kind != "Job"}),
			"job_tokens": sum(cint(r.tokens) for r in jobs),
			"people_own_key": len({r.person for r in personal}),
			"personal_tokens": sum(cint(r.tokens) for r in personal),
		},
		"per_day": [{"date": str(d), "tokens": t} for d, t in sorted(days.items())],
		"by_model": models,
	}
	if everyone:
		out["tiles"]["people_total"] = _people_total({r.person for r in rows if r.key_kind != "Job"})
		out["by_person"] = _by_person(rows, titles)
	else:
		out["me"] = _mine(user, start, keys)
	return out


def _by_person(rows: list, titles: dict) -> list:
	people: dict = {}
	jobs = [r for r in rows if r.key_kind == "Job"]
	rows = [r for r in rows if r.key_kind != "Job"]
	for r in rows:
		p = people.setdefault(
			r.person, {"user": r.person, "company_tokens": 0, "own_tokens": 0, "models": {}}
		)
		if r.key_kind == "Personal":
			p["own_tokens"] += cint(r.tokens)
		else:
			p["company_tokens"] += cint(r.tokens)
			p["models"][r.model] = p["models"].get(r.model, 0) + cint(r.tokens)
	ranked = sorted(people.values(), key=lambda p: (-(p["company_tokens"] + p["own_tokens"]), p["user"]))
	roles: dict = {}
	for r in frappe.get_all(
		"Has Role",
		filters={"parenttype": "User", "parent": ("in", [p["user"] for p in ranked[:MAX_PEOPLE]] or [""])},
		fields=["parent", "role"],
	):
		roles.setdefault(r.parent, set()).add(r.role)
	out = []
	for p in ranked[:MAX_PEOPLE]:
		most = max(p["models"], key=p["models"].get) if p["models"] else None
		out.append(
			{
				"user": p["user"],
				"full_name": get_fullname(p["user"]),
				"role": _main_role(roles.get(p["user"], set())),
				"company_tokens": p["company_tokens"],
				"own_tokens": p["own_tokens"],
				# Among company models only: an own key's model stays the person's.
				"most_used": (titles.get(most) or most)
				if most
				else (_("Own key") if p["own_tokens"] else None),
			}
		)
	if jobs:
		# Scheduled jobs' tokens in one row: they are the company's, not their person's (brief 0053, decision 6).
		by = {}
		for r in jobs:
			by[r.model] = by.get(r.model, 0) + cint(r.tokens)
		most = max(by, key=by.get)
		out.append(
			{
				"user": None,
				"full_name": _("Scheduled Jobs"),
				"role": None,
				"company_tokens": sum(by.values()),
				"own_tokens": 0,
				"most_used": titles.get(most) or most,
				"jobs": True,
			}
		)
	rest = ranked[MAX_PEOPLE:]
	if rest:
		out.append(
			{
				"user": None,
				"full_name": _("{0} others").format(len(rest)),
				"role": None,
				"company_tokens": sum(p["company_tokens"] for p in rest),
				"own_tokens": sum(p["own_tokens"] for p in rest),
				"most_used": None,
			}
		)
	return out


def _mine(user: str, start, keys: str = "all") -> dict:
	values = frappe.db.get_singles_dict("TMS Settings")
	# Each chat proposal once, by the key its card carries: confirming re-runs the preview, and a retry repeats it.
	# The chat's preview cards, not the audit: a card's outcome is saved in the same transaction as its change, while
	# an audit row outlives a change rolled back after it. A change whose outcome wasn't recorded reads as confirmed
	# (chat._mark_committed), as the chat shows it.
	messages = frappe.get_all(
		"Vecto AI Message",
		filters={"person": user, "role": "assistant", "creation": (">=", start)},
		fields=["name", "parts", "key_kind"],
	)
	chat._mark_committed(messages, user)
	kind = None if keys == "all" else ("Personal" if keys == "personal" else "Company")
	cards = [
		p
		for m in messages
		for p in m.parts
		if p.get("type") == "preview" and (not kind or (p.get("key_kind") or m.key_kind) == kind)
	]
	return {
		"company_tokens_today": chat.tokens_today(user, company_only=True),
		"daily_limit": chat._int(values, "chat_daily_tokens"),
		"changes_confirmed": sum(1 for c in cards if c.get("outcome") == "confirmed"),
		"previews": len(cards),
		# Answers per key, each once: an answer that two models of one key finished counts one.
		"company_answers": 0 if keys == "personal" else _answers(start, person=user, keys="company"),
		"own_answers": 0 if keys == "company" else _answers(start, person=user, keys="personal"),
		"largest_conversations": _largest(user, start, keys),
	}


def _largest(user: str, start, keys: str = "all") -> list:
	"""The person's chats that used the most tokens since `start` on the keys asked for; a deleted one still counts,
	without its title. The model shown is the one those tokens went to (or how many, when several did)."""
	rows = frappe.db.sql(
		"""
		SELECT u.conversation, c.name AS live, c.title, u.model, u.own_model,
			SUM(COALESCE(u.input_tokens, 0) + COALESCE(u.output_tokens, 0)) AS tokens
		FROM `tabVecto AI Usage` u
		LEFT JOIN `tabVecto AI Conversation` c ON c.name = u.conversation AND c.person = u.person
		WHERE u.person = %(user)s AND u.day >= %(start)s AND u.key_kind != 'Job'
			AND (%(kind)s IS NULL OR u.key_kind = %(kind)s)
		GROUP BY u.conversation, c.name, c.title, u.model, u.own_model
		""",
		{
			"user": user,
			"start": start,
			"kind": None if keys == "all" else ("Personal" if keys == "personal" else "Company"),
		},
		as_dict=True,
	)
	chats: dict = {}
	for r in rows:
		c = chats.setdefault(r.conversation, {"live": r.live, "title": r.title, "tokens": 0, "models": {}})
		c["tokens"] += cint(r.tokens)
		name = r.own_model or r.model
		c["models"][name] = c["models"].get(name, 0) + cint(r.tokens)
	ranked = sorted(chats.items(), key=lambda kv: (-kv[1]["tokens"], cstr(kv[0])))[:MAX_CONVERSATIONS]
	titles = _company_titles({m for _k, c in ranked for m in c["models"] if not ai_keys.parse(m)})
	own = _own_titles(user)
	out = []
	for convo, c in ranked:
		names = list(c["models"])
		mine = [bool(ai_keys.parse(m)) for m in names]
		if len(names) == 1:
			model = (
				(own.get(names[0]) or _("A removed model")) if mine[0] else (titles.get(names[0]) or names[0])
			)
		else:
			model = _("{0} models").format(len(names))
		out.append(
			{
				"conversation": convo if c["live"] else None,
				"title": (c["title"] or _("Untitled chat")) if c["live"] else _("A deleted chat"),
				"model": model,
				"own": all(mine),
				"tokens": c["tokens"],
			}
		)
	return out


def ask_for_more(*, dry_run: bool = True) -> dict:
	"""Board 128's Ask for More: a notification to every TMS Admin with the person's name and today's company tokens.
	Once a day per person. Returns {ok, dry_run, replayed, preview, errors} (codes: NOT_PERMITTED, NO_CHANGE)."""
	result = {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": []}
	user = frappe.session.user
	if not chat._desk_user(user) or user == "Administrator":
		result["errors"] = [_error("NOT_PERMITTED", _("Only people who use Vecto AI ask for more."))]
		return result
	if _asked_today(user):
		result["errors"] = [_error("NO_CHANGE", _("You already asked today."), _("A TMS Admin has it."))]
		return result
	admins = _admins()
	if not admins:
		result["errors"] = [
			_error(
				"NOT_PERMITTED",
				_("No TMS Admin gets notifications to ask."),
				_("Ask a TMS Admin directly, or ask one to turn their notifications on."),
			)
		]
		return result
	values = frappe.db.get_singles_dict("TMS Settings")
	used, limit = chat.tokens_today(user, company_only=True), chat._int(values, "chat_daily_tokens")
	subject = _("{0} asks for more company AI tokens: {1} of {2} used today.").format(
		get_fullname(user), f"{used:,}", f"{limit:,}"
	)
	result["preview"] = preview(
		changes=[],
		notifications=[_("{0} TMS Admins get a notification: {1}").format(len(admins), subject)],
	)
	if not dry_run:
		# Once a day, also for two requests at the same moment: a reservation in Redis until the site's midnight,
		# taken atomically; the notifications stay the record once it expires.
		key = _reserve_today(user)
		if not key:
			result["errors"] = [_error("NO_CHANGE", _("You already asked today."), _("A TMS Admin has it."))]
			return result
		# Nothing sent if the request rolls back: free the reservation so the person can ask again.
		frappe.db.after_rollback.add(lambda: frappe.cache.delete(key))
		make_notification_logs(
			frappe._dict(
				{
					"type": "Alert",
					"subject": frappe.utils.escape_html(subject),
					"document_type": "User",
					"document_name": user,
					"from_user": user,
					# Opens AI Usage, and marks the notification as an Ask for More (_asked_today).
					"link": ASK_LINK,
				}
			),
			admins,
		)
	result["ok"] = True
	return result


def _admins() -> list[str]:
	"""Enabled TMS Admins who get notifications: Frappe skips the rest, so they can't be asked."""
	return [
		u
		for u in frappe.get_all(
			"Has Role", filters={"parenttype": "User", "role": "TMS Admin"}, pluck="parent", distinct=True
		)
		if u not in ("Administrator", "Guest")
		and frappe.db.get_value("User", u, "enabled")
		and is_notifications_enabled(u)
	]


def _reserve_today(user: str) -> str | None:
	"""Today's reservation for this person, taken atomically: its Redis key, or None when it was taken already."""
	left = time_diff_in_seconds(get_datetime(add_days(getdate(), 1)), now_datetime())
	key = frappe.cache.make_key(f"vecto:ai_usage:asked:{user}:{getdate()}")
	return key if frappe.cache.set(key, 1, nx=True, ex=max(1, int(left))) else None


def _asked_today(user: str) -> bool:
	# Read at the service level: the person can't read the admins' notifications, and the check is about theirs.
	return bool(
		frappe.db.exists(
			"Notification Log",
			{
				"from_user": user,
				"document_type": "User",
				"document_name": user,
				"link": ASK_LINK,
				"creation": (">=", getdate()),
			},
		)
	)
