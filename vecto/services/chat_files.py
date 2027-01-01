# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Files in Vecto AI chat (brief 0051, part 2).

- The browser uploads each file with Frappe's upload as a private file of the person, in the Vecto AI folder, attached
  to nothing yet. `chat.send` takes their names; `check` refuses anything that isn't the person's own unsent upload, a
  PDF, PNG or JPEG by its content, at most 20 MB, at most 5 a question and 10 a chat.
- Sent, a file is attached to its question's Vecto AI Message, so it follows the message's owner-only permission, and
  deleting the chat deletes it with the message (Frappe deletes a record's attachments with it).
- A chat's files go with every later answer: the model keeps nothing between requests.
- Only company models marked Reads Files (Vecto AI Model) take them; an own key's model doesn't in this brief.
- Unsent uploads older than a day are removed by a daily job.
"""

import json
import re

import frappe
from frappe import _
from frappe.utils import add_days, cint, cstr, now_datetime

from vecto.exceptions import VectoError
from vecto.integrations import llm
from vecto.services import ai_extract, ai_keys
from vecto.services.load_edit import _error

FOLDER_NAME = "Vecto AI"
FOLDER = f"Home/{FOLDER_NAME}"
# What marks a file as a chat upload: the chat's upload sends it as Frappe's `fieldname` with no record, so it is kept
# on the File. A file put in the folder any other way (Desk, before this feature) has none, and is never sent or
# removed by the chat.
MARK = "vecto_chat_upload"
TYPES = (llm.PDF_TYPE, "image/png", "image/jpeg")
MAX_PER_MESSAGE = ai_extract.MAX_FILES
MAX_PER_CHAT = 10
MAX_BYTES = ai_extract.MAX_FILE_BYTES
ESTIMATED_TOKENS = 1500  # a file's tokens when the provider reports none (the daily limit isn't undercounted)
UNSENT_DAYS = 1


def ensure_folder() -> None:
	"""The folder chat uploads go to: marks them as Vecto AI's, so the daily job removes only its own unsent ones."""
	if frappe.db.exists("File", {"is_folder": 1, "name": FOLDER}):
		return
	folder = frappe.new_doc("File")
	folder.file_name = FOLDER_NAME
	folder.is_folder = 1
	folder.folder = "Home"
	# ignore_permissions: an install and migrate step, not a person's request (ADR-0002: system action).
	folder.insert(ignore_permissions=True, ignore_if_duplicate=True)


def max_bytes() -> int:
	"""20 MB, or less when the site's Max File Size (System Settings) is lower: Frappe refuses larger uploads."""
	from frappe.core.api.file import get_max_file_size

	site = cint(get_max_file_size())
	return min(MAX_BYTES, site) if site > 0 else MAX_BYTES


def limits() -> dict:
	"""What the chat takes, for the paperclip and the drop zone."""
	return {
		"folder": FOLDER,
		"field": MARK,
		"types": list(TYPES),
		"max_bytes": max_bytes(),
		"max_per_message": MAX_PER_MESSAGE,
		"max_per_chat": MAX_PER_CHAT,
	}


def reads_files(model: str | None) -> bool:
	"""Whether a model takes files: a company model marked Reads Files; never an own key's model (brief 0051)."""
	if not model or ai_keys.parse(model):
		return False
	return bool(cint(frappe.db.get_value("Vecto AI Model", {"flow_model": model}, "reads_files")))


def _listed(conversation: str) -> list[tuple[str, str]]:
	"""(question, file) for every file the chat's questions list in their parts, oldest question first and in each
	question's own order: the one list the count, the checks and the model all read."""
	listed: list[tuple[str, str]] = []
	for m in frappe.get_all(
		"Vecto AI Message",
		filters={"conversation": conversation, "role": "user"},
		fields=["name", "parts"],
		order_by="creation asc, name asc",
	):
		try:
			parts = json.loads(m.parts or "[]")
		except ValueError:
			parts = []
		listed += [
			(m.name, p["file"])
			for p in parts
			if isinstance(p, dict) and p.get("type") == "file" and isinstance(p.get("file"), str)
		]
	return listed


def in_chat(conversation: str | None) -> list[dict]:
	"""The files the person sent in a chat, oldest first: {name, message, file_name, file_size}. Only files its
	questions list, still attached to them; a file attached to a message any other way isn't one."""
	if not conversation:
		return []
	listed = _listed(conversation)
	if not listed:
		return []
	rows = {
		r.name: r
		for r in frappe.get_all(
			"File",
			filters={
				"name": ("in", list({f for _m, f in listed})),
				"attached_to_doctype": "Vecto AI Message",
			},
			fields=["name", "attached_to_name", "file_name", "file_size", "owner", "is_private", "is_folder"],
		)
	}
	owner = frappe.db.get_value("Vecto AI Conversation", conversation, "owner")
	# The same test the model's files pass (attachments): still attached to its question, private, the owner's.
	return [
		frappe._dict(name=f, message=m, file_name=rows[f].file_name, file_size=rows[f].file_size)
		for m, f in listed
		if f in rows
		and rows[f].attached_to_name == m
		and rows[f].owner == owner
		and cint(rows[f].is_private)
		and not cint(rows[f].is_folder)
	]


def gone(conversation: str | None) -> bool:
	"""Whether a file a question in the chat sent is missing now (deleted, or detached from its question): its answers
	would fail with FILE_MISSING, so a follow-up is refused before it is saved."""
	return bool(conversation) and len(in_chat(conversation)) < len(_listed(conversation))


def check(names, *, model: str | None, conversation: str | None, user: str) -> tuple[list, list[dict]]:
	"""(the File records to attach, errors) for the files a question sends. Codes: INVALID_VALUE, FILE_NOT_FOUND,
	FILE_TYPE, FILE_TOO_LARGE, TOO_MANY_FILES, CHAT_FILES_FULL, MODEL_NO_FILES."""
	if names is None:
		return [], []
	if not isinstance(names, list) or any(not isinstance(n, str) or not n.strip() for n in names):
		return [], [_error("INVALID_VALUE", _("Files are a list of uploaded file names."), field="files")]
	names = list(dict.fromkeys(n.strip() for n in names))
	if not names:
		return [], []
	if len(names) > MAX_PER_MESSAGE:
		return [], [
			_error(
				"TOO_MANY_FILES",
				_("At most {0} files go with one question.").format(MAX_PER_MESSAGE),
				_("Remove some, and send them with your next question."),
				field="files",
			)
		]
	if not reads_files(model):
		return [], [
			_error(
				"MODEL_NO_FILES",
				_("Your own key's models don't read files yet.")
				if ai_keys.parse(model)
				else _("This model doesn't read files."),
				_("Pick a model marked Reads Files, or remove the files."),
				field="files",
			)
		]
	sent = len(in_chat(conversation))
	if sent + len(names) > MAX_PER_CHAT:
		return [], [
			_error(
				"CHAT_FILES_FULL",
				_("A chat takes at most {0} files; this one has {1}.").format(MAX_PER_CHAT, sent),
				_("Start a new chat for more files."),
				field="files",
			)
		]
	rows = frappe.get_all(
		"File",
		filters={"name": ("in", names)},
		fields=WAITING_FIELDS,
	)
	found = {r.name: r for r in rows}
	docs, errors = [], []
	for place, name in enumerate(names, start=1):
		row = found.get(name)
		# Someone else's, sent already, public or from elsewhere: all read as not found, so nothing about others' files
		# is told.
		if not _waiting(row, user):
			errors.append(
				_error(
					"FILE_NOT_FOUND",
					_("A file isn't one of your uploads waiting to be sent."),
					_("Attach it again."),
					field="files",
				)
			)
			continue
		doc = frappe.get_doc("File", name)
		# By its place in the question, not its name: errors are kept in the AI Audit Log, which TMS Admins read.
		label = _("File {0}").format(place)
		try:
			data = doc.get_content()
		except Exception:
			data = None
		if isinstance(data, str):
			data = data.encode()
		if data is None:
			errors.append(
				_error(
					"FILE_NOT_FOUND",
					_("{0} can't be read.").format(label),
					_("Attach it again."),
					field="files",
				)
			)
			continue
		if len(data) > MAX_BYTES:
			errors.append(
				_error(
					"FILE_TOO_LARGE",
					_("{0} is over {1} MB.").format(label, MAX_BYTES // (1024 * 1024)),
					_("Send a smaller copy."),
					field="files",
				)
			)
			continue
		if llm.sniff_type(data) not in TYPES:
			errors.append(
				_error(
					"FILE_TYPE",
					_("{0} isn't a PDF, PNG or JPG.").format(label),
					_("Vecto AI reads PDFs and images (PNG, JPG)."),
					field="files",
				)
			)
			continue
		docs.append(doc)
	return docs, errors


def part(doc) -> dict:
	"""How a sent file shows on its question (board 130): its name, size and where its owner opens it."""
	return {
		"type": "file",
		"file": doc.name,
		"file_name": doc.file_name,
		"size": cint(doc.file_size),
		"url": doc.file_url,
	}


# The prefix a chat upload travels under (chatFiles.travelName), taken off when the file is sent.
TRAVEL_PREFIX = re.compile(r"^vcu[0-9a-f]{10}_")


def shown_name(file_name: str | None) -> str:
	"""A chat upload's own name, without the prefix it travelled under."""
	return TRAVEL_PREFIX.sub("", cstr(file_name), count=1)


WAITING_FIELDS = [
	"name",
	"owner",
	"is_private",
	"is_folder",
	"folder",
	"attached_to_doctype",
	"attached_to_name",
	"attached_to_field",
	"file_name",
	"file_url",
]


def _waiting(row, user: str) -> bool:
	"""Whether a File is the person's own chat upload, private and not sent yet."""
	return bool(
		row
		and row.owner == user
		and cint(row.is_private)
		and not cint(row.is_folder)
		and row.folder == FOLDER
		and row.attached_to_field == MARK
		and not row.attached_to_doctype
		and not row.attached_to_name
	)


def lock(docs: list, user: str) -> list[dict]:
	"""Locks the checked uploads (by name, sorted) for the send that attaches them, and checks each again as it is now:
	the check above read without a lock, so another send may have taken one, or it may have been moved or made public.
	The question's parts then use the file as locked."""
	by_name = {d.name: d for d in docs}
	for name in sorted(by_name):
		row = frappe.db.get_value("File", name, WAITING_FIELDS, as_dict=True, for_update=True)
		if _waiting(row, user):
			by_name[name].file_name, by_name[name].file_url = shown_name(row.file_name), row.file_url
		else:
			return [
				_error(
					"FILE_NOT_FOUND",
					_("A file isn't one of your uploads waiting to be sent."),
					_("Attach it again."),
					field="files",
				)
			]
	return []


def attach(docs: list, message: str) -> None:
	"""Attaches the checked uploads to their question, so they follow its owner-only permission."""
	for doc in docs:
		# Not doc.save(): Frappe's File save would move it to Home/Attachments and re-check the link as a write on the
		# message, which nobody has (messages are saved only by the chat service). `check` confirmed the person owns it.
		frappe.db.set_value(
			"File",
			doc.name,
			# The mark goes: Frappe reads attached_to_field as a field of the record, which a message hasn't.
			{
				"attached_to_doctype": "Vecto AI Message",
				"attached_to_name": message,
				"attached_to_field": None,
				"file_name": shown_name(doc.file_name),
			},
			update_modified=False,
		)


def attachments(conversation: str) -> dict[str, list]:
	"""The chat's files as the model reads them, by question: {message: [llm.Attachment]}. Only the files the person
	sent: those a question lists in its parts, still attached to it, private and the chat owner's. A file attached to
	a message any other way never goes. Each in the order the question lists them, not upload order, so "the first
	file" means the same to the model as on screen. Raises VectoError FILE_MISSING when one can't be read any more:
	an answer never goes on quietly without a file the chat shows."""
	owner = frappe.db.get_value("Vecto AI Conversation", conversation, "owner")
	listed = _listed(conversation)
	if not listed:
		return {}
	files = {
		f.name: f
		for f in frappe.get_all(
			"File",
			filters={"name": ("in", list({f for _m, f in listed}))},
			fields=[
				"name",
				"owner",
				"is_private",
				"is_folder",
				"attached_to_doctype",
				"attached_to_name",
				"file_name",
			],
		)
	}
	out: dict[str, list] = {}
	for message, name in listed:
		row = files.get(name)
		if not (
			row
			and row.owner == owner
			and cint(row.is_private)
			and not cint(row.is_folder)
			and row.attached_to_doctype == "Vecto AI Message"
			and row.attached_to_name == message
		):
			raise missing()
		try:
			data = frappe.get_doc("File", name).get_content()
		except Exception:
			raise missing() from None
		if isinstance(data, str):
			data = data.encode()
		kind = llm.sniff_type(data or b"")
		if kind not in TYPES:
			raise missing()
		out.setdefault(message, []).append(llm.Attachment(kind, data, cstr(row.file_name)))
	return out


def missing() -> VectoError:
	return VectoError(
		"FILE_MISSING",
		_("A file sent in this chat can't be read any more, so nothing was sent to the model."),
		_("Start a new chat and attach the file again."),
	)


def remove_unsent() -> None:
	"""Daily: chat uploads never sent within a day are removed, with their file on disk. Only files the chat's upload
	marked, each locked and checked again first: a question sent meanwhile keeps its file."""
	for name in sorted(
		frappe.get_all(
			"File",
			filters={
				"folder": FOLDER,
				"is_folder": 0,
				"attached_to_field": MARK,
				"attached_to_doctype": ("is", "not set"),
				"creation": ("<", add_days(now_datetime(), -UNSENT_DAYS)),
			},
			pluck="name",
		)
	):
		row = frappe.db.get_value(
			"File",
			name,
			["attached_to_doctype", "attached_to_name", "attached_to_field", "folder", "is_folder"],
			as_dict=True,
			for_update=True,
		)
		if (
			not row
			or row.attached_to_doctype
			or row.attached_to_name
			or row.attached_to_field != MARK
			or row.folder != FOLDER  # moved elsewhere meanwhile: not the chat's to remove
			or cint(row.is_folder)
		):
			continue
		# ignore_permissions: a scheduled cleanup of Vecto AI's own uploads (ADR-0002: system action).
		frappe.delete_doc("File", name, ignore_permissions=True, delete_permanently=True)


def model_error() -> VectoError:
	return VectoError(
		"MODEL_NO_FILES",
		_("This chat has files, and this model doesn't read files."),
		_("Pick a model marked Reads Files, or start a new chat."),
	)
