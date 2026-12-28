# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Rate a lane from the rate sheets and the fuel surcharge table (brief 0041). Quotes, the lane test and later new
loads all price through `rate_lane`, so they give the same answer.

Matching: a line matches a lane when each end matches by its own type (a zip line end by the 5-digit zip, a state
end by the 2-letter state, a zone end by the zone's states or zip prefixes) and its equipment and mode match. Among
matching lines the most specific wins: zip over state over zone, both ends counted. No match gives no price: the
result says `matched: false` and has no amounts, so a lane without a line is never priced at 0.
"""

import re

import frappe
from frappe import _
from frappe.utils import cstr, flt, getdate, nowdate

LEVELS = ("Zip", "State", "Zone")
SCORE = {"Zip": 3, "State": 2, "Zone": 1}
POUNDS = {"lb", "lbs", "pound", "pounds"}
KILOS = {"kg", "kgs", "kilogram", "kilograms"}
KG_TO_LB = 2.20462
MONEY = 2


# --- lane ends ----------------------------------------------------------------------------------------------------
def lane_end(location: str | None = None, zip_code: str | None = None, state: str | None = None) -> dict:
	"""{zip, state, label} for one end of a lane: from a TMS Location (read permission checked) or typed values."""
	if location:
		if not frappe.has_permission("TMS Location", "read", location):
			raise frappe.PermissionError(_("Not permitted to read facility {0}").format(location))
		row = frappe.db.get_value(
			"TMS Location", location, ["location_name", "city", "state", "zip_code"], as_dict=True
		)
		if not row:
			raise frappe.DoesNotExistError(_("Facility {0} not found").format(location))
		zip_code, state = row.zip_code, row.state
		label = ", ".join(p for p in (row.city, cstr(row.state).upper()) if p) or row.location_name
	else:
		label = ""
	end = {"zip": zip5(zip_code), "state": state_code(state)}
	end["label"] = " · ".join(p for p in (label, end["zip"]) if p) or end["state"] or ""
	return end


def zip5(value) -> str | None:
	"""The 5-digit zip of a US zip or ZIP+4; None when there isn't one."""
	match = re.match(r"^\s*(\d{5})(?:-?\d{4})?\s*$", cstr(value))
	return match.group(1) if match else None


def state_code(value) -> str | None:
	text = cstr(value).strip().upper()
	return text if re.fullmatch(r"[A-Z]{2}", text) else None


# --- zones --------------------------------------------------------------------------------------------------------
def split_codes(text) -> list[str]:
	return [p for p in re.split(r"[\s,;]+", cstr(text).strip().upper()) if p]


def zones(names) -> dict:
	"""{zone name (as stored): {states: set, zips: set}} for the zones named, in one query. Zones are configuration
	every rate sheet reader needs to match lines, so they are read with the sheet's own permission."""
	names = list({n for n in names if n})
	if not names:
		return {}
	rows = frappe.get_all(
		"Rate Zone", filters={"zone_name": ["in", names]}, fields=["zone_name", "states", "zip_prefixes"]
	)
	return {
		r.zone_name: {"states": set(split_codes(r.states)), "zips": set(split_codes(r.zip_prefixes))}
		for r in rows
	}


# --- matching -----------------------------------------------------------------------------------------------------
def end_matches(kind: str, value: str, end: dict, zone_map: dict) -> bool:
	if kind == "Zip":
		return bool(end.get("zip")) and value == end["zip"]
	if kind == "State":
		return bool(end.get("state")) and value == end["state"]
	zone = zone_map.get(value)
	if not zone:
		return False
	return bool(end.get("state") and end["state"] in zone["states"]) or bool(
		end.get("zip") and end["zip"][:3] in zone["zips"]
	)


def best_line(
	lines,
	origin: dict,
	destination: dict,
	equipment_type: str | None,
	mode: str | None,
	zone_map: dict | None = None,
):
	"""(line, steps) for the most specific line matching the lane, or (None, steps). Ties go to the earlier line.

	`steps` says, per level (a line's level is its most specific end), whether a line at that level matched, so the
	lane test can show "Zip line: no line · State line: matched · Zone line: not checked". not_used: a line at that
	level matched too but didn't win."""
	if zone_map is None:
		zone_map = line_zones(lines)
	best, best_score, found = None, 0, set()
	for ln in lines:
		if ln.equipment_type != equipment_type or ln.mode != (mode or "FTL"):
			continue  # equipment and mode are never wildcards: a lane is priced for one of each
		if not end_matches(ln.origin_type, ln.origin_value, origin, zone_map):
			continue
		if not end_matches(ln.destination_type, ln.destination_value, destination, zone_map):
			continue
		found.add(level(ln))
		score = SCORE[ln.origin_type] + SCORE[ln.destination_type]
		if score > best_score:
			best, best_score = ln, score
	won = level(best) if best else None
	steps = []
	for lvl in LEVELS:
		if lvl == won:
			state = "matched"
		elif lvl in found:
			state = "not_used"  # a line at this level matched too, but a more specific (or earlier) one won
		elif won is None or LEVELS.index(lvl) < LEVELS.index(won):
			state = "no_line"
		else:
			state = "not_checked"
		steps.append({"level": lvl, "state": state, "lane": lane_text(best) if state == "matched" else None})
	return best, steps


def line_zones(lines) -> dict:
	"""The zones a set of lines names, in one query."""
	return zones(
		[ln.origin_value for ln in lines if ln.origin_type == "Zone"]
		+ [ln.destination_value for ln in lines if ln.destination_type == "Zone"]
	)


def level(line) -> str:
	return min((line.origin_type, line.destination_type), key=LEVELS.index)


def lane_text(line) -> str:
	return f"{line.origin_value} → {line.destination_value}"


# --- sheets -------------------------------------------------------------------------------------------------------
def sheet_in_force(party_type: str, party: str | None, on_date, currency: str | None = None) -> dict | None:
	"""The active sheet of a party in force on a date ({name, rate_sheet_number, rate_sheet_name, currency}); for a
	customer with no sheet of its own, the general tariff (a Customer sheet with no customer)."""
	date = getdate(on_date or nowdate())
	candidates = []
	if party_type == "Customer":
		if party:
			candidates.append({"shipper": party})
		candidates.append({"shipper": ["is", "not set"]})
	elif party:
		candidates.append({"carrier": party})
	for extra in candidates:
		filters = {
			"party_type": party_type,
			"is_active": 1,
			"effective_date": ["<=", date],
			**extra,
		}
		rows = frappe.get_all(
			"Rate Sheet",
			filters=filters,
			or_filters=[["expiry_date", "is", "not set"], ["expiry_date", ">=", date]],
			fields=["name", "rate_sheet_number", "rate_sheet_name", "currency"],
			order_by="effective_date desc, creation desc",
			limit=1,
		)
		if rows:
			return rows[0]
	return None


def sheet_lines(sheet: str) -> list:
	return frappe.get_all(
		"Rate Line Detail",
		filters={"parent": sheet, "parenttype": "Rate Sheet", "parentfield": "lines"},
		fields=[
			"name",
			"idx",
			"origin_type",
			"origin_value",
			"destination_type",
			"destination_value",
			"equipment_type",
			"mode",
			"base_rate",
			"rate_unit",
			"min_charge",
		],
		order_by="idx asc",
	)


# --- pricing ------------------------------------------------------------------------------------------------------
def pounds(weight, uom: str | None) -> float | None:
	"""The weight in pounds, or None when the unit isn't pounds or kilograms (Per CWT can't price it)."""
	if flt(weight) <= 0:
		return None
	unit = cstr(uom).strip().lower()
	if not unit or unit in POUNDS:
		return flt(weight)
	if unit in KILOS:
		return flt(weight) * KG_TO_LB
	return None


def linehaul(line, miles=None, weight=None, weight_uom=None) -> dict:
	"""{amount, needs, min_applied}: the line's linehaul. `needs` is "miles" or "weight" when the line can't price
	without them (amount None)."""
	base = flt(line.base_rate, MONEY)
	if line.rate_unit == "Flat":
		return {"amount": base, "needs": None, "min_applied": False}
	if line.rate_unit == "Per Mile":
		if flt(miles) <= 0:
			return {"amount": None, "needs": "miles", "min_applied": False}
		amount = flt(base * flt(miles), MONEY)
	else:  # Per CWT: per hundred pounds
		lbs = pounds(weight, weight_uom)
		if lbs is None:
			return {"amount": None, "needs": "weight", "min_applied": False}
		amount = flt(base * lbs / 100, MONEY)
	floor = flt(line.min_charge, MONEY)
	if floor and amount < floor:
		return {"amount": floor, "needs": None, "min_applied": True}
	if amount <= 0:  # a tiny rate times a quantity that rounds to 0.00 is no price, never a free lane
		return {"amount": None, "needs": "quantity", "min_applied": False}
	return {"amount": amount, "needs": None, "min_applied": False}


def rate_lane(
	origin: dict,
	destination: dict,
	*,
	equipment_type: str | None = None,
	mode: str | None = "FTL",
	miles=None,
	weight=None,
	weight_uom: str | None = None,
	shipper: str | None = None,
	carrier: str | None = None,
	on_date=None,
	currency: str | None = None,
) -> dict:
	"""Price a lane on both sides. Returns {origin, destination, on_date, fuel: fuel_now(), sell: side, buy: side},
	a side being {matched, sheet, line, steps, linehaul, needs, min_applied, fuel, total, currency, reason}.

	The customer side uses the shipper's sheet, else the general tariff; the carrier side needs a carrier. A sheet in
	another currency than `currency` (when given) isn't used, with a reason."""
	if not frappe.has_permission("Rate Sheet", "read"):
		raise frappe.PermissionError(_("Not permitted to read rate sheets"))
	date = getdate(on_date or nowdate())
	fuel = fuel_now(date)
	return {
		"origin": origin,
		"destination": destination,
		"on_date": str(date),
		"fuel": fuel,
		"sell": _side(
			"Customer",
			shipper,
			origin,
			destination,
			equipment_type,
			mode,
			miles,
			weight,
			weight_uom,
			date,
			currency,
			fuel,
		),
		"buy": _side(
			"Carrier",
			carrier,
			origin,
			destination,
			equipment_type,
			mode,
			miles,
			weight,
			weight_uom,
			date,
			currency,
			fuel,
		)
		if carrier
		else None,
	}


def _side(
	party_type,
	party,
	origin,
	destination,
	equipment_type,
	mode,
	miles,
	weight,
	weight_uom,
	date,
	currency,
	fuel,
):
	side = {
		"matched": False,
		"sheet": None,
		"line": None,
		"steps": [],
		"linehaul": None,
		"needs": None,
		"min_applied": False,
		"fuel": None,
		"fuel_percent": None,
		"total": None,
		"currency": None,
		"reason": None,
	}
	sheet = sheet_in_force(party_type, party, date)
	if not sheet:
		side["reason"] = _("No active rate sheet is in force on {0}.").format(frappe.format(date, "Date"))
		return side
	if not frappe.has_permission("Rate Sheet", "read", sheet.name):
		side["reason"] = _("You can't read the rate sheet that prices this side.")
		return side
	side["sheet"] = sheet
	side["currency"] = sheet.currency
	if not equipment_type:
		side["needs"] = "equipment"
		side["reason"] = _("Pick the equipment: lines are priced per equipment type.")
		return side
	if currency and sheet.currency != currency:
		side["reason"] = _("{0} is in {1}, not {2}.").format(
			sheet.rate_sheet_number, sheet.currency, currency
		)
		return side
	line, steps = best_line(sheet_lines(sheet.name), origin, destination, equipment_type, mode)
	side["steps"] = steps
	if not line:
		side["reason"] = _("No line on {0} matches this lane, equipment and mode. Price it by hand.").format(
			sheet.rate_sheet_number
		)
		return side
	side["line"] = {
		"name": line.name,
		"idx": line.idx,
		"lane": lane_text(line),
		"level": level(line),
		"rate_unit": line.rate_unit,
		"base_rate": flt(line.base_rate, MONEY),
		"min_charge": flt(line.min_charge, MONEY),
	}
	haul = linehaul(line, miles, weight, weight_uom)
	side["needs"] = haul["needs"]
	if haul["amount"] is None:
		side["reason"] = (
			_("Line {0} is priced per mile: enter the miles.").format(line.idx)
			if haul["needs"] == "miles"
			else _("Line {0} is priced per hundredweight: enter the weight in pounds or kilograms.").format(
				line.idx
			)
			if haul["needs"] == "weight"
			else _("Line {0} works out to 0 for this quantity. Price it by hand.").format(line.idx)
		)
		return side
	side["matched"] = True
	side["linehaul"] = haul["amount"]
	side["min_applied"] = haul["min_applied"]
	if fuel.get("percent") is not None:
		side["fuel_percent"] = fuel["percent"]
		side["fuel"] = flt(haul["amount"] * flt(fuel["percent"]) / 100, MONEY)
	side["total"] = flt(haul["amount"] + flt(side["fuel"]), MONEY)
	return side


# --- fuel ---------------------------------------------------------------------------------------------------------
def fuel_now(on_date=None) -> dict:
	"""{table, table_name, price, price_date, source, percent, row, reason}: the latest diesel price on or before the
	date and the row of the active FSC table it falls in. percent is None, with a reason, when there's no active
	table, no price, or the price is outside the table. Readers of rate sheets may read it."""
	date = getdate(on_date or nowdate())
	out = {
		"table": None,
		"table_name": None,
		"price": None,
		"price_date": None,
		"source": None,
		"percent": None,
		"row": None,
		"reason": None,
	}
	table = frappe.get_all(
		"FSC Table",
		filters={"is_active": 1},
		or_filters=[["effective_date", "is", "not set"], ["effective_date", "<=", date]],
		fields=["name", "table_name"],
		limit=1,
	)
	price = frappe.get_all(
		"Diesel Price",
		filters={"price_date": ["<=", date]},
		fields=["price", "price_date", "source"],
		order_by="price_date desc",
		limit=1,
	)
	if price:
		out.update(price=flt(price[0].price, 3), price_date=str(price[0].price_date), source=price[0].source)
	if not table:
		out["reason"] = _("No fuel surcharge table is active on this date.")
		return out
	out.update(table=table[0].name, table_name=table[0].table_name)
	if not price:
		out["reason"] = _("No diesel price is entered.")
		return out
	rows = fsc_rows(table[0].name)
	row = fsc_row(rows, out["price"])
	if row is None:
		out["reason"] = _("The diesel price {0} is outside the table's rows.").format(out["price"])
		return out
	out.update(percent=flt(row["surcharge_rate"], 3), row=row["idx"])
	return out


def fsc_rows(table: str) -> list[dict]:
	return frappe.get_all(
		"FSC Line Detail",
		filters={"parent": table, "parenttype": "FSC Table", "parentfield": "lines"},
		fields=["idx", "diesel_price_low", "diesel_price_high", "surcharge_rate"],
		order_by="diesel_price_low asc, idx asc",
	)


def fsc_row(rows, price) -> dict | None:
	"""The row a price falls in: the last row starting at or below it, if the price is within that row or in the gap
	before the next one ($3.195 between $3.00-$3.19 and $3.20-$3.39 stays in the first). Above the last row or below
	the first: None."""
	price = flt(price, 3)
	found = None
	for i, row in enumerate(rows):
		if flt(row["diesel_price_low"], 3) > price:
			break
		found = (i, row)
	if not found:
		return None
	i, row = found
	if price <= flt(row["diesel_price_high"], 3) or i + 1 < len(rows):
		return row
	return None
