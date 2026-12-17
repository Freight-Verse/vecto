# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""A load's activity, newest first (brief 0013, Load Form right rail): status changes, edits and comments.

Status changes come from the status log (it knows the source); edits come from Frappe's Version records
(`track_changes`), leaving out what the log or the totals already say; comments are Frappe Comments.
"""

import json
from html import unescape

import frappe
from frappe import _
from frappe.utils import cint, cstr, escape_html, strip_html

from vecto.services.preview import field_change, preview
from vecto.services.status import error

# Version entries for these fields duplicate the status log, are computed, or are Frappe bookkeeping.
SKIP_FIELDS = {"status", "total_sell", "total_buy", "margin", "margin_pct", "modified", "docstatus", "idx"}
SKIP_TABLES = {"status_log"}
MAX_LIMIT = 50


def load_activity(load_name: str, limit: int = 20) -> list[dict]:
	"""Events newest first: [{at, kind, by, by_title, ...}].

	kind "status": {status, source, notes}; "change": {changes: [{field, label, from, to, row?}]};
	"comment": {text}.
	"""
	if not frappe.db.exists("Load Order", load_name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load_name))
	if not frappe.has_permission("Load Order", "read", load_name):
		raise frappe.PermissionError(_("Not permitted to read Load Order {0}").format(load_name))

	limit = max(1, min(cint(limit) or 20, MAX_LIMIT))
	return _with_names(
		_status_events(load_name, limit)
		+ _change_events("Load Order", load_name, limit)
		+ _comments("Load Order", load_name, limit),
		limit,
	)


def record_activity(doctype: str, name: str, limit: int = 20) -> list[dict]:
	"""Edits and comments of any record, newest first, in the same shape as `load_activity` (kind "change" or
	"comment"). The caller checks read permission on the record."""
	limit = max(1, min(cint(limit) or 20, MAX_LIMIT))
	return _with_names(_change_events(doctype, name, limit) + _comments(doctype, name, limit), limit)


def _with_names(events: list[dict], limit: int) -> list[dict]:
	events.sort(key=lambda e: cstr(e["at"]), reverse=True)
	events = events[:limit]
	names = dict(
		frappe.get_all(
			"User",
			filters={"name": ["in", list({e["by"] for e in events if e["by"]})]},
			fields=["name", "full_name"],
			as_list=True,
		)
	)
	for event in events:
		event["by_title"] = names.get(event["by"]) or event["by"]
	return events


def _status_events(load_name: str, limit: int) -> list[dict]:
	# The parent's read permission was checked; the log is its child table.
	rows = frappe.get_all(
		"Load Status Log",
		filters={"parent": load_name, "parenttype": "Load Order"},
		fields=["timestamp", "status", "updated_by", "source", "notes"],
		order_by="timestamp desc",
		limit=limit,
	)
	return [
		{
			"at": r.timestamp,
			"kind": "status",
			"by": r.updated_by,
			"status": r.status,
			"source": r.source,
			"notes": r.notes,
		}
		for r in rows
	]


def _change_events(doctype: str, docname: str, limit: int) -> list[dict]:
	versions = frappe.get_all(
		"Version",
		filters={"ref_doctype": doctype, "docname": docname},
		fields=["owner", "creation", "data"],
		order_by="creation desc",
		limit=limit * 2,  # some versions only touch skipped fields
	)
	meta = frappe.get_meta(doctype)
	events = []
	for version in versions:
		data = json.loads(version.data or "{}")
		changes = [
			_change(meta, field, old, new)
			for field, old, new in data.get("changed") or []
			if field not in SKIP_FIELDS
		]
		for table, idx, _name, fields in data.get("row_changed") or []:
			if table in SKIP_TABLES:
				continue
			row_meta = frappe.get_meta(meta.get_field(table).options) if meta.get_field(table) else None
			changes += [_change(row_meta, f, old, new, row=cint(idx) + 1) for f, old, new in fields]
		for key, label in (("added", "Added"), ("removed", "Removed")):
			for table, _row in data.get(key) or []:
				if table not in SKIP_TABLES:
					changes.append({"field": table, "label": _(label), "from": None, "to": None, "row": None})
		if changes:
			events.append({"at": version.creation, "kind": "change", "by": version.owner, "changes": changes})
	return events


def _change(meta, field: str, old, new, row: int | None = None) -> dict:
	df = meta.get_field(field) if meta else None
	return {"field": field, "label": _(df.label) if df else field, "from": old, "to": new, "row": row}


def _comments(doctype: str, docname: str, limit: int) -> list[dict]:
	rows = frappe.get_all(
		"Comment",
		filters={"reference_doctype": doctype, "reference_name": docname, "comment_type": "Comment"},
		fields=["creation", "owner", "content"],
		order_by="creation desc",
		limit=limit,
	)
	return [
		# Desk stores comments as HTML: drop the tags, then decode entities, so agents and the SPA get text.
		{
			"at": r.creation,
			"kind": "comment",
			"by": r.owner,
			"text": unescape(strip_html(r.content or "")).strip(),
		}
		for r in rows
	]


MAX_COMMENT = 5000


def add_comment(load_name: str, text: str, *, dry_run: bool = True) -> dict:
	"""Add a plain-text comment to a load's activity (Frappe Comment). Anyone who can read the load can comment.

	Returns {ok, dry_run, replayed, load, comment, preview, errors}.
	"""
	if not frappe.db.exists("Load Order", load_name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(load_name))
	if not frappe.has_permission("Load Order", "read", load_name):
		raise frappe.PermissionError(_("Not permitted to comment on Load Order {0}").format(load_name))

	text = (text or "").strip()
	result = {"ok": False, "dry_run": bool(dry_run), "replayed": False, "load": load_name, "comment": None}
	result["preview"] = preview(changes=[field_change("Comment", None, "content", None, text)])
	if not text or len(text) > MAX_COMMENT:
		result["errors"] = [
			error(
				"INVALID_COMMENT",
				_("A comment needs 1 to {0} characters.").format(MAX_COMMENT),
				_("Write the comment as plain text."),
			)
		]
		return result
	result["errors"] = []
	if dry_run:
		result["ok"] = True
		return result
	doc = frappe.get_doc("Load Order", load_name)
	comment = doc.add_comment("Comment", escape_html(text))  # stored as text, never as HTML
	result.update(ok=True, comment=comment.name)
	return result
