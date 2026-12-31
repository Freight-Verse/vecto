# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""The AI Audit Log (brief 0048): every Vecto tool call, what it touched and how its preview led to its confirm.

Vecto Tool Call rows are written by the tool registry (`vecto/mcp/registry.py`) and are insert-only. This module
works out what each row shows (its mode, number and record) and reads the log. TMS Admins and System Managers read
every call; everyone else reads only their own (the DocType's permission hooks).
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_datetime, now_datetime

from vecto.services.numbering import next_number

DOCTYPE = "Vecto Tool Call"
MODES = ("Read", "Preview", "Confirmed", "Denied", "Error", "Cancelled")
DENIED_CODES = {"NOT_PERMITTED", "PermissionError"}
# Records only their owner reads: the audit keeps their ID, never a title (a chat's, a personal key's provider).
PRIVATE_RECORDS = {"Vecto AI Conversation", "Vecto AI Message", "Vecto AI Personal Key"}
CHAIN_LIMIT = 20  # a chain is a preview, a confirm and its replays; past this, the entry itself is added
VIEWS = {"all": None, "changes": "Confirmed", "denied": "Denied", "errors": "Error", "log_reads": None}
# Reads of the log itself: still recorded (who looked at whose calls stays auditable), shown only in the Log Reads
# view or when asked for by tool, so they don't fill the other views.
LOG_READS = ("vecto_tool_audit_search", "vecto_tool_audit_get")
# The field people read as a record's number; other DocTypes show their title field.
NUMBER_FIELDS = {
	"Load Order": "load_number",
	"Tender": "tender_number",
	"Trip": "trip_number",
	"Freight Bill": "bill_number",
	"Rate Sheet": "rate_sheet_number",
	"Quote": "quote_number",
	"Load Exception": "exception_number",
	"Claim": "claim_number",
	"Shipment Order": "shipment_number",
	"EDI Message": "message_number",
	DOCTYPE: "audit_number",
}
# Arguments that name one record when a tool doesn't declare its own (`@vecto_tool(record=…)`). Only names that mean
# one DocType wherever they appear; a tool whose argument is just `name` declares its record.
RECORD_ARGS = {
	"load": "Load Order",
	"customer_id": "Shipper",
	"carrier_id": "Carrier",
	"facility_id": "TMS Location",
	"exception": "Load Exception",
}
ROW_FIELDS = (
	"name",
	"audit_number",
	"called_at",
	"creation",
	"mode",
	"replayed",
	"dry_run",
	"tool",
	"method",
	"source",
	"user",
	"status",
	"error_code",
	"error_message",
	"record_doctype",
	"record_name",
	"record_title",
	"result_count",
	"duration_ms",
	"idempotency_key",
)
SORTS = {
	"time": "called_at",
	"audit_number": "creation",  # numbers follow creation; their text may change with the format
	"tool": "tool",
	"mode": "mode",
	"user": "user",
	"source": "source",
	"record": "record_title",
	"duration": "duration_ms",
}


# --- writing a row: called by the DocType's controller ------------------------------------------------


def prepare(doc) -> None:
	"""Before a row is inserted: its number and its mode."""
	doc.audit_number = doc.audit_number or next_number(DOCTYPE)
	doc.called_at = doc.called_at or now_datetime()
	# Always worked out: a new row's Select already holds its first option.
	doc.mode = mode_for(doc.tool, doc.status, doc.error_code, doc.dry_run)


def with_record(row: dict) -> dict:
	"""The row with its record's ID and number, from the ID or number the call gave. A record that doesn't exist, or
	that the caller can't read, keeps only what the call gave, as text."""
	doctype, value = row.get("record_doctype"), row.get("record_name")
	if not (doctype and value):
		return row
	row = dict(row)
	name = resolve_record(doctype, value)
	# Only what the caller may read: their own entry must not tell them a record's ID or number they were refused.
	if name and not frappe.has_permission(doctype, "read", name, user=row.get("user") or frappe.session.user):
		name = None
	if name:
		row["record_name"] = name
		row["record_title"] = row.get("record_title") or record_title(doctype, name)
	else:
		row["record_title"] = row.get("record_title") or cstr(value)[:140]
		row["record_doctype"] = row["record_name"] = None
	return row


def mode_for(tool: str | None, status: str | None, error_code: str | None, dry_run) -> str:
	"""Read, Preview, Confirmed, Denied, Error or Cancelled. Fixed: it follows the call itself, not a business's words.
	Cancelled: a person turned down a Vecto AI preview (brief 0049)."""
	if status == "Cancelled":
		return "Cancelled"
	if status == "Error":
		return "Denied" if error_code in DENIED_CODES else "Error"
	if cint(dry_run):
		return "Preview"
	return "Read" if _read_only(tool) else "Confirmed"


def _read_only(tool: str | None) -> bool:
	from vecto.mcp import registry

	spec = registry.get_spec(tool) if tool else None
	# Not a registered tool (a model call Vecto made, brief 0046): nothing in Vecto changed.
	return spec is None or spec.read_only


def resolve_record(doctype: str, value) -> str | None:
	"""The record's ID from an ID or its number (L-00042)."""
	value = cstr(value).strip()
	if not value or not frappe.db.exists("DocType", doctype):
		return None
	if frappe.db.exists(doctype, value):
		return value
	field = NUMBER_FIELDS.get(doctype)
	return frappe.db.get_value(doctype, {field: value}, "name") if field else None


def record_title(doctype: str, name: str) -> str:
	"""What people read for the record: its number, else its title field, else its ID. A Vecto AI chat's title is
	the person's own words: the log shows only its ID (brief 0049)."""
	if doctype in PRIVATE_RECORDS:
		return cstr(name)[:140]
	field = NUMBER_FIELDS.get(doctype) or frappe.get_meta(doctype).title_field
	title = frappe.db.get_value(doctype, name, field) if field else None
	return cstr(title or name)[:140]


# --- reading the log ----------------------------------------------------------------------------------


def can_read() -> bool:
	return bool(frappe.has_permission(DOCTYPE, "read"))


def search(
	*,
	view: str = "all",
	query: str | None = None,
	tool: str | None = None,
	user: str | None = None,
	source: str | None = None,
	mode: str | None = None,
	date_from: str | None = None,
	date_to: str | None = None,
	chat_message: str | None = None,
	sort: list | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""Calls this user may read, newest first: {items, total, next_cursor, has_more}. Views: all, changes
	(Confirmed), denied, errors, log_reads (the log's own reads, which the other views leave out unless `tool` names
	one)."""
	if not can_read():
		raise frappe.PermissionError(_("You can't read the AI Audit Log."))
	if view not in VIEWS:
		raise frappe.ValidationError(_("Unknown view {0}").format(view))
	filters: dict = {}
	if VIEWS[view]:
		filters["mode"] = VIEWS[view]
	if mode:
		if mode not in MODES:
			raise frappe.ValidationError(_("Unknown mode {0}").format(mode))
		# Within the view: another view's mode finds nothing there.
		filters["mode"] = mode if not VIEWS[view] or VIEWS[view] == mode else ""
	if view == "log_reads":
		filters["tool"] = ("in", ([tool] if tool in LOG_READS else [""]) if tool else list(LOG_READS))
	elif tool:
		filters["tool"] = tool
	else:
		filters["tool"] = ("not in", list(LOG_READS))
	if user:
		filters["user"] = user
	if source:
		filters["source"] = source
	if chat_message:
		filters["chat_message"] = chat_message  # one Vecto AI answer's calls (its tool steps link here)
	if date_from or date_to:
		start = get_datetime(f"{date_from} 00:00:00") if date_from else None
		end = get_datetime(f"{date_to} 23:59:59.999999") if date_to else None
		# The day a call ran, as the log shows it; `creation` only bounds the pages (below).
		if start and end:
			filters["called_at"] = ("between", [start, end])
		elif start:
			filters["called_at"] = (">=", start)
		else:
			filters["called_at"] = ("<=", end)
	or_filters = None
	q = cstr(query).strip()
	if q:
		like = f"%{q}%"
		or_filters = {
			"audit_number": ("like", like),
			"tool": ("like", like),
			"record_title": ("like", like),
			"user": ("like", like),
		}
	if sort and (not isinstance(sort, list) or not all(isinstance(s, dict) for s in sort)):
		raise frappe.ValidationError(_("Sort is a list of {field, dir}."))
	order = []
	for s in sort or []:
		field = SORTS.get(cstr(s.get("field")))
		if not field:
			raise frappe.ValidationError(_("Can't sort the AI Audit Log by {0}").format(cstr(s.get("field"))))
		way = "asc" if cstr(s.get("dir")).lower() == "asc" else "desc"
		order.append(f"`tab{DOCTYPE}`.`{field}` {way}")
	# Newest call first; ties keep one order across pages.
	order += [
		f"`tab{DOCTYPE}`.`called_at` desc",
		f"`tab{DOCTYPE}`.`creation` desc",
		f"`tab{DOCTYPE}`.`name` desc",
	]
	# Reading the log adds rows to it: every page reads the log as it was at the first page, so rows don't shift.
	start, until = _parse_cursor(cursor)
	filters["creation"] = ("<=", until)
	rows = frappe.get_list(
		DOCTYPE, filters=filters, or_filters=or_filters, fields=[{"COUNT": "name", "as": "total"}]
	)
	total = cint((rows or [{}])[0].get("total"))
	size = max(1, min(cint(limit) or 30, 50))
	rows = frappe.get_list(
		DOCTYPE,
		filters=filters,
		or_filters=or_filters,
		fields=list(ROW_FIELDS),
		order_by=", ".join(order),
		limit_start=start,
		limit_page_length=size,
	)
	items = shape_rows(rows)
	more = start + len(items) < total
	return {
		"items": items,
		"total": total,
		"next_cursor": f"{start + len(items)}@{until}" if more else None,
		"has_more": more,
	}


def _parse_cursor(cursor: str | None) -> tuple[int, str]:
	"""(offset, the first page's time) from `"<offset>@<time>"`; a first page starts now."""
	if not cursor:
		return 0, str(now_datetime())
	offset, _sep, until = cstr(cursor).partition("@")
	try:
		return max(cint(offset), 0), str(get_datetime(until)) if until else str(now_datetime())
	except Exception:
		raise frappe.ValidationError(
			_("This page's cursor can't be read; start again from the first page.")
		) from None


def resolve(ref: str) -> str | None:
	ref = cstr(ref).strip()
	if not ref:
		return None
	if frappe.db.exists(DOCTYPE, ref):
		return ref
	return frappe.db.get_value(DOCTYPE, {"audit_number": ref}, "name")


def get(ref: str) -> dict:
	"""One call: its arguments and result as stored (secrets masked, private fields withheld), What Changed, the
	record, and the chain: every call this user made to this tool with the same idempotency key, in time order."""
	if not can_read():
		raise frappe.PermissionError(_("You can't read the AI Audit Log."))
	name = resolve(ref)
	if not name:
		raise frappe.DoesNotExistError(_("Audit entry {0} not found").format(ref))
	doc = frappe.get_doc(DOCTYPE, name)
	frappe.has_permission(DOCTYPE, "read", doc, throw=True)
	chain, chain_total = [doc.as_dict()], 1
	if doc.idempotency_key:
		same = {"user": doc.user, "tool": doc.tool, "idempotency_key": doc.idempotency_key}
		chain = frappe.get_list(
			DOCTYPE,
			filters=same,
			fields=list(ROW_FIELDS),
			# By when each call ran: workers may insert a confirm's row before its preview's.
			order_by=f"`tab{DOCTYPE}`.`called_at` asc, `tab{DOCTYPE}`.`creation` asc, `tab{DOCTYPE}`.`name` asc",
			limit_page_length=CHAIN_LIMIT,
		)
		counted = frappe.get_list(DOCTYPE, filters=same, fields=[{"COUNT": "name", "as": "total"}])
		chain_total = cint((counted or [{}])[0].get("total"))
		if doc.name not in {c.name for c in chain}:  # a long run of retries: the entry itself still shows
			chain.append(doc.as_dict())
	out = shape_rows([doc.as_dict()])[0]
	changes = _json(doc.changes) or []
	omitted = 0
	if isinstance(changes, list) and changes and isinstance(changes[-1], dict) and "omitted" in changes[-1]:
		omitted = cint(changes.pop()["omitted"])
	out.update(
		outcome=out["result"],  # the row's short result ("OK", the error); `result` is the call's own
		args=_json(doc.args),
		result=_json(doc.result_summary),
		changes=changes,
		changes_omitted=omitted,
		chain=shape_rows(chain),
		chain_total=chain_total,
		conversation=_conversation_context(doc),
		# Which key answered (brief 0050): Personal when a person's own key did. Not secret, so every reader sees it.
		# Recorded with the call; rows from before that take the message's.
		key_kind=doc.get("key_kind")
		or (
			frappe.db.get_value("Vecto AI Message", doc.chat_message, "key_kind")
			if doc.get("chat_message")
			else None
		),
	)
	return out


def _conversation_context(doc) -> dict | None:
	"""The chat a Vecto AI call came from and the question that led to it, for the chat's own person only
	(brief 0049): {name, title, question}. None for anyone else, and for calls from elsewhere."""
	if not doc.get("conversation"):
		return None
	convo = frappe.db.get_value(
		"Vecto AI Conversation", doc.conversation, ["name", "title", "person"], as_dict=True
	)
	if not convo or convo.person != frappe.session.user:
		return None
	answer = (
		frappe.db.get_value("Vecto AI Message", doc.get("chat_message"), "creation")
		if doc.get("chat_message")
		else None
	)
	filters = {"conversation": convo.name, "role": "user"}
	if answer:
		filters["creation"] = ("<=", answer)
	question = frappe.get_all(
		"Vecto AI Message", filters=filters, fields=["content"], order_by="creation desc", limit_page_length=1
	)
	return {"name": convo.name, "title": convo.title, "question": question[0].content if question else None}


def shape_rows(rows: list) -> list[dict]:
	# Once per tool, not per row: a page or an export repeats a handful of tools.
	read_only = {t: _read_only(t) for t in {r.get("tool") for r in rows}}
	users = {r.get("user") for r in rows if r.get("user")}
	names = (
		dict(
			frappe.get_all(
				"User", filters={"name": ("in", list(users))}, fields=["name", "full_name"], as_list=True
			)
		)
		if users
		else {}
	)
	out = []
	for r in rows:
		ok = r.get("status") != "Error"
		number = r.get("audit_number")
		out.append(
			{
				"name": r.get("name"),
				"audit_number": number,
				"time": str(r.get("called_at") or r.get("creation") or "") or None,
				"mode": r.get("mode"),
				"read_only": read_only[r.get("tool")],  # what the tool does, whatever the outcome
				"replayed": bool(cint(r.get("replayed"))),
				"dry_run": bool(cint(r.get("dry_run"))),
				"tool": r.get("tool"),
				"method": r.get("method"),
				"source": r.get("source"),
				"user": r.get("user"),
				"user_name": names.get(r.get("user")) or r.get("user"),
				"status": r.get("status"),
				"error_code": r.get("error_code"),
				"result": _("OK") if ok else (r.get("error_message") or r.get("error_code") or _("Error")),
				"record": {
					"doctype": r.get("record_doctype"),
					"name": r.get("record_name"),
					"title": r.get("record_title"),
				}
				if r.get("record_title")
				else None,
				"result_count": cint(r["result_count"]) if cstr(r.get("result_count")).strip() else None,
				"duration_ms": cint(r.get("duration_ms")),
				"has_key": bool(r.get("idempotency_key")),
				"url": f"/vecto/ai-audit-log/{number or r.get('name')}",
			}
		)
	return out


def _json(text):
	if not text:
		return None
	if not isinstance(text, str):
		return text
	try:
		return json.loads(text)
	except ValueError:
		return text  # a result cut to its summary isn't whole JSON: show it as text
