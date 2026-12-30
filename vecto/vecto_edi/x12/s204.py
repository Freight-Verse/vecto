# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""204 Motor Carrier Load Tender, read into plain data with each value's segment reference (boards 91, 93)."""

from __future__ import annotations

import re
from datetime import datetime

from vecto.vecto_edi.x12 import Transaction

PURPOSES = {"00": "Original", "01": "Cancel", "04": "Change", "05": "Replace"}
PAYMENT = {"PP": "Prepaid", "CC": "Collect", "TP": "Third Party"}
PICKUP_REASONS = {"CL", "LD", "PL"}  # complete load, load, partial load
DELIVERY_REASONS = {"CU", "UL", "PU"}  # complete unload, unload, partial unload
WEIGHT_UNITS = {"L": "Pound", "K": "Kg"}
ZIP = re.compile(r"^(\d{5}(-?\d{4})?|[A-Z]\d[A-Z] ?\d[A-Z]\d)$", re.IGNORECASE)


# G62-05 time codes: LT (or none) is the facility's own clock; these name another zone.
TIME_CODES = {
	"UT": "UTC",
	"GM": "UTC",
	"ET": "America/New_York",
	"CT": "America/Chicago",
	"MT": "America/Denver",
	"PT": "America/Los_Angeles",
	"ES": "-05:00",
	"ED": "-04:00",
	"CS": "-06:00",
	"CD": "-05:00",
	"MS": "-07:00",
	"MD": "-06:00",
	"PS": "-08:00",
	"PD": "-07:00",
}
# G62-01: the window's earliest (or the requested) date and its latest.
WINDOW_START = {"10", "37", "53", "68", "69", "70"}
WINDOW_END = {"38", "54"}
TIME = re.compile(r"^([01]\d|2[0-3])([0-5]\d)(?:([0-5]\d)\d{0,2})?$")


def _when(date: str, time: str) -> str | None:
	"""CCYYMMDD and HHMM[SS[dd]] as "YYYY-MM-DD HH:MM:SS", the facility's wall clock; no time is midnight. None for a
	date or time that isn't one."""
	if not re.fullmatch(r"\d{8}", date or ""):
		return None
	try:
		datetime.strptime(date, "%Y%m%d")  # 20270230 isn't a day
	except ValueError:
		return None
	if not time:
		return f"{date[:4]}-{date[4:6]}-{date[6:8]} 00:00:00"
	m = TIME.match(time)
	if not m:
		return None
	return f"{date[:4]}-{date[4:6]}-{date[6:8]} {m.group(1)}:{m.group(2)}:{m.group(3) or '00'}"


def _unit(out: dict, code: str, where: str) -> str:
	"""L or K as Vecto's UOM; no code is "" (the tender's unit applies); any other code is a problem, never a guess."""
	code = (code or "").strip().upper()
	if not code:
		return ""
	if code not in WEIGHT_UNITS:
		out["problems"].append(
			{
				"field": "weight",
				"message": f"{where}: weight unit {code} isn't L (pounds) or K (kilograms).",
				"ref": where,
			}
		)
		return ""
	return WEIGHT_UNITS[code]


