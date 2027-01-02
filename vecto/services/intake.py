# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Intake (brief 0046 part 2): incoming email and uploads, read by Vecto AI, matched to a record and filed with one
Confirm.

An email on an incoming Email Account marked Vecto Intake, or files uploaded on the Intake screen, become one Intake
Item. A background job reads it (when a TMS Admin has turned reading on, services/ai_extract.py) and matches it to a
record by Vecto's own rules, which say why. Nothing changes a load, tender, quote or carrier until a person confirms
(decision 3): a POD goes on its load and marks the POD received, a signed rate confirmation goes on the load's accepted
tender, a quote request becomes a draft quote, and a carrier packet's files become the carrier's documents.

The document types and the item's states are fixed lists, not vocabulary users rename: each type has its own Confirm,
and the states are a workflow (ADR-0006 covers configurable vocabulary).
"""

import json
import re

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_datetime, now_datetime

from vecto.exceptions import VectoError
from vecto.integrations import llm
from vecto.services import ai_extract
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly

DOCTYPE = "Intake Item"
STATES = ("New", "Read", "Needs Review", "Matched", "Done", "Not Needed")
OPEN_STATES = ("New", "Read", "Needs Review", "Matched")
CLOSED_STATES = ("Done", "Not Needed")
DOCUMENT_TYPES = ai_extract.DOCUMENT_TYPES
# The record each type is filed on. "Other" is filed nowhere: Not Needed closes it.
MATCH_TARGET = {
	"POD": "Load Order",
	"Rate Confirmation": "Load Order",
	"Quote Request": "Shipper",
	"Carrier Packet": "Carrier",
}
MATCHABLE = ("Load Order", "Shipper", "Carrier")
REFERENCE_KEYS = ("load_number",)
MAX_UPLOAD_FILES = 20
MAX_TOKENS = 300
MAX_BODY_CHARS = ai_extract.MAX_TEXT_CHARS
# Numbers are configurable (ADR-0008), so any word with a digit in it may be one: the database says which are.
RUN = re.compile(r"[A-Za-z0-9\-_/.#]+")  # maximal runs, scanned once: no backtracking on long text


def _find_tokens(text: str) -> list[str]:
	"""Runs of number characters that hold a digit, trimmed of punctuation at either end."""
	return [t for t in (m.strip(".-/#") for m in RUN.findall(text)) if t and any(c.isdigit() for c in t)]


# --- who may -------------------------------------------------------------------------------------------------------


def can_work(user: str | None = None) -> bool:
	"""Dispatchers, Account Managers and TMS Admins work Intake; Tracking Reps and TMS Finance read it."""
	return ai_extract.can_use(user)


def check_plain_save(doc) -> None:
	"""Every door (rule 10): an Intake Item changes only through this service, never by a plain save."""
	if doc.flags.vecto_intake:
		return
	frappe.throw(_("Intake Items change only through Intake."), frappe.PermissionError)


def _save(doc, insert: bool = False) -> None:
	doc.flags.vecto_intake = True
	# The service's own record: who may work the item is checked by each function before this (see can_work).
	doc.flags.ignore_permissions = True
	doc.insert() if insert else doc.save()


# --- arriving --------------------------------------------------------------------------------------------------------


def on_communication(doc, method=None) -> None:
	"""Communication after_insert: a received email on an Email Account marked Vecto Intake becomes an Intake Item,
	read in a job (its attachments are saved after the Communication)."""
	if (
		doc.communication_type != "Communication"
		or doc.sent_or_received != "Received"
		or not doc.email_account
	):
		return
	if not cint(frappe.db.get_value("Email Account", doc.email_account, "vecto_intake")):
		return
	if frappe.db.exists(DOCTYPE, {"communication": doc.name}):
		return
	item = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"source": "Email",
			"communication": doc.name,
			"from_address": _address(doc.sender),
			"subject": cstr(doc.subject)[:140] or _("(No subject)"),
			"received_at": doc.communication_date or now_datetime(),
			"state": "New",
		}
	)
	_save(item, insert=True)
	_enqueue(item.name)


def _address(sender: str | None) -> str:
	from email.utils import parseaddr

	return parseaddr(cstr(sender))[1].lower()


def _enqueue(item: str, force: bool = False, expected: str | None = None) -> None:
	frappe.enqueue(
		"vecto.services.intake.process",
		queue="default",
		item=item,
		force=force,
		expected=expected,
		enqueue_after_commit=True,
	)


def upload(files: list[str], subject: str | None = None, *, dry_run: bool = True) -> dict:
	"""Files the user just uploaded (private, unattached, their own) become one Intake Item, read in a job.
	Returns {ok, dry_run, replayed, preview, errors, item}."""
	result = _result(dry_run)
	if not can_work() or not frappe.has_permission(DOCTYPE, "create"):
		result["errors"] = [_error("NOT_PERMITTED", _("You can't add to Intake."), _("Ask a TMS Admin."))]
		return result
	names = list(dict.fromkeys(cstr(f) for f in files or [] if cstr(f)))
	if not names:
		result["errors"] = [_error("NO_FILES", _("Upload at least one file."), field="files")]
		return result
	if len(names) > MAX_UPLOAD_FILES:
		result["errors"] = [
			_error(
				"TOO_MANY_FILES",
				_("Upload at most {0} files at once.").format(MAX_UPLOAD_FILES),
				field="files",
			)
		]
		return result
	file = frappe.qb.DocType("File")
	rows = (  # locked by primary key, in one order: two uploads of one file can't both claim it
		frappe.qb.from_(file)
		.select(
			file.name,
			file.file_name,
			file.file_url,
			file.owner,
			file.is_private,
			file.attached_to_doctype,
			file.is_folder,
		)
		.where(file.name.isin(sorted(names)))
		.orderby(file.name)
		.for_update()
		.run(as_dict=True)
	)
	staged = {
		r.name: r
		for r in rows
		if r.owner == frappe.session.user and r.is_private and not r.attached_to_doctype and not r.is_folder
	}
	missing = [n for n in names if n not in staged]
	if missing:
		result["errors"] = [
			_error(
				"FILE_NOT_STAGED",
				_("Some files aren't your own new uploads: {0}.").format(", ".join(missing)),
				_("Upload them again from the Intake screen."),
				field="files",
			)
		]
		return result
	subject = cstr(subject).strip()[:140] or staged[names[0]].file_name
	result["preview"] = preview(
		changes=[field_change(DOCTYPE, None, "subject", None, subject)],
		notifications=[_("{0} files go to Intake.").format(len(names)), *_read_notice(len(names))],
	)
	if dry_run:
		result["ok"] = True
		return result
	item = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"source": "Upload",
			"from_address": cstr(frappe.db.get_value("User", frappe.session.user, "email")).lower(),
			"subject": subject,
			"received_at": now_datetime(),
			"state": "New",
			"files": [
				{"file": n, "file_name": staged[n].file_name, "file_url": staged[n].file_url} for n in names
			],
		}
	)
	_save(item, insert=True)
	for n in names:  # the uploads become the item's, readable as the item is
		frappe.db.set_value("File", n, {"attached_to_doctype": DOCTYPE, "attached_to_name": item.name})
	_enqueue(item.name)
	result.update(ok=True, item=view(item))
	return result


def _read_notice(files: int) -> list[str]:
	state = ai_extract.reading_state(frappe.db.get_singles_dict("TMS Settings"))
	if not state["ready"]:
		return [_("Vecto AI won't read them: {0}").format(state["reason"])]
	where = llm.describe(state["model"]) or {}
	return [
		_("The text and up to {0} files are sent to {1} to be read.").format(
			min(files, ai_extract.MAX_FILES), where.get("provider") or state["model"]
		)
	]


# --- reading and matching --------------------------------------------------------------------------------------------


def process(item: str, force: bool = False, expected: str | None = None) -> None:
	"""The job: collect the email's files, read the item (when reading is on and it wasn't read yet, or `force`) and
	match it. Runs as the user who added the item, or the mail job's user."""
	doc = frappe.get_doc(DOCTYPE, item, for_update=True)
	if doc.state in CLOSED_STATES:
		return
	if expected and get_datetime(expected) != get_datetime(doc.modified):
		return  # a person changed it after asking for Read Again: their edit stays
	_gather_files(doc)
	text = _text(doc)
	if force or not (doc.fields or doc.document_type):  # a person's type, set while the job waited, stays
		_read(doc, text)
	if doc.match_doctype and MATCH_TARGET.get(doc.document_type) not in (None, doc.match_doctype):
		doc.match_doctype = doc.match_name = doc.match_reason = doc.match_decision = None
	_match(doc, text)
	_save(doc)


