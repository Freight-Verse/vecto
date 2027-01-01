# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Vecto AI chat tools (brief 0049): for Vecto's own chat panel and page. Thin adapters over `services.chat`.
Vecto AI never sees these (services.chat.OWN_PREFIX). A person reads and changes only their own chats."""

from typing import Literal

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import chat

# A chat's text is the person's own: the audit keeps only that the call was made. So are the models it names, which
# can be their own key's (brief 0050).
PRIVATE = (
	"text",
	"query",
	"page_context",
	"title",
	"messages",
	"content",
	"parts",
	"model",
	"models",
	"default",
)
# The models withheld without their size, which could tell one provider's model IDs from another's.
OPAQUE = ("model", "models", "default")


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, private=PRIVATE, opaque=OPAQUE)
def status() -> dict:
	"""READ: Whether Vecto AI chat works for this person now, and the models they may chat with.

	Call it before showing the chat. Not set up means no Chat Model, chat turned off, or no model allowed for the
	person's roles; `reason` says what to do and `can_manage` says whether this person can fix it in Settings.

	Returns:
		{ready, reason, models: [{name, title, provider, reads_files}], default, can_manage, max_tool_calls,
		max_tokens, tokens_today (the tokens this person's answers used today), files: {folder, types, max_bytes,
		max_per_message, max_per_chat, field} (what send() takes as files)}.
	"""
	return chat.state()


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, private=PRIVATE, opaque=OPAQUE)
def conversations(query: str | None = None, cursor: str | None = None, limit: int = 30) -> dict:
	"""READ: This person's own Vecto AI chats, newest first.

	Only the person who started a chat can see it, whatever their roles.

	Args:
		query: Words in the chat's title.
		cursor: next_cursor from the previous page.
		limit: At most 50. Defaults to 30.

	Returns:
		{items: [{name, title, last_message_at, model}], next_cursor, has_more}.
	"""
	return chat.conversations(query=query, cursor=cursor, limit=limit)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True, private=PRIVATE, opaque=OPAQUE)
def conversation(name: str) -> dict:
	"""READ: One of this person's Vecto AI chats with its messages, oldest first.

	Args:
		name: The chat's ID.

	Returns:
		{name, title, model, page_context, messages: [{name, role, status, content, parts, error_code, model, time,
		tool_calls}]}. `parts` are text, tool steps ({type: step, tool, ok, code}), preview cards ({type: preview,
		tool, label, args, preview, outcome}) and problems ({type: problem, code, message}). Raises NOT_FOUND for a
		chat that isn't the person's.
	"""
	return chat.conversation(name)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True, private=PRIVATE, opaque=OPAQUE)
def send(
	text: str,
	conversation: str | None = None,
	model: str | None = None,
	page_context: dict | str | None = None,
	files: list | str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Ask Vecto AI a question; the answer streams over realtime (event vecto_chat) as it is written.

	The question and the page the person is on go to the model's provider. Vecto AI reads through Vecto's tools as
	the person and proposes changes only as previews for the person to confirm. Call with dry_run=true to see where
	the question goes, then dry_run=false with an idempotency_key.

	Args:
		text: The question.
		conversation: The chat to continue; empty starts a new one.
		model: A model from status().models; empty uses the default.
		page_context: {route, label, doctype, record} of the page the person is on.
		files: Names of the person's own chat uploads to send with the question (private files uploaded to the
			folder status().files.folder with fieldname status().files.field, and not sent yet): PDF, PNG or JPG by content, at most 20 MB each, 5 per
			question and 10 per chat. Only a model with reads_files takes them. A chat's files go with every later
			answer in it.
		dry_run: Preview only; nothing is sent. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per question.

	Returns:
		{ok, dry_run, replayed, conversation, message (the answer's ID), preview, errors}. Codes: INVALID_VALUE,
		NOT_SET_UP, MODEL_NOT_ALLOWED, NOT_FOUND, BUSY, DAILY_LIMIT (today's company tokens are used up; own keys
		aren't counted), FILE_NOT_FOUND (not one of the person's unsent uploads), FILE_TYPE, FILE_TOO_LARGE,
		TOO_MANY_FILES, CHAT_FILES_FULL (start a new chat), MODEL_NO_FILES (the model doesn't read files, and the
		chat or the question has some), FILE_MISSING (a file sent earlier in the chat is gone: start a new chat).
	"""
	if isinstance(page_context, str):
		page_context = frappe.parse_json(page_context) if page_context.strip() else None
	if isinstance(files, str):
		files = frappe.parse_json(files) if files.strip() else None
	return chat.send(
		text,
		conversation=conversation,
		model=model,
		page_context=page_context,
		files=files,
		dry_run=sbool(dry_run),
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def stop(message: str, dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: Stop an answer Vecto AI is writing. What it wrote so far stays.

	Args:
		message: The answer's ID (send().message).
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview, errors}. Codes: NOT_FOUND, NO_CHANGE.
	"""
	return chat.stop(message, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def confirm_preview(
	message: str,
	part: int,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Commit the change a Vecto AI preview card shows: the card's own button.

	Runs the card's tool with its arguments and its own idempotency key, as this person, and records the card as
	confirmed, all at once, so a cancel from another window can't land in between. A refused change leaves the card
	open and returns the tool's errors. A card already confirmed returns ok.

	Args:
		message: The answer's ID.
		part: The card's index in the answer's parts.
		dry_run: Preview only: returns the card's preview. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview, outcome (the card's outcome after this), errors}. Codes: NOT_FOUND,
		NO_CHANGE (cancelled), NOT_PERMITTED, FAILED, and the card tool's own codes.
	"""
	return chat.confirm_preview(message, int(part), dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def settle_preview(
	message: str,
	part: int,
	outcome: Literal["confirmed", "cancelled"],
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: Record what the person did with a preview card in a Vecto AI answer.

	cancelled turns it down (the AI Audit Log shows it as Cancelled); a card whose change was committed can't be
	cancelled and reads as confirmed. confirmed is for a client that committed the change through the card's tool
	itself; Vecto's own button uses confirm_preview.

	Args:
		message: The answer's ID.
		part: The card's index in the answer's parts.
		outcome: confirmed or cancelled.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview, outcome (the card's outcome after this), errors}. Codes: INVALID_VALUE,
		NOT_FOUND, NO_CHANGE (already decided; `outcome` says how).
	"""
	return chat.settle_preview(message, int(part), outcome, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True, private=PRIVATE, opaque=OPAQUE)
def rename(name: str, title: str, dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: Rename one of this person's Vecto AI chats.

	Args:
		name: The chat's ID.
		title: The new title.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview, errors}. Codes: NOT_FOUND, INVALID_VALUE, NO_CHANGE.
	"""
	return chat.rename(name, title, dry_run=sbool(dry_run))


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, destructive=True, idempotent=True)
def delete(name: str, dry_run: bool | str = True, idempotency_key: str | None = None) -> dict:
	"""WRITE: Delete one of this person's Vecto AI chats and its messages. The tools it used stay in the AI Audit Log.

	Args:
		name: The chat's ID.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, preview, errors}. Codes: NOT_FOUND, BUSY.
	"""
	return chat.delete(name, dry_run=sbool(dry_run))
