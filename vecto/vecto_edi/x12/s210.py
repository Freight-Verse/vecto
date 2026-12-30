# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""210 Motor Carrier Freight Details and Invoice: a load's customer invoice."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def cents(amount) -> int:
	"""X12 money is N2: whole cents, two implied decimals."""
	return int((Decimal(str(amount or 0)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def build(
	*,
	scac: str,
	invoice: str,
	shipment_id: str,
	payment: str,
	date: str,
	total,
	currency: str,
	po: str,
	bill_to: str,
	lines: list[dict],
	weight,
	weight_unit: str,
) -> list[list]:
	"""B3, C3 (currency), N9 (PO), N1 (bill to), an LX/L1 per invoice line, L3 totals. `lines`: [{description, amount}]."""
	day = date.replace("-", "")[:8]
	code = {"PP": "PP", "CC": "CC", "TP": "TP", "Prepaid": "PP", "Collect": "CC", "Third Party": "TP"}.get(
		payment, "PP"
	)
	body: list[list] = [["B3", "", invoice, shipment_id, code, "", day, cents(total), "", "", "", scac, day]]
	body.append(["C3", currency])
	if po:
		body.append(["N9", "PO", po])
	if bill_to:
		body.append(["N1", "BT", bill_to])
	for i, line in enumerate(lines, start=1):
		body.append(["LX", i])
		body.append(
			[
				"L1",
				i,
				"",
				"",
				cents(line.get("amount")),
				"",
				"",
				"",
				"",
				"",
				"",
				"",
				line.get("description") or "",
			]
		)
	unit = {"Pound": "L", "Kg": "K"}.get(weight_unit, "")
	body.append(
		[
			"L3",
			int(weight) if weight else "",
			"G" if weight else "",
			"",
			"",
			cents(total),
			"",
			"",
			"",
			"",
			"",
			"",  # L3-11 lading quantity
			unit,  # L3-12 weight unit
		]
	)
	return body