def on_file(file, method=None) -> None:
	"""File after_insert: a file saved on an email that is an Intake Item goes on the item at once, in the mail job,
	so the item never waits for its files (people who work Intake can't read the Communication)."""
	if file.attached_to_doctype != "Communication" or file.is_folder:
		return
	name = frappe.db.get_value(DOCTYPE, {"communication": file.attached_to_name})
	if not name:
		return
	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if doc.state in CLOSED_STATES:
		return
	_gather_files(doc)
	_save(doc)


def _gather_files(doc, copy: bool = True) -> None:
	"""The email's files on the item. Without `copy` (a preview) the rows only name them; nothing is written."""
	if not doc.communication:
		return
	have = {r.file for r in doc.files}
	for f in frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": "Communication",
			"attached_to_name": doc.communication,
			"is_folder": 0,
		},
		fields=["name", "file_name", "file_url"],
		order_by="creation asc",
	):
		if f.file_url in {r.file_url for r in doc.files} or f.name in have:
			continue
		if not copy:
			doc.append("files", {"file": f.name, "file_name": f.file_name, "file_url": f.file_url})
			continue
		# The item's own File for the email's file: people who work Intake can't read the Communication, so they
		# reach the file (and copy it onto a load) through the item.
		own = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f.file_name,
				"file_url": f.file_url,
				"is_private": 1,
				"attached_to_doctype": DOCTYPE,
				"attached_to_name": doc.name,
			}
		).insert(ignore_permissions=True)  # the service's own record, in the mail job
		doc.append("files", {"file": own.name, "file_name": f.file_name, "file_url": f.file_url})


def body(doc) -> str:
	"""The email's text (no HTML), as Intake shows and reads it."""
	if not doc.communication:
		return ""
	from frappe.core.utils import html2text

	content = cstr(frappe.db.get_value("Communication", doc.communication, "content"))
	return html2text(content)[:MAX_BODY_CHARS] if content else ""


def _text(doc) -> str:
	names = ", ".join(r.file_name for r in doc.files if r.file_name)
	return "\n".join(
		[
			_("From: {0}").format(doc.from_address or ""),
			_("Subject: {0}").format(doc.subject or ""),
			_("Attachments: {0}").format(names or _("none")),
			"",
			body(doc),
		]
	)


def _read(doc, text: str) -> None:
	state = ai_extract.reading_state(frappe.db.get_singles_dict("TMS Settings"))
	if not state["ready"]:
		return
	attachments = []
	for row in doc.files:
		if len(attachments) >= ai_extract.MAX_FILES:
			break
		file = frappe.get_doc("File", row.file)
		if file.is_remote_file or cint(file.file_size) > ai_extract.MAX_FILE_BYTES:
			continue  # a link, or too large to read: the person files it by hand
		try:
			data = file.get_content()
		except Exception:
			continue  # gone from disk: the rest are still read
		if isinstance(data, str):
			data = data.encode()
		if len(data) > ai_extract.MAX_FILE_BYTES:
			continue
		# Its type from its content, not its name (as the chat's files): a PDF named .bin is read, a .pdf that isn't
		# one is not.
		kind = llm.sniff_type(data)
		if not kind:
			continue
		attachments.append(llm.Attachment(kind, data, row.file_name))
	try:
		got = ai_extract.extract(text, attachments, reference=doc.name)
	except (VectoError, frappe.PermissionError) as e:
		doc.read_error = cstr(getattr(e, "message", None) or e)[:500]
		return
	doc.document_type = got["document_type"]
	doc.summary = got["summary"]
	doc.fields = json.dumps(got["fields"])
	doc.read_truncated = 1 if got.get("truncated") else 0
	doc.read_error = None


