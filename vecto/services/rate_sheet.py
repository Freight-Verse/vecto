from urllib.parse import quote

# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Rate sheets and rate zones (brief 0041, part 1).

A sheet holds lane rates for a customer (Customer Sell) or a carrier (Carrier Buy) between two dates. A new sheet is a
Draft and prices nothing until it is activated. Two active sheets of one party can't be in force on the same day.
One line per lane, equipment and mode. The rules run in `validate_sheet`, so they hold for every save: the tools
here, Desk, REST and the generic MCP tools. Matching and pricing live in `services/rating.py`.
"""

import re

import frappe
from frappe import _
from frappe.query_builder import Criterion
from frappe.utils import add_days, cint, cstr, flt, get_datetime, getdate, today

from vecto.services import guards, numbering, rating
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly

DOCTYPE = "Rate Sheet"
RATE_TYPE = {"Customer": "Customer Sell", "Carrier": "Carrier Buy"}
UNITS = ("Flat", "Per Mile", "Per CWT")
EXPIRING_DAYS = 30
USED_DAYS = 90
MAX_IMPORT_ROWS = 5000
LINE_FIELDS = (
	"origin_type",
	"origin_value",
	"destination_type",
	"destination_value",
	"equipment_type",
	"mode",
	"base_rate",
	"rate_unit",
	"min_charge",
)
UNIT_WORDS = {
	"flat": "Flat",
	"per mile": "Per Mile",
	"mile": "Per Mile",
	"per cwt": "Per CWT",
	"cwt": "Per CWT",
	"per hundredweight": "Per CWT",
	"hundredweight": "Per CWT",
}
COLUMNS = {
	"origin type": "origin_type",
	"origin": "origin_value",
	"destination type": "destination_type",
	"destination": "destination_value",
	"equipment": "equipment_type",
	"mode": "mode",
	"base rate": "base_rate",
	"unit": "rate_unit",
	"min charge": "min_charge",
}
REQUIRED_COLUMNS = (
	"origin_type",
	"origin_value",
	"destination_type",
	"destination_value",
	"equipment_type",
	"base_rate",
	"rate_unit",
)


class RateSheetError(frappe.ValidationError):
	"""A rule refused the save; `code` is the error code the tools report."""

	def __init__(self, code: str, message: str):
		super().__init__(message)
		self.code = code


def sheet_url(number: str) -> str:
	"""The sheet page's link. A number format may add `/`, `#` or `?`, so the number is one encoded path segment."""
	return "/vecto/rate-sheets/" + quote(number or "", safe="")


def _fail(code: str, message: str):
	frappe.msgprint(
		message, title=_("Not Saved"), indicator="red", raise_exception=RateSheetError(code, message)
	)


def can_edit() -> bool:
	"""Account Managers and TMS Admins edit rate sheets (brief 0041); the DocType's permissions decide."""
	return bool(frappe.has_permission(DOCTYPE, "write"))


# --- statuses -----------------------------------------------------------------------------------------------------
def status_of(row, on=None) -> str:
	"""Draft (not active), Expired (past its expiry date), Expiring (within 30 days of it) or Active."""
	day = getdate(on or today())
	if not cint(row.get("is_active")):
		return "Draft"
	expiry = getdate(row.get("expiry_date")) if row.get("expiry_date") else None
	if expiry and expiry < day:
		return "Expired"
	if expiry and expiry <= add_days(day, EXPIRING_DAYS):
		return "Expiring"
	return "Active"


# --- line values --------------------------------------------------------------------------------------------------
def clean_end(kind, value, zone_names: dict) -> tuple[str | None, str | None]:
	"""(canonical value, error) for one end of a line. zone_names maps lower-case names to stored names."""
	text = cstr(value).strip()
	if kind == "Zip":
		return (text, None) if re.fullmatch(r"\d{5}", text) else (None, _("A zip is 5 digits, like 75247."))
	if kind == "State":
		code = text.upper()
		return (
			(code, None)
			if re.fullmatch(r"[A-Z]{2}", code)
			else (None, _("A state is a 2-letter code, like TX."))
		)
	if kind == "Zone":
		name = zone_names.get(text.lower())
		return (name, None) if name else (None, _("No zone is named {0}.").format(text or "—"))
	return None, _("The type is Zip, State or Zone.")


def lookups() -> dict:
	"""The zone and equipment names lines may use, keyed by lower case."""
	return {
		"zones": {n.lower(): n for n in frappe.get_all("Rate Zone", pluck="zone_name")},
		"equipment": {n.lower(): n for n in frappe.get_all("Equipment Type", pluck="name")},
	}


def clean_line(values: dict, known: dict) -> tuple[dict, list[dict]]:
	"""(clean values, field errors) for a rate line, checked as the screens check them as typed."""
	errors, clean = [], {}
	for end in ("origin", "destination"):
		kind = cstr(values.get(f"{end}_type")).strip().title()
		value, problem = clean_end(kind, values.get(f"{end}_value"), known["zones"])
		clean[f"{end}_type"] = kind
		clean[f"{end}_value"] = value
		if problem:
			errors.append(_error("INVALID_VALUE", problem, field=f"{end}_value"))
	equipment = known["equipment"].get(cstr(values.get("equipment_type")).strip().lower())
	clean["equipment_type"] = equipment
	if not equipment:
		errors.append(
			_error(
				"INVALID_VALUE",
				_("No equipment type is named {0}.").format(cstr(values.get("equipment_type")) or "—"),
				field="equipment_type",
			)
		)
	mode = cstr(values.get("mode") or "FTL").strip().upper()
	mode = next((m for m in modes() if m.upper() == mode), None)
	clean["mode"] = mode
	if not mode:
		errors.append(
			_error("INVALID_VALUE", _("The mode is one of {0}.").format(", ".join(modes())), field="mode")
		)
	unit = UNIT_WORDS.get(cstr(values.get("rate_unit")).strip().lower())
	clean["rate_unit"] = unit
	if not unit:
		errors.append(_error("INVALID_VALUE", _("The unit is Flat, Per Mile or Per CWT."), field="rate_unit"))
	rate = money(values.get("base_rate"))
	clean["base_rate"] = rate
	if rate is None or rate <= 0:
		errors.append(_error("INVALID_VALUE", _("The rate must be above 0."), field="base_rate"))
	floor = money(values.get("min_charge")) if cstr(values.get("min_charge")).strip() else 0.0
	if floor is None or floor < 0:
		errors.append(_error("INVALID_VALUE", _("Min Charge can't be negative."), field="min_charge"))
		floor = 0.0
	if unit == "Flat" and floor:
		errors.append(
			_error(
				"INVALID_VALUE",
				_("A Flat rate is already the whole linehaul: leave Min Charge empty."),
				field="min_charge",
			)
		)
	clean["min_charge"] = floor
	return clean, errors


def modes() -> list[str]:
	"""The load modes, from the Load Order's own `load_type` options, so a line can match any mode a load can have."""
	field = frappe.get_meta("Load Order").get_field("load_type")
	return [o for o in (field.options or "").split("\n") if o.strip()]


