# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""The fuel surcharge table and the weekly diesel price (brief 0041, board 69).

One FSC Table is active at a time: `active_key` is a unique column set only on the active table, so two activations
at the same moment can't both succeed. The diesel price is entered by hand for now; the latest price on or before a
date picks the table row (`rating.fuel_now`).
"""

from itertools import pairwise

import frappe
from frappe import _
from frappe.utils import add_days, cint, cstr, flt, get_datetime, getdate, today

from vecto.services import rating
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly

TABLE = "FSC Table"
PRICE = "Diesel Price"
OPEN_LOADS = ("Draft", "Planning", "Tendering", "Covered", "Dispatched", "In Transit", "Delivered")
HISTORY_WEEKS = 10


def validate_table(doc) -> None:
	"""FSC Table validate: each row's band runs low to high, bands don't overlap, surcharges aren't negative; the
	active table holds the unique `active_key`."""
	rows = sorted(doc.lines, key=lambda r: flt(r.diesel_price_low, 3))
	for row in doc.lines:
		if flt(row.diesel_price_low, 3) < 0 or flt(row.diesel_price_high, 3) <= flt(row.diesel_price_low, 3):
			frappe.throw(
				_("Row {0}: Diesel To must be above Diesel From.").format(row.idx), title="INVALID_ROW"
			)
		if flt(row.surcharge_rate) < 0:
			frappe.throw(_("Row {0}: the surcharge can't be negative.").format(row.idx), title="INVALID_ROW")
	for a, b in pairwise(rows):
		if flt(b.diesel_price_low, 3) <= flt(a.diesel_price_high, 3):
			frappe.throw(
				_("Rows {0} and {1} overlap: each diesel price belongs to one row.").format(a.idx, b.idx),
				title="OVERLAPPING_ROWS",
			)
	if cint(doc.is_active) and not doc.lines:
		frappe.throw(_("A table with no rows can't be active."), title="NO_ROWS")
	doc.active_key = "1" if cint(doc.is_active) else None


def validate_price(doc) -> None:
	if flt(doc.price, 3) <= 0:
		frappe.throw(_("The diesel price must be above 0."), title="INVALID_PRICE")
	doc.source = cstr(doc.source).strip() or "Entered"


def can_edit() -> bool:
	return bool(frappe.has_permission(TABLE, "write"))


def get(table: str | None = None) -> dict:
	"""Board 69: the active table (or `table`, to open another one) and its rows, the other tables, the fuel now, the
	last 10 weekly prices, when the next price is due and how many open loads carry a fuel surcharge."""
	if not frappe.has_permission(TABLE, "read"):
		raise frappe.PermissionError(_("Not permitted to read the fuel surcharge table"))
	tables = frappe.get_list(
		TABLE,
		fields=["name", "table_name", "effective_date", "is_active", "modified"],
		order_by="is_active desc, modified desc",
		limit_page_length=0,
	)
	fuel = rating.fuel_now()
	active = next((t for t in tables if cint(t.is_active)), None)
	if table:
		shown = next((t for t in tables if t.name == table), None)
		if not shown:
			raise frappe.DoesNotExistError(_("FSC table {0} not found").format(table))
	else:
		shown = active or (tables[0] if tables else None)
	rows = []
	if shown:
		rows = [
			{
				"idx": r["idx"],
				"diesel_price_low": flt(r["diesel_price_low"], 3),
				"diesel_price_high": flt(r["diesel_price_high"], 3),
				"surcharge_rate": flt(r["surcharge_rate"], 3),
				"current": bool(active and shown.name == active.name and r["idx"] == fuel.get("row")),
			}
			for r in rating.fsc_rows(shown.name)
		]
	prices = frappe.get_all(
		PRICE, fields=["price_date", "price", "source"], order_by="price_date desc", limit=HISTORY_WEEKS
	)
	last = prices[0].price_date if prices else None
	return {
		"table": {
			"name": shown.name,
			"table_name": shown.table_name,
			"effective_date": str(shown.effective_date) if shown.effective_date else None,
			"is_active": cint(shown.is_active),
			"modified": str(shown.modified),
			"rows": rows,
		}
		if shown
		else None,
		"tables": [
			{
				"name": t.name,
				"table_name": t.table_name,
				"is_active": cint(t.is_active),
				"modified": str(t.modified),
			}
			for t in tables
		],
		"fuel": fuel,
		"prices": [
			{"price_date": str(p.price_date), "price": flt(p.price, 3), "source": p.source}
			for p in reversed(prices)
		],
		"next_update": str(add_days(last, 7)) if last else None,
		"loads_using": loads_using(),
		"can_edit": can_edit(),
		"can_enter_price": bool(frappe.has_permission(PRICE, "create")),
	}


def loads_using() -> int:
	"""Open loads (before Billing) the user may read that carry a fuel surcharge on either side."""
	statuses = frappe.get_all("Load Status", filters={"category": ["in", OPEN_LOADS]}, pluck="name")
	if not statuses:
		return 0
	return len(
		frappe.get_list(
			"Load Order",
			filters={"status": ["in", statuses]},
			or_filters={"fsc_sell": [">", 0], "fsc_buy": [">", 0]},
			pluck="name",
			limit_page_length=0,
		)
	)


def save_table(
	name: str | None,
	values: dict,
	*,
	activate: bool = False,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Add a table (`name` empty) or change one: table_name, effective_date and rows (the full list of
	{diesel_price_low, diesel_price_high, surcharge_rate}). With `activate`, it becomes the active table and the one
	active before is turned off, both in the preview."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"table": name,
		"modified": None,
		"preview": None,
		"notes": [],
		"errors": [],
	}
	values = values or {}
	unknown = set(values) - {"table_name", "effective_date", "rows"}
	if unknown:
		result["errors"] = [_error("INVALID_FIELD", _("{0} can't be set here.").format(sorted(unknown)[0]))]
		return result
	if name:
		if not frappe.db.exists(TABLE, name):
			raise frappe.DoesNotExistError(_("Fuel surcharge table {0} not found").format(name))
		if not frappe.has_permission(TABLE, "write", name):
			return _denied(result)
		doc = frappe.get_doc(TABLE, name)
		if modified and get_datetime(modified) != get_datetime(doc.modified):
			result["errors"] = [
				_error(
					"RECORD_CHANGED", _("Someone changed this table since you opened it."), _("Reload it.")
				)
			]
			return result
	else:
		if not frappe.has_permission(TABLE, "create"):
			return _denied(result)
		doc = frappe.new_doc(TABLE)
		if not cstr(values.get("table_name")).strip():
			result["errors"] = [_error("REQUIRED", _("The table needs a name."), field="table_name")]
			return result
	changes = []
	for field in ("table_name", "effective_date"):
		if field in values and cstr(doc.get(field)) != cstr(values[field] or ""):
			changes.append(
				field_change(TABLE, doc.name if name else None, field, doc.get(field), values[field])
			)
			doc.set(field, values[field] or None)
	if "rows" in values:
		rows, errors = _rows(values["rows"])
		if errors:
			result["errors"] = errors
			return result
		old = [_band(r) for r in doc.lines]
		new = [_band(r) for r in rows]
		if old != new:
			changes += [field_change("FSC Line Detail", None, "row", b, None) for b in old if b not in new]
			changes += [field_change("FSC Line Detail", None, "row", None, b) for b in new if b not in old]
			doc.set("lines", rows)
	others = []
	if activate and not cint(doc.is_active):
		doc.is_active = 1
		changes.append(field_change(TABLE, doc.name if name else None, "is_active", 0, 1))
		others = frappe.get_all(TABLE, filters={"is_active": 1, "name": ["!=", doc.name or ""]}, pluck="name")
	if not changes:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	mark = realtime_mark()
	frappe.db.savepoint("vecto_fsc_table")
	try:
		for other in others:
			od = frappe.get_doc(TABLE, other, for_update=True)
			od.is_active = 0
			od.save()
			changes.append(field_change(TABLE, other, "is_active", 1, 0))
			result["notes"].append(_("{0} is turned off: only one table is active.").format(od.table_name))
		doc.save()
	except frappe.ValidationError as e:
		rollback_quietly("vecto_fsc_table", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The table couldn't be saved."))]
		return result
	if dry_run:
		rollback_quietly("vecto_fsc_table", mark)
	result["notes"].append(_("Loads already in Billing keep the surcharge they had."))
	result.update(
		ok=True,
		table=None if dry_run and not name else doc.name,
		modified=None if dry_run else cstr(doc.modified),
		preview=preview(changes=changes),
	)
	return result


def _band(row) -> str:
	return f"{flt(row.get('diesel_price_low'), 3):.3f}-{flt(row.get('diesel_price_high'), 3):.3f}: {flt(row.get('surcharge_rate'), 3)}%"


def _rows(rows) -> tuple[list[dict], list[dict]]:
	if not isinstance(rows, list):
		return [], [_error("INVALID_ROWS", _("rows must be a list."), field="rows")]
	out, errors = [], []
	for i, row in enumerate(rows, start=1):
		try:
			low, high, rate = (
				float(row.get("diesel_price_low")),
				float(row.get("diesel_price_high")),
				float(row.get("surcharge_rate")),
			)
		except TypeError, ValueError, AttributeError:
			errors.append(
				_error("INVALID_ROWS", _("Row {0}: enter Diesel From, Diesel To and Surcharge.").format(i))
			)
			continue
		out.append(
			{
				"diesel_price_low": flt(low, 3),
				"diesel_price_high": flt(high, 3),
				"surcharge_rate": flt(rate, 3),
			}
		)
	return out, errors


def set_price(price_date, price, *, dry_run: bool = True) -> dict:
	"""Enter the week's diesel price ($/gal). A week already entered is updated. The preview names the surcharge it
	sets."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"preview": None,
		"notes": [],
		"errors": [],
	}
	if not frappe.has_permission(PRICE, "create"):
		return _denied(result)
	try:
		if not cstr(price_date).strip():
			raise ValueError
		day = getdate(price_date)
		value = flt(float(price), 3)
	except TypeError, ValueError, frappe.ValidationError:
		frappe.clear_last_message()
		result["errors"] = [_error("INVALID_VALUE", _("Enter the week and the price."))]
		return result
	if day > getdate(today()):
		result["errors"] = [_error("INVALID_DATE", _("The week can't be in the future."), field="price_date")]
		return result
	existing = frappe.db.get_value(PRICE, {"price_date": day}, "name")
	doc = frappe.get_doc(PRICE, existing, for_update=True) if existing else frappe.new_doc(PRICE)
	if existing and flt(doc.price, 3) == value:
		result["errors"] = [_error("NO_CHANGE", _("That price is already entered for this week."))]
		return result
	old = flt(doc.price, 3) if existing else None
	doc.update({"price_date": day, "price": value, "source": "Entered"})
	mark = realtime_mark()
	frappe.db.savepoint("vecto_diesel_price")
	try:
		doc.save()
	except frappe.ValidationError as e:
		rollback_quietly("vecto_diesel_price", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e))]
		return result
	fuel = rating.fuel_now()
	if fuel.get("percent") is not None:
		result["notes"].append(
			_("The surcharge is now {0}% of linehaul for new quotes and loads.").format(fuel["percent"])
		)
	elif fuel.get("reason"):
		result["notes"].append(fuel["reason"])
	if dry_run:
		rollback_quietly("vecto_diesel_price", mark)
	result.update(
		ok=True,
		fuel=fuel,
		preview=preview(changes=[field_change(PRICE, doc.name if existing else None, "price", old, value)]),
	)
	return result


def _denied(result: dict) -> dict:
	result["errors"] = [
		_error(
			"NOT_PERMITTED",
			_("You can't change the fuel surcharge."),
			_("Ask an Account Manager or a TMS Admin."),
		)
	]
	return result