def read_fields(doc) -> list[dict]:
	try:
		fields = json.loads(doc.fields or "[]")
	except ValueError:
		return []
	return [f for f in fields if isinstance(f, dict) and f.get("key")] if isinstance(fields, list) else []


def _field(doc, key: str) -> str:
	return next((cstr(f.get("value")) for f in read_fields(doc) if f["key"] == key), "")


def _match(doc, text: str) -> None:
	"""Vecto's own rules pick the record and say why (decision 3). A person's pick, or their Not This Record, stays."""
	if _picked(doc) or _declined(doc):
		_set_state(doc)
		return
	kind = doc.document_type or None
	found = None
	if kind in (None, "POD", "Rate Confirmation"):
		found = _match_load(doc, text)
	if not found and kind in (None, "Quote Request"):
		found = _match_shipper(doc)
	if not found and kind in (None, "Carrier Packet"):
		found = _match_carrier(doc)
	if found:
		doctype, record, reason = found
		doc.match_doctype, doc.match_name, doc.match_reason = (doctype if record else None), record, reason
		doc.match_decision = "Rules"
	else:
		doc.match_doctype = doc.match_name = doc.match_reason = doc.match_decision = None
	_set_state(doc)


def _picked(doc) -> bool:
	return bool(doc.match_name) and doc.match_decision == "Picked"


def _declined(doc) -> bool:
	return not doc.match_name and doc.match_decision == "Declined"


def _set_state(doc) -> None:
	if doc.match_name:
		doc.state = "Matched"
	elif doc.document_type == "Other":
		doc.state = "Read"
	elif doc.document_type or doc.read_error:
		doc.state = "Needs Review"
	else:
		doc.state = "New"


def _tokens(doc, text: str) -> list[str]:
	stems = [cstr(r.file_name).rsplit(".", 1)[0] for r in doc.files]  # LOAD-12345.pdf names LOAD-12345
	# Only read fields that are references: a piece count, an amount or an MC number names no load.
	refs = [cstr(f.get("value")) for f in read_fields(doc) if f["key"] in REFERENCE_KEYS]
	seen = dict.fromkeys(t for p in (*refs, *stems, text) for t in _find_tokens(p))
	kept = [t for t in seen if 3 <= len(t) <= 40]
	firm = len(dict.fromkeys(t for p in (*refs, *stems) for t in _find_tokens(p)))
	return kept[
		: max(MAX_TOKENS, firm)
	]  # references and file names first; only the email's own text is capped


def _where(token: str, doc, text: str) -> str:
	if token.lower() in cstr(doc.subject).lower():
		return _("the subject")
	if any(token.lower() in cstr(r.file_name).lower() for r in doc.files):
		return _("a file name")
	if any(token.lower() in cstr(f.get("value")).lower() for f in read_fields(doc)):
		return _("what Vecto AI read")
	return _("the email")


def _match_load(doc, text: str):
	"""A load by its number, PO number, an accepted or open tender's number, or a quote or shipment order that
	became exactly one load."""
	# The sender is for contact matching only: mail from 12345@example.com names no load.
	tokens = _tokens(doc, text.replace(_("From: {0}").format(doc.from_address or ""), "", 1))
	if not tokens:
		return None
	found: dict[str, tuple[str, str]] = {}  # load name -> (load number, why)

	def add(load: str, number: str, why: str):
		found.setdefault(load, (number, why))

	for r in frappe.get_all(
		"Load Order", filters={"load_number": ["in", tokens]}, fields=["name", "load_number"], limit=20
	):
		add(
			r.name,
			r.load_number,
			_("load number {0} in {1}").format(r.load_number, _where(r.load_number, doc, text)),
		)
	for r in frappe.get_all(
		"Load Order",
		filters={"po_number": ["in", tokens]},
		fields=["name", "load_number", "po_number"],
		limit=20,
	):
		add(
			r.name,
			r.load_number,
			_("PO number {0} in {1}").format(r.po_number, _where(r.po_number, doc, text)),
		)
	for dt, field, why in (
		("Tender", "tender_number", _("tender {0} in {1}")),
		("Quote", "quote_number", _("quote {0} in {1}")),
	):
		live = {"status": ["in", ("Pending", "Accepted")]} if dt == "Tender" else {}
		for r in frappe.get_all(
			dt,
			filters={field: ["in", tokens], "load_order": ["is", "set"], **live},
			fields=[field, "load_order"],
			limit=20,
		):
			number = frappe.db.get_value("Load Order", r.load_order, "load_number")
			add(r.load_order, number, why.format(r[field], _where(r[field], doc, text)))
	for r in frappe.get_all(
		"Shipment Order",
		filters={"shipment_number": ["in", tokens]},
		fields=["name", "shipment_number"],
		limit=20,
	):
		loads = frappe.get_all(
			"Load Order", filters={"shipment_order": r.name}, fields=["name", "load_number"], limit=2
		)
		if len(loads) == 1:
			add(
				loads[0].name,
				loads[0].load_number,
				_("shipment order {0} in {1}").format(
					r.shipment_number, _where(r.shipment_number, doc, text)
				),
			)
	if not found:
		return None
	if len(found) > 1:
		# The job matches with every record in reach and the reason is stored: no load numbers in it.
		return ("Load Order", None, _("It names {0} loads. Pick the right one.").format(len(found)))
	(load, (number, why)) = next(iter(found.items()))
	return ("Load Order", load, _("Matched {0}: {1}.").format(number, why))


def _sender(doc) -> str:
	"""Who sent the email. An upload's from_address is the person who uploaded it, not where it came from."""
	return cstr(doc.from_address).lower() if doc.source == "Email" else ""


