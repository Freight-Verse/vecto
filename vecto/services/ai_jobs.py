# Copyright (c) 2027, Freightverse and contributors
# For license information, please see license.txt

"""Scheduled AI jobs (brief 0053): a question Vecto AI asks on a schedule, as a chosen person.

A job runs with exactly its person's permissions (decision 1), through the chat's own answer loop (`chat.Answer`),
on company models only. It may read, flag records and draft changes: every write tool runs as a dry run, and its
preview is kept as a Draft item. Nothing is written until someone who gets the job's results confirms the draft, as
themselves (decisions 3 and 5). The registry refuses any other commit inside a run.

Results are Vecto AI Job Run records with their items (decision 2). Who sees what (decision 7): people holding one of
the job's roles see its items about records they may read; the run's answer only when they may read everything the
job's person may. So runs are read here, at the service level, and only TMS Admins read them in Desk and REST.
"""

import hashlib
import json
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from functools import partial

import frappe
from frappe import _
from frappe.desk.doctype.notification_log.notification_log import make_notification_logs
from frappe.desk.doctype.notification_settings.notification_settings import is_notifications_enabled
from frappe.query_builder import DocType
from frappe.utils import (
	add_days,
	add_to_date,
	cint,
	cstr,
	get_datetime,
	get_fullname,
	get_time,
	getdate,
	now_datetime,
)

from vecto.exceptions import VectoError
from vecto.services import chat, settings
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly

DOCTYPE = "Vecto AI Job"
RUN = "Vecto AI Job Run"
ITEM = "Vecto AI Job Item"
ROLE_TABLE = "Vecto AI Job Role"
FLAG_TOOL = "vecto_ai_jobs_flag"
SCHEDULES = ("Every 15 Minutes", "Every 30 Minutes", "Hourly", "Daily", "Weekdays", "Weekly")
EVERY = {"Every 15 Minutes": 15, "Every 30 Minutes": 30, "Hourly": 60}
AT_TIME = ("Daily", "Weekdays", "Weekly")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MAX_PROMPT = 4000
MAX_NOTE = 500
MAX_ITEMS = 50  # items one run may add
KEEP_DAYS = 90  # decision 9
STALE_HOURS = 2  # a run still Running after this never finished (a worker that died)
MAX_LIMIT = 50
ITEM_PAGE = 500
COUNTER = "ai_job_runs_counted"
FIELDS = ("title", "prompt", "schedule", "at_time", "weekday", "run_as", "model", "recipients", "active")
JOBS_LINK = "/vecto/settings/ai-jobs"
SAVEPOINT = "vecto_ai_jobs"


@contextmanager
def _service_save():
	"""Vecto's own writes of runs and of a job's run state (next run, running, admins told)."""
	before = frappe.flags.vecto_ai_jobs_save
	frappe.flags.vecto_ai_jobs_save = True
	try:
		yield
	finally:
		frappe.flags.vecto_ai_jobs_save = before


def can_manage(user: str | None = None) -> bool:
	"""TMS Admins and System Managers add, change and remove jobs (decision: brief 0053)."""
	return settings.can_manage(user)


def _roles(user: str) -> set:
	return chat._roles(user)


def _recipient_roles(job) -> set:
	return {r.role for r in job.get("recipients") or []}


def _receives(job, user: str) -> bool:
	return bool(_recipient_roles(job) & _roles(user))


# --- when it runs ---------------------------------------------------------------------------------------------------
def _at(job) -> time:
	return time(0, 0) if _blank(job.at_time) else get_time(job.at_time)