def read(tx: Transaction) -> dict:
	"""{shipment_id, purpose, payment, scac, po, references, weight, weight_unit, pieces, commodity, stops: [{sequence,
	stop_type, reason, weight, weight_unit, pieces, reference, start, end, name, street, city, state, zip, refs}],
	problems: [{field, message, ref}]}. `refs` maps each value to the segment it came from."""
	out: dict = {
		"shipment_id": "",
		"purpose": "",  # B2A is required: no B2A, no order
		"payment": "",
		"scac": "",
		"po": "",
		"references": [],
		"weight": None,
		"weight_unit": "",
		"pieces": None,
		"commodity": "",
		"stops": [],
		"refs": {},
		"problems": [],
	}
	stop: dict | None = None
	for seg in tx.segments:
		tag = seg.tag
		if tag == "B2":
			out["scac"] = seg.get(2)
			out["shipment_id"] = seg.get(4)
			out["payment"] = PAYMENT.get(seg.get(6), seg.get(6))
			out["refs"].update(shipment_id="B2", payment="B2")
		elif tag == "B2A":
			out["purpose"] = PURPOSES.get(seg.get(1), seg.get(1))
			out["refs"]["purpose"] = "B2A"
		elif tag == "S5":
			stop = {
				"sequence": seg.get(1),
				"reason": seg.get(2),
				"stop_type": "Pickup"
				if seg.get(2) in PICKUP_REASONS
				else "Delivery"
				if seg.get(2) in DELIVERY_REASONS
				else "",
				"weight": _number(seg.get(3), out, f"S5 {seg.get(1)} weight"),
				"weight_unit": _unit(out, seg.get(4), f"S5 {seg.get(1)}"),
				"pieces": _number(seg.get(5), out, f"S5 {seg.get(1)} pieces"),
				"reference": "",
				"start": None,
				"end": None,
				"name": "",
				"street": "",
				"city": "",
				"state": "",
				"zip": "",
				"ref": f"S5 {seg.get(1)}",
			}
			out["stops"].append(stop)
		elif tag == "L11":
			if stop is None:
				out["references"].append({"value": seg.get(1), "qualifier": seg.get(2)})
				if seg.get(2) == "PO" and not out["po"]:
					out["po"] = seg.get(1)
					out["refs"]["po"] = "L11"
			elif not stop["reference"]:
				stop["reference"] = seg.get(1)
		elif tag == "G62" and stop is not None:
			when = _when(seg.get(2), seg.get(4))
			code = (seg.get(5) or "").strip().upper()
			if not when:
				stop.setdefault("bad_dates", []).append(f"{seg.get(2)} {seg.get(4)}".strip())
			elif code and code != "LT" and code not in TIME_CODES:
				stop.setdefault("bad_dates", []).append(f"{seg.get(2)} {seg.get(4)} {code}")
				when = None
			qualifier = seg.get(1)
			key = "start" if qualifier in WINDOW_START else "end" if qualifier in WINDOW_END else None
			if when and key is None:
				when = None  # another date (a response deadline…), not the appointment window
			elif when and stop[key]:
				stop.setdefault("bad_dates", []).append(
					f"{qualifier} {seg.get(2)} {seg.get(4)} (given twice)"
				)
				when = None
			if when:
				stop[key] = when
				# A time given in another zone (G62-05) is turned into the facility's clock once its facility is known.
				stop[f"{key}_zone"] = TIME_CODES.get(code)
		elif tag == "N1" and stop is not None:
			stop["name"] = seg.get(2)
		elif tag == "N3" and stop is not None and not stop["street"]:
			stop["street"] = seg.get(1)
		elif tag == "N4" and stop is not None:
			stop["city"], stop["state"], stop["zip"] = seg.get(1), seg.get(2), seg.get(3)
		elif tag == "AT8" and stop is None:
			out["weight_unit"] = _unit(out, seg.get(2), "AT8")
			out["weight"] = _number(seg.get(3), out, "AT8 weight")
			out["pieces"] = _number(seg.get(4), out, "AT8 pieces")
			out["refs"]["weight"] = "AT8"
		elif tag == "AT8":
			# A stop's own AT8 (in its loop) gives its weight and pieces when S5 didn't.
			where = f"AT8 at S5 {stop['sequence']}"
			weight, pieces = (
				_number(seg.get(3), out, f"{where} weight"),
				_number(seg.get(4), out, f"{where} pieces"),
			)
			if not stop["weight"] and weight:
				stop["weight"] = weight
				stop["weight_unit"] = _unit(out, seg.get(2), where)
			if not stop["pieces"] and pieces:
				stop["pieces"] = pieces
		elif tag == "L5" and not out["commodity"]:
			out["commodity"] = seg.get(2)
			out["refs"]["commodity"] = "L5"
	for s in out["stops"]:
		if not s["start"] and s["end"]:
			s["start"], s["start_zone"] = s["end"], s.get("end_zone")
		if not s["end"]:
			s["end"], s["end_zone"] = s["start"], s.get("start_zone")
		if s["start"] and s["end"] and s.get("start_zone") == s.get("end_zone") and s["end"] < s["start"]:
			out["problems"].append(
				{
					"field": "stops",
					"message": f"Stop {s['sequence']}: the window ends before it starts (G62).",
					"ref": s["ref"],
				}
			)
		if not s["stop_type"]:
			out["problems"].append(
				{
					"field": "stops",
					"message": f"Stop {s['sequence']}: reason {s['reason'] or '—'} is neither a pickup nor a delivery.",
					"ref": s["ref"],
				}
			)
		for bad in s.pop("bad_dates", []):
			out["problems"].append(
				{
					"field": "stops",
					"message": f'Stop {s["sequence"]}: G62 "{bad}" isn\'t a date (CCYYMMDD), time (HHMM) and time code Vecto knows.',
					"ref": s["ref"],
				}
			)
		if not s["start"]:
			out["problems"].append(
				{"field": "stops", "message": f"Stop {s['sequence']}: no date (G62).", "ref": s["ref"]}
			)
		if not ZIP.match(s["zip"] or ""):
			out["problems"].append(
				{
					"field": "address",
					"message": f'Stop {s["sequence"]}: N4 ZIP "{s["zip"]}" isn\'t a valid ZIP or postal code.',
					"ref": "N4",
				}
			)
	if not out["shipment_id"]:
		out["problems"].append({"field": "shipment_id", "message": "No shipment ID (B2-04).", "ref": "B2"})
	kinds = {s["stop_type"] for s in out["stops"]}
	if out["purpose"] and out["purpose"] != "Cancel" and not {"Pickup", "Delivery"} <= kinds:
		# A cancel may name no stops; any other tender needs a route, or the order would be empty.
		out["problems"].append(
			{
				"field": "stops",
				"message": "The tender needs at least one pickup and one delivery (S5).",
				"ref": "S5",
			}
		)
	return out


def _number(value: str, out: dict | None = None, where: str = "") -> float | None:
	"""A number, or None when the element is empty. A value that isn't a number is a problem, never a silent 0."""
	try:
		return float(value) if value else None
	except ValueError:
		if out is not None:
			out["problems"].append(
				{"field": "weight", "message": f"{where}: {value} isn't a number.", "ref": where}
			)
		return None