def _match_shipper(doc):
	sender = _sender(doc)
	if sender:
		shippers = set(frappe.get_all("Shipper", filters={"email": sender}, pluck="name"))
		shippers |= set(
			frappe.get_all(
				"Shipper Contact Detail", filters={"email": sender, "parenttype": "Shipper"}, pluck="parent"
			)
		)
		if len(shippers) == 1:
			name = shippers.pop()
			return (
				"Shipper",
				name,
				_("Matched {0}: the sender {1} is its contact.").format(_title("Shipper", name), sender),
			)
	customer = _field(doc, "customer_name").strip()
	if customer:
		names = frappe.get_all("Shipper", filters={"shipper_name": customer}, pluck="name", limit=2)
		if len(names) == 1:
			return (
				"Shipper",
				names[0],
				_("Matched {0}: the customer named in the request.").format(customer),
			)
	return None


def _digits(value: str) -> str:
	return re.sub(r"\D", "", cstr(value))


def _match_carrier(doc):
	for key, field, label in (("mc_number", "mc_number", "MC"), ("dot_number", "dot_number", "DOT")):
		number = _digits(_field(doc, key))
		if not number:
			continue
		names = [
			r.name
			for r in frappe.get_all(
				"Carrier", filters={field: ["like", f"%{number}%"]}, fields=["name", field]
			)
			if _digits(r[field]) == number
		]  # no limit before the exact check: a shared substring mustn't push the real one out
		if len(names) == 1:
			return (
				"Carrier",
				names[0],
				_("Matched {0}: {1} number {2}.").format(_title("Carrier", names[0]), label, number),
			)
	sender = _sender(doc)
	if sender and doc.document_type in ("Carrier Packet", None, ""):
		names = frappe.get_all("Carrier", filters={"email": sender}, pluck="name", limit=2)
		if len(names) == 1:
			return (
				"Carrier",
				names[0],
				_("Matched {0}: the sender {1} is its email.").format(_title("Carrier", names[0]), sender),
			)
	return None


# --- a person's edits -----------------------------------------------------------------------------------------------


def _start(name: str, modified: str | None, dry_run: bool, *, closed_ok: bool = False):
	result = _result(dry_run)
	if not frappe.db.exists(DOCTYPE, name):
		result["errors"] = [_error("NOT_FOUND", _("Intake item {0} not found.").format(name))]
		return None, result
	if not can_work() or not frappe.has_permission(DOCTYPE, "write", name):
		result["errors"] = [_error("NOT_PERMITTED", _("You can't work Intake."), _("Ask a TMS Admin."))]
		return None, result
	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if not frappe.has_permission(
		DOCTYPE, "write", doc
	):  # again on the locked item: its match may have changed
		result["errors"] = [_error("NOT_PERMITTED", _("You can't work Intake."), _("Ask a TMS Admin."))]
		return None, result
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		result["errors"] = [
			_error("RECORD_CHANGED", _("Someone changed this item since you opened it."), _("Reload it."))
		]
		return None, result
	if doc.state in CLOSED_STATES and not closed_ok:
		result["errors"] = [_error("ALREADY_DONE", _("This item is {0}.").format(_(doc.state)))]
		return None, result
	return doc, result