def next_after(job, after: datetime) -> datetime:
	"""The first time after `after` the job is due, in site time (decision 4). Times are kept as the site's wall clock,
	as Frappe stores them, so "daily at 06:00" stays 06:00 across a daylight-saving change."""
	after = get_datetime(after).replace(second=0, microsecond=0)
	if job.schedule in EVERY:
		step = EVERY[job.schedule]
		midnight = datetime.combine(after.date(), time(0, 0))
		minutes = after.hour * 60 + after.minute
		return midnight + timedelta(minutes=(minutes // step + 1) * step)
	due = datetime.combine(after.date(), _at(job))
	if due <= after:
		due += timedelta(days=1)
	for _i in range(8):
		if job.schedule == "Weekdays" and due.weekday() >= 5:
			due += timedelta(days=1)
		elif job.schedule == "Weekly" and WEEKDAYS[due.weekday()] != job.weekday:
			due += timedelta(days=1)
		else:
			break
	return due


def schedule_text(job) -> str:
	"""Board 135's Schedule column: "Daily at 06:00", "Mondays at 07:00", "Every 30 minutes"."""
	at = _at(job).strftime("%H:%M")
	if job.schedule == "Every 15 Minutes":
		return _("Every 15 minutes")
	if job.schedule == "Every 30 Minutes":
		return _("Every 30 minutes")
	if job.schedule == "Hourly":
		return _("Every hour")
	if job.schedule == "Daily":
		return _("Daily at {0}").format(at)
	if job.schedule == "Weekdays":
		return _("Weekdays at {0}").format(at)
	return _("{0}s at {1}").format(_(job.weekday or ""), at)


# --- every door -----------------------------------------------------------------------------------------------------
def _problems(doc) -> list[dict]:
	"""What's wrong with a job as it would be saved: [{code, message, hint, field}]."""
	errors = []
	if not cstr(doc.title).strip():
		errors.append(_error("INVALID_VALUE", _("Name the job."), field="title"))
	if not cstr(doc.prompt).strip():
		errors.append(_error("INVALID_VALUE", _("Say what the job asks Vecto AI."), field="prompt"))
	elif len(cstr(doc.prompt)) > MAX_PROMPT:
		errors.append(
			_error(
				"INVALID_VALUE",
				_("The question is at most {0} characters.").format(MAX_PROMPT),
				field="prompt",
			)
		)
	if doc.schedule not in SCHEDULES:
		errors.append(
			_error(
				"INVALID_VALUE", _("Schedule is one of {0}.").format(", ".join(SCHEDULES)), field="schedule"
			)
		)
	elif doc.schedule in AT_TIME and _blank(doc.at_time):
		errors.append(_error("INVALID_VALUE", _("Pick the time it runs."), field="at_time"))
	if doc.schedule == "Weekly" and doc.weekday not in WEEKDAYS:
		errors.append(_error("INVALID_VALUE", _("Pick the day it runs."), field="weekday"))
	if not _blank(doc.at_time):
		try:
			get_time(doc.at_time)
		except Exception:
			errors.append(_error("INVALID_VALUE", _("The time isn't a time of day."), field="at_time"))
	person = _person_problem(doc.run_as)
	if person:
		errors.append(_error("INVALID_VALUE", person, field="run_as"))
	elif doc.model and not _may_use(doc.run_as, doc.model):
		errors.append(
			_error(
				"MODEL_NOT_ALLOWED",
				_("{0} may not use this model.").format(get_fullname(doc.run_as)),
				_("Pick a model their roles allow, or allow it for their role in Settings → AI Models."),
				field="model",
			)
		)
	elif not doc.model:
		errors.append(_error("INVALID_VALUE", _("Pick a model."), field="model"))
	roles = [r.role for r in doc.get("recipients") or []]
	if not roles:
		errors.append(_error("NO_ROLES", _("Pick the roles that get its results."), field="recipients"))
	elif any(not frappe.db.exists("Role", r) for r in roles):
		errors.append(
			_error("INVALID_VALUE", _("A role in Send Results To doesn't exist."), field="recipients")
		)
	return errors


def _blank(value) -> bool:
	"""No time set. Midnight is a time: the database gives it back as timedelta(0), which is falsy."""
	return value is None or value == ""


def _same(field: str, was, now) -> bool:
	"""A field unchanged by a save: a time read back from the database (a timedelta) equals the same time as text."""
	if field == "at_time" and not (_blank(was) or _blank(now)):
		try:
			return get_time(was) == get_time(now)
		except Exception:
			return False
	return cstr(was) == cstr(now)


def _problems_for(doc, before) -> list[dict]:
	"""The problems a save must fix. A job whose person later lost access is kept: its runs are skipped (decision 8),
	so saving another field (pausing it, say) doesn't need that fixed first; changing who or what it runs as does.
	`before` is the job as it was (a document or a dict), None for a new one."""

	def roles(value):
		return sorted(cstr(r.get("role")) for r in value or [])

	errors = _problems(doc)
	if before is None:
		return errors
	if all(
		_same(f, before.get(f), doc.get(f)) for f in ("run_as", "model", "schedule", "at_time", "weekday")
	):
		errors = [e for e in errors if e["field"] not in ("run_as", "model")]
	if roles(before.get("recipients")) == roles(doc.get("recipients")):
		errors = [e for e in errors if e["field"] != "recipients"]
	return errors


def _person_problem(user: str | None) -> str | None:
	if not user:
		return _("Pick the person it runs as.")
	if user in ("Administrator", "Guest"):
		return _("A job runs as a person's account, not {0}.").format(user)
	row = frappe.db.get_value("User", user, ["enabled", "user_type"], as_dict=True)
	if not row:
		return _("That person doesn't exist.")
	if row.user_type != "System User":
		return _("A job runs as someone who uses Vecto, not a website user.")
	if not cint(row.enabled):
		return _("{0}'s account is disabled.").format(get_fullname(user))
	return None


def _may_use(user: str, model: str) -> bool:
	"""A company model this person may chat with now: on, agreed to, and allowed for one of their roles."""
	return any(m["name"] == model and not m.get("own") for m in chat.models_for(user))


def _stored(value) -> str:
	"""A value as the database keeps it: a datetime and its text compare equal, and 0 and empty too."""
	if value in (None, "", 0, "0"):
		return ""
	if isinstance(value, datetime):
		return str(value.replace(microsecond=0))
	return cstr(value)


def validate_job(doc) -> None:
	"""On every save, also through Desk, REST and the generic tools."""
	if not (frappe.flags.vecto_ai_jobs_save or can_manage()):
		frappe.throw(_("Only a TMS Admin changes scheduled AI jobs."), frappe.PermissionError)
	before = doc.get_doc_before_save()
	if not _blank(doc.at_time):
		try:  # to the minute: the scheduler runs on minutes, and seconds would make a time already past count as next
			at = get_time(doc.at_time)
			if at.second or at.microsecond:
				doc.at_time = at.replace(second=0, microsecond=0).strftime("%H:%M:%S")
		except Exception:
			pass  # _problems says so
	if not frappe.flags.vecto_ai_jobs_save:
		# Next Run is worked out below; the rest only Vecto sets while it runs the job.
		doc.next_run = before.next_run if before else None
		for field in ("last_run", "running", "alerted"):
			if _stored(before.get(field) if before else None) != _stored(doc.get(field)):
				frappe.throw(
					_("{0} is set by Vecto.").format(_(doc.meta.get_label(field))), frappe.ValidationError
				)
	errors = _problems_for(doc, before)
	if errors:
		frappe.throw(errors[0]["message"], frappe.ValidationError)
	timing = not before or not all(
		_same(f, before.get(f), doc.get(f)) for f in ("schedule", "at_time", "weekday", "active")
	)
	if not cint(doc.active):
		doc.next_run = None
	elif timing or not doc.next_run:
		doc.next_run = next_after(doc, now_datetime())


# --- permissions ----------------------------------------------------------------------------------------------------
def get_permission_query_conditions(user: str | None = None) -> str:
	"""Jobs in lists (Desk, REST): all for TMS Admins, else those whose results the person gets."""
	user = user or frappe.session.user
	if can_manage(user):
		return ""
	job, role = DocType(DOCTYPE), DocType(ROLE_TABLE)
	received = (
		frappe.qb.from_(role)
		.select(role.parent)
		.where((role.parenttype == DOCTYPE) & role.role.isin(sorted(_roles(user)) or [""]))
	)
	return f"({job.name.isin(received).get_sql(quote_char='`', with_namespace=True)})"


def has_permission(doc, ptype: str = "read", user: str | None = None) -> bool:
	user = user or frappe.session.user
	if can_manage(user):
		return True
	if ptype in ("read", "select"):
		return _receives(doc, user)
	return False


def run_has_permission(doc, ptype: str = "read", user: str | None = None) -> bool:
	"""Runs aren't read in Desk or REST, not even by TMS Admins: a run holds its answer, its report rows and every
	item's preview, which decision 7 shows person by person. Everyone reads them through the service (get, items),
	which filters them."""
	return False


def run_permission_query_conditions(user: str | None = None) -> str:
	return "1=0"


# --- starting runs --------------------------------------------------------------------------------------------------
def access_problem(job, *, person: str | None = None, model: str | None = None) -> str | None:
	"""Why the job can't run as its person now (decision 8), else None. A run passes the person and model it
	started with."""
	person, model = person or job.run_as, model or job.model
	problem = _person_problem(person)
	if problem:
		return problem
	if not cint(frappe.db.get_single_value("TMS Settings", "chat_sends_data")):
		return _("Vecto AI is off: a TMS Admin turns on Chat Sends Data to the Provider.")
	if not _may_use(person, model):
		return _("{0} may no longer use {1}.").format(get_fullname(person), model)
	if not _recipient_roles(job):
		return _("No role gets its results.")
	return None


def validate_settings(doc) -> None:
	"""TMS Settings, on every save: the day's run count is Vecto's (set directly when a run starts); a save through
	Desk, REST or the settings screen keeps it as stored."""
	# Under the counter's lock, so a run starting meanwhile isn't lost when the save rewrites the Single.
	doc.set(COUNTER, frappe.db.get_single_value("TMS Settings", COUNTER, cache=False, for_update=True))


def runs_today(*, lock: bool = False) -> int:
	"""Runs started today, in site time, all jobs together (Max Job Runs per Day). Kept in TMS Settings as
	"<day> <count>", not counted from runs: deleting a job deletes its runs, and the day's runs must still count."""
	value = cstr(frappe.db.get_single_value("TMS Settings", COUNTER, cache=False, for_update=lock)).split()
	return cint(value[1]) if len(value) == 2 and value[0] == str(getdate()) else 0


def run_due() -> None:
	"""The scheduler, every 5 minutes: starts each active job that is due, once (decision 4)."""
	now = now_datetime()
	fail_stale(now)
	for name in frappe.get_all(
		DOCTYPE,
		filters={"active": 1, "next_run": ("<=", now)},
		pluck="name",
		order_by="next_run asc",
	):
		try:
			start(name, by_hand=False)
		except Exception:
			if not frappe.flags.in_test:
				frappe.db.rollback()
			frappe.log_error(title="Vecto AI job didn't start", message=frappe.get_traceback())


def _is_running(job) -> bool:
	"""A run is going: the job points at it. Only finishing or failing a run clears the pointer, in the same save;
	the run itself may be missing from this transaction's snapshot when another request just started it, so it
	counts as running unless it is found finished."""
	if not job.running:
		return False
	return frappe.db.get_value(RUN, job.running, "status") in (None, "Running")


def start(name: str, *, by_hand: bool) -> str | None:
	"""Starts one run of a job, or records it Skipped. Returns the run, or None when it was still running."""
	job = frappe.get_doc(DOCTYPE, name, for_update=True)
	now = now_datetime()
	if not by_hand and not (cint(job.active) and job.next_run and get_datetime(job.next_run) <= now):
		return None  # paused or moved since run_due picked it
	if _is_running(job):
		if by_hand:
			raise VectoError("RUNNING", _("This job is running now."), _("Wait for it to finish."))
		# Still running: this time is skipped, not queued (decision 4); it's due again next time.
		job.next_run = next_after(job, now)
		_save_job(job)
		chat._commit()
		return None
	if not by_hand:
		job.next_run = next_after(
			job, now
		)  # past the times missed while the site was down: one run for them all
	values = frappe.db.get_singles_dict("TMS Settings")
	problem = access_problem(job)
	if not problem:
		# The count is read under a lock on its row, taken after the job's, so two jobs starting at once can't
		# both take the day's last run.
		used = runs_today(lock=True)
		if used >= chat._int(values, "ai_job_runs_per_day"):
			problem = _("Today's Max Job Runs per Day is reached. It runs again tomorrow.")
		else:
			# Bookkeeping, not a settings change: an admin's open settings edit stays current.
			frappe.db.set_single_value(
				"TMS Settings", COUNTER, f"{getdate()} {used + 1}", update_modified=False
			)
	run = frappe.get_doc(
		{
			"doctype": RUN,
			"job": job.name,
			"status": "Skipped" if problem else "Running",
			"reason": problem,
			"started": now,
			"finished": now if problem else None,
			"run_as": job.run_as,
			"access_key": access_key(job.run_as),
			"model": job.model,
			"prompt": job.prompt,
			"by_hand": 1 if by_hand else 0,
		}
	)
	_save_run(run, insert=True)
	if problem:
		if not cint(job.alerted):
			_tell_admins(job, problem)
			job.alerted = 1
	else:
		job.running = run.name
		job.last_run = now
		job.alerted = 0
	_save_job(job)
	if not by_hand:
		chat._commit()  # the scheduler's own transaction; Run Now commits with the request and its idempotency key
	if not problem:
		if by_hand:
			# Queued once the request commits the run (with its idempotency key).
			frappe.db.after_commit.add(partial(_queue, run.name))
		else:
			_queue(run.name)
	return run.name


def _queue(run: str) -> None:
	"""Hands a committed run to a worker. If that fails, the run fails now, so its job isn't held until the stale
	check; the error is logged and raised."""
	try:
		frappe.enqueue(
			"vecto.services.ai_jobs.execute",
			queue="long",
			run=run,
			job_id=f"vecto_ai_job_run:{run}",
			deduplicate=True,
			enqueue_after_commit=False,
		)
	except Exception:
		_end_run(run, "Failed", _("It couldn't be queued."), code="NOT_QUEUED")
		chat._commit()
		raise


def _end_run(name: str, status: str, reason: str, *, code: str | None = None) -> None:
	"""Vecto ends a run that never answered (not queued, or its person lost access while it waited)."""
	run = frappe.get_doc(RUN, name, for_update=True)
	if run.status != "Running":
		return
	run.status, run.reason, run.error_code, run.finished = status, reason, code, now_datetime()
	_save_run(run)
	_release(run.job, run.name)


def _save_run(run, *, insert: bool = False) -> None:
	"""Vecto's own writes of a run, also while it runs as the job's person: nobody writes runs by hand, and the job's
	person holds no right to them (ignore_permissions, ADR-0002: system action)."""
	with _service_save():
		run.flags.ignore_permissions = True
		run.insert() if insert else run.save()


def _save_job(job) -> None:
	with _service_save():
		# ignore_permissions: Vecto's own run state (next run, running), set by the scheduler (ADR-0002: system action).
		job.flags.ignore_permissions = True
		job.save()


def _tell_admins(job, reason: str) -> None:
	"""One notification per job until someone fixes it (decision 8)."""
	admins = [
		u
		for u in frappe.get_all(
			"Has Role", filters={"parenttype": "User", "role": "TMS Admin"}, pluck="parent", distinct=True
		)
		if u not in ("Administrator", "Guest")
		and frappe.db.get_value("User", u, "enabled")
		and is_notifications_enabled(u)
	]
	if not admins:
		return
	make_notification_logs(
		frappe._dict(
			{
				"type": "Alert",
				"subject": frappe.utils.escape_html(
					_("Scheduled AI job {0} was skipped: {1}").format(job.title, reason)
				),
				"document_type": DOCTYPE,
				"document_name": job.name,
				"link": JOBS_LINK,
			}
		),
		admins,
	)


def fail_stale(now: datetime | None = None) -> None:
	"""A run still Running long after it started never finished (its worker died): Failed, so the job runs again."""
	cutoff = add_to_date(now or now_datetime(), hours=-STALE_HOURS)
	for name in frappe.get_all(RUN, filters={"status": "Running", "started": ("<", cutoff)}, pluck="name"):
		run = frappe.get_doc(RUN, name, for_update=True)
		if run.status != "Running":
			continue  # it finished while we looked
		run.status, run.error_code = "Failed", "STALE"
		run.reason = _("It didn't finish.")
		run.finished = now_datetime()
		_save_run(run)
		_release(run.job, run.name)
	chat._commit()


def _release(job_name: str, run_name: str) -> None:
	if frappe.db.get_value(DOCTYPE, job_name, "running") == run_name:
		frappe.db.set_value(DOCTYPE, job_name, "running", None, update_modified=False)


def execute(run: str) -> None:
	"""The background job: one run, as the job's person."""
	doc = frappe.get_doc(RUN, run)
	if doc.status != "Running":
		return
	job = frappe.get_doc(DOCTYPE, doc.job)
	problem = access_problem(job, person=doc.run_as, model=doc.model)
	if problem:
		# Lost access while it waited in the queue: the same as when it starts (decision 8).
		_end_run(doc.name, "Skipped", problem)
		job.reload()
		if not cint(job.alerted):
			_tell_admins(job, problem)
			job.alerted = 1
			_save_job(job)
		chat._commit()
		return
	# What the person may read as it runs, not when it was queued: their access may have changed meanwhile.
	doc.access_key = access_key(doc.run_as)
	_save_run(doc)
	chat._commit()
	frappe.set_user(doc.run_as)
	answer = JobAnswer(doc, job)
	try:
		answer.write()
	except Exception:
		if not frappe.flags.in_test:
			frappe.db.rollback()
		answer.fail("FAILED", _("Something went wrong while it ran."))
		frappe.log_error(title="Vecto AI job run failed", message=frappe.get_traceback())
	finally:
		frappe.flags.vecto_job_run = None


JOB_RULES = (
	"You run on a schedule: nobody is watching and nobody can answer your questions. Do the task below, then end "
	"with a short summary of what you found (at most five sentences).\n"
	"Use the tools to look things up; never guess record numbers, amounts or dates.\n"
	f"To point a person at a record, call {FLAG_TOOL} with the record and a short note saying why. To propose a change, "
	"call the write tool: it is kept as a draft that a person confirms later. Nothing you do changes a record: never "
	"say a change was made.\n"
)


def _draft_record(spec, args: dict, changes: list) -> tuple[str | None, str | None]:
	"""The record a draft is about, so only people who may read it see it: an existing record a change names, else
	the tool's record argument (a comment's load), else the type a new record is made of (record None)."""
	from vecto.mcp.registry import _named
	from vecto.services.tool_audit import RECORD_ARGS, resolve_record

	named = next((c for c in changes if c.get("doctype") and _named(c)), None)
	if named:
		return named["doctype"], named["name"]
	doctype, arg = spec.record or next(((dt, a) for a, dt in RECORD_ARGS.items() if a in args), (None, None))
	value = args.get(arg) if arg else None
	if doctype and isinstance(value, str) and value.strip():
		# A record it names but that isn't found is kept under its type with the value itself, so it shows to nobody.
		return doctype, resolve_record(doctype, value.strip()) or value.strip()
	created = next((c["doctype"] for c in changes if c.get("doctype")), None)
	return created or doctype or (spec.record or (None,))[0], None


class JobAnswer(chat.Answer):
	"""The chat's answer loop for a job's run: as its person, no stream, drafts instead of cards."""

	SOURCE = "job"
	ALLOWED_OWN = (FLAG_TOOL,)
	COMMITS = (FLAG_TOOL,)

	def __init__(self, run, job):  # super().__init__ reads a chat message; a run has none
		self.run_name = run.name
		self.job = job
		self.doc = frappe._dict(
			name=run.name,
			person=run.run_as,
			conversation=None,
			creation=run.started,
			model=run.model,
			own_model=None,
		)
		self.conversation = None
		self.values = frappe.db.get_singles_dict("TMS Settings")
		self.parts: list[dict] = []
		self.text = ""
		self.steps = 0
		self.key_kind = "Job"
		self.input_tokens = self.output_tokens = 0
		self.usage: dict[str, list[int]] = {}
		self.loaded: list[str] = []
		# What was checked when the run started, not the job as it is now: an edit to the job's person, model or
		# question while the run waits applies from the next run.
		self.model = run.model
		self.prompt = run.prompt
		self.files: dict = {}

	def write(self) -> None:
		frappe.flags.vecto_job_run = self.run_name  # the registry refuses every other commit while it's set
		try:
			super().write()
		finally:
			frappe.flags.vecto_job_run = None

	def _now(self) -> dict:
		self.job.reload()
		problem = access_problem(self.job, person=self.doc.person, model=self.model)
		return {
			"ready": problem is None,
			"reason": problem,
			"models": [m for m in chat.models_for(self.doc.person) if not m.get("own")],
			"max_tool_calls": chat._int(self.values, "chat_max_tool_calls"),
			"max_tokens": chat._int(self.values, "chat_max_tokens"),
			"company_default": None,
		}

	def _initial_tools(self) -> list[str]:
		return [*chat.REPORT_TOOLS, FLAG_TOOL]

	def _attachments(self) -> dict:
		return {}

	def _system(self) -> str:
		return (
			f"{chat._about_now()}"
			f"{JOB_RULES}"
			"You act only within this person's permissions.\n"
			f"{chat.DATA_RULE}"
			"Load a tool with load_tools before calling it. Tool catalog:\n"
			f"{chat.catalog()}"
		)

	def _history(self) -> list[dict]:
		return [{"role": "user", "content": cstr(self.prompt)}]

	def _key_of(self, model: str) -> str:
		return "Job"

	def _audit_context(self) -> dict:
		return {"job_run": self.run_name, "key_kind": "Company"}

	def _next_model(self, now: dict, tried: set, failed: str | None = None):
		return None  # a job uses the model it names

	def _publish(self, kind: str, **data) -> None:
		pass  # nobody is watching

	def _proposed(self, call, spec, args: dict, result: dict) -> tuple[dict, bool]:
		"""A write tool's preview becomes a Draft item; the run goes on (decision 5)."""
		changes = chat._titled(result["preview"].get("changes") or [])
		draft_args = {k: v for k, v in args.items() if k not in ("dry_run", "idempotency_key")}
		doctype, record = _draft_record(spec, draft_args, changes)
		added = add_item(
			self.run_name,
			{
				"kind": "Draft",
				"record_doctype": doctype,
				"record": record,
				"tool": call.name,
				"args": json.dumps(draft_args, default=str),
				"preview": json.dumps({**result["preview"], "changes": changes}, default=str),
			},
		)
		if not added:
			self._add_part({"type": "step", "tool": call.name, "ok": False, "code": "TOO_MANY_ITEMS"})
			return {"error": f"TOO_MANY_ITEMS: a run keeps at most {MAX_ITEMS} items."}, False
		self._add_part({"type": "draft", "tool": call.name, "label": chat._action_label(call.name)})
		return {
			"draft_kept": True,
			"note": "Kept as a draft for a person to confirm. Nothing was changed.",
		}, False

	def _stopped(self) -> bool:
		"""A run no longer Running (failed as stale while this worker was slow) stops: nothing more goes to the
		provider. A locking read sees what another worker committed."""
		return frappe.db.get_value(RUN, self.run_name, "status", for_update=True) != "Running"

	def _save_progress(self) -> None:
		run = frappe.get_doc(RUN, self.run_name, for_update=True)
		if run.status != "Running":
			return
		run.answer, run.parts, run.tool_calls = self.text, json.dumps(self.parts), self.steps
		_save_run(run)
		chat._commit()

	def finish(self, status: str, code: str | None = None) -> None:
		run = frappe.get_doc(RUN, self.run_name, for_update=True)
		if run.status != "Running":
			# Already failed as stale (and maybe another run started): keep that; the tokens still count.
			self._record_usage()
			chat._commit()
			return
		if code and code not in {p.get("code") for p in self.parts if p["type"] == "problem"}:
			self.parts.append({"type": "problem", "code": code, "message": chat._problem_text(code)})
		problem = next((p for p in self.parts if p["type"] == "problem"), None)
		if run.access_key and access_key(self.doc.person) != run.access_key:
			run.access_key = None  # their access changed while it ran: nobody can be matched to what it read
		run.update(
			{
				"status": "Done" if status == "done" else "Failed",
				"error_code": code,
				"reason": cstr(problem.get("message")) if problem and status != "done" else None,
				"finished": now_datetime(),
				"answer": self.text,
				"parts": json.dumps(self.parts),
				"input_tokens": self.input_tokens,
				"output_tokens": self.output_tokens,
				"tool_calls": self.steps,
			}
		)
		_save_run(run)
		self._record_usage()
		_release(run.job, run.name)
		chat._commit()

	def _record_usage(self) -> None:
		"""Job usage counts for the company, not the person's daily limit (decision 6)."""
		if frappe.db.exists("Vecto AI Usage", {"answer": self.run_name}):
			return
		for model, (used_in, used_out) in self.usage.items():
			if not used_in and not used_out:
				continue
			row = frappe.get_doc(
				{
					"doctype": "Vecto AI Usage",
					"person": self.doc.person,
					"day": getdate(self.doc.creation),
					"answer": self.run_name,
					"job": self.job.job_number,  # kept when the run goes (after 90 days, or with its job)
					"conversation": None,
					"model": model,
					"own_model": None,
					"key_kind": "Job",
					"input_tokens": used_in,
					"output_tokens": used_out,
				}
			)
			chat._save(row, insert=True)


# --- items ----------------------------------------------------------------------------------------------------------
def add_item(run_name: str, values: dict) -> bool:
	"""Adds a Flag or Draft to a run. False when the run already keeps MAX_ITEMS."""
	run = frappe.get_doc(RUN, run_name, for_update=True)
	if run.status != "Running" or len(run.items) >= MAX_ITEMS:
		return False
	run.append("items", {**values, "state": "Open", "previewed_at": now_datetime()})
	_save_run(run)
	return True


def flag(doctype: str, record: str, note: str, *, dry_run: bool = True) -> dict:
	"""Inside a job's run only: points the job's recipients at a record the person may read, with a note."""
	result = _result(dry_run)
	run = frappe.flags.get("vecto_job_run")
	if not run:
		result["errors"] = [_error("NOT_IN_JOB", _("Only a scheduled AI job flags records."))]
		return result
	doctype, record, note = cstr(doctype).strip(), cstr(record).strip(), cstr(note).strip()
	if not doctype or not frappe.db.exists("DocType", doctype) or frappe.get_meta(doctype).istable:
		result["errors"] = [_error("INVALID_VALUE", _("Name a record type."), field="doctype")]
		return result
	from vecto.services.tool_audit import record_title, resolve_record

	name = resolve_record(doctype, record) if record else None
	if not name:
		result["errors"] = [_error("INVALID_VALUE", _("That record wasn't found."), field="record")]
		return result
	if not frappe.has_permission(doctype, "read", name):
		result["errors"] = [_error("NOT_PERMITTED", _("The job's person may not read that record."))]
		return result
	if not note:
		result["errors"] = [_error("INVALID_VALUE", _("Say why it needs attention."), field="note")]
		return result
	note = note[:MAX_NOTE]
	if frappe.db.exists(
		ITEM, {"parent": run, "parenttype": RUN, "kind": "Flag", "record_doctype": doctype, "record": name}
	):
		result["errors"] = [_error("NO_CHANGE", _("This run already flagged that record."))]
		return result
	title = record_title(doctype, name)
	result["preview"] = preview(
		changes=[field_change(ITEM, None, "flagged", None, f"{title}: {note}")],
		notifications=[_("Shows in Needs Attention for the job's roles.")],
	)
	if not dry_run and not add_item(
		run, {"kind": "Flag", "record_doctype": doctype, "record": name, "note": note}
	):
		result["errors"] = [_error("TOO_MANY_ITEMS", _("A run keeps at most {0} items.").format(MAX_ITEMS))]
		return result
	result["ok"] = True
	return result


def access_key(user: str) -> str:
	"""What a person may read, as far as Vecto can tell: their roles and User Permissions."""
	roles = sorted(_roles(user) - {"All", "Guest", "Desk User"})
	limits = sorted(
		(
			r.allow,
			r.for_value,
			cstr(r.applicable_for),
			cint(r.apply_to_all_doctypes),
			cint(r.hide_descendants),
		)
		for r in frappe.get_all(
			"User Permission",
			filters={"user": user},
			fields=["allow", "for_value", "applicable_for", "apply_to_all_doctypes", "hide_descendants"],
		)
	)
	return hashlib.sha256(json.dumps([roles, limits], default=str).encode()).hexdigest()[:32]


def _sees_everything(viewer: str, run) -> bool:
	"""Whether the run's answer shows (decision 7: to people who may read every record it used). A tool's result
	doesn't name every record it read, and no role check proves another person reads the same: records can be
	shared, owner-only (a saved report for Only Me) or limited by value. So only the job's person sees it, while
	their roles and User Permissions are as they were when it ran; everyone else, TMS Admins too, sees the items
	about records they may read."""
	return viewer == run.run_as and bool(run.access_key) and access_key(viewer) == run.access_key


def _item_visible(item, viewer: str) -> bool:
	"""An item about a record shows only to people who may read it; a draft that makes a new record, to people who
	may read that type. A draft's preview shows values of every record it changes, so the viewer must read each."""
	if not item.record_doctype or not frappe.db.exists("DocType", item.record_doctype):
		return False
	if item.record:
		if not (
			frappe.db.exists(item.record_doctype, item.record)
			and frappe.has_permission(item.record_doctype, "read", item.record, user=viewer)
		):
			return False
	elif not frappe.has_permission(item.record_doctype, "read", user=viewer):
		return False
	return item.kind != "Draft" or _reads_preview(chat._json(item.preview, None), viewer)


def _reads_preview(draft: dict | None, viewer: str) -> bool:
	"""Whether the viewer may read every existing record a preview names. A child row (a stop) belongs to its
	record, checked with it; a new record has no name yet, and its type is checked."""
	from vecto.mcp.registry import _named

	for change in (draft or {}).get("changes") or []:
		doctype = change.get("doctype")
		if not doctype or not frappe.db.exists("DocType", doctype) or frappe.get_meta(doctype).istable:
			continue
		if _named(change):
			if not frappe.has_permission(doctype, "read", change["name"], user=viewer):
				return False
		elif not frappe.has_permission(doctype, "read", user=viewer):
			return False
	return True


def _received_jobs(user: str) -> dict:
	"""{job name: job row} for the jobs whose results this person gets."""
	roles = sorted(_roles(user)) or [""]
	names = frappe.get_all(
		ROLE_TABLE, filters={"parenttype": DOCTYPE, "role": ("in", roles)}, pluck="parent", distinct=True
	)
	if not names:
		return {}
	return {
		r.name: r
		for r in frappe.get_all(
			DOCTYPE, filters={"name": ("in", names)}, fields=["name", "job_number", "title", "run_as"]
		)
	}


def _shaped_item(item, run, job, viewer: str) -> dict:
	from vecto.services.tool_audit import record_title

	return {
		"run": run.name,
		"item": item.name,
		"job": job.name,
		"job_number": job.job_number,
		"job_title": job.title,
		"kind": item.kind,
		"state": item.state,
		"doctype": item.record_doctype,
		"record": item.record,
		"record_title": record_title(item.record_doctype, item.record) if item.record else None,
		"note": item.note,
		"tool": item.tool,
		"label": chat._action_label(item.tool) if item.tool else None,
		"preview": chat._json(item.preview, None) if item.kind == "Draft" else None,
		"digest": preview_digest(item.preview) if item.kind == "Draft" else None,
		"found": str(run.started),
		"answer_visible": _sees_everything(viewer, run),
	}


def items(limit: int = 20) -> dict:
	"""Open items the person may see, newest first (Needs Attention): {items, total}."""
	limit = cint(limit)
	if not 1 <= limit <= MAX_LIMIT:
		raise VectoError("INVALID_LIMIT", _("The limit must be between 1 and {0}.").format(MAX_LIMIT))
	user = frappe.session.user
	jobs = _received_jobs(user)
	if not jobs:
		return {"items": [], "total": 0}
	runs = {
		r.name: r
		for r in frappe.get_all(
			RUN,
			filters={"job": ("in", list(jobs))},
			fields=["name", "job", "started", "run_as", "access_key"],
		)
	}
	if not runs:
		return {"items": [], "total": 0}
	# Read at the service level: who sees an item is decision 7, checked item by item below. Every open item is
	# checked before the limit, so the total counts what the person sees.
	shown, start = [], 0
	while True:
		rows = frappe.get_all(
			ITEM,
			filters={"parenttype": RUN, "state": "Open", "parent": ("in", list(runs))},
			fields=["name", "parent", "kind", "state", "record_doctype", "record", "note", "tool", "preview"],
			order_by="creation desc, name desc",
			limit_start=start,
			limit=ITEM_PAGE,
		)
		shown += [
			_shaped_item(r, runs[r.parent], jobs[runs[r.parent].job], user)
			for r in rows
			if _item_visible(r, user)
		]
		if len(rows) < ITEM_PAGE:
			break
		start += ITEM_PAGE
	shown.sort(key=lambda i: i["found"], reverse=True)
	return {"items": shown[:limit], "total": len(shown)}


def _inner_key(key: str, item: str) -> str:
	"""The write tool's key for one confirmed item: the same for a retry of the same Confirm, within the key length."""
	return "job:" + hashlib.sha256(f"{key}:{item}".encode()).hexdigest()[:64]


def _runs_of(jobs: list[str]) -> list[str]:
	return frappe.get_all(RUN, filters={"job": ("in", jobs or [""])}, pluck="name") or [""]


def _item(run: str, item: str, *, lock: bool = False):
	"""(run doc, item row) the person may act on, or raises NOT_FOUND."""
	if not frappe.db.exists(RUN, run):
		raise VectoError("NOT_FOUND", _("That result wasn't found."))
	doc = frappe.get_doc(RUN, run, for_update=lock)
	row = next((i for i in doc.items if i.name == item), None)
	job = frappe.get_doc(DOCTYPE, doc.job)
	user = frappe.session.user
	if not row or not (_receives(job, user) and _item_visible(row, user)):
		raise VectoError("NOT_FOUND", _("That result wasn't found."))
	return doc, row


def _settle(doc, row, state: str) -> None:
	row.state, row.settled_by, row.settled_at = state, frappe.session.user, now_datetime()
	_save_run(doc)  # who settled it; the person's right is checked in _item


def preview_digest(preview_json: str | None) -> str:
	"""Names the preview a person saw, so Confirm makes only that change (items, get and Confirm's dry run give it)."""
	return hashlib.sha256(cstr(preview_json).encode()).hexdigest()[:16]


def confirm(
	run: str,
	item: str,
	*,
	dry_run: bool = True,
	idempotency_key: str | None = None,
	expected: str | None = None,
) -> dict:
	"""A recipient confirms a draft, as themselves (decision 3): the dry run runs its tool's preview now, with today's
	data; the commit runs the tool and records the draft Confirmed."""
	from vecto.mcp import registry

	result = _result(dry_run)
	doc, row = _item(run, item, lock=not dry_run)
	if row.state != "Open":
		result["errors"] = [
			_error("ALREADY_SETTLED", _("This was already {0}.").format(_(row.state).lower()))
		]
		return result
	if row.kind != "Draft":
		result["errors"] = [_error("INVALID_VALUE", _("Only a drafted change is confirmed."))]
		return result
	result["digest"] = preview_digest(row.preview)
	if not dry_run and expected != result["digest"]:
		# Not the preview this person saw: someone else's Confirm showed a newer one, or none was sent.
		result["errors"] = [
			_error(
				"RECORD_CHANGED",
				_("This changed since you looked, so nothing was changed."),
				_("Check today's preview and confirm again."),
				field="expected",
			)
		]
		result["preview"] = chat._json(row.preview, None)
		return result
	args = chat._json(row.args, {}) or {}
	frappe.flags.vecto_chat = {"job_run": doc.name}
	mark = realtime_mark()
	frappe.db.savepoint(SAVEPOINT)
	try:
		fresh = registry.call_tool(row.tool, {**args, "dry_run": True})
		if not (isinstance(fresh, dict) and fresh.get("ok") is True):
			result["errors"] = (fresh.get("errors") if isinstance(fresh, dict) else None) or [
				_error("FAILED", _("The change can't be made now."))
			]
			return result
		result["preview"] = fresh.get("preview")
		# The change made is the one the item shows: a record changed since (a counter offer, a new rate) is refused,
		# and the item then shows today's preview to confirm again.
		same = chat._same_change(
			chat._json(row.preview, None), fresh.get("preview"), made=row.previewed_at or doc.started
		)
		result["changed"] = not same
		if dry_run:
			result["ok"] = True
			return result
		if not same:
			rollback_quietly(SAVEPOINT, mark)
			row.preview = json.dumps(
				{**fresh["preview"], "changes": chat._titled(fresh["preview"].get("changes") or [])},
				default=str,
			)
			row.previewed_at = now_datetime()
			_save_run(doc)
			result["digest"] = preview_digest(row.preview)
			result["errors"] = [
				_error(
					"RECORD_CHANGED",
					_("This changed since the job drafted it, so nothing was changed."),
					_("Check today's preview and confirm again."),
				)
			]
			return result
		done = registry.call_tool(
			row.tool, {**args, "dry_run": False, "idempotency_key": _inner_key(idempotency_key, row.name)}
		)
		if not (isinstance(done, dict) and done.get("ok") is True):
			rollback_quietly(SAVEPOINT, mark)
			result["errors"] = (done.get("errors") if isinstance(done, dict) else None) or [
				_error("FAILED", _("The change wasn't made."))
			]
			return result
	except frappe.PermissionError:
		rollback_quietly(SAVEPOINT, mark)
		frappe.clear_last_message()
		result["errors"] = [_error("NOT_PERMITTED", _("You may not make this change."))]
		return result
	except Exception:
		rollback_quietly(SAVEPOINT, mark)
		raise
	finally:
		frappe.flags.vecto_chat = None
	_settle(doc, row, "Confirmed")
	result["ok"] = True
	return result


def dismiss(run: str, item: str, *, dry_run: bool = True) -> dict:
	"""A recipient dismisses a flag or a draft: it leaves Needs Attention."""
	result = _result(dry_run)
	doc, row = _item(run, item, lock=not dry_run)
	if row.state != "Open":
		result["errors"] = [
			_error("ALREADY_SETTLED", _("This was already {0}.").format(_(row.state).lower()))
		]
		return result
	result["preview"] = preview(changes=[field_change(ITEM, row.name, "state", "Open", "Dismissed")])
	if not dry_run:
		_settle(doc, row, "Dismissed")
	result["ok"] = True
	return result


# --- jobs -----------------------------------------------------------------------------------------------------------
def _result(dry_run: bool, **extra) -> dict:
	return {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": [], **extra}


def _model_titles(names: set) -> dict:
	from vecto.services.ai_usage import _company_titles

	return _company_titles(names)


def _main_role(user: str) -> str | None:
	from vecto.services.ai_usage import _main_role

	return _main_role(_roles(user))


def _counts(run_names: list[str]) -> dict:
	out: dict = {}
	for r in frappe.get_all(
		ITEM, filters={"parenttype": RUN, "parent": ("in", run_names or [""])}, fields=["parent", "kind"]
	):
		c = out.setdefault(r.parent, {"flags": 0, "drafts": 0})
		c["flags" if r.kind == "Flag" else "drafts"] += 1
	return out


def _shaped_run(r, counts: dict) -> dict:
	return {
		"name": r.name,
		"status": r.status,
		"reason": r.reason,
		"started": str(r.started) if r.started else None,
		"finished": str(r.finished) if r.finished else None,
		"by_hand": bool(cint(r.by_hand)),
		"tokens": cint(r.input_tokens) + cint(r.output_tokens),
		**counts.get(r.name, {"flags": 0, "drafts": 0}),
	}


RUN_FIELDS = [
	"name",
	"job",
	"status",
	"run_as",
	"access_key",
	"reason",
	"started",
	"finished",
	"by_hand",
	"input_tokens",
	"output_tokens",
]


def _shaped(job, last: dict | None, titles: dict) -> dict:
	return {
		"name": job.name,
		"job_number": job.job_number,
		"title": job.title,
		"prompt": job.prompt,
		"schedule": job.schedule,
		"at_time": None if _blank(job.at_time) else str(get_time(job.at_time))[:5],
		"weekday": job.weekday or None,
		"schedule_text": schedule_text(job),
		"run_as": job.run_as,
		"run_as_name": get_fullname(job.run_as),
		"run_as_role": _main_role(job.run_as),
		"model": job.model,
		"model_title": titles.get(job.model) or job.model,
		"recipients": sorted(_recipient_roles(job)),
		"active": bool(cint(job.active)),
		"next_run": str(job.next_run) if job.next_run else None,
		"running": bool(job.running),
		"last_run": last,
		"modified": str(job.modified),
	}


def search(query: str | None = None, cursor: str | None = None, limit: int = 20) -> dict:
	"""Jobs the person may see (TMS Admins: all; others: those whose results they get), with their last run."""
	limit = cint(limit)
	if not 1 <= limit <= MAX_LIMIT:
		raise VectoError("INVALID_LIMIT", _("The limit must be between 1 and {0}.").format(MAX_LIMIT))
	if not chat._desk_user(frappe.session.user):
		raise frappe.PermissionError(_("Scheduled AI jobs are for people who use Vecto."))
	filters = {}
	if query:
		filters["title"] = ("like", f"%{cstr(query).strip()}%")
	offset = cint(cursor)
	rows = frappe.get_list(
		DOCTYPE,
		filters=filters,
		pluck="name",
		order_by="title asc, name asc",
		start=offset,
		limit_page_length=limit + 1,
	)
	more = len(rows) > limit
	jobs = [frappe.get_doc(DOCTYPE, n) for n in rows[:limit]]
	lasts = _last_runs([j.name for j in jobs])
	counts = _counts([r.name for r in lasts.values()])
	titles = _model_titles({j.model for j in jobs})
	return {
		"items": [
			_shaped(j, _shaped_run(lasts[j.name], counts) if j.name in lasts else None, titles) for j in jobs
		],
		"next_cursor": str(offset + limit) if more else None,
		"can_manage": can_manage(),
	}


def _last_runs(jobs: list[str]) -> dict:
	out = {}
	for r in frappe.get_all(
		RUN, filters={"job": ("in", jobs or [""])}, fields=RUN_FIELDS, order_by="started desc, creation desc"
	):
		out.setdefault(r.job, r)
	return out


def get(job: str, run: str | None = None, cursor: str | None = None, limit: int = 10) -> dict:
	"""A job, its runs (newest first, paged) and one run in full: the latest, or `run`. The run's answer and items
	follow decision 7 for the person asking."""
	limit = cint(limit)
	if not 1 <= limit <= MAX_LIMIT:
		raise VectoError("INVALID_LIMIT", _("The limit must be between 1 and {0}.").format(MAX_LIMIT))
	if not frappe.db.exists(DOCTYPE, job) or not frappe.has_permission(DOCTYPE, "read", job):
		raise VectoError("NOT_FOUND", _("That job wasn't found."))
	doc = frappe.get_doc(DOCTYPE, job)
	offset = cint(cursor)
	rows = frappe.get_all(
		RUN,
		filters={"job": doc.name},
		fields=RUN_FIELDS,
		order_by="started desc, creation desc",
		start=offset,
		limit_page_length=limit + 1,
	)
	more = len(rows) > limit
	rows = rows[:limit]
	counts = _counts([r.name for r in rows])
	runs = [_shaped_run(r, counts) for r in rows]
	picked = run or (rows[0].name if rows and not offset else None)
	detail = None
	if picked:
		if frappe.db.get_value(RUN, picked, "job") != doc.name:
			raise VectoError("NOT_FOUND", _("That run wasn't found."))
		detail = _run_detail(frappe.get_doc(RUN, picked), doc)
	return {
		"job": _shaped(doc, runs[0] if runs and not offset else None, _model_titles({doc.model})),
		"runs": runs,
		"next_cursor": str(offset + limit) if more else None,
		"run": detail,
		"can_manage": can_manage(),
	}


def _run_detail(run, job) -> dict:
	user = frappe.session.user
	sees = _sees_everything(user, run)
	counts = _counts([run.name])
	return {
		**_shaped_run(run, counts),
		"answer": run.answer if sees else None,
		# Tool steps only: which tools ran and how, never what they returned.
		"steps": [
			{"tool": p.get("tool"), "ok": p.get("ok"), "code": p.get("code"), "type": p.get("type")}
			for p in chat._json(run.parts, [])
			if isinstance(p, dict) and p.get("type") in ("step", "draft")
		]
		if sees
		else [],
		"answer_visible": sees,
		"items": [_shaped_item(i, run, job, user) for i in run.items if _item_visible(i, user)],
	}


def _values_in(values: dict) -> dict:
	unknown = set(values) - set(FIELDS)
	if unknown:
		raise VectoError("INVALID_VALUE", _("Unknown fields: {0}.").format(", ".join(sorted(unknown))))
	out = dict(values)
	if "recipients" in out:
		roles = out["recipients"]
		if isinstance(roles, str):
			roles = [r.strip() for r in roles.split(",") if r.strip()]
		if not isinstance(roles, list):
			raise VectoError("INVALID_VALUE", _("Send Results To is a list of roles."))
		out["recipients"] = [{"role": cstr(r)} for r in dict.fromkeys(roles)]
	if "active" in out:
		out["active"] = 1 if out["active"] in (True, 1, "1", "true") else 0
	return out


def _shown_value(field: str, value):
	if field == "recipients":
		return ", ".join(sorted(r["role"] if isinstance(r, dict) else r.role for r in value or [])) or None
	if field == "run_as":
		return get_fullname(value) if value else None
	if field == "active":
		return bool(cint(value))
	return cstr(value) if value not in (None, "") else None


def save(job: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Adds a job (no `job`) or changes one: TMS Admins only. The preview names who it runs as, the model, the roles
	and the next run."""
	result = _result(dry_run)
	if not can_manage():
		result["errors"] = [_error("NOT_PERMITTED", _("Only a TMS Admin changes scheduled AI jobs."))]
		return result
	values = _values_in(values or {})
	if job:
		if not frappe.db.exists(DOCTYPE, job):
			result["errors"] = [_error("NOT_FOUND", _("That job wasn't found."))]
			return result
		doc = frappe.get_doc(DOCTYPE, job)
		if modified and get_datetime(modified) != get_datetime(doc.modified):
			result["errors"] = [
				_error("RECORD_CHANGED", _("Someone changed this job since you opened it."), _("Reload it."))
			]
			return result
	else:
		doc = frappe.new_doc(DOCTYPE)
		doc.active = 1
	before = {
		f: (doc.get(f) if f != "recipients" else [{"role": r.role} for r in doc.recipients]) for f in FIELDS
	}
	doc.update(values)
	errors = _problems_for(doc, before if job else None)
	if errors:
		result["errors"] = errors
		return result
	changes = []
	for f in FIELDS:
		now = doc.get(f) if f != "recipients" else [{"role": r.role} for r in doc.recipients]
		old, new = _shown_value(f, before[f]), _shown_value(f, now)
		if job is None or old != new:
			changes.append(field_change(DOCTYPE, doc.name if job else None, f, old if job else None, new))
	if job and not changes:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	mark = realtime_mark()
	frappe.db.savepoint(SAVEPOINT)
	try:
		doc.save() if job else doc.insert()
	except frappe.ValidationError as e:
		rollback_quietly(SAVEPOINT, mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e))]
		return result
	notes = [
		_(
			"Runs as {0}, with their permissions. Changes wait in Needs Attention until someone confirms."
		).format(get_fullname(doc.run_as))
	]
	notes.append(
		_("Next run: {0}.").format(frappe.utils.format_datetime(doc.next_run, "d MMM yyyy, HH:mm"))
		if doc.next_run
		else _("Paused: it doesn't run until it's turned on.")
	)
	result["preview"] = preview(changes=changes, notifications=notes)
	result["job"] = doc.name if not dry_run else None
	if dry_run:
		rollback_quietly(SAVEPOINT, mark)
	result["ok"] = True
	return result


def delete(job: str, *, dry_run: bool = True) -> dict:
	"""Removes a job with its runs and their items: TMS Admins only."""
	result = _result(dry_run)
	if not can_manage():
		result["errors"] = [_error("NOT_PERMITTED", _("Only a TMS Admin removes scheduled AI jobs."))]
		return result
	if not frappe.db.exists(DOCTYPE, job):
		result["errors"] = [_error("NOT_FOUND", _("That job wasn't found."))]
		return result
	doc = frappe.get_doc(DOCTYPE, job)
	runs = frappe.db.count(RUN, {"job": job})
	open_items = frappe.db.count(
		ITEM, {"parenttype": RUN, "parent": ("in", _runs_of([job])), "state": "Open"}
	)
	result["preview"] = preview(
		changes=[field_change(DOCTYPE, doc.name, "title", doc.title, None)],
		notifications=[
			_("Its {0} runs are removed, with {1} open items in Needs Attention.").format(runs, open_items)
		],
	)
	if not dry_run:
		frappe.delete_doc(DOCTYPE, doc.name)
	result["ok"] = True
	return result


def delete_runs(job: str) -> None:
	"""A job's runs go with it."""
	with _service_save():
		for name in frappe.get_all(RUN, filters={"job": job}, pluck="name"):
			# ignore_permissions: removed with the job a TMS Admin removes (ADR-0002: system action).
			frappe.delete_doc(RUN, name, ignore_permissions=True)


def run_now(job: str, *, dry_run: bool = True) -> dict:
	"""Board 135's Run Now: one run now, outside the schedule. TMS Admins only."""
	result = _result(dry_run)
	if not can_manage():
		result["errors"] = [_error("NOT_PERMITTED", _("Only a TMS Admin runs a job by hand."))]
		return result
	if not frappe.db.exists(DOCTYPE, job):
		result["errors"] = [_error("NOT_FOUND", _("That job wasn't found."))]
		return result
	doc = frappe.get_doc(DOCTYPE, job)
	if _is_running(doc):
		result["errors"] = [_error("RUNNING", _("This job is running now."), _("Wait for it to finish."))]
		return result
	problem = access_problem(doc)
	if problem:
		result["errors"] = [_error("NOT_SET_UP", problem)]
		return result
	if runs_today() >= chat._int(frappe.db.get_singles_dict("TMS Settings"), "ai_job_runs_per_day"):
		result["errors"] = [_daily_limit()]
		return result
	result["preview"] = preview(
		changes=[field_change(RUN, None, "job", None, doc.title)],
		notifications=[_("Runs now as {0}. Its schedule doesn't change.").format(get_fullname(doc.run_as))],
	)
	if not dry_run:
		result["run"] = start(doc.name, by_hand=True)
		ran = frappe.db.get_value(RUN, result["run"], ["status", "reason"], as_dict=True)
		if ran.status == "Skipped":  # something changed since the preview: the day's last run went, say
			result["errors"] = [_error("SKIPPED", ran.reason, _("Nothing ran."))]
			return result
	result["ok"] = True
	return result


def _daily_limit() -> dict:
	return _error(
		"DAILY_LIMIT",
		_("Today's Max Job Runs per Day is reached."),
		_("It runs again tomorrow, or a TMS Admin raises Max Job Runs per Day in Settings → Vecto AI."),
	)


def clean_up() -> None:
	"""Daily: runs older than 90 days go, with their items, unless an item is still open (decision 9)."""
	cutoff = add_days(now_datetime(), -KEEP_DAYS)
	open_runs = set(frappe.get_all(ITEM, filters={"parenttype": RUN, "state": "Open"}, pluck="parent"))
	with _service_save():
		for name in frappe.get_all(
			RUN, filters={"started": ("<", cutoff), "status": ("!=", "Running")}, pluck="name"
		):
			if name not in open_runs:
				# ignore_permissions: Vecto's own 90-day retention, a scheduled task (ADR-0002: system action).
				frappe.delete_doc(RUN, name, ignore_permissions=True)
	chat._commit()
