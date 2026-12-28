# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Quotes (brief 0041 part 2): a price for one load on a lane, with its sell and buy, fuel, charges and margin.

Totals: sell = linehaul sell + fuel + customer charges; buy = linehaul buy + fuel + carrier charges. Fuel is the
active FSC table's percent for the diesel price on the pickup date (today without one), refreshed on every save of a
Draft. Price sources (board 63): Contract (the customer's rate sheet through `rating.rate_lane`), the user's recent
loads on the lane, or entered by hand. Statuses are configurable over five fixed categories (ADR-0006); only a Draft
is edited, and the status, approval, sent, won and load fields change only through Vecto's actions.
"""

import math
from collections import Counter

import frappe
from frappe import _
from frappe.utils import add_days, cint, cstr, flt, get_datetime, getdate, nowdate

from vecto.services import charges, margin, rating, settings
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly

DOCTYPE = "Quote"
STATUS = "Quote Status"
CATEGORIES = ("Draft", "Sent", "Won", "Lost", "Expired")
OPEN = ("Draft", "Sent")
SOURCES = ("Contract", "Recent Loads", "Entered")
LANE_DAYS = 90
VALID_DAYS = 7  # a new quote's validity when Settings has none (TMS Settings quote_valid_days)
MONEY = 2

# What the quote form edits (a Draft only). Totals, fuel, the sheets that priced it, the status, approval, sent, won
# and the load are Vecto's.
EDIT_FIELDS = (
	"shipper",
	"contact",
	"origin",
	"destination",
	"equipment_type",
	"load_type",
	"pickup_date",
	"weight",
	"weight_uom",
	"pieces",
	"miles",
	"commodity",
	"carrier",
	"currency",
	"quoted_sell_rate",
	"quoted_buy_rate",
	"valid_until",
	"notes",
)
ROW_FIELDS = ("accessorial", "description", "quantity", "rate", "carrier_rate", "billable_to")
NUMBERS = ("weight", "miles", "quoted_sell_rate", "quoted_buy_rate")
COMPUTED = ("fuel_percent", "fsc_sell", "fsc_buy", "total_sell", "total_buy", "margin", "margin_pct")
# A plain save (Desk, REST, the generic tools) may change these per category; everything else is Vecto's.
PLAIN_EDITABLE = {
	"Draft": EDIT_FIELDS,
	"Sent": ("notes",),
	"Won": ("notes",),
	"Lost": ("notes",),
	"Expired": ("notes",),
}
FRAMEWORK = {"modified", "modified_by", "idx", "accessorials", "status"}
SORTS = {
	"quote_number": "quote_number",
	"status": "status",
	"shipper": "shipper",  # Group By Customer and Equipment sort by these first
	"equipment_type": "equipment_type",
	"pickup_date": "pickup_date",
	"total_sell": "total_sell",
	"total_buy": "total_buy",
	"margin": "margin",
	"margin_pct": "margin_pct",
	"valid_until": "valid_until",
	"creation": "creation",
}


class QuoteError(frappe.ValidationError):
	pass


# --- statuses -----------------------------------------------------------------------------------------------------
def category_of(status: str | None) -> str | None:
	return frappe.db.get_value(STATUS, status, "category") if status else None


def _locked_category(status: str | None) -> str | None:
	"""The status's category as committed now, under a shared lock on the status until this save ends: a Settings
	change of its category waits for the save, and the save for the change (QuoteStatus.validate)."""
	if not status:
		return None
	rows = frappe.db.sql(
		"select category from `tabQuote Status` where name = %s lock in share mode", (status,)
	)
	return rows[0][0] if rows else None


def default_status(category: str) -> str:
	"""The default active status of a category, else its first active one."""
	rows = frappe.get_all(
		STATUS,
		filters={"category": category, "is_active": 1},
		fields=["name", "is_default_for_category"],
		order_by="is_default_for_category desc, sequence asc, name asc",
		limit=1,
	)
	if not rows:
		raise QuoteError(_("No active Quote Status in category {0}.").format(_(category)))
	return rows[0].name


def statuses_in(categories) -> list[str]:
	return frappe.get_all(STATUS, filters={"category": ["in", list(categories)]}, pluck="name")


# --- totals -------------------------------------------------------------------------------------------------------
def fuel_percent(on_date=None) -> float | None:
	"""The fuel surcharge percent in force on a date; None without an active table or a price in it."""
	percent = rating.fuel_now(on_date).get("percent")
	return None if percent is None else flt(percent, 3)


def apply_totals(doc) -> None:
	"""Fuel on each linehaul, each charge's two sides, then the totals and the margin."""
	sell, buy = flt(doc.quoted_sell_rate, MONEY), flt(doc.quoted_buy_rate, MONEY)
	percent = flt(doc.fuel_percent)
	doc.fsc_sell = flt(sell * percent / 100, MONEY)
	doc.fsc_buy = flt(buy * percent / 100, MONEY)
	extra_sell = extra_buy = 0.0
	for row in doc.get("accessorials") or []:
		charges.normalise(row)
		row.total, row.carrier_total = charges.amounts(row)
		extra_sell += flt(row.total, MONEY)
		extra_buy += flt(row.carrier_total, MONEY)
	doc.total_sell = flt(sell + doc.fsc_sell + extra_sell, MONEY)
	doc.total_buy = flt(buy + doc.fsc_buy + extra_buy, MONEY)
	doc.margin = flt(doc.total_sell - doc.total_buy, MONEY)
	doc.margin_pct = flt(doc.margin / doc.total_sell * 100, 2) if doc.total_sell else 0


def default_weight_uom() -> str | None:
	"""The unit a weight sent without one is in: the same for a price lookup and a save."""
	return frappe.db.get_single_value("TMS Settings", "default_weight_uom") or None


# --- validate (every save) ----------------------------------------------------------------------------------------
def validate_quote(doc) -> None:
	"""Quote validate: the rules hold for every save, also from Desk, REST and the generic tools."""
	before = None if doc.is_new() else doc.get_doc_before_save()
	doc.status = doc.status or default_status("Draft")
	moved_to = _locked_category(doc.status)  # locked first: the checks below read it as committed now
	if not moved_to:
		frappe.throw(_("Quote Status {0} not found.").format(doc.status), QuoteError)
	if doc.flags.vecto_category and moved_to != doc.flags.vecto_category:
		frappe.throw(
			_("{0} was moved to category {1} in Settings just now. Try again.").format(doc.status, moved_to),
			QuoteError,
		)
	if before and not doc.flags.vecto_quote:
		check_plain_edit(doc, before, moved_to)
	if doc.is_new() and not doc.flags.vecto_quote:
		reset_plain_insert(doc, moved_to)
	if not doc.currency:
		from vecto.services.rate_sheet import company_currency

		doc.currency = company_currency()
	if not doc.currency:
		frappe.throw(_("Pick the quote's currency: the company has none set."), QuoteError)
	if doc.is_new() and not doc.valid_until:
		doc.valid_until = add_days(nowdate(), settings.int_setting("quote_valid_days", VALID_DAYS))
	if doc.origin and doc.origin == doc.destination:
		frappe.throw(_("The origin and destination are the same facility."), QuoteError)
	for field in NUMBERS:
		if flt(doc.get(field)) < 0:
			frappe.throw(_("{0} is 0 or more.").format(_(doc.meta.get_label(field))), QuoteError)
	if cint(doc.pieces) < 0:
		frappe.throw(_("Pieces is 0 or more."), QuoteError)
	_check_rows(doc, before)
	if doc.weight and not doc.weight_uom:
		doc.weight_uom = default_weight_uom()
		if not doc.weight_uom:
			frappe.throw(_("Pick the weight unit."), QuoteError)
	category = moved_to
	if category == "Draft":
		# A draft prices at today's fuel: the percent for its pickup date is read again on every save.
		doc.fuel_percent = fuel_percent(doc.pickup_date)
		_check_contract(doc)
	elif before and category_of(before.status) != "Draft":
		doc.fuel_percent = before.fuel_percent  # sent or decided: the figures the customer saw stay
	# Leaving Draft (Send, Mark Lost): the fuel the action priced at, read fresh by _reprice, is the one kept.
	apply_totals(doc)
	if before and category_of(before.status) == "Draft":  # a Draft, or one leaving Draft (Send)
		_follow_the_price(doc, before)


LANE_FIELDS = ("origin", "destination", "equipment_type", "currency")


def _follow_the_price(doc, before) -> None:
	"""A Draft's lane changed under a Recent Loads price: the rates are the user's own now. Its price changed after an
	approval was asked for or given: the approval is for other totals, so it goes (board 64)."""
	if doc.price_source == "Recent Loads" and not doc.flags.vecto_recent:
		if any(cstr(doc.get(f)) != cstr(before.get(f)) for f in LANE_FIELDS):
			doc.price_source = "Entered"
	if doc.approval and (not _approved_for(doc) or cstr(doc.currency) != cstr(before.currency)):
		doc.approval = doc.approved_by = doc.approval_note = None
		doc.approved_sell = doc.approved_buy = None


def _approved_for(doc) -> bool:
	"""The approval (asked for or given) is for these exact totals."""
	return flt(doc.approved_sell, MONEY) == flt(doc.total_sell, MONEY) and flt(
		doc.approved_buy, MONEY
	) == flt(doc.total_buy, MONEY)


def _check_rows(doc, before=None) -> None:
	codes = {
		r.name: r
		for r in frappe.get_list(  # a code this user can't read is refused like a missing one
			"Accessorial",
			filters={"name": ["in", [r.accessorial for r in doc.get("accessorials") or [] if r.accessorial]]},
			fields=["name", "accessorial_name", "is_active"],
			limit_page_length=0,
		)
	}
	# Each charge the quote already had may stay once: a copy of a retired one is an addition.
	kept = Counter(_rows_signature(before.get("accessorials") if before else []))
	for row in doc.get("accessorials") or []:
		code = codes.get(row.accessorial)
		if not code:
			frappe.throw(_("Row {0}: pick the charge code.").format(row.idx), QuoteError)
		signature = _rows_signature([row])[0]
		if not code.is_active and kept[signature] > 0:
			kept[signature] -= 1
		elif not code.is_active:
			# A retired code isn't added or changed; a charge the quote already had stays as it was.
			frappe.throw(
				_("Row {0}: {1} is no longer in use. Pick another charge code.").format(
					row.idx, code.accessorial_name
				),
				QuoteError,
			)
		row.description = cstr(row.description).strip() or code.accessorial_name
		# Checked as stored: a quantity that rounds to 0 would bill as 1 (charges.side_amount).
		if row.quantity is None or flt(row.quantity, 3) <= 0:
			frappe.throw(_("Row {0}: the quantity is more than 0.").format(row.idx), QuoteError)
		if flt(row.rate) < 0 or flt(row.carrier_rate) < 0:
			frappe.throw(_("Row {0}: rates are 0 or more.").format(row.idx), QuoteError)
		# Stored as compared (_rows_signature) and as priced: a fraction of a cent can't change a total unseen.
		row.quantity = flt(row.quantity, 3)
		row.rate, row.carrier_rate = flt(row.rate, MONEY), flt(row.carrier_rate, MONEY)
		row.billable_to = row.billable_to or "Both"


def _rows_signature(rows) -> list:
	return [
		(
			cstr(r.get("accessorial")),
			cstr(r.get("description")),
			flt(r.get("quantity"), 3),
			flt(r.get("rate"), MONEY),
			flt(r.get("carrier_rate"), MONEY),
			cstr(r.get("billable_to")),
		)
		for r in rows or []
	]


def check_plain_edit(doc, before, moved_to: str | None) -> None:
	"""A saved quote changed without Vecto's actions: a Draft's lane, freight, rates and charges may change, any quote's
	notes; the status only to another status of the same category. Anything else is refused, naming the fields."""
	category = category_of(before.status)
	allowed = set(PLAIN_EDITABLE.get(category, ())) | FRAMEWORK
	refused = [
		f.fieldname
		for f in doc.meta.fields
		if f.fieldname not in allowed
		and f.fieldname not in COMPUTED  # worked out again below
		and f.fieldtype not in ("Section Break", "Column Break", "Tab Break", "Table")
		and cstr(doc.get(f.fieldname)) != cstr(before.get(f.fieldname))
		and not (
			f.fieldtype == "Currency" and flt(doc.get(f.fieldname), 2) == flt(before.get(f.fieldname), 2)
		)
	]
	if moved_to != category:
		refused.append("status")
	if category != "Draft" and _rows_signature(doc.get("accessorials")) != _rows_signature(
		before.get("accessorials")
	):
		refused.append("accessorials")
	if refused:
		labels = ", ".join(dict.fromkeys(_(doc.meta.get_label(f)) for f in refused))
		frappe.throw(
			_("{0} is {1}: {2} can't be changed here. Use the quote's actions in Vecto.").format(
				doc.quote_number, before.status, labels
			),
			QuoteError,
		)
	if category == "Draft" and (
		flt(doc.quoted_sell_rate, 2) != flt(before.quoted_sell_rate, 2)
		or flt(doc.quoted_buy_rate, 2) != flt(before.quoted_buy_rate, 2)
	):
		# Rates typed outside Vecto are no longer the source's: they are entered.
		doc.price_source, doc.rate_sheet_sell, doc.rate_sheet_buy = "Entered", None, None


def reset_plain_insert(doc, category: str | None) -> None:
	"""A quote inserted without Vecto's Save (Desk, REST, the generic tools) is a Draft priced by hand: approval, sent,
	won and the load come from the actions, and the sheets that priced it from the Contract source."""
	if category != "Draft":
		frappe.throw(_("A new quote starts as a Draft; Send and Mark Won move it in Vecto."), QuoteError)
	for field in (
		"approval",
		"approved_by",
		"approval_note",
		"approved_sell",
		"approved_buy",
		"sent_on",
		"won_on",
		"lost_reason",
		"load_order",
		"rate_sheet_sell",
		"rate_sheet_buy",
	):
		doc.set(field, None)
	doc.price_source = "Entered"


# --- reads --------------------------------------------------------------------------------------------------------
def _places(names) -> dict:
	"""{TMS Location: "City, ST"} for the facilities named, in one query."""
	names = [n for n in set(names) if n]
	if not names:
		return {}
	rows = frappe.get_list(  # only facilities this user may read
		"TMS Location",
		filters={"name": ["in", names]},
		fields=["name", "location_name", "city", "state"],
		limit_page_length=0,
	)
	return {
		r.name: ", ".join(p for p in (r.city, cstr(r.state).upper()) if p) or r.location_name for r in rows
	}


def _titles(doctype: str, field: str, names) -> dict:
	names = [n for n in set(names) if n]
	if not names:
		return {}
	# Only the records this user may read (user permissions apply): a quote doesn't reveal a hidden one's name.
	return dict(
		frappe.get_list(
			doctype,
			filters={"name": ["in", names]},
			fields=["name", field],
			as_list=True,
			limit_page_length=0,
		)
	)


def _status_info(names) -> dict:
	names = [n for n in set(names) if n]
	if not names:
		return {}
	return {
		r.name: r
		for r in frappe.get_all(STATUS, filters={"name": ["in", names]}, fields=["name", "category", "color"])
	}


def quote_url(number: str | None) -> str | None:
	from urllib.parse import quote as encode

	return f"/vecto/quotes/{encode(number, safe='')}" if number else None


def search(
	*,
	query: str | None = None,
	status: str | None = None,
	shipper: str | None = None,
	view: str | None = None,
	sort: list | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""Quotes this user may read: {items, total, next_cursor, has_more, can_create}. `view` "open" keeps Draft and
	Sent quotes; `sort` is [{field, dir}] over SORTS, the default newest first."""
	if not frappe.has_permission(DOCTYPE, "read"):
		raise frappe.PermissionError(_("Not permitted to read quotes"))
	filters = {}
	if status:
		filters["status"] = status
	if shipper:
		filters["shipper"] = shipper
	if view == "open":
		keep = statuses_in(OPEN)
		if status:
			keep = [status] if status in keep else []  # an open view of a closed status is empty
		filters["status"] = ["in", keep or [""]]
	or_filters = None
	text = cstr(query).strip()
	if text:
		like = f"%{text}%"
		or_filters = {"quote_number": ["like", like]}
		shippers = frappe.get_list(
			"Shipper", filters={"shipper_name": ["like", like]}, pluck="name", limit_page_length=0
		)
		if shippers:
			or_filters["shipper"] = ["in", shippers]
	order = []
	for s in sort or []:
		field = SORTS.get(cstr((s or {}).get("field")))
		if not field:
			raise frappe.ValidationError(_("Can't sort quotes by {0}").format(cstr((s or {}).get("field"))))
		order.append(f"`tab{DOCTYPE}`.`{field}` {'asc' if cstr(s.get('dir')).lower() == 'asc' else 'desc'}")
	order.append(f"`tab{DOCTYPE}`.`creation` desc")
	total = cint(
		(
			frappe.get_list(
				DOCTYPE, filters=filters, or_filters=or_filters, fields=[{"COUNT": "name", "as": "total"}]
			)
			or [{}]
		)[0].get("total")
	)
	start = cint(cursor) if cursor else 0
	size = max(1, min(cint(limit) or 30, 50))
	rows = frappe.get_list(
		DOCTYPE,
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name",
			"quote_number",
			"status",
			"shipper",
			"origin",
			"destination",
			"equipment_type",
			"load_type",
			"pickup_date",
			"valid_until",
			"currency",
			"total_sell",
			"total_buy",
			"margin",
			"margin_pct",
			"load_order",
		],
		order_by=", ".join(order),
		limit_start=start,
		limit_page_length=size,
	)
	items = _items(rows)
	more = start + len(items) < total
	return {
		"items": items,
		"total": total,
		"next_cursor": str(start + len(items)) if more else None,
		"has_more": more,
		"can_create": bool(frappe.has_permission(DOCTYPE, "create")),
	}


def _items(rows) -> list[dict]:
	places = _places([r.origin for r in rows] + [r.destination for r in rows])
	shippers = _titles("Shipper", "shipper_name", [r.shipper for r in rows])
	equipment = _titles("Equipment Type", "equipment_name", [r.equipment_type for r in rows])
	info = _status_info([r.status for r in rows])
	bounds = margin.limits()
	out = []
	for r in rows:
		s = info.get(r.status) or {}
		out.append(
			{
				"name": r.name,
				"quote_number": r.quote_number,
				"status": r.status,
				"status_category": s.get("category"),
				"status_color": s.get("color"),
				"shipper": r.shipper,
				"shipper_title": shippers.get(r.shipper) or r.shipper,
				"origin": r.origin,
				"destination": r.destination,
				"lane": " → ".join(p for p in (places.get(r.origin), places.get(r.destination)) if p) or None,
				"equipment_type": r.equipment_type,
				"equipment_title": equipment.get(r.equipment_type) or r.equipment_type,
				"load_type": r.load_type,
				"pickup_date": str(r.pickup_date) if r.pickup_date else None,
				"valid_until": str(r.valid_until) if r.valid_until else None,
				"currency": r.currency,
				"total_sell": flt(r.total_sell, MONEY),
				"total_buy": flt(r.total_buy, MONEY),
				"margin": flt(r.margin, MONEY),
				"margin_pct": flt(r.margin_pct, 2),
				"band": margin.band(r.margin, r.total_sell, bounds),
				"load_order": r.load_order,
				"url": quote_url(r.quote_number),
			}
		)
	return out


def resolve(ref: str) -> str | None:
	"""A quote's name from its name or its number."""
	if not ref:
		return None
	if frappe.db.exists(DOCTYPE, ref):
		return ref
	return frappe.db.get_value(DOCTYPE, {"quote_number": ref}, "name")


def get(ref: str) -> dict:
	"""One quote: its fields with titles, charges, status category, the margin band against the minimum and target,
	the lane's last 90 days and whether this user may edit it."""
	name = resolve(ref)
	if not name:
		raise frappe.DoesNotExistError(_("Quote {0} not found").format(ref))
	if not frappe.has_permission(DOCTYPE, "read", name):
		raise frappe.PermissionError(_("Not permitted to read quote {0}").format(ref))
	return shape(frappe.get_doc(DOCTYPE, name))


def shape(doc) -> dict:
	places = _places([doc.origin, doc.destination])
	status = _status_info([doc.status]).get(doc.status) or {}
	low, good = margin.limits()
	category = status.get("category")
	codes = _titles("Accessorial", "accessorial_name", [r.accessorial for r in doc.get("accessorials") or []])
	out = {f: doc.get(f) for f in EDIT_FIELDS}
	for f in ("pickup_date", "valid_until"):
		out[f] = str(out[f]) if out[f] else None
	out.update(
		{
			"name": doc.name,
			"quote_number": doc.quote_number,
			"status": doc.status,
			"status_category": category,
			"status_color": status.get("color"),
			"shipper_title": _titles("Shipper", "shipper_name", [doc.shipper]).get(doc.shipper),
			"origin_title": places.get(doc.origin),
			"destination_title": places.get(doc.destination),
			"equipment_title": _titles("Equipment Type", "equipment_name", [doc.equipment_type]).get(
				doc.equipment_type
			),
			"carrier_title": _titles("Carrier", "carrier_name", [doc.carrier]).get(doc.carrier),
			"contact_title": _titles("Contact", "full_name", [doc.contact]).get(doc.contact),
			"price_source": doc.price_source,
			"rate_sheet_sell": doc.rate_sheet_sell,
			"rate_sheet_buy": doc.rate_sheet_buy,
			"fuel_percent": None if doc.fuel_percent is None else flt(doc.fuel_percent, 3),
			"accessorials": [
				{
					"name": r.name,
					"idx": r.idx,
					**{f: r.get(f) for f in ROW_FIELDS},
					"accessorial_title": codes.get(r.accessorial) or r.accessorial,
					"total": flt(r.total, MONEY),
					"carrier_total": flt(r.carrier_total, MONEY),
				}
				for r in doc.get("accessorials") or []
			],
			**{
				f: flt(doc.get(f), MONEY)
				for f in ("fsc_sell", "fsc_buy", "total_sell", "total_buy", "margin")
			},
			"margin_pct": flt(doc.margin_pct, 2),
			"band": margin.band(doc.margin, doc.total_sell, (low, good)),
			"minimum_pct": low,
			"target_pct": good,
			"below_minimum": margin.band(doc.margin, doc.total_sell, (low, good))
			== "low",  # as below_minimum()
			"approval": doc.approval or None,
			"approved_by": doc.approved_by,
			"approval_note": doc.approval_note,
			"approved_sell": None if doc.approved_sell is None else flt(doc.approved_sell, MONEY),
			"approved_buy": None if doc.approved_buy is None else flt(doc.approved_buy, MONEY),
			"sent_on": str(doc.sent_on) if doc.sent_on else None,
			"won_on": str(doc.won_on) if doc.won_on else None,
			"lost_reason": doc.lost_reason,
			"load_order": doc.load_order,
			"load_number": _titles("Load Order", "load_number", [doc.load_order]).get(doc.load_order),
			"modified": str(doc.modified),
			"can_edit": category == "Draft" and bool(frappe.has_permission(DOCTYPE, "write", doc.name)),
			"actions": actions(doc, category),
			"url": quote_url(doc.quote_number),
			"lane_history": lane_history(doc.origin, doc.destination, exclude=doc.name),
		}
	)
	return out


def lane_history(origin: str | None, destination: str | None, *, exclude: str | None = None) -> dict:
	"""Board 63's "This Lane, Last 90 Days": the readable quotes on this lane made in the last 90 days, how many were
	won, and their average sell, buy and margin percent."""
	out = {"days": LANE_DAYS, "quotes": 0, "won": 0, "won_pct": None, "avg_sell": None, "avg_buy": None}
	out["avg_margin_pct"] = None
	if not (origin and destination):
		return out
	filters = {
		"origin": origin,
		"destination": destination,
		"creation": [">=", add_days(nowdate(), -LANE_DAYS)],
	}
	if exclude:
		filters["name"] = ["!=", exclude]
	rows = frappe.get_list(
		DOCTYPE,
		filters=filters,
		fields=["status", "total_sell", "total_buy", "margin_pct", "currency"],
		limit_page_length=0,
	)
	if not rows:
		return out
	won = set(statuses_in(("Won",)))
	priced = [r for r in rows if flt(r.total_sell) > 0]
	out["quotes"] = len(rows)
	out["won"] = sum(1 for r in rows if r.status in won)
	out["won_pct"] = flt(out["won"] / len(rows) * 100, 1)
	if priced and len({r.currency for r in priced}) == 1:  # averages only in one currency
		out["currency"] = priced[0].currency
		out["avg_sell"] = flt(sum(flt(r.total_sell) for r in priced) / len(priced), MONEY)
		out["avg_buy"] = flt(sum(flt(r.total_buy) for r in priced) / len(priced), MONEY)
		out["avg_margin_pct"] = flt(sum(flt(r.margin_pct) for r in priced) / len(priced), 1)
	return out


# --- price sources ------------------------------------------------------------------------------------------------
def price_sources(values: dict) -> dict:
	"""Board 63's Price Sources for a lane (saved or not): Contract from the customer's rate sheet, the recent loads on
	the lane, and the two sources Vecto doesn't have yet. {fuel, sources: [{source, available, sell, buy, title,
	detail, sheet, reason}]}. Rates are linehaul; fuel and charges are added by the quote."""
	if not frappe.has_permission(DOCTYPE, "read"):
		raise frappe.PermissionError(_("Not permitted to read quotes"))
	values = dict(values or {})
	if values.get("weight") and not values.get("weight_uom"):
		values["weight_uom"] = default_weight_uom()
	currency = values.get("currency") or _default_currency()
	fuel = rating.fuel_now(values.get("pickup_date"))
	return {
		"fuel": {
			"percent": fuel.get("percent"),
			"table_name": fuel.get("table_name"),
			"price": fuel.get("price"),
			"price_date": str(fuel["price_date"]) if fuel.get("price_date") else None,
			"reason": fuel.get("reason"),
		},
		"sources": [
			_contract(values, currency),
			_recent_loads(values, currency),
			{
				"source": "Carrier Quote",
				"available": False,
				"title": _("Carrier quote"),
				"reason": _("Reading carrier prices from email isn't available yet."),
			},
			{
				"source": "Market Rate",
				"available": False,
				"title": _("Market rate"),
				"reason": _("Needs a market data provider (planned)."),
			},
		],
	}


def _default_currency() -> str | None:
	from vecto.services.rate_sheet import company_currency

	return company_currency()


def _contract(values: dict, currency: str | None) -> dict:
	out = {"source": "Contract", "available": False, "title": _("Contract"), "sell": None, "buy": None}
	out.update(sheet=None, detail=None, reason=None)
	if not (values.get("origin") and values.get("destination")):
		out["reason"] = _("Pick the origin and destination.")
		return out
	lane = rating.rate_lane(
		rating.lane_end(values.get("origin")),
		rating.lane_end(values.get("destination")),
		equipment_type=values.get("equipment_type"),
		mode=values.get("load_type") or "FTL",
		miles=values.get("miles"),
		weight=values.get("weight"),
		weight_uom=values.get("weight_uom"),
		shipper=values.get("shipper"),
		carrier=values.get("carrier"),
		on_date=values.get("pickup_date"),
		currency=currency,
	)
	buy = lane.get("buy")
	if buy:  # a carrier named: its sheet prices the buy side
		out["buy_sheet"] = (
			{
				"name": buy["sheet"].name,
				"rate_sheet_number": buy["sheet"].rate_sheet_number,
				"rate_sheet_name": buy["sheet"].rate_sheet_name,
			}
			if buy.get("sheet")
			else None
		)
		out["buy"] = buy["linehaul"] if buy.get("matched") else None
		out["buy_reason"] = None if buy.get("matched") else buy.get("reason")
	side = lane["sell"]
	sheet = side.get("sheet")
	if sheet:
		out["sheet"] = {
			"name": sheet.name,
			"rate_sheet_number": sheet.rate_sheet_number,
			"rate_sheet_name": sheet.rate_sheet_name,
		}
		out["title"] = _("Contract · Rate Sheet {0} {1}").format(
			sheet.rate_sheet_number, sheet.rate_sheet_name
		)
	if not side.get("matched"):
		out["reason"] = side.get("reason")
		out["needs"] = side.get("needs")
		return out
	line = side["line"]
	out.update(available=True, sell=side["linehaul"])
	out["detail"] = _("Matched line {0}: {1}, {2}.").format(line["idx"], line["lane"], _(line["rate_unit"]))
	return out


def _recent_loads(values: dict, currency: str | None) -> dict:
	"""The user's loads on this lane in the last 90 days, by the same facilities, else the same state pair, with the
	same equipment: how many and their average linehaul each side."""
	out = {"source": "Recent Loads", "available": False, "title": _("Your recent loads on this lane")}
	out.update(sell=None, buy=None, detail=None, reason=None, loads=0, match=None)
	origin, destination = values.get("origin"), values.get("destination")
	if not (origin and destination):
		out["reason"] = _("Pick the origin and destination.")
		return out
	if not values.get("equipment_type"):  # loads of other equipment price differently
		out["reason"] = _("Pick the equipment.")
		return out
	base = {
		"pickup_date": ["between", [add_days(nowdate(), -LANE_DAYS), nowdate()]],
		"currency": currency,
		"equipment_type": values["equipment_type"],
	}
	live = frappe.get_all(
		"Load Status", filters={"category": ["not in", ["Draft", "Cancelled"]]}, pluck="name"
	)
	base["status"] = ["in", live or [""]]
	rows = _loads({**base, "origin": origin, "destination": destination})
	out["match"] = "facility"
	if not rows:
		states = frappe.get_all(
			"TMS Location", filters={"name": ["in", [origin, destination]]}, fields=["name", "state"]
		)
		state = {r.name: cstr(r.state).strip().upper() for r in states}
		if state.get(origin) and state.get(destination):
			rows = _loads(
				{
					**base,
					"origin": ["in", _in_state(state[origin])],
					"destination": ["in", _in_state(state[destination])],
				}
			)
			out["match"] = "state"
	if not rows:
		out["reason"] = _("No loads on this lane in the last {0} days.").format(LANE_DAYS)
		out["match"] = None
		return out
	sells = [flt(r.sell_rate) for r in rows if flt(r.sell_rate) > 0]
	buys = [flt(r.buy_rate) for r in rows if flt(r.buy_rate) > 0]
	out.update(
		available=bool(sells or buys),
		loads=len(rows),
		sell=flt(sum(sells) / len(sells), MONEY) if sells else None,
		buy=flt(sum(buys) / len(buys), MONEY) if buys else None,
	)
	facility = out["match"] == "facility"
	if len(rows) == 1:
		out["detail"] = _("1 load between these facilities") if facility else _("1 load between these states")
	else:
		out["detail"] = (
			_("{0} loads between these facilities") if facility else _("{0} loads between these states")
		).format(len(rows))
	return out


def _loads(filters: dict) -> list:
	return frappe.get_list(
		"Load Order", filters=filters, fields=["sell_rate", "buy_rate"], limit_page_length=0
	)


def _in_state(state: str) -> list[str]:
	return frappe.get_all("TMS Location", filters={"state": state}, pluck="name") or [""]


# --- save ---------------------------------------------------------------------------------------------------------
def _result(dry_run: bool) -> dict:
	return {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"preview": None,
		"errors": [],
		"quote": None,
	}


def money(value) -> float | None:
	"""An amount as sent, or None when it isn't a finite number (flt would read it as 0)."""
	if isinstance(value, bool):
		return None
	try:
		amount = float(value)
	except TypeError, ValueError:
		return None
	return amount if math.isfinite(amount) else None


def save(name: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Create a quote (`name` empty) or edit a Draft, preview first. `values` holds EDIT_FIELDS, `price_source`
	(Contract, Recent Loads, Entered) and `accessorials` (every charge row: accessorial, description, quantity, rate,
	carrier_rate, billable_to; a rate left out takes the charge code's default)."""
	result = _result(dry_run)
	values = dict(values or {})
	if name:
		ref = resolve(name)
		if not ref:
			result["errors"] = [_error("NOT_FOUND", _("Quote {0} not found.").format(name))]
			return result
		if not frappe.has_permission(DOCTYPE, "write", ref):
			result["errors"] = [_error("NOT_PERMITTED", _("You can't change quote {0}.").format(name))]
			return result
		doc = frappe.get_doc(DOCTYPE, ref, for_update=True)
		if modified and get_datetime(modified) != get_datetime(doc.modified):
			result["errors"] = [
				_error(
					"RECORD_CHANGED",
					_("Someone changed {0} since you opened it.").format(doc.quote_number),
					_("Reload the quote and make your change again."),
				)
			]
			return result
		if category_of(doc.status) != "Draft":
			result["errors"] = [
				_error(
					"NOT_EDITABLE",
					_("{0} is {1}: only a Draft quote is edited.").format(doc.quote_number, doc.status),
				)
			]
			return result
	else:
		if not frappe.has_permission(DOCTYPE, "create"):
			result["errors"] = [_error("NOT_PERMITTED", _("You can't create quotes."))]
			return result
		doc = frappe.new_doc(DOCTYPE)
	errors = _check_values(values)
	if errors:
		result["errors"] = errors
		return result
	tracked = (*EDIT_FIELDS, "price_source", "rate_sheet_sell", "rate_sheet_buy")
	old = {f: doc.get(f) for f in (*tracked, "fuel_percent", "total_sell", "total_buy", "margin")}
	old_rows = _rows_signature(doc.get("accessorials"))
	for field in EDIT_FIELDS:
		if field in values:
			value = values[field]
			doc.set(field, None if value == "" else value)
	if "price_source" in values:
		doc.price_source = values["price_source"] or "Entered"
	elif doc.is_new() or any(
		f in values and flt(old[f], MONEY) != flt(doc.get(f), MONEY)
		for f in ("quoted_sell_rate", "quoted_buy_rate")
	):
		doc.price_source = "Entered"  # rates typed without naming a source are entered
	if "accessorials" in values:
		doc.set("accessorials", [])
		for row in values["accessorials"] or []:
			doc.append("accessorials", {f: row.get(f) for f in ROW_FIELDS})
		_fill_code_rates(doc)
	doc.flags.vecto_contract = doc.price_source == "Contract" and values.get("price_source") == "Contract"
	doc.flags.vecto_recent = values.get("price_source") == "Recent Loads"  # picked again for the new lane
	doc.flags.vecto_quote = True
	mark = realtime_mark()
	frappe.db.savepoint("vecto_quote_save")
	try:
		doc.save() if not doc.is_new() else doc.insert()
	except frappe.PermissionError:  # a linked record the user may not use (user permissions)
		rollback_quietly("vecto_quote_save", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("NOT_PERMITTED", _("This quote links a record you can't use."))]
		return result
	except (frappe.ValidationError, frappe.LinkValidationError) as e:
		rollback_quietly("vecto_quote_save", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The quote couldn't be saved."))]
		return result
	changes = [
		field_change(DOCTYPE, doc.name if name else None, f, old[f], doc.get(f))
		for f in tracked
		if cstr(old[f]) != cstr(doc.get(f))
		and not (f in NUMBERS and old[f] is not None and flt(old[f], 3) == flt(doc.get(f), 3))
	]
	for f in ("fuel_percent", "total_sell", "total_buy"):  # repriced by fuel alone still saves
		if name and flt(old[f], 3) != flt(doc.get(f), 3) and not any(c["field"] == f for c in changes):
			changes.append(field_change(DOCTYPE, doc.name, f, old[f], doc.get(f)))
	if _rows_signature(doc.get("accessorials")) != old_rows:
		changes.append(
			field_change(
				DOCTYPE,
				doc.name if name else None,
				"accessorials",
				len(old_rows),
				len(doc.get("accessorials") or []),
			)
		)
	if name and not changes:
		rollback_quietly("vecto_quote_save", mark)
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	same_currency = not name or cstr(old["currency"]) == cstr(doc.currency)
	money_change = (
		None
		if not same_currency
		else {
			"currency": doc.currency,
			"sell_delta": flt(flt(doc.total_sell) - flt(old["total_sell"]), MONEY),
			"buy_delta": flt(flt(doc.total_buy) - flt(old["total_buy"]), MONEY),
			"margin_delta": flt(flt(doc.margin) - flt(old["margin"]), MONEY),
		}
	)
	result.update(ok=True, preview=preview(changes=changes, money=money_change), quote=shape(doc))
	if dry_run:
		rollback_quietly("vecto_quote_save", mark)
		if not name:
			result["quote"]["name"] = result["quote"]["quote_number"] = result["quote"]["url"] = None
	return result


def _check_values(values: dict) -> list[dict]:
	errors = []
	unknown = sorted(set(values) - set(EDIT_FIELDS) - {"price_source", "accessorials"})
	if unknown:
		errors.append(
			_error("INVALID_FIELD", _("{0} can't be set here.").format(unknown[0]), field=unknown[0])
		)
	source = values.get("price_source")
	if source not in (None, "", *SOURCES):
		errors.append(
			_error(
				"INVALID_VALUE",
				_("The price source is Contract, Recent Loads or Entered."),
				field="price_source",
			)
		)
	for field in NUMBERS:
		value = values.get(field)
		if value not in (None, "") and (money(value) is None or money(value) < 0):
			errors.append(
				_error("INVALID_VALUE", _("{0} is a number, 0 or more.").format(field), field=field)
			)
	pieces = values.get("pieces")
	if pieces not in (None, "") and (
		money(pieces) is None or money(pieces) < 0 or money(pieces) != int(money(pieces))
	):
		errors.append(_error("INVALID_VALUE", _("pieces is a whole number, 0 or more."), field="pieces"))
	for field in ("pickup_date", "valid_until"):
		value = values.get(field)
		if value not in (None, ""):
			try:
				parsed = getdate(value)  # None for a sentinel such as 0000-00-00
			except Exception:
				parsed = None
			if not parsed:
				errors.append(_error("INVALID_DATE", _("{0} isn't a date.").format(value), field=field))
	rows = values.get("accessorials")
	if rows is not None and not isinstance(rows, list):
		errors.append(_error("INVALID_VALUE", _("accessorials is a list of charges."), field="accessorials"))
	for i, row in enumerate(rows if isinstance(rows, list) else [], start=1):
		if not isinstance(row, dict) or not row.get("accessorial"):
			errors.append(
				_error("REQUIRED", _("Row {0}: pick the charge code.").format(i), field="accessorials")
			)
			continue
		for field in ("quantity", "rate", "carrier_rate"):
			value = row.get(field)
			if value not in (None, "") and (money(value) is None or money(value) < 0):
				errors.append(
					_error(
						"INVALID_VALUE",
						_("Row {0}: {1} is 0 or more.").format(i, field),
						field="accessorials",
					)
				)
		if row.get("billable_to") not in (None, "", "Customer", "Carrier", "Both"):
			errors.append(
				_error(
					"INVALID_VALUE",
					_("Row {0}: billable to is Customer, Carrier or Both.").format(i),
					field="accessorials",
				)
			)
	return errors


def _fill_code_rates(doc) -> None:
	"""A charge row sent without a rate takes its code's: a flat or per-unit amount, or a Percent of Linehaul code's
	percent of that side's linehaul, as an amount."""
	codes = {
		r.name: r
		for r in frappe.get_list(  # only codes this user may read: a hidden code's rates aren't shown
			"Accessorial",
			filters={"name": ["in", [r.accessorial for r in doc.accessorials if r.accessorial]]},
			fields=["name", "charge_type", "default_amount", "default_carrier_amount", "billable_to"],
			limit_page_length=0,
		)
	}
	for row in doc.accessorials:
		code = codes.get(row.accessorial)
		if not code:
			continue
		row.billable_to = row.billable_to or code.billable_to or "Both"
		if row.quantity in (None, ""):
			row.quantity = 1
		percent = code.charge_type == "Percent of Linehaul"
		if row.rate in (None, ""):
			row.rate = (
				flt(flt(doc.quoted_sell_rate) * flt(code.default_amount) / 100, MONEY)
				if percent
				else flt(code.default_amount, MONEY)
			)
		if row.carrier_rate in (None, ""):
			carrier = charges.code_carrier_amount(code)
			row.carrier_rate = (
				flt(flt(doc.quoted_buy_rate) * flt(carrier) / 100, MONEY) if percent else flt(carrier, MONEY)
			)


def _check_contract(doc) -> None:
	"""A Draft's Contract price is the customer's sheet pricing this lane now at this linehaul sell; the sheet is
	recorded. Asked for and not so, Save is refused with the contract's price; a lane or rate changed since (a plain
	save) makes the price Entered. Other sources have no sheet."""
	doc.rate_sheet_sell = doc.rate_sheet_buy = None
	if doc.price_source != "Contract":
		return
	contract = _contract(doc.as_dict(), doc.currency)
	if contract.get("available") and flt(contract["sell"], MONEY) == flt(doc.quoted_sell_rate, MONEY):
		doc.rate_sheet_sell = contract["sheet"]["name"]
		# The carrier's sheet when its price is the buy; a buy typed over it is the user's own.
		if contract.get("buy") is not None and flt(contract["buy"], MONEY) == flt(doc.quoted_buy_rate, MONEY):
			doc.rate_sheet_buy = contract["buy_sheet"]["name"]
		return
	if doc.flags.vecto_contract:
		frappe.throw(
			_("The contract prices this lane at {0}.").format(contract["sell"])
			if contract.get("available")
			else contract.get("reason") or _("No contract prices this lane."),
			QuoteError,
		)
	doc.price_source = "Entered"


# --- actions: send, approval, won and lost, the load, expiry (brief 0041 part 2b) -----------------------------------
APPROVER_ROLES = {"TMS Admin", "System Manager"}
PRINT_FORMAT = "Quote"


def actions(doc, category: str | None = None) -> list[str]:
	"""The actions this user can start on the quote now, by its category, approval and their permissions: the ones
	the screen offers. A Draft is judged at today's fuel, as the approval actions price it (`_reprice`), on a copy, so
	the quote shown keeps its saved totals. Each action checks again, with the rest, when it runs."""
	category = category or category_of(doc.status)
	write = bool(frappe.has_permission(DOCTYPE, "write", doc.name))
	priced = doc
	if category == "Draft":
		priced = frappe.get_doc(doc.as_dict())  # a copy: repricing it saves and changes nothing
		_reprice(priced)
	low = category in OPEN and below_minimum(priced)  # a resend is gated too: the minimum may have risen
	current = doc.approval in ("Pending", "Approved") and _approved_for(priced)  # for the totals it will have
	out = []
	approved = doc.approval == "Approved" and current
	if category in OPEN and not (low and not approved) and frappe.has_permission(DOCTYPE, "email", doc.name):
		out.append("send")
	if category == "Draft" and low and write and not current:
		out.append("request_approval")
	if category == "Draft" and doc.approval == "Pending" and current and write and can_approve():  # it saves
		out.append("decide_approval")
	if category == "Sent" and write:
		out.append("mark_won")
	if category in OPEN and write:
		out.append("mark_lost")
	if category == "Won" and write and not doc.load_order and frappe.has_permission("Load Order", "create"):
		out.append("create_load")
	return out


def can_approve(user: str | None = None) -> bool:
	"""Who approves a quote below the minimum margin (brief 0041: TMS Admin)."""
	user = user or frappe.session.user
	return user == "Administrator" or bool(APPROVER_ROLES & set(frappe.get_roles(user)))


def below_minimum(doc) -> bool:
	"""The margin is below the minimum, compared as an amount as the screen shows it (margin.band), never rounded."""
	return margin.band(doc.margin, doc.total_sell) == "low"


def _reprice(doc) -> bool:
	"""A Draft priced again at today's fuel, as its next save would: True when its totals moved since it was saved."""
	if category_of(doc.status) != "Draft":
		return False
	was = (flt(doc.total_sell, MONEY), flt(doc.total_buy, MONEY))
	doc.fuel_percent = fuel_percent(doc.pickup_date)
	apply_totals(doc)
	return was != (flt(doc.total_sell, MONEY), flt(doc.total_buy, MONEY))


def _start(ref: str, dry_run: bool, modified: str | None, ptype: str = "write"):
	"""(result, doc) for an action, the quote locked; doc is None when the result already holds the error."""
	result = _result(dry_run)
	name = resolve(ref)
	if not name:
		result["errors"] = [_error("NOT_FOUND", _("Quote {0} not found.").format(ref))]
		return result, None
	if not frappe.has_permission(DOCTYPE, ptype, name):
		result["errors"] = [_error("NOT_PERMITTED", _("You can't change this quote."), _("Ask a TMS Admin."))]
		return result, None
	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		result["errors"] = [
			_error(
				"RECORD_CHANGED",
				_("Someone changed this quote since you opened it."),
				_("Reload and try again."),
			)
		]
		return result, None
	return result, doc


def _refuse(result: dict, code: str, message: str, hint: str | None = None, field: str | None = None) -> dict:
	result["errors"] = [_error(code, message, hint, field=field)]
	return result


def _move(doc, category: str) -> None:
	doc.status = default_status(category)
	doc.flags.vecto_category = category


def _finish(result: dict, doc, changes: list, dry_run: bool, after=None, notifications=None) -> dict:
	"""Save the quote as the action set it, inside a savepoint; a dry run rolls back. `after` runs once it saved."""
	doc.flags.vecto_quote = True
	mark = realtime_mark()
	frappe.db.savepoint("vecto_quote_action")
	try:
		doc.save()
		extra = after() if after else None
	except frappe.PermissionError:
		rollback_quietly("vecto_quote_action", mark)
		frappe.clear_last_message()
		return _refuse(result, "NOT_PERMITTED", _("You can't do this for this quote."))
	except frappe.ValidationError as e:
		rollback_quietly("vecto_quote_action", mark)
		frappe.clear_last_message()
		return _refuse(result, "VALIDATION", cstr(e) or _("The quote couldn't be saved."))
	result.update(
		ok=True, preview=preview(changes=changes, notifications=notifications or []), quote=shape(doc)
	)
	if extra:
		result.update(extra)
	if dry_run:
		rollback_quietly("vecto_quote_action", mark)
	return result


def _changes(doc, before: dict) -> list:
	return [
		field_change(DOCTYPE, doc.name, f, before[f], doc.get(f))
		for f in before
		if cstr(before[f]) != cstr(doc.get(f))
	]


def _snapshot(doc, fields) -> dict:
	return {f: doc.get(f) for f in fields}


# Send (board 65) ---------------------------------------------------------------------------------------------------
def _recipient(doc) -> str | None:
	return frappe.db.get_value("Contact", doc.contact, "email_id") if doc.contact else None


def _email(doc) -> tuple[str, str]:
	"""The default subject and body: lane, pickup, the all-in price and until when it holds."""
	places = _places([doc.origin, doc.destination])
	lane = f"{places.get(doc.origin) or ''} → {places.get(doc.destination) or ''}"
	subject = _("Quote {0}: {1}").format(doc.quote_number, lane)
	first = cstr(frappe.db.get_value("Contact", doc.contact, "first_name")) if doc.contact else ""
	price = frappe.format_value(doc.total_sell, {"fieldtype": "Currency", "options": "currency"}, doc)
	lines = [
		_("Hi {0},").format(first) if first else _("Hello,"),
		"",
		_("Thank you for the opportunity. Our all-in price for {0} is {1}.").format(lane, price),
	]
	if doc.pickup_date:
		lines.append(_("Pickup: {0}.").format(frappe.utils.formatdate(doc.pickup_date)))
	if doc.valid_until:
		lines.append(_("This quote is valid until {0}.").format(frappe.utils.formatdate(doc.valid_until)))
	lines += ["", _("The quote is attached. Reply to this email to book the load.")]
	return subject, "\n".join(lines)


def _confirm_token(*parts) -> str:
	import hashlib

	return hashlib.sha256("\x1f".join(cstr(p) for p in parts).encode()).hexdigest()[:16]


def _outgoing_account() -> bool:
	"""Frappe can send this quote's email: the account it would pick (by DocType, then the default, then site_config)."""
	from frappe.email.doctype.email_account.email_account import EmailAccount

	try:
		sender = frappe.db.get_value("User", frappe.session.user, "email")  # as Communication picks it
		return bool(EmailAccount.find_outgoing(match_by_email=sender, match_by_doctype=DOCTYPE))
	except Exception:
		return False


def quote_html(doc) -> str:
	"""The customer's page, from the Quote print format itself: never Frappe's print chooser, which can fall back to
	the standard print (buy rates, margin)."""
	html = frappe.db.get_value(
		"Print Format", {"name": PRINT_FORMAT, "doc_type": DOCTYPE, "disabled": 0}, "html"
	)
	if not html:
		frappe.throw(_("The Quote print format is missing or disabled."), QuoteError)
	return frappe.render_template(html, {"doc": doc})


def _pdf(page: str) -> bytes:
	"""The PDF of the page the confirm value was made from."""
	from frappe.utils.pdf import get_pdf

	return get_pdf(page)


def _print_format_ready() -> bool:
	"""The customer's PDF: never Frappe's Standard print, which shows buy rates and the margin."""
	return bool(frappe.db.exists("Print Format", {"name": PRINT_FORMAT, "doc_type": DOCTYPE, "disabled": 0}))


def send(
	ref: str,
	*,
	subject: str | None = None,
	message: str | None = None,
	confirm: str | None = None,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Email the quote with its PDF to its contact and move it to Sent. Below the minimum margin it needs an approval
	for these exact totals. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, NOT_SENDABLE, NO_RECIPIENT, EXPIRED,
	NO_PRICE, NEEDS_APPROVAL, NO_PRINT_FORMAT, NO_EMAIL_ACCOUNT, PREVIEW_CHANGED, VALIDATION. The dry run returns
	`confirm`; the commit needs it, and is refused when the recipient, subject, message or price changed since."""
	result, doc = _start(ref, dry_run, modified, "email")
	if not doc:
		return result
	category = category_of(doc.status)
	if category not in OPEN:
		return _refuse(
			result,
			"NOT_SENDABLE",
			_("{0} is {1}: only a Draft or Sent quote is sent.").format(doc.quote_number, doc.status),
		)
	if doc.contact and not frappe.has_permission("Contact", "read", doc.contact):
		return _refuse(result, "NOT_PERMITTED", _("You can't read this quote's contact."), field="contact")
	# The PDF names the shipper and both facilities: only someone who may read them sends it.
	for doctype, field in (
		("Shipper", "shipper"),
		("TMS Location", "origin"),
		("TMS Location", "destination"),
	):
		if doc.get(field) and not frappe.has_permission(doctype, "read", doc.get(field)):
			return _refuse(
				result,
				"NOT_PERMITTED",
				_("You can't read this quote's {0}.").format(_(doc.meta.get_label(field))),
				field=field,
			)
	to = _recipient(doc)
	if not to:
		return _refuse(
			result, "NO_RECIPIENT", _("Pick the contact to send to, with an email address."), field="contact"
		)
	if doc.valid_until and getdate(doc.valid_until) < getdate(nowdate()):
		return _refuse(
			result,
			"EXPIRED",
			_("The quote was valid until {0}.").format(doc.valid_until),
			_("Set a new Valid Until date first."),
			field="valid_until",
		)
	_reprice(doc)  # checked at the totals it is sent with
	if flt(doc.total_sell, MONEY) <= 0:
		return _refuse(
			result,
			"NO_PRICE",
			_("The quote has no price to send."),
			_("Enter the linehaul sell."),
			field="quoted_sell_rate",
		)
	if below_minimum(doc) and not (doc.approval == "Approved" and _approved_for(doc)):
		return _refuse(
			result,
			"NEEDS_APPROVAL",
			_("The margin is below the {0}% minimum.").format(flt(margin.limits()[0])),
			_("Request approval, or raise the price."),
		)
	if not _print_format_ready():
		return _refuse(
			result,
			"NO_PRINT_FORMAT",
			_("The Quote print format is missing or disabled."),
			_("Ask a System Manager to enable it; Vecto won't attach the standard print."),
		)
	if not _outgoing_account():
		return _refuse(
			result,
			"NO_EMAIL_ACCOUNT",
			_("No email account sends mail from this site."),
			_("Ask a System Manager to set up an outgoing Email Account."),
		)
	default_subject, default_body = _email(doc)
	subject = cstr(subject).strip() or default_subject
	body = cstr(message).strip() or default_body
	before = _snapshot(doc, ("status", "sent_on"))
	_move(doc, "Sent")
	doc.sent_on = frappe.utils.now_datetime()
	result["email"] = {"to": to, "subject": subject, "message": body, "attachment": f"{doc.quote_number}.pdf"}
	# The commit sends only what the dry run showed: who, what and at which price.
	# The quote and its revision too: any edit to what the PDF shows changes `modified`.
	page = quote_html(doc)  # what the PDF will show, masters' names included
	token = _confirm_token(doc.name, doc.modified, to, subject, body, doc.currency, doc.total_sell, page)
	result["confirm"] = token
	if not dry_run and cstr(confirm) != token:
		return _refuse(
			result,
			"PREVIEW_CHANGED",
			_("The email or price is no longer what the preview showed."),
			_("Preview the email again, then send with its confirm value."),
		)

	def mail():
		if dry_run:
			return None
		from frappe.core.doctype.communication.email import make

		# The PDF is rendered now and attached as a file: a queued print reference would be rendered later and could
		# fall back to the standard print, which shows buy rates and the margin.
		attachment = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"{doc.quote_number}.pdf",
				"attached_to_doctype": DOCTYPE,
				"attached_to_name": doc.name,
				"is_private": 1,
				"content": _pdf(page),
			}
		).insert()
		out = make(
			doctype=DOCTYPE,
			name=doc.name,
			content=frappe.utils.escape_html(body).replace("\n", "<br>"),
			subject=subject,
			recipients=to,
			send_email=True,
			attachments=[attachment.name],
		)
		return {"communication": out.get("name")}

	return _finish(result, doc, _changes(doc, before), dry_run, after=mail)


# Approval (board 64) -----------------------------------------------------------------------------------------------
def request_approval(
	ref: str, *, note: str | None = None, modified: str | None = None, dry_run: bool = True
) -> dict:
	"""Ask a TMS Admin to approve a Draft below the minimum margin at its current totals. Codes: NOT_FOUND,
	NOT_PERMITTED, RECORD_CHANGED, NOT_DRAFT, NOT_BELOW_MINIMUM, ALREADY_PENDING, VALIDATION."""
	result, doc = _start(ref, dry_run, modified)
	if not doc:
		return result
	if category_of(doc.status) != "Draft":
		return _refuse(result, "NOT_DRAFT", _("Only a Draft quote asks for approval."))
	_reprice(doc)  # fuel moved since the save: the request is for the totals it will have
	if not below_minimum(doc):
		return _refuse(result, "NOT_BELOW_MINIMUM", _("The margin meets the minimum: no approval is needed."))
	if doc.approval in ("Pending", "Approved") and _approved_for(doc):
		return _refuse(
			result, "ALREADY_PENDING", _("Approval is already {0} for these totals.").format(_(doc.approval))
		)
	before = _snapshot(doc, ("approval", "approved_sell", "approved_buy", "approval_note"))
	doc.approval, doc.approved_by = "Pending", None
	doc.approved_sell, doc.approved_buy = doc.total_sell, doc.total_buy  # what is asked for
	doc.approval_note = cstr(note).strip() or None
	admins = _approvers(doc)
	subject = _("Approve quote {0}: margin {1}%").format(doc.quote_number, flt(doc.margin_pct, 1))

	def notify():
		if not dry_run and admins:
			from frappe.desk.doctype.notification_log.notification_log import make_notification_logs

			make_notification_logs(
				frappe._dict(
					type="Alert",
					subject=frappe.utils.escape_html(subject),
					document_type=DOCTYPE,
					document_name=doc.name,
					from_user=frappe.session.user,
				),
				admins,
			)

	notes = [_("{0} TMS Admins are asked to approve.").format(len(admins))] if admins else []
	return _finish(result, doc, _changes(doc, before), dry_run, after=notify, notifications=notes)


def _approvers(doc=None) -> list[str]:
	users = frappe.get_all(
		"Has Role", filters={"role": ["in", list(APPROVER_ROLES)], "parenttype": "User"}, pluck="parent"
	)
	return sorted(
		u
		for u in set(users)
		if u not in ("Administrator", "Guest")
		and frappe.db.get_value("User", u, "enabled")
		and (
			doc is None or frappe.has_permission(DOCTYPE, "read", doc, user=u)
		)  # only who may read the quote
	)


def decide_approval(
	ref: str, decision: str, *, note: str | None = None, modified: str | None = None, dry_run: bool = True
) -> dict:
	"""A TMS Admin approves or rejects (with a reason) a pending approval. Codes: NOT_FOUND, NOT_PERMITTED,
	RECORD_CHANGED, NOT_PENDING, PRICE_CHANGED, INVALID_VALUE, REASON_REQUIRED, VALIDATION."""
	result, doc = _start(ref, dry_run, modified, "read")
	if not doc:
		return result
	if not can_approve():
		return _refuse(result, "NOT_PERMITTED", _("Only a TMS Admin approves quotes."))
	if decision not in ("Approved", "Rejected"):
		return _refuse(result, "INVALID_VALUE", _("The decision is Approved or Rejected."), field="decision")
	if doc.approval != "Pending" or category_of(doc.status) != "Draft":
		return _refuse(result, "NOT_PENDING", _("{0} has no approval waiting.").format(doc.quote_number))
	if _reprice(doc) or not _approved_for(doc):
		return _refuse(
			result,
			"PRICE_CHANGED",
			_("The price changed since approval was asked for."),
			_("Ask the requester to request approval again."),
		)
	if decision == "Rejected" and not cstr(note).strip():
		return _refuse(result, "REASON_REQUIRED", _("Say why the quote is rejected."), field="note")
	before = _snapshot(doc, ("approval", "approved_by", "approval_note"))
	doc.approval, doc.approved_by = decision, frappe.session.user
	doc.approval_note = cstr(note).strip() or doc.approval_note
	return _finish(result, doc, _changes(doc, before), dry_run)


# Won and lost (board 66) -------------------------------------------------------------------------------------------
def mark_won(ref: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""The customer accepted a Sent quote. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, NOT_SENT, VALIDATION."""
	result, doc = _start(ref, dry_run, modified)
	if not doc:
		return result
	if category_of(doc.status) != "Sent":
		return _refuse(result, "NOT_SENT", _("Only a Sent quote is won."))
	before = _snapshot(doc, ("status", "won_on"))
	_move(doc, "Won")
	doc.won_on = frappe.utils.now_datetime()
	return _finish(result, doc, _changes(doc, before), dry_run)


def mark_lost(ref: str, reason: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""The customer turned down a Draft or Sent quote, with the reason. Codes: NOT_FOUND, NOT_PERMITTED,
	RECORD_CHANGED, NOT_OPEN, REASON_REQUIRED, VALIDATION."""
	result, doc = _start(ref, dry_run, modified)
	if not doc:
		return result
	if category_of(doc.status) not in OPEN:
		return _refuse(result, "NOT_OPEN", _("Only a Draft or Sent quote is lost."))
	if not cstr(reason).strip():
		return _refuse(result, "REASON_REQUIRED", _("Say why the quote was lost."), field="reason")
	before = _snapshot(doc, ("status", "lost_reason"))
	_move(doc, "Lost")
	doc.lost_reason = cstr(reason).strip()
	return _finish(result, doc, _changes(doc, before), dry_run)


# The load (board 66) -----------------------------------------------------------------------------------------------
def create_load(ref: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""A Won quote becomes a Draft Load Order, once: shipper, both stops, equipment, freight, linehaul and fuel both
	sides and the quote's charges as planned charges. The quote's carrier is a suggestion for the dispatcher's
	tender, not assigned. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, NOT_WON, ALREADY_CREATED, VALIDATION."""
	result, doc = _start(ref, dry_run, modified)
	if not doc:
		return result
	if not frappe.has_permission("Load Order", "create"):
		return _refuse(result, "NOT_PERMITTED", _("You can't create loads."))
	if category_of(doc.status) != "Won":
		return _refuse(result, "NOT_WON", _("Only a Won quote becomes a load."))
	if doc.load_order:
		number = _titles("Load Order", "load_number", [doc.load_order]).get(doc.load_order)  # if readable
		return _refuse(
			result,
			"ALREADY_CREATED",
			_("Quote {0} is already load {1}.").format(doc.quote_number, number)
			if number
			else _("Quote {0} is already a load.").format(doc.quote_number),
		)
	load = frappe.get_doc(
		{
			"doctype": "Load Order",
			"shipper": doc.shipper,
			"load_type": doc.load_type,
			"origin": doc.origin,
			"destination": doc.destination,
			"pickup_date": doc.pickup_date,
			"equipment_type": doc.equipment_type,
			"commodity": doc.commodity,
			"weight": doc.weight,
			"weight_uom": doc.weight_uom,
			"pieces": doc.pieces,
			"miles": doc.miles,
			"currency": doc.currency,
			"sell_rate": doc.quoted_sell_rate,
			"buy_rate": doc.quoted_buy_rate,
			"fsc_sell": doc.fsc_sell,
			"fsc_buy": doc.fsc_buy,
			"notes": _("From quote {0}.").format(doc.quote_number),
			"stops": [
				{"sequence": 1, "stop_type": "Pickup", "location": doc.origin},
				{"sequence": 2, "stop_type": "Delivery", "location": doc.destination},
			],
			"accessorials": [
				{
					"accessorial": row.accessorial,
					"description": row.description,
					"quantity": row.quantity,
					"rate": row.rate,
					"carrier_rate": row.carrier_rate,
					"billable_to": row.billable_to,
					"planned": 1,
				}
				for row in doc.accessorials
			],
		}
	)
	before = _snapshot(doc, ("load_order",))
	load.flags.vecto_agreed_codes = {
		row.accessorial for row in doc.accessorials
	}  # accepted, even if retired since

	def insert():
		if dry_run:  # validated, not inserted: a dry run doesn't use a load number (ADR-0008)
			load.set("__islocal", 1)  # new, as insert would mark it
			load.run_method("validate")
			return {"load": None, "load_number": None, "load_url": None, "suggested_carrier": doc.carrier}
		load.insert()  # the Draft category's status; planned charges are approved (charges.classify)
		frappe.db.set_value(DOCTYPE, doc.name, "load_order", load.name, update_modified=False)  # unique: once
		return {
			"load": load.name,
			"load_number": None if dry_run else load.load_number,
			"load_url": None if dry_run else f"/vecto/loads/{load.load_number}",
			"suggested_carrier": doc.carrier,
		}

	out = _finish(result, doc, [], dry_run, after=insert)
	if out.get("ok"):
		shown = (
			"shipper",
			"origin",
			"destination",
			"pickup_date",
			"equipment_type",
			"sell_rate",
			"buy_rate",
			"fsc_sell",
			"fsc_buy",
			"currency",
		)
		out["preview"]["changes"] = [
			field_change(
				# A dry run makes no load: it reads as the new one to come, not as "—" on both sides.
				DOCTYPE,
				doc.name,
				"load_order",
				before["load_order"],
				_("A new load order") if dry_run else load.name,
			),
			*(
				field_change("Load Order", None, f, None, load.get(f))
				for f in shown
				if load.get(f) not in (None, "")
			),
		]
		out["proposed_load"] = {
			**{f: load.get(f) for f in shown},
			"stops": [
				{"sequence": s.sequence, "stop_type": s.stop_type, "location": s.location} for s in load.stops
			],
			"charges": [
				{"accessorial": a.accessorial, "description": a.description, "quantity": a.quantity}
				for a in load.accessorials
			],
		}
		if dry_run:
			out["load"] = None
		else:
			out["quote"] = shape(frappe.get_doc(DOCTYPE, doc.name))
	return out


# Expiry (daily) -----------------------------------------------------------------------------------------------------
def expire_quotes() -> int:
	"""Move Draft and Sent quotes past their Valid Until date to the Expired category; how many moved."""
	names = frappe.get_all(
		DOCTYPE,
		filters={"status": ["in", statuses_in(OPEN)], "valid_until": ["<", nowdate()]},
		pluck="name",
		order_by="name asc",
	)
	moved = 0
	for name in names:
		doc = frappe.get_doc(DOCTYPE, name, for_update=True)
		if (
			category_of(doc.status) not in OPEN
			or not doc.valid_until
			or getdate(doc.valid_until) >= getdate(nowdate())
		):
			continue  # changed while the job waited
		_move(doc, "Expired")
		doc.flags.vecto_quote = True
		doc.save()  # the scheduler runs as Administrator
		moved += 1
		frappe.db.commit()  # one quote at a time: a failure keeps the ones already expired
	return moved