def edit(
	name: str,
	*,
	document_type: str | None = None,
	fields: list[dict] | None = None,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Change the type and the read fields before Confirm. `fields` lists {key, value}: a value replaces what was read
	(its confidence becomes Entered), an empty value removes it. Another type drops a match that doesn't fit it."""
	doc, result = _start(name, modified, dry_run)
	if not doc:
		return result
	changes = []
	if document_type is not None and document_type != (doc.document_type or ""):
		if document_type not in DOCUMENT_TYPES:
			result["errors"] = [
				_error(
					"INVALID_VALUE",
					_("Pick one of: {0}.").format(", ".join(DOCUMENT_TYPES)),
					field="document_type",
				)
			]
			return result
		changes.append(field_change(DOCTYPE, doc.name, "document_type", doc.document_type, document_type))
		if _declined(doc) and MATCH_TARGET.get(doc.document_type) != MATCH_TARGET.get(document_type):
			doc.match_reason = doc.match_decision = None  # "not this load" says nothing about a customer
		doc.document_type = document_type
		keep = set(ai_extract.TYPE_FIELDS.get(document_type) or ())
		for f in read_fields(doc):
			if f["key"] not in keep:
				changes.append(
					field_change(DOCTYPE, doc.name, f"fields.{f['key']}", cstr(f.get("value")) or None, None)
				)
		doc.fields = json.dumps([f for f in read_fields(doc) if f["key"] in keep])
		if doc.match_doctype and MATCH_TARGET.get(document_type) != doc.match_doctype:
			changes.append(
				field_change(
					DOCTYPE, doc.name, "match_name", _seen_title(doc.match_doctype, doc.match_name), None
				)
			)
			doc.match_doctype = doc.match_name = doc.match_reason = doc.match_decision = None
	if fields is not None:
		allowed = set(ai_extract.TYPE_FIELDS.get(doc.document_type) or ())
		current = {f["key"]: f for f in read_fields(doc)}
		for f in fields:
			key, value = (
				cstr((f or {}).get("key")),
				cstr((f or {}).get("value")).strip()[: ai_extract.MAX_VALUE_CHARS],
			)
			if key not in allowed:
				result["errors"] = [
					_error(
						"INVALID_VALUE",
						_("{0} isn't a field of a {1}.").format(key, doc.document_type or _("document")),
						field="fields",
					)
				]
				return result
			old = cstr(current.get(key, {}).get("value"))
			if old == value:
				continue
			changes.append(field_change(DOCTYPE, doc.name, f"fields.{key}", old or None, value or None))
			if value:
				current[key] = {
					"key": key,
					"label": current.get(key, {}).get("label") or key.replace("_", " ").title(),
					"value": value,
					"confidence": "Entered",
					"source": "",
				}
			else:
				current.pop(key, None)
		doc.fields = json.dumps(list(current.values()))
	if not changes:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	before = _seen_title(doc.match_doctype, doc.match_name)
	_match(doc, _text(doc))  # what was corrected may name another record; a person's pick or decline stays
	after = _seen_title(doc.match_doctype, doc.match_name)
	if after != before and not any(c["field"] == "match_name" for c in changes):
		changes.append(field_change(DOCTYPE, doc.name, "match_name", before, after))
	result["preview"] = preview(changes=changes)
	if not dry_run:
		_save(doc)
		result["item"] = view(doc)
	result["ok"] = True
	return result


def match(
	name: str,
	*,
	doctype: str | None = None,
	record: str | None = None,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Pick the record the item belongs to, or with no `record` say it's not this one (Not This Load): the item then
	waits for a pick."""
	doc, result = _start(name, modified, dry_run)
	if not doc:
		return result
	if record:
		doctype = doctype or MATCH_TARGET.get(doc.document_type) or doc.match_doctype
		wanted = MATCH_TARGET.get(doc.document_type)
		if doctype not in MATCHABLE or (wanted and doctype != wanted):
			result["errors"] = [
				_error(
					"INVALID_VALUE",
					_("A {0} is filed on a {1}.").format(doc.document_type, wanted)
					if wanted
					else _("Pick a load, customer or carrier."),
					field="doctype",
				)
			]
			return result
		if not frappe.db.exists(doctype, record):
			result["errors"] = [
				_error("NOT_FOUND", _("{0} {1} not found.").format(_(doctype), record), field="record")
			]
			return result
		if not frappe.has_permission(doctype, "read", record):
			result["errors"] = [_error("NOT_PERMITTED", _("You can't open that record."), field="record")]
			return result
		reason = _("Picked by {0}.").format(frappe.utils.get_fullname(frappe.session.user))
		new = (doctype, record, reason, "Picked")
	else:
		# The stored reason names nothing: once the match is gone no one can check who may see that record.
		new = (None, None, _("Not this record.") if doc.match_name else None, "Declined")
	same = (doc.match_doctype, doc.match_name) == new[:2]
	if same and (not new[1] or doc.match_decision == "Picked"):  # picking Vecto's own match pins it
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	result["preview"] = preview(
		changes=[
			field_change(
				DOCTYPE,
				doc.name,
				"match_name",
				_seen_title(doc.match_doctype, doc.match_name) if doc.match_name else None,
				_seen_title(new[0], new[1]) if new[1] else None,
			)
		]
	)
	if not dry_run:
		doc.match_doctype, doc.match_name, doc.match_reason, doc.match_decision = new
		_set_state(doc)
		_save(doc)
		result["item"] = view(doc)
	result["ok"] = True
	return result


def dismiss(name: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Not Needed: close the item without filing it."""
	doc, result = _start(name, modified, dry_run)
	if not doc:
		return result
	result["preview"] = preview(changes=[field_change(DOCTYPE, doc.name, "state", doc.state, "Not Needed")])
	if not dry_run:
		doc.state = "Not Needed"
		doc.done_by, doc.done_at = frappe.session.user, now_datetime()
		_save(doc)
		result["item"] = view(doc)
	result["ok"] = True
	return result


def read_again(name: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Have Vecto AI read the item again (for example after reading was turned on); a person's pick is kept."""
	doc, result = _start(name, modified, dry_run)
	if not doc:
		return result
	state = ai_extract.reading_state(frappe.db.get_singles_dict("TMS Settings"))
	if not state["ready"]:
		result["errors"] = [
			_error("AI_NOT_SET_UP", _("Vecto AI doesn't read documents yet."), state["reason"])
		]
		return result
	result["preview"] = preview(changes=[], notifications=_read_notice(len(doc.files)))
	if not dry_run:
		_enqueue(doc.name, force=True, expected=cstr(doc.modified))
	result["ok"] = True
	return result


# --- Confirm ---------------------------------------------------------------------------------------------------------


def confirm(
	name: str, values: dict | None = None, *, modified: str | None = None, dry_run: bool = True
) -> dict:
	"""File the item by its type (decision 6), preview first:
	- POD: the files go on the matched load and its POD is marked received (as the load's own action does).
	- Rate Confirmation: the files go on the load's accepted tender.
	- Quote Request: a draft quote from `values` (the quote's fields, as the quote's own Save takes them; the matched
	  customer when `values` names none); the files go on it.
	- Carrier Packet: `values.documents` lists {file (an Intake Item File row or its File), document_type (a Carrier
	  Document Type), expiry_date}; each becomes one of the matched carrier's documents, for review.
	"""
	doc, result = _start(name, modified, dry_run)
	if not doc:
		return result
	_gather_files(
		doc, copy=False
	)  # a file the hook below missed shows in the preview; Confirm refuses it unread
	held = [
		tuple(frappe.db.get_value("File", r.file, ["attached_to_doctype", "attached_to_name"]) or ())
		for r in doc.files
		if r.file
	]
	if any(h and h[0] == DOCTYPE and h[1] != doc.name for h in held):
		result["errors"] = [
			_error(
				"FILE_ELSEWHERE",
				_("One of its files went to another Intake item."),
				_("Upload it again here."),
			)
		]
		return result
	if any(h != (DOCTYPE, doc.name) for h in held):
		result["errors"] = [
			_error("FILES_PENDING", _("Its files are still arriving."), _("Wait a moment and open it again."))
		]
		return result
	values = dict(values or {})
	if not doc.document_type:
		result["errors"] = [_error("NO_TYPE", _("Pick what this document is first."), field="document_type")]
		return result
	if doc.document_type == "Other":
		result["errors"] = [
			_error("NOTHING_TO_FILE", _("An Other document isn't filed anywhere."), _("Mark it Not Needed."))
		]
		return result
	target = MATCH_TARGET[doc.document_type]
	if doc.document_type in ("POD", "Rate Confirmation", "Carrier Packet") and not doc.files:
		result["errors"] = [
			_error(
				"NO_FILES",
				_("This item has no files to file."),
				_("Upload the document, or mark it Not Needed."),
			)
		]
		return result
	if doc.document_type != "Quote Request" and not (doc.match_doctype == target and doc.match_name):
		result["errors"] = [
			_error("NO_MATCH", _("Pick the {0} first.").format(_(target).lower()), field="match_name")
		]
		return result
	mark = realtime_mark()
	frappe.db.savepoint("intake_confirm")
	try:
		filed = {
			"POD": _file_pod,
			"Rate Confirmation": _file_rate_confirmation,
			"Quote Request": _file_quote_request,
			"Carrier Packet": _file_carrier_packet,
		}[doc.document_type](doc, values, dry_run, result)
	except frappe.ValidationError as e:
		rollback_quietly("intake_confirm", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e))]
		return result
	if result["errors"]:
		rollback_quietly("intake_confirm", mark)
		return result
	result["preview"]["changes"].append(field_change(DOCTYPE, doc.name, "state", doc.state, "Done"))
	if dry_run:
		rollback_quietly("intake_confirm", mark)
		result["ok"] = True
		return result
	doc.state = "Done"
	doc.done_by, doc.done_at = frappe.session.user, now_datetime()
	doc.result_doctype, doc.result_name = filed
	_save(doc)
	result.update(ok=True, item=view(doc))
	return result


def _attach(doc, doctype: str, record: str, dry_run: bool) -> list[str]:
	"""The item's files on `record` as its own File records (the item keeps its copy), skipping one already there."""
	names = [r.file_name for r in doc.files]
	if dry_run:
		return names
	there = set(
		frappe.get_all(
			"File", filters={"attached_to_doctype": doctype, "attached_to_name": record}, pluck="file_url"
		)
	)
	for r in doc.files:
		if r.file_url in there:
			continue
		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": r.file_name,
				"file_url": r.file_url,
				"is_private": 1,
				"attached_to_doctype": doctype,
				"attached_to_name": record,
			}
		).insert(ignore_permissions=True)  # write on `record` was checked by the caller
	return names


