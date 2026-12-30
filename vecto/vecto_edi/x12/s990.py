# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""990 Response to a Load Tender (board 92)."""

from __future__ import annotations


def build(
	*, scac: str, shipment_id: str, date: str, accept: bool, order_number: str, reason: str = ""
) -> list[list]:
	"""B1 (A accepts, D declines), N9 with Vecto's order number, K1 with the reason for a decline."""
	body: list[list] = [["B1", scac, shipment_id, date.replace("-", "")[:8], "A" if accept else "D"]]
	if order_number:
		body.append(["N9", "CN", order_number])
	if not accept and reason:
		body.append(["K1", reason[:30], reason[30:90]])
	return body