AMOUNT = re.compile(r"^\$?\s*(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$")


def money(value) -> float | None:
	"""A typed amount ("$2,100.00", "2100") as a number, or None when it isn't one ("2,50" and "1$20" aren't)."""
	if isinstance(value, (int, float)):
		return flt(value, 2)
	text = cstr(value).strip()
	if not text or not AMOUNT.match(text):
		return None
	text = text.replace("$", "").replace(",", "").strip()
	try:
		return flt(float(text), 2)
	except ValueError:
		return None


def lane_key(line) -> tuple:
	return (
		line.get("origin_type"),
		line.get("origin_value"),
		line.get("destination_type"),
		line.get("destination_value"),
		line.get("equipment_type"),
		line.get("mode"),
	)


def line_text(line) -> str:
	return _("{0} {1} → {2} {3}, {4} {5}").format(
		_(line.get("origin_type")),
		line.get("origin_value"),
		_(line.get("destination_type")),
		line.get("destination_value"),
		line.get("equipment_type"),
		line.get("mode"),
	)


# --- validate (every door) ----------------------------------------------------------------------------------------
def validate_sheet(doc) -> None:
	"""Rate Sheet validate: party and rate type, dates, lines checked and unique, and the activation rules."""
	guards.fixed_after_insert(doc, "rate_sheet_number")
	if doc.party_type not in RATE_TYPE:
		_fail("INVALID_VALUE", _("The party type is Customer or Carrier."))
	doc.rate_type = RATE_TYPE[doc.party_type]
	if doc.party_type == "Customer":
		doc.carrier = None
		doc.shipper = (
			doc.shipper or None
		)  # blank is the general tariff, stored as NULL like the overlap check reads it
	else:
		doc.shipper = None
		if not doc.carrier:
			_fail("REQUIRED", _("A carrier rate sheet needs its carrier."))
	if doc.expiry_date and getdate(doc.expiry_date) < getdate(doc.effective_date):
		_fail("INVALID_DATES", _("The sheet can't expire before it takes effect."))
	known = lookups()
	seen = {}
	for row in doc.lines:
		clean, errors = clean_line(row.as_dict(), known)
		if errors:
			_fail("INVALID_LINE", _("Line {0}: {1}").format(row.idx, errors[0]["message"]))
		row.update(clean)
		key = lane_key(row)
		if key in seen:
			_fail(
				"DUPLICATE_LINE",
				_("Line {0} has the same lane, equipment and mode as line {1}.").format(row.idx, seen[key]),
			)
		seen[key] = row.idx
	before = None if doc.is_new() else doc.get_doc_before_save()
	if doc.is_new() and cint(doc.is_active):
		_fail("NOT_DRAFT", _("A new rate sheet starts as a Draft. Activate it once it has lines."))
	if cint(doc.is_active):
		if not doc.lines:
			_fail("NO_LINES", _("A sheet with no lines can't be active."))
		party_changed = before and (
			before.party_type != doc.party_type
			or (before.shipper or None) != (doc.shipper or None)
			or (before.carrier or None) != (doc.carrier or None)
		)
		if party_changed:
			_fail("ACTIVE_PARTY", _("The party of an active sheet can't change."))
		clash = [s for s in overlapping(doc, lock=True) if cint(s.is_active)]
		if clash:
			named = [s for s in clash if frappe.has_permission(DOCTYPE, "read", s.name)]
			if not named:
				_fail(
					"OVERLAPS_ACTIVE",
					_("Another active sheet for the same party is in force on some of these dates."),
				)
			_fail(
				"OVERLAPS_ACTIVE",
				_("{0} is active for the same party on some of these dates. Change the dates first.").format(
					", ".join(s.rate_sheet_number for s in named)
				),
			)


def validate_zone(doc) -> None:
	"""Rate Zone validate: codes checked and stored upper case, one per value; a zone in use keeps its name."""
	states = rating.split_codes(doc.states)
	zips = rating.split_codes(doc.zip_prefixes)
	bad = [s for s in states if not re.fullmatch(r"[A-Z]{2}", s)] + [
		z for z in zips if not re.fullmatch(r"\d{3}", z)
	]
	if bad:
		frappe.throw(_("Not a 2-letter state or 3-digit zip prefix: {0}.").format(", ".join(bad)))
	if not states and not zips:
		frappe.throw(_("A zone needs at least one state or zip prefix."))
	doc.states = ", ".join(dict.fromkeys(states))
	doc.zip_prefixes = ", ".join(dict.fromkeys(zips))
	if not doc.is_new():
		before = doc.get_doc_before_save()
		if before and before.zone_name != doc.zone_name and zone_in_use(before.zone_name):
			frappe.throw(_("Rate lines use zone {0}, so its name can't change.").format(before.zone_name))


def check_zone_delete(doc) -> None:
	"""Rate Zone on_trash: rate lines name zones as text, so Frappe's link check can't keep a used zone."""
	if zone_in_use(doc.zone_name):
		_fail("ZONE_IN_USE", _("Rate lines use zone {0}, so it can't be deleted.").format(doc.zone_name))


def zone_in_use(name: str) -> bool:
	line = frappe.qb.DocType("Rate Line Detail")
	return bool(
		frappe.qb.from_(line)
		.select(line.name)
		.where(
			(line.parenttype == DOCTYPE)
			& (
				((line.origin_type == "Zone") & (line.origin_value == name))
				| ((line.destination_type == "Zone") & (line.destination_value == name))
			)
		)
		.limit(1)
		.run()
	)


def overlapping(doc, *, lock: bool = False) -> list:
	"""The party's other sheets whose dates overlap this one's: [{name, rate_sheet_number, is_active,
	effective_date, expiry_date}].

	With `lock`, a locking read: it sees what other requests committed, and two activations for the same party wait
	for each other. The read goes through the party's index (shipper or carrier), so it only locks that party's
	sheets."""
	sheet = frappe.qb.DocType(DOCTYPE)
	party = (
		(sheet.carrier == doc.carrier)
		if doc.party_type == "Carrier"
		else (sheet.shipper == doc.shipper)
		if doc.shipper
		else (sheet.shipper.isnull() | (sheet.shipper == ""))
	)
	start = getdate(doc.effective_date)
	end = getdate(doc.expiry_date) if doc.expiry_date else None
	conditions = [party, sheet.party_type == doc.party_type, sheet.name != (doc.name or "")]
	conditions.append(sheet.expiry_date.isnull() | (sheet.expiry_date >= start))
	if end:
		conditions.append(sheet.effective_date <= end)
	query = (
		frappe.qb.from_(sheet)
		.select(sheet.name, sheet.rate_sheet_number, sheet.is_active, sheet.effective_date, sheet.expiry_date)
		.where(Criterion.all(conditions))
		.orderby(sheet.effective_date)
	)
	if lock:
		query = query.for_update()
	return query.run(as_dict=True)