def _files_notice(names: list[str], title: str) -> str:
	return _("Attaches {0} to {1}.").format(", ".join(names) or _("no files"), title)


def _file_pod(doc, values, dry_run, result):
	from vecto.services.load_edit import mark_pod_received

	load = doc.match_name
	title = _title("Load Order", load)
	if not frappe.has_permission("Load Order", "write", load):
		result["errors"] = [_error("NOT_PERMITTED", _("You can't change {0}.").format(title))]
		return None
	pod = mark_pod_received(load, dry_run=dry_run)
	notes = [_files_notice([r.file_name for r in doc.files], title)]
	changes = []
	if pod["errors"] and pod["errors"][0]["code"] == "NO_CHANGE":
		notes.append(_("{0}'s POD is already marked received.").format(title))
	elif pod["errors"]:
		result["errors"] = pod["errors"]
		return None
	else:
		changes = (pod.get("preview") or {}).get("changes") or []
		notes += (pod.get("preview") or {}).get("notifications") or []
	_attach(doc, "Load Order", load, dry_run)
	result["preview"] = preview(changes=list(changes), notifications=notes)
	return ("Load Order", load)


def _file_rate_confirmation(doc, values, dry_run, result):
	load = doc.match_name
	tender = frappe.db.get_value(
		"Tender", {"load_order": load, "status": "Accepted"}, ["name", "tender_number"], as_dict=True
	)
	if not tender:
		result["errors"] = [
			_error(
				"NO_ACCEPTED_TENDER",
				_("{0} has no accepted tender.").format(_title("Load Order", load)),
				_("A rate confirmation goes on the tender the carrier accepted."),
			)
		]
		return None
	if not frappe.has_permission("Tender", "write", tender.name):  # first: a refusal names no tender
		result["errors"] = [_error("NOT_PERMITTED", _("You can't change the accepted tender."))]
		return None
	if _names_another_tender(doc, tender.name):
		result["errors"] = [
			_error(
				"TENDER_MISMATCH",
				_("It names another tender than the accepted one, {0}.").format(tender.tender_number),
				_("Check with the carrier: this may be an old rate confirmation."),
			)
		]
		return None
	names = _attach(doc, "Tender", tender.name, dry_run)
	result["preview"] = preview(
		changes=[], notifications=[_files_notice(names, _("tender {0}").format(tender.tender_number))]
	)
	return ("Tender", tender.name)


def _names_another_tender(doc, accepted: str) -> bool:
	"""Whether the whole email (not the capped text matching reads), its file names or its read fields name a tender
	other than the `accepted` one (by name, so the database's case rules apply alike). Checked in chunks; which
	tenders they are isn't said."""
	from frappe.utils import strip_html_tags

	content = (
		cstr(frappe.db.get_value("Communication", doc.communication, "content")) if doc.communication else ""
	)
	text = strip_html_tags(content) if content else ""  # as the person sees it: TND-<b>123</b> reads TND-123
	files = [cstr(r.file_name) for r in doc.files]
	parts = [
		cstr(doc.subject),
		content,
		text,
		*files,
		*(f.rsplit(".", 1)[0] for f in files),
	]  # TND-1.pdf names TND-1
	parts += [cstr(f.get("value")) for f in read_fields(doc)]
	found = {t for p in parts for t in _find_tokens(p)}
	# A list like TND-123/TND-456 is one run; its pieces may be numbers too (a number may hold "-", so split on "/").
	found |= {piece.strip(".-#") for t in found if "/" in t for piece in t.split("/")}
	tokens = sorted(t for t in found if t)
	for k in range(0, len(tokens), 500):
		if frappe.db.exists(
			"Tender", {"tender_number": ["in", tokens[k : k + 500]], "name": ["!=", accepted]}
		):
			return True
	return False


def _file_quote_request(doc, values, dry_run, result):
	from vecto.services import quote

	values = {**_quote_defaults(doc), **values}  # what the person kept; their own values win
	if not values.get("shipper") and doc.match_doctype == "Shipper":
		values["shipper"] = doc.match_name
	if not cstr(values.get("notes")).strip():
		values["notes"] = _("From Intake: {0}").format(doc.subject)
	got = quote.save(None, values, dry_run=dry_run)
	if got["errors"]:
		result["errors"] = got["errors"]
		return None
	made = got.get("quote") or {}
	notes = list((got.get("preview") or {}).get("notifications") or [])
	if not dry_run:
		_attach(doc, "Quote", made["name"], False)
	notes.append(_files_notice([r.file_name for r in doc.files], _("the new quote")))
	result["preview"] = preview(
		changes=list((got.get("preview") or {}).get("changes") or []), notifications=notes
	)
	result["quote"] = made
	return ("Quote", made.get("name"))


