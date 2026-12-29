# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Vecto AI tools (brief 0046 part 1). Thin adapters over `services.ai_extract`."""

import frappe

from vecto.mcp.registry import vecto_tool
from vecto.services import ai_extract


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def intake_status() -> dict:
	"""READ: whether Vecto AI reads incoming emails and documents for Intake now, and with which model.

	Use before suggesting that Vecto AI read a document, or to explain why Intake shows no fields read. Dispatchers,
	Account Managers, TMS Admins and System Managers may call it. A TMS Admin sets the Intake Model and turns reading on
	with vecto.api.settings.update (intake_model, intake_reads_documents); models and provider keys are Frappe's
	(Settings → Models).

	Returns:
		{ready (bool), reads_documents (bool), model (the Flow Model's name, or null), model_ready (bool: on and not an
		embedding model), reason (what to do when not ready, else null)}.
	"""
	return ai_extract.status()
