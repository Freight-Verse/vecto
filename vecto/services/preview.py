# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""One preview shape for every write tool's dry run and commit (ADR-0003)."""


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