def _quote_defaults(doc) -> dict:
	"""The quote fields a quote request's read (or corrected) fields fill plainly: a date, a weight with its unit, an
	equipment type or commodity named exactly. Places and anything unclear are left for the person to pick."""
	from frappe.utils import flt, getdate

	out = {}
	date = _field(doc, "pickup_date").strip()
	if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):  # only a full ISO date; 03/04/2027 could be either month
		try:
			out["pickup_date"] = str(getdate(date))
		except Exception:
			pass
	# The whole value, with thousands in groups of three: "12,5 kg" or "100 lbs per pallet" is left to the person.
	weight = re.fullmatch(
		r"\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(\.[0-9]+)?\s*([A-Za-z]+)\s*", _field(doc, "weight")
	)
	if weight:
		unit = {
			"lb": "Pound",
			"lbs": "Pound",
			"pound": "Pound",
			"pounds": "Pound",
			"kg": "Kg",
			"kgs": "Kg",
		}.get(weight.group(3).lower())
		if unit and frappe.db.exists("UOM", unit):
			out["weight"] = flt(weight.group(1).replace(",", "") + (weight.group(2) or ""))
			out["weight_uom"] = unit
	for key, doctype in (("equipment", "Equipment Type"), ("commodity", "Commodity")):
		name = _field(doc, key).strip()
		if name and frappe.db.exists(doctype, name):
			out["equipment_type" if key == "equipment" else "commodity"] = name
	return out


def _file_carrier_packet(doc, values, dry_run, result):
	carrier = doc.match_name
	title = _title("Carrier", carrier)
	if not frappe.has_permission("Carrier", "write", carrier):
		result["errors"] = [_error("NOT_PERMITTED", _("You can't change {0}.").format(title))]
		return None
	rows = {r.name: r for r in doc.files} | {r.file: r for r in doc.files}
	wanted = values.get("documents") or []
	if not isinstance(wanted, list) or not wanted:
		result["errors"] = [_error("NO_DOCUMENTS", _("Pick each file's document type."), field="documents")]
		return None
	picked = {
		rows[cstr(w.get("file"))].name for w in wanted if isinstance(w, dict) and cstr(w.get("file")) in rows
	}
	left = [r.file_name for r in doc.files if r.name not in picked]
	if left:
		result["errors"] = [
			_error(
				"NO_DOCUMENTS",
				_("Pick a document type for each file: {0}.").format(", ".join(left)),
				field="documents",
			)
		]
		return None
	types = set(frappe.get_all("Carrier Document Type", filters={"is_active": 1}, pluck="name"))
	carrier_doc = frappe.get_doc("Carrier", carrier)
	changes = []
	for w in wanted:
		w = w if isinstance(w, dict) else {}
		row = rows.get(cstr(w.get("file")))
		if not row:
			result["errors"] = [
				_error(
					"INVALID_VALUE",
					_("{0} isn't one of this item's files.").format(cstr(w.get("file"))),
					field="documents",
				)
			]
			return None
		if cstr(w.get("document_type")) not in types:
			result["errors"] = [
				_error(
					"INVALID_VALUE",
					_("Pick an active document type for {0}.").format(row.file_name),
					field="documents",
				)
			]
			return None
		carrier_doc.append(
			"documents",
			{
				"document_type": w["document_type"],
				"file": row.file_url,
				"expiry_date": w.get("expiry_date") or None,
				"notes": _("From Intake: {0}").format(doc.subject)[:140],
			},
		)
		changes.append(
			field_change("Carrier", carrier, "documents", None, f"{w['document_type']}: {row.file_name}")
		)
	carrier_doc.save()  # in the savepoint: a dry run shows what the carrier's own checks would refuse
	_attach(doc, "Carrier", carrier, dry_run)
	result["preview"] = preview(
		changes=changes,
		notifications=[_("The documents wait for review; the carrier's compliance isn't changed by hand.")],
	)
	return ("Carrier", carrier)


# --- reading ---------------------------------------------------------------------------------------------------------


def _result(dry_run: bool) -> dict:
	return {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"preview": None,
		"errors": [],
		"item": None,
	}


TITLE_FIELD = {
	"Load Order": "load_number",
	"Shipper": "shipper_name",
	"Carrier": "carrier_name",
	"Tender": "tender_number",
	"Quote": "quote_number",
}


def _seen_title(doctype: str | None, name: str | None) -> str | None:
	"""A title for the person working the item: a record they can't open stays unnamed."""
	if name and not frappe.has_permission(doctype, "read", name):
		return _("a record you can't open")
	return _title(doctype, name)


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Intake Item has_permission hook: every door (Desk, REST, the generic tools) refuses an item whose match or
	result the user can't open, since the item stores that record's name and why it matched."""
	for doctype, name in ((doc.match_doctype, doc.match_name), (doc.result_doctype, doc.result_name)):
		if doctype and name and not frappe.has_permission(doctype, "read", name, user=user):
			return False
	return True


# The records an item can name: its match (MATCHABLE) and what Confirm filed (the _file_* functions).
LINKED = {"match": MATCHABLE, "result": ("Load Order", "Tender", "Quote", "Carrier")}


def get_permission_query_conditions(user: str | None = None) -> str:
	"""Intake Item list condition: the same rule as has_permission, for lists (Desk, REST, search). An item shows only
	when the user can read its match and its result, each by that record type's own list query, so User Permissions
	and other apps' conditions apply as they do on the record itself."""
	from frappe.query_builder.terms import EscapedValueWrapper

	user = user or frappe.session.user
	if user == "Administrator":
		return ""
	table = f"`tab{DOCTYPE}`"
	parts = []
	for field, doctypes in LINKED.items():
		kind, name = f"{table}.`{field}_doctype`", f"{table}.`{field}_name`"
		allowed = [f"coalesce({kind}, '') = ''", f"coalesce({name}, '') = ''"]
		for doctype in doctypes:
			try:
				readable = frappe.get_list(doctype, fields=["name"], user=user, order_by=None, run=False)
			except frappe.PermissionError:
				continue  # no read at all: items naming this type stay hidden
			sql = readable.get_sql(param_wrapper=EscapedValueWrapper())
			allowed.append(f"({kind} = {frappe.db.escape(doctype)} and {name} in ({sql}))")
		parts.append("(" + " or ".join(allowed) + ")")
	return " and ".join(parts)


