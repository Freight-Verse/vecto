# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""One preview shape for every write tool's dry run and commit (ADR-0003)."""

import frappe


def realtime_mark() -> int:
	"""How many live updates are queued for after the commit; pass it to `rollback_quietly`."""
	return len(getattr(frappe.local, "_realtime_log", None) or [])


def rollback_quietly(save_point: str, mark: int) -> None:
	"""Roll back to a savepoint and drop the live updates queued since `mark`.

	Rolling back to a savepoint keeps what Frappe queued for after the commit, so a dry run that saves and rolls back
	would still tell every open list that the record changed.
	"""
	frappe.db.rollback(save_point=save_point)
	log = getattr(frappe.local, "_realtime_log", None)
	if log is not None:
		del log[mark:]


def preview(
	*, changes: list[dict], money: dict | None = None, notifications: list[str] | None = None
) -> dict:
	"""What a write will do (dry run) or did (commit).

	Args:
		changes: [{doctype, name, field, from, to}].
		money: {currency, sell_delta, buy_delta, margin_delta} when totals change, else None.
		notifications: who is told what, e.g. "Carrier ABC gets the rate confirmation by email".
	"""
	return {"changes": changes, "money": money, "notifications": notifications or []}


def field_change(doctype: str, name: str, field: str, old, new) -> dict:
	return {"doctype": doctype, "name": name, "field": field, "from": old, "to": new}
