# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Block states (brief 0039, boards 213 to 218): a block that couldn't show is reported to the site's own admins, and the
SPA learns when a new build was deployed. Reports hold technical details only: never record data."""

import os
import re
import time

import frappe
from frappe import _
from frappe.utils import cstr

# The only keys a report keeps, each trimmed; anything else the caller sends is dropped.
DETAIL_KEYS = (
	"component",
	"component_version",
	"app_version",
	"build",
	"page",
	"path",
	"time",
	"error",
	"attempts",
)
MAX_VALUE = 300
MAX_ERROR = 4000
MAX_NOTE = 1000
# Reports per user per hour: a broken page reported again and again can't flood the Error Log.
_LIMIT_KEY = "vecto:block_reports:"
HOURLY_LIMIT = 10
ADMIN_ROLES = ("TMS Admin", "System Manager")

_ENTRY = re.compile(r"/assets/vecto/frontend/assets/index-([A-Za-z0-9_-]+)\.js")
_build: dict = {}


def report_problem(details: dict | None, note: str | None = None) -> dict:
	"""Save a block failure as an Error Log and tell the TMS Admins and System Managers. Any Desk user may report;
	Website Users and Guests can't. Returns {reference}: the Error Log's name."""
	if frappe.session.user == "Guest" or frappe.get_cached_value(
		"User", frappe.session.user, "user_type"
	) != ("System User"):
		raise frappe.PermissionError(_("Only signed-in Vecto users can report a problem."))
	# Counted per clock hour: the key names the hour, so a report never extends the window.
	# The slot is reserved atomically before anything is written, so reports sent at the same moment can't all pass.
	key = frappe.cache.make_key(f"{_LIMIT_KEY}{frappe.session.user}:{int(time.time() // 3600)}")
	frappe.cache.set(key, 0, ex=3600, nx=True)  # starts the hour's count with its expiry; incr keeps it
	if frappe.cache.incr(key) > HOURLY_LIMIT:
		raise frappe.ValidationError(
			_("You've sent {0} reports this hour. Try again later.").format(HOURLY_LIMIT)
		)
	kept = clean(details)
	note = cstr(note).strip()[:MAX_NOTE]
	component = kept.get("component") or _("unknown block")
	lines = [f"{k}: {kept[k]}" for k in DETAIL_KEYS if k in kept]
	if note:
		lines.append(f"note: {note}")
	lines.append(f"user: {frappe.session.user}")
	text = "\n".join(lines)
	# frappe.log_error inserts the Error Log itself (Frappe's own permission bypass for logging).
	log = frappe.log_error(title=f"Vecto block: {component}"[:140], message=text)
	_notify(log.name, component, text)
	return {"reference": log.name}


def clean(details: dict | None) -> dict:
	"""Only the known keys, as text, trimmed."""
	out = {}
	for key in DETAIL_KEYS:
		value = (details or {}).get(key)
		if value is None or value == "":
			continue
		out[key] = cstr(value).strip()[: MAX_ERROR if key == "error" else MAX_VALUE]
	return out


def _notify(reference: str, component: str, text: str) -> None:
	from frappe.desk.doctype.notification_log.notification_log import make_notification_logs

	users = admins()
	if not users:
		return
	make_notification_logs(
		{
			"type": "Alert",
			"subject": _("A Vecto block couldn't load: {0}").format(component),
			# The details in the body: a TMS Admin without Error Log access can still read them.
			"email_content": "<pre>" + frappe.utils.escape_html(text) + "</pre>",
			"document_type": "Error Log",
			"document_name": reference,
			"from_user": frappe.session.user,
		},
		users,
	)


def admins() -> list[str]:
	"""Enabled Desk users with TMS Admin or System Manager, in one query."""
	has_role = frappe.qb.DocType("Has Role")
	user = frappe.qb.DocType("User")
	rows = (
		frappe.qb.from_(has_role)
		.join(user)
		.on(user.name == has_role.parent)
		.select(user.name)
		.distinct()
		.where(
			(has_role.parenttype == "User")
			& has_role.role.isin(ADMIN_ROLES)
			& (user.enabled == 1)
			& (user.user_type == "System User")
			& (user.name != "Guest")
		)
		.run(pluck=True)
	)
	return sorted(rows)


def build_id() -> str | None:
	"""The deployed SPA's build: the content hash in the entry file name of `vecto/www/vecto.html`. Read again when
	the file changes, so a deploy is seen without a restart."""
	path = frappe.get_app_path("vecto", "www", "vecto.html")
	try:
		mtime = os.path.getmtime(path)
	except OSError:
		return None
	if _build.get("mtime") != mtime:
		with open(path, encoding="utf-8") as f:
			match = _ENTRY.search(f.read())
		_build.update(mtime=mtime, id=match.group(1) if match else None)
	return _build.get("id")