def _title(doctype: str | None, name: str | None) -> str | None:
	if not (doctype and name):
		return None
	field = TITLE_FIELD.get(doctype)
	return cstr(frappe.db.get_value(doctype, name, field) if field else name) or name


def _url(doctype: str | None, name: str | None) -> str | None:
	from urllib.parse import quote as encode

	title = _title(doctype, name)
	return (
		{
			"Load Order": f"/vecto/loads/{encode(cstr(title), safe='')}",
			"Shipper": f"/vecto/customers/{encode(cstr(name), safe='')}",
			"Carrier": f"/vecto/carriers/{encode(cstr(name), safe='')}",
			"Quote": f"/vecto/quotes/{encode(cstr(title), safe='')}",
		}.get(doctype)
		if title
		else None
	)


def _match_view(doc) -> dict:
	"""The match, unless the reader can't open the record: the mail job matched it with every record in reach."""
	if doc.match_name and not frappe.has_permission(doc.match_doctype, "read", doc.match_name):
		return {
			"match": {"doctype": doc.match_doctype, "name": None, "title": None, "url": None},
			"match_reason": _("Matched a record you can't open."),
		}
	return {"match": _ref(doc.match_doctype, doc.match_name), "match_reason": doc.match_reason}


def _readable_ref(doctype, name) -> dict | None:
	if name and not frappe.has_permission(doctype, "read", name):
		return {"doctype": doctype, "name": None, "title": None, "url": None}
	return _ref(doctype, name)


def _ref(doctype, name) -> dict | None:
	return (
		{"doctype": doctype, "name": name, "title": _title(doctype, name), "url": _url(doctype, name)}
		if name
		else None
	)


def view(doc, *, full: bool = False) -> dict:
	out = {
		"name": doc.name,
		"subject": doc.subject,
		"source": doc.source,
		"state": doc.state,
		"document_type": doc.document_type or None,
		"from_address": doc.from_address,
		"received_at": cstr(doc.received_at) or None,
		"file_count": len(doc.files),
		**_match_view(doc),
		"result": _readable_ref(doc.result_doctype, doc.result_name),
		"modified": cstr(doc.modified),
	}
	if full:
		out.update(
			summary=doc.summary,
			fields=read_fields(doc),
			read_error=doc.read_error,
			read_truncated=bool(doc.read_truncated),
			body=body(doc),
			files=[
				{"name": r.name, "file": r.file, "file_name": r.file_name, "url": r.file_url}
				for r in doc.files
			],
			done_by=doc.done_by,
			done_at=cstr(doc.done_at) or None,
			can_work=can_work() and frappe.has_permission(DOCTYPE, "write", doc.name),
			reading=ai_extract.reading_state(frappe.db.get_singles_dict("TMS Settings"))["ready"],
			# The fields each type takes, so a person can fill them in by hand (reading off, or a wrong type).
			type_fields={
				t: [{"key": k, "label": _(ai_extract.label(k))} for k in keys]
				for t, keys in ai_extract.TYPE_FIELDS.items()
			},
		)
	return out


def get(name: str) -> dict:
	if not frappe.db.exists(DOCTYPE, name):
		raise VectoError("NOT_FOUND", _("Intake item {0} not found.").format(name))
	if not frappe.has_permission(DOCTYPE, "read", name):
		raise frappe.PermissionError(_("You can't open this Intake item."))
	return view(frappe.get_doc(DOCTYPE, name), full=True)


def _open_count() -> int:
	rows = frappe.get_list(
		DOCTYPE, filters={"state": ["in", OPEN_STATES]}, fields=[{"COUNT": "name", "as": "n"}]
	)
	return cint(rows[0].get("n")) if rows else 0


def search(
	*,
	view_name: str = "open",
	query: str | None = None,
	document_type: str | None = None,
	limit: int = 20,
	cursor: str | None = None,
) -> dict:
	"""Intake items, newest first: view open (New, Read, Needs Review, Matched), done (Done, Not Needed) or all."""
	if not frappe.has_permission(DOCTYPE, "read"):
		raise frappe.PermissionError(_("You can't open Intake."))
	filters = {}
	if view_name == "open":
		filters["state"] = ["in", OPEN_STATES]
	elif view_name == "done":
		filters["state"] = ["in", CLOSED_STATES]
	elif view_name != "all":
		raise VectoError("INVALID_VALUE", _("View is open, done or all."))
	if document_type:
		filters["document_type"] = document_type
	or_filters = None
	if cstr(query).strip():
		like = f"%{cstr(query).strip()}%"
		or_filters = {"subject": ["like", like], "from_address": ["like", like]}
	limit = max(1, min(cint(limit) or 20, 50))
	start = cint(cursor)
	names = frappe.get_list(
		DOCTYPE,
		filters=filters,
		or_filters=or_filters,
		pluck="name",
		order_by="received_at desc, creation desc",
		start=start,
		page_length=limit + 1,
	)
	items = [view(frappe.get_doc(DOCTYPE, n)) for n in names[:limit]]
	return {
		"items": items,
		"next_cursor": str(start + limit) if len(names) > limit else None,
		"open_count": _open_count(),
		"can_work": can_work() and bool(frappe.has_permission(DOCTYPE, "write")),
		"reading": ai_extract.reading_state(frappe.db.get_singles_dict("TMS Settings"))["ready"],
	}