# --- reads --------------------------------------------------------------------------------------------------------
def search(
	*,
	query: str | None = None,
	party_type: str | None = None,
	party: str | None = None,
	status: str | None = None,
	view: str | None = None,
	sort: list | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""Rate sheets this user may read: {items, total, next_cursor, has_more, can_create}. `status` is Draft, Active,
	Expiring or Expired; `view` "active" keeps the sheets pricing today (Active and Expiring). `sort` is
	[{field, dir}] over SORTS; the default is by number."""
	if not frappe.has_permission(DOCTYPE, "read"):
		raise frappe.PermissionError(_("Not permitted to read rate sheets"))
	if status and status not in ("Draft", "Active", "Expiring", "Expired"):
		raise frappe.ValidationError(_("status is Draft, Active, Expiring or Expired"))
	filters = {}
	if party_type:
		filters["party_type"] = party_type
	if party:
		filters[("carrier" if party_type == "Carrier" else "shipper")] = party
	or_filters = None
	text = cstr(query).strip()
	if text:
		like = f"%{text}%"
		or_filters = {"rate_sheet_number": ["like", like], "rate_sheet_name": ["like", like]}
		shippers = frappe.get_list(
			"Shipper", filters={"shipper_name": ["like", like]}, pluck="name", limit_page_length=0
		)
		if shippers:
			or_filters["shipper"] = ["in", shippers]
		carriers = frappe.get_list(
			"Carrier", filters={"carrier_name": ["like", like]}, pluck="name", limit_page_length=0
		)
		if carriers:
			or_filters["carrier"] = ["in", carriers]
	rows = frappe.get_list(
		DOCTYPE,
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name",
			"rate_sheet_number",
			"rate_sheet_name",
			"party_type",
			"shipper",
			"carrier",
			"rate_type",
			"currency",
			"effective_date",
			"expiry_date",
			"is_active",
			"modified",
		],
		order_by="rate_sheet_number asc",
		limit_page_length=0,
	)
	items = [_item(r) for r in rows]
	if status:
		items = [i for i in items if i["status"] == status]
	elif view == "active":  # pricing today: an activated sheet that starts later isn't
		now = getdate(today())
		items = [
			i
			for i in items
			if i["status"] in ("Active", "Expiring")
			and (not i["effective_date"] or getdate(i["effective_date"]) <= now)
		]
	items = _sorted(items, sort)
	start = cint(cursor) if cursor else 0
	size = max(1, min(cint(limit) or 30, 50))
	page = items[start : start + size]
	counts = _line_counts([i["name"] for i in page])  # only for the page shown
	titles = _party_titles(page)
	for i in page:
		i["lines"] = counts.get(i["name"], 0)
		i["party_title"] = titles.get(i["party"]) or (
			_("General Tariff") if i["party_type"] == "Customer" else None
		)
	more = start + size < len(items)
	return {
		"items": page,
		"total": len(items),
		"next_cursor": str(start + size) if more else None,
		"has_more": more,
		"can_create": bool(frappe.has_permission(DOCTYPE, "create")),
	}


SORTS = (
	"rate_sheet_number",
	"rate_sheet_name",
	"status",
	"party_type",
	"rate_type",
	"effective_date",
	"expiry_date",
)


def _sorted(items: list[dict], sort: list | None) -> list[dict]:
	"""Stable sort with empty values last; an unknown field is refused."""
	for spec in reversed(sort or []):
		field = cstr((spec or {}).get("field"))
		if field not in SORTS:
			raise frappe.ValidationError(_("Sort by one of {0}").format(", ".join(SORTS)))
		desc = cstr(spec.get("dir")).lower() == "desc"
		present = [i for i in items if i.get(field)]
		absent = [i for i in items if not i.get(field)]
		present.sort(key=lambda i: i[field], reverse=desc)
		items = present + absent
	return items


def _item(r) -> dict:
	return {
		"name": r.name,
		"rate_sheet_number": r.rate_sheet_number,
		"rate_sheet_name": r.rate_sheet_name,
		"party_type": r.party_type,
		"party": r.shipper if r.party_type == "Customer" else r.carrier,
		"rate_type": r.rate_type,
		"currency": r.currency,
		"effective_date": str(r.effective_date) if r.effective_date else None,
		"expiry_date": str(r.expiry_date) if r.expiry_date else None,
		"is_active": cint(r.is_active),
		"status": status_of(r),
		"modified": str(r.modified),
		"url": sheet_url(r.rate_sheet_number),
	}


def _line_counts(names: list[str]) -> dict:
	if not names:
		return {}
	line = frappe.qb.DocType("Rate Line Detail")
	from frappe.query_builder.functions import Count

	rows = (
		frappe.qb.from_(line)
		.select(line.parent, Count(line.name))
		.where((line.parenttype == DOCTYPE) & (line.parent.isin(names)))
		.groupby(line.parent)
		.run()
	)
	return dict(rows)


def _party_titles(items) -> dict:
	shippers = {i["party"] for i in items if i["party_type"] == "Customer" and i["party"]}
	carriers = {i["party"] for i in items if i["party_type"] == "Carrier" and i["party"]}
	titles = {}
	if shippers:
		titles.update(
			dict(
				frappe.get_all(
					"Shipper",
					filters={"name": ["in", list(shippers)]},
					fields=["name", "shipper_name"],
					as_list=True,
				)
			)
		)
	if carriers:
		titles.update(
			dict(
				frappe.get_all(
					"Carrier",
					filters={"name": ["in", list(carriers)]},
					fields=["name", "carrier_name"],
					as_list=True,
				)
			)
		)
	return titles


def get(name: str) -> dict:
	"""One sheet: header, status, lines with how many loads each priced in the last 90 days, the party's other
	sheets, the history and what the user may do."""
	doc = _doc(name)
	if not frappe.has_permission(DOCTYPE, "read", doc.name):
		raise frappe.PermissionError(_("Not permitted to read rate sheet {0}").format(name))
	item = _item(doc)
	item["party_title"] = _party_titles([item]).get(item["party"]) or (
		_("General Tariff") if doc.party_type == "Customer" else None
	)
	used = used_counts(doc)
	item["lines"] = [
		{
			"name": ln.name,
			"idx": ln.idx,
			**{f: ln.get(f) for f in LINE_FIELDS},
			"base_rate": flt(ln.base_rate, 2),
			"min_charge": flt(ln.min_charge, 2),
			"used": used.get(ln.name, 0),
		}
		for ln in doc.lines
	]
	item["line_count"] = len(doc.lines)
	item["others"] = [
		{**_item(r), "party_title": item["party_title"]}
		for r in frappe.get_list(
			DOCTYPE,
			filters={
				"party_type": doc.party_type,
				"shipper": doc.shipper if doc.party_type == "Customer" and doc.shipper else ["is", "not set"],
				**({"carrier": doc.carrier} if doc.party_type == "Carrier" else {}),
				"name": ["!=", doc.name],
			},
			fields=[
				"name",
				"rate_sheet_number",
				"rate_sheet_name",
				"party_type",
				"shipper",
				"carrier",
				"rate_type",
				"currency",
				"effective_date",
				"expiry_date",
				"is_active",
				"modified",
			],
			order_by="effective_date desc",
			limit=20,
		)
	]
	item["history"] = history(doc.name)
	editable = can_edit() and bool(frappe.has_permission(DOCTYPE, "write", doc.name))
	item["can_edit"] = editable
	item["can_activate"] = editable and not doc.is_active and bool(doc.lines)
	# The line form's choices, from the DocType (the UI offers what the server accepts).
	meta = frappe.get_meta("Rate Line Detail")
	item["options"] = {
		"end_type": [o for o in (meta.get_options("origin_type") or "").split("\n") if o],
		"rate_unit": [o for o in (meta.get_options("rate_unit") or "").split("\n") if o],
		"mode": modes(),
	}
	return item


def history(name: str, limit: int = 20) -> list[dict]:
	rows = frappe.get_all(
		"Comment",
		filters={"reference_doctype": DOCTYPE, "reference_name": name, "comment_type": "Info"},
		fields=["creation", "content", "owner"],
		order_by="creation desc",
		limit=limit,
	)
	return [
		{
			"when": str(r.creation),
			"text": frappe.utils.strip_html(r.content),
			"by": frappe.utils.get_fullname(r.owner),
		}
		for r in rows
	]


def _own_sheet(ld, own) -> bool:
	"""Whether the load's customer had an active sheet of its own in force on its pickup date (then the general
	tariff didn't price it)."""
	day = getdate(ld.pickup_date)
	return any(
		o.shipper == ld.shipper
		and getdate(o.effective_date) <= day
		and (not o.expiry_date or getdate(o.expiry_date) >= day)
		for o in own
	)


def used_counts(doc) -> dict:
	"""{line name: loads that would price from it}, for loads picking up in the last 90 days that the user may read,
	of the sheet's party (a general tariff: customers with no active sheet of their own)."""
	if not doc.lines:
		return {}
	since = add_days(today(), -USED_DAYS)
	filters = {"pickup_date": ["between", [since, today()]]}
	if doc.party_type == "Carrier":
		filters["assigned_carrier"] = doc.carrier
	elif doc.shipper:
		filters["shipper"] = doc.shipper
	own = (
		frappe.get_all(
			DOCTYPE,
			filters={"party_type": "Customer", "is_active": 1, "shipper": ["is", "set"]},
			fields=["shipper", "effective_date", "expiry_date"],
		)
		if doc.party_type == "Customer" and not doc.shipper
		else []
	)
	loads = frappe.get_list(
		"Load Order",
		filters=filters,
		fields=["name", "shipper", "origin", "destination", "equipment_type", "load_type", "pickup_date"],
		limit_page_length=0,
	)
	start, end = getdate(doc.effective_date), getdate(doc.expiry_date) if doc.expiry_date else None
	loads = [
		ld
		for ld in loads
		if ld.pickup_date
		and getdate(ld.pickup_date) >= start
		and (not end or getdate(ld.pickup_date) <= end)
		and not _own_sheet(ld, own)
	]
	places = {
		r.name: r
		for r in frappe.get_all(
			"TMS Location",
			filters={
				"name": ["in", list({p for ld in loads for p in (ld.origin, ld.destination) if p}) or [""]]
			},
			fields=["name", "state", "zip_code"],
		)
	}
	lines = list(doc.lines)
	zone_map = rating.line_zones(lines)
	counts: dict = {}
	for ld in loads:
		o, d = places.get(ld.origin), places.get(ld.destination)
		if not (o and d):
			continue
		line, _steps = rating.best_line(
			lines,
			{"zip": rating.zip5(o.zip_code), "state": rating.state_code(o.state)},
			{"zip": rating.zip5(d.zip_code), "state": rating.state_code(d.state)},
			ld.equipment_type,
			ld.load_type or "FTL",
			zone_map,
		)
		if line:
			counts[line.name] = counts.get(line.name, 0) + 1
	return counts


def test_lane(
	name: str,
	origin: dict,
	destination: dict,
	*,
	equipment_type: str | None = None,
	mode: str | None = "FTL",
	miles=None,
	weight=None,
	weight_uom: str | None = None,
	carrier: str | None = None,
	on_date=None,
) -> dict:
	"""Board 68's Test a Lane: this sheet's answer for a lane, as quotes and new loads get it, and the carrier side
	from the carrier's sheet when one is given. {sheet, steps, line, linehaul, needs, min_applied, fuel, fuel_percent,
	total, matched, reason, currency, carrier_side}."""
	doc = _doc(name)
	if not frappe.has_permission(DOCTYPE, "read", doc.name):
		raise frappe.PermissionError(_("Not permitted to read rate sheet {0}").format(name))
	date = getdate(on_date or today())
	fuel = rating.fuel_now(date)
	line, steps = rating.best_line(list(doc.lines), origin, destination, equipment_type, mode)
	out = {
		"sheet": doc.rate_sheet_number,
		"currency": doc.currency,
		"steps": steps,
		"matched": False,
		"line": None,
		"linehaul": None,
		"needs": None,
		"min_applied": False,
		"fuel": None,
		"fuel_percent": None,
		"total": None,
		"reason": None,
		"in_force": doc.is_active
		and status_of(doc, date) != "Expired"
		and getdate(doc.effective_date) <= date,
		"fuel_table": fuel,
		"carrier_side": None,
	}
	if line:
		out["line"] = {
			"name": line.name,
			"idx": line.idx,
			"lane": rating.lane_text(line),
			"rate_unit": line.rate_unit,
		}
		haul = rating.linehaul(line, miles, weight, weight_uom)
		out.update(needs=haul["needs"], min_applied=haul["min_applied"])
		if haul["amount"] is not None:
			out.update(matched=True, linehaul=haul["amount"])
			if fuel.get("percent") is not None:
				out["fuel_percent"] = fuel["percent"]
				out["fuel"] = flt(haul["amount"] * flt(fuel["percent"]) / 100, 2)
			out["total"] = flt(haul["amount"] + flt(out["fuel"]), 2)
		else:
			out["reason"] = {
				"miles": _("Enter the miles."),
				"weight": _("Enter the weight."),
			}.get(haul["needs"], _("This line works out to 0 for this quantity."))
	elif not equipment_type:
		out["needs"] = "equipment"
		out["reason"] = _("Pick the equipment: lines are priced per equipment type.")
	else:
		out["reason"] = _("No line on this sheet matches. A load on this lane is priced by hand.")
	if carrier:
		out["carrier_side"] = rating.rate_lane(
			origin,
			destination,
			equipment_type=equipment_type,
			mode=mode,
			miles=miles,
			weight=weight,
			weight_uom=weight_uom,
			carrier=carrier,
			on_date=date,
			currency=doc.currency,  # the carrier side as a load in this sheet's currency would get it
		)["buy"]
	return out


# --- writes -------------------------------------------------------------------------------------------------------
def _doc(name: str):
	key = frappe.db.get_value(DOCTYPE, {"rate_sheet_number": name}, "name") or name
	if not frappe.db.exists(DOCTYPE, key):
		raise frappe.DoesNotExistError(_("Rate sheet {0} not found").format(name))
	return frappe.get_doc(DOCTYPE, key)


def _result(doc, dry_run: bool) -> dict:
	return {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"rate_sheet": doc.name if doc and not doc.is_new() else None,
		"rate_sheet_number": doc.rate_sheet_number if doc else None,
		"modified": cstr(doc.modified) if doc and not doc.is_new() else None,
		"url": sheet_url(doc.rate_sheet_number) if doc and not doc.is_new() else None,
		"preview": None,
		"notes": [],
		"errors": [],
	}


def _denied(result: dict) -> dict:
	result["errors"] = [
		_error(
			"NOT_PERMITTED", _("You can't change rate sheets."), _("Ask an Account Manager or a TMS Admin.")
		)
	]
	return result


def _open(name: str, modified: str | None, dry_run: bool) -> tuple:
	"""(doc, result, errors) for a write on an existing sheet: permission and staleness checked."""
	doc = _doc(name)
	result = _result(doc, dry_run)
	if not (can_edit() and frappe.has_permission(DOCTYPE, "write", doc.name)):
		return doc, _denied(result), True
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		result["errors"] = [
			_error(
				"RECORD_CHANGED",
				_("Someone changed this rate sheet since you opened it."),
				_("Reload it and try again."),
			)
		]
		return doc, result, True
	return doc, result, False


def _commit(
	doc, result: dict, dry_run: bool, changes: list, comment: str | None, notes: list | None = None
) -> dict:
	"""Save inside a savepoint so every rule runs; roll back a dry run. Adds the history line on commit."""
	mark = realtime_mark()
	frappe.db.savepoint("vecto_rate_sheet")
	try:
		doc.save()
	except frappe.ValidationError as e:
		rollback_quietly("vecto_rate_sheet", mark)
		frappe.clear_last_message()
		result["errors"] = [_error(_code(e), cstr(e) or _("The rate sheet couldn't be saved."))]
		return result
	if dry_run:
		rollback_quietly("vecto_rate_sheet", mark)
	elif comment:
		doc.add_comment("Info", comment)
	result.update(
		ok=True,
		modified=cstr(doc.modified) if not dry_run else result["modified"],
		preview=preview(changes=changes),
		notes=[*(notes or []), _("Quotes already sent and loads already priced keep their rates.")],
	)
	return result


def _code(e) -> str:
	return getattr(e, "code", None) or "VALIDATION"


def save(name: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""New Rate Sheet (`name` empty; a Draft) or rename one. values: rate_sheet_name, and for a new sheet party_type,
	shipper or carrier, currency, effective_date, expiry_date."""
	values = values or {}
	if name:
		doc, result, stop = _open(name, modified, dry_run)
		if stop:
			return result
		unknown = set(values) - {"rate_sheet_name"}
		if unknown:
			result["errors"] = [
				_error(
					"INVALID_FIELD",
					_("Only the name changes here; dates through Edit Dates."),
					field=sorted(unknown)[0],
				)
			]
			return result
		new = cstr(values.get("rate_sheet_name")).strip()
		if not new:
			result["errors"] = [_error("REQUIRED", _("The sheet needs a name."), field="rate_sheet_name")]
			return result
		if new == doc.rate_sheet_name:
			result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
			return result
		changes = [field_change(DOCTYPE, doc.name, "rate_sheet_name", doc.rate_sheet_name, new)]
		doc.rate_sheet_name = new
		return _commit(doc, result, dry_run, changes, _("Renamed to {0}").format(new))
	result = _result(None, dry_run)
	if not (can_edit() and frappe.has_permission(DOCTYPE, "create")):
		return _denied(result)
	unknown = set(values) - {
		"rate_sheet_name",
		"party_type",
		"shipper",
		"carrier",
		"currency",
		"effective_date",
		"expiry_date",
	}
	if unknown:
		result["errors"] = [
			_error(
				"INVALID_FIELD",
				_("{0} can't be set here.").format(sorted(unknown)[0]),
				field=sorted(unknown)[0],
			)
		]
		return result
	values = {**values, "currency": values.get("currency") or company_currency()}
	errors = _check_new(values)
	if errors:
		result["errors"] = errors
		return result
	doc = frappe.get_doc(
		{"doctype": DOCTYPE, **{k: v for k, v in values.items() if v not in (None, "")}, "is_active": 0}
	)
	return _insert(doc, result, dry_run, _("Sheet created as a Draft"))


def company_currency() -> str | None:
	"""The default company's currency (else the site's default currency): a new sheet's currency unless one is
	given."""
	from erpnext import get_company_currency, get_default_company

	company = get_default_company()
	return (get_company_currency(company) if company else None) or frappe.db.get_default("currency")


def _check_new(values: dict) -> list[dict]:
	errors = []
	if not cstr(values.get("rate_sheet_name")).strip():
		errors.append(_error("REQUIRED", _("The sheet needs a name."), field="rate_sheet_name"))
	party_type = values.get("party_type")
	if party_type not in RATE_TYPE:
		errors.append(
			_error("INVALID_VALUE", _("The party type is Customer or Carrier."), field="party_type")
		)
	elif party_type == "Carrier":
		if not values.get("carrier"):
			errors.append(_error("REQUIRED", _("Pick the carrier."), field="carrier"))
		elif not frappe.has_permission("Carrier", "read", values["carrier"]):
			errors.append(_error("NOT_PERMITTED", _("You can't read that carrier."), field="carrier"))
	elif values.get("shipper") and not frappe.has_permission("Shipper", "read", values["shipper"]):
		errors.append(_error("NOT_PERMITTED", _("You can't read that customer."), field="shipper"))
	if not values.get("currency") or not frappe.db.exists("Currency", values.get("currency")):
		errors.append(_error("REQUIRED", _("Pick the currency."), field="currency"))
	for field in ("effective_date", "expiry_date"):
		if values.get(field):
			try:
				getdate(values[field], parse_day_first=False)
			except Exception:
				errors.append(
					_error("INVALID_DATE", _("Not a date: {0}.").format(values[field]), field=field)
				)
	if not values.get("effective_date"):
		errors.append(_error("REQUIRED", _("Pick the date it takes effect."), field="effective_date"))
	return errors


def _insert(doc, result: dict, dry_run: bool, comment: str) -> dict:
	mark = realtime_mark()
	frappe.db.savepoint("vecto_rate_sheet")
	try:
		if (
			dry_run
		):  # checked as a save would, without inserting: a preview uses no document number (ADR-0008)
			doc.rate_sheet_number = numbering.render(
				numbering.number_format(DOCTYPE), numbering.peek(DOCTYPE)
			)
			doc.run_method("validate")
		else:
			doc.insert()
	except frappe.ValidationError as e:
		rollback_quietly("vecto_rate_sheet", mark)
		frappe.clear_last_message()
		result["errors"] = [_error(_code(e), cstr(e) or _("The rate sheet couldn't be saved."))]
		return result
	changes = [
		field_change(DOCTYPE, None, f, None, doc.get(f))
		for f in (
			"rate_sheet_number",
			"rate_sheet_name",
			"party_type",
			"shipper",
			"carrier",
			"rate_type",
			"currency",
			"effective_date",
			"expiry_date",
		)
		if doc.get(f)
	]
	changes.append(field_change(DOCTYPE, None, "status", None, "Draft"))
	if dry_run:
		rollback_quietly("vecto_rate_sheet", mark)
	else:
		doc.add_comment("Info", comment)
	result.update(
		ok=True,
		rate_sheet=None if dry_run else doc.name,
		rate_sheet_number=doc.rate_sheet_number,
		modified=None if dry_run else cstr(doc.modified),
		url=None if dry_run else sheet_url(doc.rate_sheet_number),
		preview=preview(changes=changes),
		notes=[_("A Draft prices nothing until it is activated.")],
	)
	return result


def save_line(
	name: str, line: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True
) -> dict:
	"""Add a line (`line` empty) or change one (its row name), preview first. Refuses a duplicate lane, equipment and
	mode, naming the line that has it; says when a more specific line takes over from a broader one."""
	doc, result, stop = _open(name, modified, dry_run)
	if stop:
		return result
	clean, errors = clean_line(values or {}, lookups())
	if errors:
		result["errors"] = errors
		return result
	row = next((r for r in doc.lines if r.name == line), None) if line else None
	if line and not row:
		result["errors"] = [_error("NOT_FOUND", _("That line isn't on this sheet."), field="line")]
		return result
	for other in doc.lines:
		if other is not row and lane_key(other) == lane_key(clean):
			result["errors"] = [
				_error(
					"DUPLICATE_LINE",
					_("Line {0} already covers this lane, equipment and mode.").format(other.idx),
					_("Edit line {0} instead.").format(other.idx),
				)
			]
			return result
	if row:
		changes = [
			field_change("Rate Line Detail", row.name, f, row.get(f), clean[f])
			for f in LINE_FIELDS
			if cstr(row.get(f)) != cstr(clean[f])
			and not (f in ("base_rate", "min_charge") and flt(row.get(f), 2) == flt(clean[f], 2))
		]
		if not changes:
			result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
			return result
		old = {f: row.get(f) for f in LINE_FIELDS}
		row.update(clean)
		comment = _("Line {0} changed {1} → {2}").format(
			line_text(row), _rate_text(old, doc.currency), _rate_text(clean, doc.currency)
		)
	else:
		row = doc.append("lines", clean)
		changes = [
			field_change(
				"Rate Line Detail",
				None,
				"line",
				None,
				f"{line_text(clean)} · {_rate_text(clean, doc.currency)}",
			)
		]
		comment = _("Line {0} added at {1}").format(line_text(clean), _rate_text(clean, doc.currency))
	notes = _takeover_notes(doc, row)
	result["line"] = row.name if not dry_run and not row.is_new() else None
	out = _commit(doc, result, dry_run, changes, comment, notes)
	if out["ok"]:
		out["line"] = None if dry_run else row.name
		out["line_idx"] = row.idx
	return out


def _rate_text(line, currency: str | None) -> str:
	rate = frappe.format_value(flt(line.get("base_rate"), 2), {"fieldtype": "Currency"}, currency=currency)
	return f"{rate} {_(line.get('rate_unit'))}"


def _takeover_notes(doc, row) -> list[str]:
	"""Board 234: when the new or changed line is more specific than a line that also covers some of its lanes."""
	notes = []
	mine = rating.SCORE[row.origin_type] + rating.SCORE[row.destination_type]
	known = rating.zones(
		[
			v
			for r in doc.lines
			for t, v in ((r.origin_type, r.origin_value), (r.destination_type, r.destination_value))
			if t == "Zone"
		]
	)
	for other in doc.lines:
		if other is row or other.equipment_type != row.equipment_type or other.mode != row.mode:
			continue
		if rating.SCORE[other.origin_type] + rating.SCORE[other.destination_type] >= mine:
			continue
		if _covers(other, row, known):
			notes.append(
				_(
					"{0} lines are checked before {1} lines, so loads on this lane get this rate instead of line {2}."
				).format(_(rating.level(row)), _(rating.level(other)), other.idx)
			)
	return notes


def _covers(broad, narrow, zone_map) -> bool:
	"""Whether every lane the narrow line covers is also covered by the broad one, judged by each end."""

	def end_in(kind_b, value_b, kind_n, value_n) -> bool:
		if kind_b == kind_n:
			return value_b == value_n
		zone = zone_map.get(value_b) if kind_b == "Zone" else None
		if kind_b == "State" and kind_n == "Zip":
			return value_b in _zip_states(value_n)
		if zone and kind_n == "State":
			return value_n in zone["states"]
		if zone and kind_n == "Zip":
			return value_n[:3] in zone["zips"]
		return False

	return end_in(broad.origin_type, broad.origin_value, narrow.origin_type, narrow.origin_value) and end_in(
		broad.destination_type, broad.destination_value, narrow.destination_type, narrow.destination_value
	)


def _zip_states(zip_code: str) -> set:
	"""The states of the facilities at a zip: how a zip line is known to sit inside a state line."""
	rows = frappe.get_all("TMS Location", filters={"zip_code": ["like", f"{zip_code}%"]}, pluck="state")
	return {rating.state_code(s) for s in rows if rating.state_code(s)}


def remove_line(name: str, line: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Remove a line, preview first. An active sheet keeps at least one line."""
	doc, result, stop = _open(name, modified, dry_run)
	if stop:
		return result
	row = next((r for r in doc.lines if r.name == line), None)
	if not row:
		result["errors"] = [_error("NOT_FOUND", _("That line isn't on this sheet."), field="line")]
		return result
	text = f"{line_text(row)} · {_rate_text(row, doc.currency)}"
	doc.remove(row)
	for i, r in enumerate(doc.lines, start=1):
		r.idx = i
	return _commit(
		doc,
		result,
		dry_run,
		[field_change("Rate Line Detail", line, "line", text, None)],
		_("Line {0} removed").format(text),
	)


def set_dates(
	name: str, effective_date, expiry_date=None, *, modified: str | None = None, dry_run: bool = True
) -> dict:
	"""Edit Dates (boards 239-240): refused when an active sheet of the party would overlap an active one; a Draft that
	overlaps is allowed, with a note that it can't be activated until the dates are fixed."""
	doc, result, stop = _open(name, modified, dry_run)
	if stop:
		return result
	try:
		start = getdate(effective_date) if effective_date else None
		end = getdate(expiry_date) if expiry_date else None
		if (effective_date and not start) or (expiry_date and not end):
			raise ValueError  # "0000-00-00" parses to None: never clear a date by accident
	except Exception:
		result["errors"] = [_error("INVALID_DATE", _("Not a date."))]
		return result
	if not start:
		result["errors"] = [_error("REQUIRED", _("Pick the date it takes effect."), field="effective_date")]
		return result
	old = (doc.effective_date and getdate(doc.effective_date), doc.expiry_date and getdate(doc.expiry_date))
	if old == (start, end):
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	changes = [
		field_change(DOCTYPE, doc.name, "effective_date", str(old[0]) if old[0] else None, str(start)),
		field_change(
			DOCTYPE, doc.name, "expiry_date", str(old[1]) if old[1] else None, str(end) if end else None
		),
	]
	changes = [c for c in changes if c["from"] != c["to"]]
	doc.effective_date, doc.expiry_date = start, end
	notes = []
	# Only sheets the user may read are named; the overlap rule itself counts every sheet (validate).
	readable = [o for o in overlapping(doc) if frappe.has_permission(DOCTYPE, "read", o.name)]
	for other in readable:
		if cint(other.is_active) and cint(doc.is_active):
			continue  # validate refuses it, naming the sheet
		who = other.rate_sheet_number if not cint(other.is_active) else doc.rate_sheet_number
		notes.append(
			_("These dates overlap {0}. {1} can't be activated until the dates no longer overlap.").format(
				other.rate_sheet_number, who
			)
		)
	result["others"] = [
		{
			"name": o.name,
			"rate_sheet_number": o.rate_sheet_number,
			"effective_date": str(o.effective_date) if o.effective_date else None,
			"expiry_date": str(o.expiry_date) if o.expiry_date else None,
			"status": status_of(o),
		}
		for o in readable
	]
	text = _("Dates changed: {0} to {1}").format(
		frappe.format(start, "Date"), frappe.format(end, "Date") if end else _("no end")
	)
	return _commit(doc, result, dry_run, changes, text, notes)


def activate(name: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Activate Sheet: Draft → Active. Needs a line; refused while an active sheet of the same party overlaps."""
	doc, result, stop = _open(name, modified, dry_run)
	if stop:
		return result
	if cint(doc.is_active):
		result["errors"] = [_error("NO_CHANGE", _("{0} is already active.").format(doc.rate_sheet_number))]
		return result
	doc.is_active = 1
	start = getdate(doc.effective_date)
	note = _("Loads picking up from {0} price from this sheet.").format(frappe.format(start, "Date"))
	return _commit(
		doc,
		result,
		dry_run,
		[field_change(DOCTYPE, doc.name, "status", "Draft", status_of(doc))],
		_("Sheet activated"),
		[note],
	)


def copy(name: str, values: dict | None = None, *, dry_run: bool = True) -> dict:
	"""Copy to New Sheet: a Draft with the same party, currency and lines. values may set rate_sheet_name,
	effective_date and expiry_date (default: the copy starts the day after the original expires)."""
	source = _doc(name)
	result = _result(None, dry_run)
	if not frappe.has_permission(DOCTYPE, "read", source.name):
		raise frappe.PermissionError(_("Not permitted to read rate sheet {0}").format(name))
	if not (can_edit() and frappe.has_permission(DOCTYPE, "create")):
		return _denied(result)
	if not source.lines:
		result["errors"] = [
			_error("NO_LINES", _("{0} has no lines to copy.").format(source.rate_sheet_number))
		]
		return result
	values = values or {}
	start = values.get("effective_date") or (
		add_days(source.expiry_date, 1) if source.expiry_date else today()
	)
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"rate_sheet_name": cstr(values.get("rate_sheet_name")).strip()
			or _("Copy of {0}").format(source.rate_sheet_name),
			"party_type": source.party_type,
			"shipper": source.shipper,
			"carrier": source.carrier,
			"currency": source.currency,
			"effective_date": start,
			"expiry_date": values.get("expiry_date") or None,
			"is_active": 0,
			"lines": [{f: ln.get(f) for f in LINE_FIELDS} for ln in source.lines],
		}
	)
	return _insert(
		doc,
		result,
		dry_run,
		_("Copied from {0} with {1} lines").format(source.rate_sheet_number, len(source.lines)),
	)


# --- import -------------------------------------------------------------------------------------------------------
def import_lines(
	name: str, file_url: str, *, mode: str = "add", modified: str | None = None, dry_run: bool = True
) -> dict:
	"""Import Lines (boards 237-238) from a CSV or XLSX file the user uploaded. The dry run is the row-by-row result:
	New line, Updates line N (old → new), Same as line N, or the error; rows with an error are skipped. mode add keeps
	lines missing from the file; replace removes them and lists them first. A row updates the line with the same
	lane, equipment and mode, never by position."""
	doc, result, stop = _open(name, modified, dry_run)
	if stop:
		return result
	if mode not in ("add", "replace"):
		result["errors"] = [_error("INVALID_VALUE", _("mode is add or replace."), field="mode")]
		return result
	rows, columns, problem = read_file(file_url)
	if problem:
		result["errors"] = [problem]
		return result
	known = lookups()
	by_key = {lane_key(r): r for r in doc.lines}
	seen: dict = {}
	out = []
	for number, raw in rows:
		clean, errors = clean_line(raw, known)
		entry = {"row": number, **{f: raw.get(f) for f in LINE_FIELDS}}
		if errors:
			entry.update(kind="error", error="; ".join(e["message"] for e in errors))
		else:
			key = lane_key(clean)
			entry.update({f: clean[f] for f in LINE_FIELDS})
			if key in seen:
				entry.update(
					kind="error", error=_("Same lane, equipment and mode as row {0}.").format(seen[key])
				)
			else:
				seen[key] = number
				line = by_key.get(key)
				if not line:
					entry.update(kind="new")
				elif (
					flt(line.base_rate, 2) == clean["base_rate"]
					and line.rate_unit == clean["rate_unit"]
					and flt(line.min_charge, 2) == clean["min_charge"]
				):
					entry.update(kind="same", line_idx=line.idx)
				else:
					entry.update(
						kind="update",
						line_idx=line.idx,
						old_rate=flt(line.base_rate, 2),
						old_unit=line.rate_unit,
						old_min_charge=flt(line.min_charge, 2),
					)
		out.append(entry)
	removed = []
	if mode == "replace":
		removed = [
			{"idx": r.idx, "lane": line_text(r), "base_rate": flt(r.base_rate, 2), "rate_unit": r.rate_unit}
			for r in doc.lines
			if lane_key(r) not in seen
		]
	counts = {k: sum(1 for e in out if e["kind"] == k) for k in ("new", "update", "same", "error")}
	result.update(
		rows=sorted(out, key=lambda e: (e["kind"] != "error", e["row"])),
		counts=counts,
		removed=removed,
		columns=columns,
	)
	todo = [e for e in out if e["kind"] in ("new", "update")]
	if mode == "replace" and counts["error"]:
		result["errors"] = [
			_error(
				"ROWS_WITH_ERRORS",
				_(
					"{0} rows have an error. Replace All Lines would remove their lanes: fix them first."
				).format(counts["error"]),
				_("Or import with Add and Update, which skips them."),
			)
		]
		return result
	if not todo and not removed:
		result["errors"] = [
			_error("NO_CHANGE", _("Nothing to import: every row is the same or has an error."))
		]
		return result
	for e in todo:
		values = {f: e[f] for f in LINE_FIELDS}
		if e["kind"] == "update":
			by_key[lane_key(values)].update(values)
		else:
			doc.append("lines", values)
	if removed:
		keep = [r for r in doc.lines if lane_key(r) in seen]
		doc.set("lines", keep)
		for i, r in enumerate(doc.lines, start=1):
			r.idx = i
	file_name = frappe.db.get_value("File", {"file_url": file_url}, "file_name") or file_url
	comment = _("Imported {0} lines from {1}").format(len(todo), file_name) + (
		_(", removed {0}").format(len(removed)) if removed else ""
	)
	changes = [
		field_change("Rate Sheet", doc.name, "new_lines", None, counts["new"]),
		field_change("Rate Sheet", doc.name, "updated_lines", None, counts["update"]),
	]
	if removed:
		changes.append(field_change("Rate Sheet", doc.name, "removed_lines", None, len(removed)))
	notes = (
		[_("Lines that aren't in the file stay as they are.")]
		if mode == "add"
		else [
			_("Lines that aren't in the file are removed: {0}.").format(
				", ".join(str(r["idx"]) for r in removed)
			)
		]
		if removed
		else []
	)
	if counts["error"]:
		notes.append(
			_("1 row with an error is skipped.")
			if counts["error"] == 1
			else _("{0} rows with an error are skipped.").format(counts["error"])
		)
	return _commit(doc, result, dry_run, changes, comment, notes)


def read_file(file_url: str) -> tuple[list, dict, dict | None]:
	"""([(row number, {field: value})], {field: header}, error) from an uploaded CSV or XLSX the user may read."""
	from frappe.utils.csvutils import read_csv_content
	from frappe.utils.xlsxutils import read_xlsx_file_from_attached_file

	name = frappe.db.get_value("File", {"file_url": file_url}, "name") if file_url else None
	if not name:
		return [], {}, _error("NOT_FOUND", _("Upload the file first."), field="file_url")
	file = frappe.get_doc("File", name)
	if not file.has_permission("read"):
		return [], {}, _error("NOT_PERMITTED", _("You can't read that file."), field="file_url")
	extension = cstr(file.file_name or file.file_url).rsplit(".", 1)[-1].lower()
	try:
		content = file.get_content()
		if extension == "csv":
			table = read_csv_content(content)
		elif extension == "xlsx":
			table = read_xlsx_file_from_attached_file(fcontent=content)
		else:
			return [], {}, _error("INVALID_FILE", _("Upload a .csv or .xlsx file."), field="file_url")
	except Exception:
		frappe.clear_last_message()
		return (
			[],
			{},
			_error(
				"INVALID_FILE", _("The file couldn't be read."), _("Download the template and try again.")
			),
		)
	# Blank rows are skipped but keep the spreadsheet's row numbers, so an error points at the right row.
	table = [(n, row) for n, row in enumerate(table or [], start=1) if any(cstr(c).strip() for c in row)]
	if not table:
		return [], {}, _error("INVALID_FILE", _("The file has no rows."), field="file_url")
	if len(table) < 2:
		return [], {}, _error("INVALID_FILE", _("The file has no rows below the header."), field="file_url")
	header_row = table[0][1]
	header = [cstr(c).strip().lower() for c in header_row]
	index = {COLUMNS[h]: i for i, h in enumerate(header) if h in COLUMNS}
	missing = [f for f in REQUIRED_COLUMNS if f not in index]
	if missing:
		labels = {v: k.title() for k, v in COLUMNS.items()}
		return (
			[],
			{},
			_error(
				"MISSING_COLUMNS",
				_("The file has no column {0}.").format(", ".join(labels[f] for f in missing)),
				_("Download the template for the column names."),
			),
		)
	if len(table) - 1 > MAX_IMPORT_ROWS:
		return [], {}, _error("TOO_MANY_ROWS", _("A file can have up to {0} rows.").format(MAX_IMPORT_ROWS))
	rows = []
	for n, raw in table[1:]:
		rows.append((n, {f: (raw[i] if i < len(raw) else None) for f, i in index.items()}))
	columns = {f: header_row[i] for f, i in index.items()}
	return rows, columns, None


# --- zones --------------------------------------------------------------------------------------------------------
def zone_list() -> dict:
	if not frappe.has_permission("Rate Zone", "read"):
		raise frappe.PermissionError(_("Not permitted to read rate zones"))
	rows = frappe.get_list(
		"Rate Zone",
		fields=["name", "zone_name", "states", "zip_prefixes", "description", "modified"],
		order_by="zone_name asc",
		limit_page_length=0,
	)
	return {
		"zones": [{**r, "modified": str(r.modified)} for r in rows],
		"can_edit": bool(frappe.has_permission("Rate Zone", "write")),
	}


def save_zone(name: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Add a zone (`name` empty) or change one: zone_name, states, zip_prefixes, description."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"zone": name,
		"modified": None,
		"preview": None,
		"errors": [],
	}
	allowed = {"zone_name", "states", "zip_prefixes", "description"}
	if set(values or {}) - allowed:
		result["errors"] = [
			_error("INVALID_FIELD", _("{0} can't be set here.").format(sorted(set(values) - allowed)[0]))
		]
		return result
	if name:
		if not frappe.db.exists("Rate Zone", name):
			raise frappe.DoesNotExistError(_("Zone {0} not found").format(name))
		if not frappe.has_permission("Rate Zone", "write", name):
			result["errors"] = [
				_error(
					"NOT_PERMITTED",
					_("You can't change rate zones."),
					_("Ask an Account Manager or a TMS Admin."),
				)
			]
			return result
		doc = frappe.get_doc("Rate Zone", name)
		if modified and get_datetime(modified) != get_datetime(doc.modified):
			result["errors"] = [_error("RECORD_CHANGED", _("Someone changed this zone since you opened it."))]
			return result
	else:
		if not frappe.has_permission("Rate Zone", "create"):
			result["errors"] = [
				_error(
					"NOT_PERMITTED",
					_("You can't change rate zones."),
					_("Ask an Account Manager or a TMS Admin."),
				)
			]
			return result
		doc = frappe.new_doc("Rate Zone")
	changes = []
	for field, value in (values or {}).items():
		if cstr(doc.get(field)) != cstr(value):
			changes.append(
				field_change("Rate Zone", doc.name if name else None, field, doc.get(field), value)
			)
			doc.set(field, value)
	if not changes:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	mark = realtime_mark()
	frappe.db.savepoint("vecto_rate_zone")
	try:
		doc.save()
	except frappe.ValidationError as e:
		rollback_quietly("vecto_rate_zone", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e))]
		return result
	if dry_run:
		rollback_quietly("vecto_rate_zone", mark)
	result.update(
		ok=True,
		zone=None if dry_run and not name else doc.name,
		modified=None if dry_run else cstr(doc.modified),
		preview=preview(changes=changes),
	)
	return result
