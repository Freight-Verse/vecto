# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load tools: REST, Frappe's /api/v2/mcp `call_method`, the in-app chat and Desk. Thin adapters only."""

import frappe
from frappe import _
from frappe.utils import sbool

from vecto.mcp.registry import service_source, vecto_tool
from vecto.services import load_lifecycle
from vecto.services.status import error


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def allowed_transitions(load: str) -> list[dict]:
	"""READ: statuses this Load Order can move to now, for the current user.

	Use before vecto.api.load.transition to offer valid choices. Statuses that break the fixed category
	order are left out.

	Args:
		load: Load Order name, e.g. LOAD-2026-00007.

	Returns:
		[{status, category, color, requires_reason}] in Load Status sequence order.
	"""
	return load_lifecycle.allowed_transitions(load)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def transition(
	load: str,
	to_status: str,
	reason: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: move a Load Order to another status, through the lifecycle rules.

	Call with dry_run=true first and show the preview to the user; after they confirm, call again with
	dry_run=false and an idempotency_key. Retrying with the same key returns the first result without a
	second change. Don't use this to edit other load fields.

	Args:
		load: Load Order name.
		to_status: Load Status name to move to (see allowed_transitions).
		reason: Why. Required when moving to a Cancelled-category status.
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, load, from_status, to_status, from_category, to_category, status_log,
		errors: [{code, message, hint}]}. Codes: STATUS_NOT_FOUND, STATUS_INACTIVE, NO_CHANGE,
		CATEGORY_GUARD, REASON_REQUIRED, IDEMPOTENCY_CONFLICT, IDEMPOTENCY_KEY_REQUIRED.
	"""
	dry_run = sbool(dry_run)
	if not dry_run and not (idempotency_key or "").strip():
		return {
			"ok": False,
			"dry_run": False,
			"load": load,
			"errors": [
				error(
					"IDEMPOTENCY_KEY_REQUIRED",
					_("idempotency_key is required when dry_run is false"),
					_("Send a unique string, and reuse it if you retry the same change."),
				)
			],
		}
	return load_lifecycle.transition(
		load,
		to_status,
		reason=reason,
		dry_run=dry_run,
		idempotency_key=idempotency_key,
		source=service_source(),
	)
