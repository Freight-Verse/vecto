# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""214 Shipment Status Message: one status of one load."""

from __future__ import annotations


def build(
	*,
	scac: str,
	load_number: str,
	shipment_id: str,
	order_number: str,
	status_code: str,
	when: str,
	zone: str,
	city: str,
	state: str,
	stop_reference: str,
) -> list[list]:
	"""B10, L11, LX, AT7 (status, date, time, zone), MS1 (where), L11 with the stop's reference."""
	date = when[:10].replace("-", "")
	time = when[11:16].replace(":", "")
	body: list[list] = [["B10", load_number, shipment_id, scac]]
	if order_number:
		body.append(["L11", order_number, "CN"])
	body.append(["LX", 1])
	body.append(["AT7", status_code, "NS", "", "", date, time, zone])
	if city or state:
		body.append(["MS1", city, state])
	if stop_reference:
		body.append(["L11", stop_reference, "QN"])
	return body
