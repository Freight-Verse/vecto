# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Carrier Document Type tools (brief 0037): Settings: Document Requirements, REST, /api/v2/mcp and the chat. Thin
adapters over `services.carrier`."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import carrier


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def search() -> dict:
	"""READ: the document types carriers keep on file (W-9, insurance certificate, agreement…), which are required,
	which expire, and how many carriers have one on file.

	Use to answer "what documents does a carrier need?" or "does the W-9 expire?". A required type missing on a
	carrier puts it in review before a tender; an expired one too, when the type expires.

	Returns:
		{document_types: [{name, document_type_name, is_required, has_expiry, is_active, description, modified,
		carriers}], can_edit}.
	"""
	return carrier.document_types()


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save(
	values: dict | str,
	document_type: str | None = None,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: add a carrier document type or change one. TMS Admin or System Manager only.

	Call with dry_run=true first and show the preview; after the user confirms, call again with dry_run=false and an
	idempotency_key. Making a type required puts carriers without it in review before their next tender.

	Args:
		values: document_type_name (when adding; the name can't change later), is_required, has_expiry, is_active,
			description.
		document_type: The Carrier Document Type to change. Leave out to add one.
		modified: Its `modified` from vecto.api.carrier_document_type.search. If it changed since, RECORD_CHANGED.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, document_type, modified, url, preview, errors}. Codes: NOT_PERMITTED,
		FIELD_NOT_EDITABLE, REQUIRED, RECORD_CHANGED, NO_CHANGE, VALIDATION, IDEMPOTENCY_CONFLICT,
		IDEMPOTENCY_KEY_REQUIRED.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return carrier.save_document_type(document_type, values, modified=modified, dry_run=sbool(dry_run))
