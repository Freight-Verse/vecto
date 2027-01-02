# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Vecto AI table and chart answers, saved as reports (brief 0052, board 185).

A report is a small spec, never SQL or code from the model: one of six record types, filters, a date range (rolling
or fixed), at most one group by and a measure, shown as a table or a bar chart. `run` reads it through
`frappe.get_list` as the person asking, so each viewer sees only the records they may read. A saved report keeps the
spec, not the numbers (Vecto AI Saved Report); it is shared with Only Me or roles.

- Fields: a type's own fields at permission level 0, except passwords, child tables and layout fields. Filters and
  group by take data fields; sums and averages take number and currency fields.
- Money never mixes currencies: a currency measure is grouped by the record's currency as well.
- A configurable status (Load Order, Quote, Freight Bill, Claim) is grouped and filtered by its *category*
  (ADR-0006), never a status name.
"""

import json
from contextlib import contextmanager
from datetime import timedelta

import frappe
from frappe import _
from frappe.query_builder import DocType
from frappe.utils import cint, cstr, flt, get_datetime, getdate
from frappe.utils.messages import clear_last_message

from vecto.exceptions import VectoError
from vecto.services import reports, settings
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.status import STATUS_CATEGORIES

DOCTYPE = "Vecto AI Saved Report"
ROLE_TABLE = (
	"Vecto AI Saved Report Role"  # not Has Role: disabling a role deletes its Has Role rows everywhere
)
TYPES = ("Load Order", "Tender", "Carrier", "Quote", "Freight Bill", "Claim")
PLURAL = {
	"Load Order": "Loads",
	"Tender": "Tenders",
	"Carrier": "Carriers",
	"Quote": "Quotes",
	"Freight Bill": "Freight Bills",
	"Claim": "Claims",
}
OPERATORS = ("=", "!=", "<", "<=", ">", ">=", "in", "not in", "like", "is set", "is not set")
MEASURES = ("count", "sum", "avg")
SHOW_AS = ("table", "bar")
PERIODS = reports.PERIODS  # 30d, 90d, year, custom (fixed from and to)
DATE_GROUPS = ("day", "week", "month")
MAX_FILTERS = 10
MAX_GROUPS = 50
MAX_RECORDS = 100_000
MAX_LIST = 50
# The pseudo field for a configurable status's category (ADR-0006: rules use the fixed category, never a name people
# can rename). The status field itself isn't offered on these types.
STATUS_CATEGORY = "status_category"
STATUS_DOCTYPES = {
	"Load Order": "Load Status",
	"Quote": "Quote Status",
	"Freight Bill": "Freight Bill Status",
	"Claim": "Claim Status",
}


def category_options(doctype: str) -> list[str]:
	"""The fixed categories of a type's configurable status."""
	if doctype == "Load Order":
		return list(STATUS_CATEGORIES)
	df = frappe.get_meta(STATUS_DOCTYPES[doctype]).get_field("category")
	return [o for o in cstr(df.options).split("\n") if o]


DATA_TYPES = {
	"Data",
	"Link",
	"Select",
	"Date",
	"Datetime",
	"Int",
	"Float",
	"Currency",
	"Percent",
	"Check",
	"Duration",
}
GROUP_TYPES = {"Data", "Link", "Select", "Date", "Datetime", "Check"}
NUMBER_TYPES = {"Int", "Float", "Currency", "Percent"}
DATE_TYPES = {"Date", "Datetime"}
STANDARD_DATES = ("creation", "modified")


# --- the spec ------------------------------------------------------------------------------------------------------
def _field(doctype: str, fieldname: str):
	"""The field a report may use, or None: the type's own field at permission level 0, with data in it."""
	if fieldname in STANDARD_DATES:
		return frappe._dict(
			fieldname=fieldname, fieldtype="Datetime", label=_(fieldname.title()), permlevel=0
		)
	df = frappe.get_meta(doctype).get_field(fieldname)
	# A virtual field has no column for get_list to filter, group or add up.
	if not df or cint(df.permlevel) or cint(df.get("is_virtual")) or df.fieldtype not in DATA_TYPES:
		return None
	return df


def _bad(message: str, field: str | None = None) -> VectoError:
	e = VectoError("INVALID_VALUE", message, _("Fix the report and run it again."))
	e.field = field  # which part of the spec, for a tool's error
	return e


def _not_allowed(message: str) -> VectoError:
	return VectoError(
		"NOT_ALLOWED",
		message,
		_(
			"Reports use Load Orders, Tenders, Carriers, Quotes, Freight Bills and Claims, and their own fields."
		),
	)


def _name(doctype: str, fieldname: str, allow_status: bool = True):
	if allow_status and doctype in STATUS_DOCTYPES and fieldname == STATUS_CATEGORY:
		return frappe._dict(fieldname=STATUS_CATEGORY, fieldtype="Select", label=_("Status Category"))
	if not isinstance(fieldname, str) or not fieldname.strip():
		raise _bad(_("A field name is missing."))
	if doctype in STATUS_DOCTYPES and fieldname.strip() == "status":
		raise _not_allowed(
			_("Use status_category for {0}: status names can be renamed, their categories can't.").format(
				_(doctype)
			)
		)
	df = _field(doctype, fieldname.strip())
	if not df:
		raise _not_allowed(_("{0} has no field {1} a report may use.").format(_(doctype), fieldname))
	return df


def check(spec) -> dict:
	"""The spec, checked and in its standard shape. Raises VectoError INVALID_VALUE or NOT_ALLOWED."""
	if isinstance(spec, str):
		try:
			spec = json.loads(spec)
		except ValueError:
			raise _bad(_("The report isn't valid JSON.")) from None
	if not isinstance(spec, dict):
		raise _bad(_("A report is an object with doctype, filters, group_by, measure and show_as."))
	unknown = set(spec) - {
		"doctype",
		"filters",
		"date_field",
		"period",
		"from",
		"to",
		"group_by",
		"date_group",
		"measure",
		"measure_field",
		"show_as",
	}
	if unknown:
		raise _bad(_("A report has no {0}.").format(", ".join(sorted(unknown))))
	doctype = cstr(spec.get("doctype")).strip()
	if doctype not in TYPES:
		raise _not_allowed(_("A report can't read {0}.").format(doctype or _("that")))
	out = {"doctype": doctype, "filters": [], "show_as": cstr(spec.get("show_as") or "table")}
	if out["show_as"] not in SHOW_AS:
		raise _bad(_("Show as is table or bar."), "show_as")

	filters = spec.get("filters") or []
	if not isinstance(filters, list):
		raise _bad(_("Filters are a list of [field, operator, value]."), "filters")
	if len(filters) > MAX_FILTERS:
		raise _bad(_("A report has at most {0} filters.").format(MAX_FILTERS), "filters")
	for f in filters:
		if not isinstance(f, list | tuple) or len(f) not in (2, 3):
			raise _bad(_("Each filter is [field, operator, value]."), "filters")
		field, op = f[0], cstr(f[1]).strip().lower()
		value = f[2] if len(f) == 3 else None
		df = _name(doctype, field)
		if op not in OPERATORS:
			raise _bad(_("A filter's operator is one of {0}.").format(", ".join(OPERATORS)), "filters")
		if op in ("in", "not in"):
			if not isinstance(value, list) or not value or len(value) > 100:
				raise _bad(_("{0} takes a list of up to 100 values.").format(op), "filters")
			if any(isinstance(v, dict | list) for v in value):
				raise _bad(_("A filter's values are plain values."), "filters")
		elif op in ("is set", "is not set"):
			value = None
		elif value is None or len(f) == 2:
			# ["status_category", "="] would read as "= nothing": say is set or is not set instead.
			raise _bad(
				_("A filter with {0} needs a value; use is set or is not set for an empty one.").format(op),
				"filters",
			)
		elif isinstance(value, dict | list):
			raise _bad(_("A filter's value is a plain value."), "filters")
		if df.fieldname == STATUS_CATEGORY:
			options = category_options(doctype)
			for v in value if isinstance(value, list) else [value] if value is not None else []:
				if v not in options:
					raise _bad(_("A status category is one of {0}.").format(", ".join(options)), "filters")
			if op not in ("=", "!=", "in", "not in"):
				raise _bad(_("A status category is compared with =, !=, in or not in."), "filters")
		out["filters"].append([df.fieldname, op, value])

	date_field = spec.get("date_field")
	if not date_field and any(spec.get(k) for k in ("period", "from", "to")):
		# A range with no date to apply it to would run as all time, a different answer from the one asked.
		raise _bad(_("A date range needs date_field, the date it counts by."), "date_field")
	if date_field:
		df = _name(doctype, date_field, allow_status=False)
		if df.fieldtype not in DATE_TYPES:
			raise _bad(_("{0} isn't a date.").format(_(df.label)), "date_field")
		bounds = spec.get("from") or spec.get("to")
		# From and To without a period are a fixed range; with a rolling period they would be dropped unseen.
		period = cstr(spec.get("period") or ("custom" if bounds else "30d"))
		if bounds and period != "custom":
			raise _bad(
				_("From and To go with the custom period; a rolling period counts from today."), "period"
			)
		if period not in PERIODS:
			raise _bad(_("The period is 30d, 90d, year or custom."), "period")
		try:
			first, last = reports.date_range(period, spec.get("from"), spec.get("to"))
		except VectoError as e:
			raise _bad(e.message, "period") from None
		out.update(date_field=df.fieldname, period=period)
		if period == "custom":
			out.update({"from": str(first), "to": str(last)})

	group_by = spec.get("group_by")
	if group_by:
		df = _name(doctype, group_by)
		if df.fieldtype not in GROUP_TYPES:
			raise _bad(_("A report can't be grouped by {0}.").format(_(df.label)), "group_by")
		out["group_by"] = df.fieldname
		if df.fieldtype in DATE_TYPES:
			out["date_group"] = cstr(spec.get("date_group") or "day")
			if out["date_group"] not in DATE_GROUPS:
				raise _bad(_("Dates group by day, week or month."), "date_group")

	measure = cstr(spec.get("measure") or "count")
	if measure not in MEASURES:
		raise _bad(_("The measure is count, sum or avg."), "measure")
	out["measure"] = measure
	if measure != "count":
		if not spec.get("measure_field"):
			raise _bad(_("A sum or an average needs measure_field, the number to add up."), "measure_field")
		df = _name(doctype, spec.get("measure_field"), allow_status=False)
		if df.fieldtype not in NUMBER_TYPES:
			raise _bad(_("{0} isn't a number.").format(_(df.label)), "measure_field")
		out["measure_field"] = df.fieldname
	return out


def fields(doctype: str) -> dict:
	"""What a report on `doctype` may use: {doctype, fields: [{field, label, type, options, group, measure, date}]}.
	Options for a Select; status_category with its categories for a type whose statuses people name (ADR-0006)."""
	doctype = cstr(doctype).strip()
	if doctype not in TYPES:
		raise _not_allowed(_("A report can't read {0}.").format(doctype or _("that")))
	if not frappe.has_permission(doctype, "read"):
		raise VectoError("NOT_PERMITTED", _("You can't read {0}.").format(_(doctype)), _("Ask a TMS Admin."))
	out = []
	if doctype in STATUS_DOCTYPES:
		out.append(
			{
				"field": STATUS_CATEGORY,
				"label": _("Status Category"),
				"type": "Select",
				"options": category_options(doctype),
				"group": True,
				"measure": False,
				"date": False,
			}
		)
	meta = frappe.get_meta(doctype)
	for name in (*[df.fieldname for df in meta.fields], *STANDARD_DATES):
		df = _field(doctype, name)
		if not df or (doctype in STATUS_DOCTYPES and name == "status"):
			continue  # status_category instead (ADR-0006)
		out.append(
			{
				"field": df.fieldname,
				"label": _(df.label),
				"type": df.fieldtype,
				"options": [o for o in cstr(df.options).split("\n") if o]
				if df.fieldtype == "Select"
				else None,
				"links_to": df.options if df.fieldtype == "Link" else None,
				"group": df.fieldtype in GROUP_TYPES,
				"measure": df.fieldtype in NUMBER_TYPES,
				"date": df.fieldtype in DATE_TYPES,
			}
		)
	return {"doctype": doctype, "fields": out}


# --- running -------------------------------------------------------------------------------------------------------
def _categories(doctype: str) -> dict[str, str]:
	"""{status: category} for a type's configurable status."""
	return {r.name: r.category for r in frappe.get_all(STATUS_DOCTYPES[doctype], fields=["name", "category"])}


def _filters(spec: dict, counted: dict | None = None) -> list:
	out = []
	categories = _categories(spec["doctype"]) if spec["doctype"] in STATUS_DOCTYPES else {}
	for field, op, value in spec["filters"]:
		if field == STATUS_CATEGORY:
			wanted = set(value if isinstance(value, list) else [value])
			names = [s for s, c in categories.items() if c in wanted] or [""]
			out.append(["status", "not in" if op in ("!=", "not in") else "in", names])
		elif op == "is set":
			out.append([field, "is", "set"])
		elif op == "is not set":
			out.append([field, "is", "not set"])
		else:
			out.append([field, op, value])
	if counted:
		first, last = getdate(counted["from"]), getdate(counted["to"])
		df = _field(spec["doctype"], spec["date_field"])
		if df.fieldtype == "Date":
			out.append([spec["date_field"], "between", [str(first), str(last)]])
		else:
			out.append([spec["date_field"], ">=", f"{first} 00:00:00"])
			out.append([spec["date_field"], "<", f"{last + timedelta(days=1)} 00:00:00"])
	return out


def _unit_field(doctype: str, fieldname: str) -> tuple[str | None, str | None]:
	"""(field holding the measure's unit, "currency" or "unit"): money is kept per currency, a weight per its UOM
	(AGENTS.md §4: value + UOM), so a sum never adds dollars to euros or pounds to kilograms."""
	meta = frappe.get_meta(doctype)
	df = meta.get_field(fieldname)
	if df.fieldtype == "Currency":
		# A currency field names its currency field in options ("currency"), else it is in the company's currency.
		options = cstr(df.options)
		field, kind = (options if options and meta.get_field(options) else None), "currency"
	else:
		uom = meta.get_field(f"{fieldname}_uom")
		field, kind = (uom.fieldname if uom and uom.fieldtype == "Link" else None), "unit"
	if field and not _field(doctype, field):
		# Its unit is one the viewer mayn't read (a higher permission level): adding it up without would mix units.
		raise _not_allowed(_("{0} can't be added up in a report here.").format(_(df.label)))
	return field, kind


def _bucket(value, date_group: str) -> str | None:
	if not value:
		return None
	day = getdate(value)
	if date_group == "week":
		return str(day - timedelta(days=day.weekday()))  # the week's Monday
	if date_group == "month":
		return day.strftime("%Y-%m")
	return str(day)


def _labels(spec: dict, keys: set) -> dict:
	"""How each group reads: a linked record by its title (only one the person may read), an option or a category in
	their language, a date as the date."""
	field = spec.get("group_by")
	if not field:
		return {}
	if field == STATUS_CATEGORY:
		return {k: _(k) for k in keys if k}
	df = _field(spec["doctype"], field)
	if df.fieldtype == "Link" and df.options == "User":
		# A person's full name, as Vecto shows it everywhere (a dispatcher, an owner), not their login.
		# In one query, not one per person. A person's full name isn't private to desk users: Frappe sends every
		# user's name to each of them at sign-in (boot user_info, for avatars and Assigned To).
		names = frappe.get_all(
			"User", filters={"name": ["in", [k for k in keys if k] or [""]]}, fields=["name", "full_name"]
		)
		full = {u.name: u.full_name for u in names}
		return {k: full.get(k) or k for k in keys if k}
	if df.fieldtype == "Link":
		meta = frappe.get_meta(df.options)
		title = meta.title_field or "name"
		titles = reports._titles(df.options, title, keys)
		return {k: cstr(titles.get(k)) or _("A record you can't open") for k in keys if k}
	if df.fieldtype == "Select":
		return {k: _(k) for k in keys if k}
	if df.fieldtype == "Check":
		return {k: _("Yes") if cint(k) else _("No") for k in keys}
	return {k: cstr(k) for k in keys if k}


def _counted(spec: dict) -> dict | None:
	"""The days a run counts, worked out once: a rolling range read again later could have moved past midnight."""
	if not spec.get("date_field"):
		return None
	first, last = reports.date_range(spec["period"], spec.get("from"), spec.get("to"))
	label = _(_field(spec["doctype"], spec["date_field"]).label)
	return {"from": str(first), "to": str(last), "field": label}


def describe(spec: dict) -> dict:
	"""The spec in words, as board 185 shows it: Data, Period, Grouped By, Measure."""
	doctype = spec["doctype"]
	data = _(PLURAL[doctype])
	for field, op, value in spec["filters"]:
		df = _name(doctype, field)
		shown = (
			", ".join(_(cstr(v)) for v in value)
			if isinstance(value, list)
			else ("" if value is None else _(cstr(value)))
		)
		data += ", " + f"{_(df.label)} {op} {shown}".strip()
	if spec.get("date_field"):
		label = _(_field(doctype, spec["date_field"]).label)
		period = {
			"30d": _("The last 30 days, counted from the day it's opened"),
			"90d": _("The last 90 days, counted from the day it's opened"),
			"year": _("This year so far, counted from the day it's opened"),
		}.get(spec["period"]) or _("{0} to {1}").format(spec["from"], spec["to"])
		period = f"{period} ({label})"
	else:
		period = _("All time")
	if spec.get("group_by"):
		grouped = _(_name(doctype, spec["group_by"]).label)
		if spec.get("date_group"):
			grouped += (
				" · " + {"day": _("by day"), "week": _("by week"), "month": _("by month")}[spec["date_group"]]
			)
	else:
		grouped = _("Not grouped")
	if spec["measure"] == "count":
		measure = _("Number of {0}").format(_(PLURAL[doctype]))
	else:
		label = _(_field(doctype, spec["measure_field"]).label)
		if spec["measure"] == "avg":
			measure = _("Average {0}").format(label)
		else:
			# A field already called a total (Total Sell) isn't "Total Total Sell".
			total = _("Total")
			measure = label if label.lower().startswith(total.lower()) else _("Total {0}").format(label)
	return {"data": data, "period": period, "grouped_by": grouped, "measure": measure}


def run(spec) -> dict:
	"""Runs a report as the person asking: {spec, rows: [{key, label, value, count, currency}], columns, total,
	left_out, show_as, description}. Raises VectoError INVALID_VALUE, NOT_ALLOWED, NOT_PERMITTED or
	TOO_MANY_RECORDS."""
	spec = check(spec)
	# Always the person asking: the titles of linked records are read as them too (reports._titles).
	user = frappe.session.user
	doctype = spec["doctype"]
	if not frappe.has_permission(doctype, "read", user=user):
		raise VectoError(
			"NOT_PERMITTED",
			_("You can't read {0}, so this report shows nothing for you.").format(_(doctype)),
			_("Ask a TMS Admin."),
		)
	group = spec.get("group_by")
	read_group = "status" if group == STATUS_CATEGORY else group
	measure_field = spec.get("measure_field")
	unit_field, unit_kind = _unit_field(doctype, measure_field) if measure_field else (None, None)
	fields = ["name", *{f for f in (read_group, measure_field, unit_field) if f}]
	counted = _counted(spec)
	rows = frappe.get_list(
		doctype,
		filters=_filters(spec, counted),
		fields=fields,
		limit_page_length=MAX_RECORDS + 1,
		order_by="name asc",
		user=user,
	)
	if len(rows) > MAX_RECORDS:
		raise VectoError(
			"TOO_MANY_RECORDS",
			_("This report reads more than {0} records.").format(f"{MAX_RECORDS:,}"),
			_("Add a filter or a shorter date range."),
		)
	categories = _categories(doctype) if group == STATUS_CATEGORY else {}
	company = reports._company_currency() if unit_kind == "currency" and not unit_field else None
	precisions: dict = {}

	def precision(unit):
		# The measure field's own precision; money's follows its currency (AGENTS.md §4), so 1.234 KWD stays 1.234.
		if unit not in precisions:
			currency = unit if unit_kind == "currency" else None
			found = frappe.get_precision(doctype, measure_field, currency=currency)
			precisions[unit] = (
				2 if found is None else cint(found)
			)  # 0 is a real precision (a currency with no cents)
		return precisions[unit]

	buckets: dict[tuple, dict] = {}
	for r in rows:
		if group == STATUS_CATEGORY:
			key = categories.get(r.status)
		elif group and spec.get("date_group"):
			key = _bucket(r.get(group), spec["date_group"])
		elif group:
			# Empty and never set read the same: one "(None)" group, not two.
			key = cstr(r.get(group)) or None
		else:
			key = ""
		unit = (cstr(r.get(unit_field)) or None) if unit_field else company
		b = buckets.setdefault((key, unit), {"count": 0, "sum": 0.0, "n": 0})
		b["count"] += 1
		if measure_field and r.get(measure_field) is not None:
			b["sum"] = flt(b["sum"] + flt(r.get(measure_field)), 9)
			b["n"] += 1
	labels = _labels(spec, {k for k, _c in buckets})
	out = []
	for (key, unit), b in buckets.items():
		if spec["measure"] == "count":
			value = b["count"]
		elif spec["measure"] == "sum":
			value = flt(b["sum"], precision(unit))
		else:
			value = flt(b["sum"] / b["n"], precision(unit)) if b["n"] else None
		label = (labels.get(key) or _("(None)")) if group else _("All")
		out.append(
			{
				"key": key,
				"label": label,
				"value": value,
				"count": b["count"],
				"currency": unit if unit_kind == "currency" else None,
				"unit": unit if unit_kind == "unit" else None,
			}
		)
	# The largest groups are kept; ties by label, so the same data always reads the same way. Dates then read in order.
	out.sort(key=lambda r: (-(r["value"] or 0), r["label"], r["currency"] or r["unit"] or ""))
	left_out = max(0, len(out) - MAX_GROUPS)
	shown = out[:MAX_GROUPS]
	if spec.get("date_group"):
		shown.sort(key=lambda r: (r["key"] is None, r["key"] or "", r["currency"] or r["unit"] or ""))
	desc = describe(spec)
	return {
		"spec": spec,
		"rows": shown,
		"left_out": left_out,
		"total": len(rows),
		"show_as": spec["show_as"],
		"description": desc,
		"columns": [
			{"key": "label", "label": desc["grouped_by"] if group else _("Records")},
			{"key": "value", "label": desc["measure"]},
		],
		# The days it counted, for a rolling range too, so a screen can offer to keep them fixed (board 185).
		"range": counted,
		"currencies": sorted({r["currency"] for r in shown if r["currency"]}),
		"units": sorted({r["unit"] for r in shown if r["unit"]}),
	}


# --- who may -------------------------------------------------------------------------------------------------------
def _roles(user: str) -> set:
	from vecto.services.chat import _roles as roles_of

	return roles_of(user)


def can_save(user: str | None = None) -> bool:
	"""Anyone who can chat with Vecto AI now (decision 5)."""
	from vecto.services import chat

	user = user or frappe.session.user
	return chat._desk_user(user) and bool(chat.state(user)["ready"])


def shareable_roles(user: str | None = None) -> list[str]:
	"""The roles a person may share with: those they hold; a TMS Admin any TMS role (decision 5)."""
	from vecto.install import TMS_ROLES

	user = user or frappe.session.user
	tms = [
		r
		for r in TMS_ROLES
		if r not in ("TMS Customer", "TMS Carrier Portal", "Vecto Agent", "EDI Connector")
	]
	if settings.can_manage(user):
		return tms
	held = _roles(user)
	return [r for r in tms if r in held]


def _shared_with(names: list[str]) -> dict[str, list[str]]:
	out: dict[str, list[str]] = {}
	for r in frappe.get_all(
		ROLE_TABLE,
		filters={"parenttype": DOCTYPE, "parent": ["in", names or [""]]},
		fields=["parent", "role"],
		order_by="idx asc",
	):
		out.setdefault(r.parent, []).append(r.role)
	return out


def get_permission_query_conditions(user: str | None = None) -> str:
	"""Lists (Vecto, Desk, REST): the person's own reports, and those shared with one of their roles."""
	user = user or frappe.session.user
	if user == "Administrator":
		return ""
	report, role = DocType(DOCTYPE), DocType(ROLE_TABLE)
	shared = (
		frappe.qb.from_(role)
		.select(role.parent)
		.where((role.parenttype == DOCTYPE) & role.role.isin(sorted(_roles(user)) or [""]))
	)
	condition = (report.owner == user) | ((report.only_me == 0) & report.name.isin(shared))
	# Query Builder escapes the values; Frappe's hook takes the condition as SQL text.
	return f"({condition.get_sql(quote_char='`', with_namespace=True)})"


def has_permission(doc, ptype: str = "read", user: str | None = None) -> bool:
	"""Read: the owner and the roles it is shared with. Change: only its owner. Delete: its owner or a TMS Admin."""
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	# The stored owner, never the one sent with a save (Frappe checks write on the document as sent).
	mine = doc.is_new() or frappe.db.get_value(DOCTYPE, doc.name, "owner") == user
	if ptype in ("read", "select", "print", "export"):
		if mine:
			return True
		return not cint(doc.get("only_me")) and bool({r.role for r in doc.get("roles") or []} & _roles(user))
	if ptype == "delete":
		return mine or settings.can_manage(user)
	if ptype in ("write", "create"):
		return mine
	return False


# --- every door ----------------------------------------------------------------------------------------------------
@contextmanager
def _service_save():
	before = frappe.flags.vecto_ai_reports_save
	frappe.flags.vecto_ai_reports_save = True
	try:
		yield
	finally:
		frappe.flags.vecto_ai_reports_save = before


def validate_report(doc) -> None:
	"""On every save, also through Desk, REST and the generic tools: the spec is a valid report and only this service
	changes it; roles are ones the owner may share with; the chat it came from is the owner's."""
	owner = doc.owner if not doc.is_new() else frappe.session.user
	before = doc.get_doc_before_save()
	if before and before.owner != doc.owner:
		# Frappe checks write permission on the document as sent: a viewer naming themselves owner would pass it.
		frappe.throw(_("A report's owner doesn't change."), frappe.PermissionError)
	if doc.is_new() and not can_save(owner):
		frappe.throw(_("Saving reports is for people who use Vecto AI."), frappe.PermissionError)
	if before and not frappe.flags.vecto_ai_reports_save:
		for field in ("spec", "conversation", "message"):
			if cstr(before.get(field)) != cstr(doc.get(field)):
				frappe.throw(
					_("{0} is set by Vecto AI when a report is saved.").format(doc.meta.get_label(field)),
					frappe.ValidationError,
				)
	try:
		spec = check(doc.spec)
	except VectoError as e:
		frappe.throw(e.message, frappe.ValidationError)
	doc.spec = json.dumps(spec, sort_keys=True)
	doc.show_as = spec["show_as"]
	doc.record_type = spec["doctype"]
	if cint(doc.only_me):
		# A private report keeps no roles: sharing it later picks them again, and they are checked then.
		doc.set("roles", [])
	roles = [r.role for r in doc.get("roles") or []]
	allowed = set(shareable_roles(owner))
	refused = [r for r in roles if r not in allowed]
	changed_roles = not before or sorted(r.role for r in before.get("roles") or []) != sorted(roles)
	if refused and changed_roles:
		frappe.throw(
			_("You can share only with roles you hold: not {0}.").format(", ".join(refused)),
			frappe.ValidationError,
		)
	if not cint(doc.only_me) and not roles:
		frappe.throw(_("Pick the roles that may see it, or Only Me."), frappe.ValidationError)
	# The chat it came from is checked when it is set, not on later saves: a deleted chat keeps its reports editable.
	source_set = not before or (before.conversation, before.message) != (doc.conversation, doc.message)
	if not source_set:
		return
	if doc.conversation and frappe.db.get_value("Vecto AI Conversation", doc.conversation, "person") != owner:
		frappe.throw(_("A report comes from one of your own chats."), frappe.ValidationError)
	if doc.message and (
		not doc.conversation
		or frappe.db.get_value("Vecto AI Message", doc.message, "conversation") != doc.conversation
	):
		frappe.throw(_("The answer isn't in that chat."), frappe.ValidationError)


# --- the tools -----------------------------------------------------------------------------------------------------
FIELDS = ("title", "only_me", "roles", "show_as", "period", "from", "to")


def _result(dry_run: bool, **extra) -> dict:
	return {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": [], **extra}


def _who(only_me, roles: list[str]) -> str:
	return _("Only you") if cint(only_me) else ", ".join([_("You"), *[_(r) for r in roles]])


def _commit(doc, result: dict, savepoint: str, dry_run: bool) -> bool:
	mark = realtime_mark()
	frappe.db.savepoint(savepoint)
	try:
		with _service_save():
			doc.insert() if doc.is_new() else doc.save()
	except frappe.ValidationError as e:
		rollback_quietly(savepoint, mark)
		clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e) or _("The report couldn't be saved."))]
		return False
	if dry_run:
		rollback_quietly(savepoint, mark)
	return True


def _sharing(values: dict, errors: list) -> tuple[int | None, list[str] | None]:
	only_me = None
	if "only_me" in values:
		# Only a clear yes or no: cint("true") is 0, which would share a report meant to be private.
		flag = values["only_me"]
		flag = flag.strip().lower() if isinstance(flag, str) else flag
		if flag in (True, 1, "1", "true", "yes"):
			only_me = 1
		elif flag in (False, 0, "0", "false", "no"):
			only_me = 0
		else:
			errors.append(_error("INVALID_OPTION", _("Only Me is true or false."), field="only_me"))
	roles = None
	if "roles" in values:
		v = values["roles"]
		if not isinstance(v, list | tuple) or not all(isinstance(r, str) and r.strip() for r in v):
			errors.append(_error("INVALID_OPTION", _("Roles must be a list of role names."), field="roles"))
		else:
			roles = sorted({r.strip() for r in v})
			refused = [r for r in roles if r not in set(shareable_roles())]
			if refused:
				errors.append(
					_error(
						"ROLE_NOT_ALLOWED",
						_("You can share only with roles you hold: not {0}.").format(", ".join(refused)),
						_("Pick from your own roles, or Only Me."),
						field="roles",
					)
				)
	return only_me, roles


def save(values: dict, *, dry_run: bool = True) -> dict:
	"""Save a chat answer's report. values: title, spec, only_me, roles, conversation, message. Returns {ok, dry_run,
	replayed, report, number, preview, errors}."""
	result = _result(dry_run, report=None, number=None)
	if not can_save() or not frappe.has_permission(DOCTYPE, "create"):
		result["errors"] = [
			_error(
				"NOT_PERMITTED", _("Saving reports is for people who use Vecto AI."), _("Ask a TMS Admin.")
			)
		]
		return result
	if values is not None and not isinstance(values, dict):
		result["errors"] = [_error("INVALID_VALUE", _("values is an object."), field="values")]
		return result
	values = dict(values or {})
	errors = [
		_error("FIELD_NOT_EDITABLE", _("{0} can't be set here.").format(k), field=k)
		for k in values
		if k not in ("title", "spec", "only_me", "roles", "conversation", "message")
	]
	title = cstr(values.get("title")).strip()
	if not title:
		errors.append(_error("REQUIRED", _("Report Name is required."), field="title"))
	elif len(title) > 140:
		errors.append(_error("INVALID_VALUE", _("Report Name is at most 140 characters."), field="title"))
	try:
		spec = check(values.get("spec"))
	except VectoError as e:
		errors.append(_error(e.code, e.message, e.hint, field=getattr(e, "field", None) or "spec"))
		spec = None
	values.setdefault("only_me", 1)
	values.setdefault("roles", [])
	only_me, roles = _sharing(values, errors)
	if not errors and not only_me and not roles:
		errors.append(_error("REQUIRED", _("Pick the roles that may see it, or Only Me."), field="roles"))
	conversation, message = cstr(values.get("conversation")) or None, cstr(values.get("message")) or None
	if conversation and not frappe.db.exists(
		"Vecto AI Conversation", {"name": conversation, "person": frappe.session.user}
	):
		errors.append(_error("NOT_FOUND", _("That chat isn't one of yours."), field="conversation"))
	if errors:
		result["errors"] = errors
		return result
	doc = frappe.new_doc(DOCTYPE)
	doc.update(
		{
			"title": title,
			"spec": json.dumps(spec, sort_keys=True),
			"only_me": only_me,
			"conversation": conversation,
			"message": message,
		}
	)
	doc.set("roles", [] if only_me else [{"role": r} for r in roles])
	shown_roles = [] if only_me else roles
	result["preview"] = preview(
		changes=[
			field_change(
				DOCTYPE,
				None,
				"title",
				None,
				f"{title} · {_('bar chart') if spec['show_as'] == 'bar' else _('table')}",
			),
			field_change(DOCTYPE, None, "where", None, _("Reports · From Vecto AI")),
			field_change(DOCTYPE, None, "who_can_see", None, _who(only_me, shown_roles)),
			field_change(
				DOCTYPE,
				None,
				"source",
				None,
				_("Linked to this chat; the chat keeps its answer as it was")
				if conversation
				else _("Vecto AI"),
			),
		],
		notifications=[
			_(
				"Saves the question, not the numbers. It runs again each time someone opens it, with their permissions."
			)
		],
	)
	if not _commit(doc, result, "ai_reports_save", dry_run):
		return result
	result["ok"] = True
	if not dry_run:
		result.update(report=doc.name, number=doc.report_number)
	return result


def _own(report: str, ptype: str):
	if not report or not frappe.db.exists(DOCTYPE, report):
		return None, _error("NOT_FOUND", _("Report not found."))
	# Locked before `modified` is compared, and held through the save or delete: an edit committed in between would
	# otherwise be overwritten or deleted unseen.
	doc = frappe.get_doc(DOCTYPE, report, for_update=True)
	# One you can't see reads as missing. A TMS Admin may delete any report by its ID (decision 5) without being able to
	# open it: its numbers stay theirs to see only through a role it is shared with.
	admin_delete = ptype == "delete" and settings.can_manage()
	if not admin_delete and not frappe.has_permission(DOCTYPE, "read", doc):
		return None, _error("NOT_FOUND", _("Report not found."))
	if not frappe.has_permission(DOCTYPE, ptype, doc):
		who = (
			_("Only its owner or a TMS Admin can delete it.")
			if ptype == "delete"
			else _("Only its owner can change it.")
		)
		return None, _error("NOT_PERMITTED", who, _("Ask its owner."))
	return doc, None


def _shown_name(doc) -> str:
	"""The report's name for someone who may open it, else its number (a TMS Admin deleting one by ID)."""
	return doc.title if frappe.has_permission(DOCTYPE, "read", doc) else doc.report_number


def _stale(doc, modified: str | None) -> dict | None:
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		return _error(
			"RECORD_CHANGED",
			_("{0} was changed after you opened it.").format(_shown_name(doc)),
			_("Open it again, then make your change."),
		)
	return None


def update(report: str, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Its owner renames it, changes who sees it, how it shows, or its date range. Returns {ok, dry_run, replayed,
	report, modified, preview, errors}."""
	result = _result(dry_run, report=report, modified=None)
	doc, error = _own(report, "write")
	if error:
		result["errors"] = [error]
		return result
	result["modified"] = cstr(doc.modified)
	if stale := _stale(doc, modified):
		result["errors"] = [stale]
		return result
	if values is not None and not isinstance(values, dict):
		result["errors"] = [_error("INVALID_VALUE", _("values is an object."), field="values")]
		return result
	values = dict(values or {})
	errors = [
		_error("FIELD_NOT_EDITABLE", _("{0} can't be changed here.").format(k), field=k)
		for k in values
		if k not in FIELDS
	]
	spec = json.loads(doc.spec)
	new_spec = dict(spec)
	if "show_as" in values:
		new_spec["show_as"] = cstr(values["show_as"])
	if {"period", "from", "to"} & set(values):
		if not spec.get("date_field"):
			errors.append(_error("INVALID_VALUE", _("This report has no date range."), field="period"))
		else:
			bounds = {k: values[k] for k in ("from", "to") if values.get(k)}
			# From and To without a period make a fixed range, as in check(); with a rolling period, check() refuses.
			period = values.get("period") or ("custom" if bounds else spec.get("period"))
			new_spec["period"] = cstr(period)
			new_spec.pop("from", None), new_spec.pop("to", None)
			if new_spec["period"] == "custom":
				new_spec.update({"from": spec.get("from"), "to": spec.get("to"), **bounds})
			else:
				new_spec.update(bounds)
	try:
		new_spec = check(new_spec)
	except VectoError as e:
		errors.append(_error(e.code, e.message, e.hint, field=getattr(e, "field", None) or "spec"))
	only_me, roles = _sharing(values, errors)
	title = cstr(values["title"]).strip() if "title" in values else doc.title
	if not title:
		errors.append(_error("REQUIRED", _("Report Name is required."), field="title"))
	old_roles = sorted(r.role for r in doc.roles)
	only_me = cint(doc.only_me) if only_me is None else only_me
	roles = old_roles if roles is None else roles
	if only_me:
		roles = []
	if not errors and not only_me and not roles:
		errors.append(_error("REQUIRED", _("Pick the roles that may see it, or Only Me."), field="roles"))
	if errors:
		result["errors"] = errors
		return result
	diff = []
	if title != doc.title:
		diff.append(field_change(DOCTYPE, doc.name, "title", doc.title, title))
		doc.title = title
	if (cint(doc.only_me), old_roles) != (only_me, roles):
		diff.append(
			field_change(DOCTYPE, doc.name, "who_can_see", _who(doc.only_me, old_roles), _who(only_me, roles))
		)
		doc.only_me = only_me
		doc.set("roles", [{"role": r} for r in roles])
	if new_spec != spec:
		before, after = describe(spec), describe(new_spec)
		if before["period"] != after["period"]:
			diff.append(field_change(DOCTYPE, doc.name, "period", before["period"], after["period"]))
		if spec["show_as"] != new_spec["show_as"]:
			diff.append(field_change(DOCTYPE, doc.name, "show_as", spec["show_as"], new_spec["show_as"]))
		doc.spec = json.dumps(new_spec, sort_keys=True)
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	result["preview"] = preview(
		changes=diff, notifications=[_("People see the change the next time they open it.")]
	)
	if not _commit(doc, result, "ai_reports_update", dry_run):
		return result
	result["ok"] = True
	if not dry_run:
		result["modified"] = cstr(frappe.db.get_value(DOCTYPE, doc.name, "modified"))
	return result


def delete(report: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Its owner or a TMS Admin deletes it. The chat it came from keeps its answer. Returns {ok, dry_run, replayed,
	report, preview, errors}."""
	result = _result(dry_run, report=report)
	doc, error = _own(report, "delete")
	if error:
		result["errors"] = [error]
		return result
	if stale := _stale(doc, modified):
		result["errors"] = [stale]
		return result
	result["preview"] = preview(
		# A TMS Admin deletes by ID a report they may not open: its name stays unseen, the number says which.
		changes=[
			field_change(
				DOCTYPE,
				doc.name,
				"title",
				_shown_name(doc),
				None,
			)
		],
		notifications=[_("Nobody can open it after this. The chat it came from keeps its answer.")],
	)
	mark = realtime_mark()
	frappe.db.savepoint("ai_reports_delete")
	try:
		frappe.delete_doc(DOCTYPE, doc.name)
	except (frappe.ValidationError, frappe.LinkExistsError) as e:
		rollback_quietly("ai_reports_delete", mark)
		clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e))]
		return result
	if dry_run:
		rollback_quietly("ai_reports_delete", mark)
	result["ok"] = True
	return result


def _row(r, shared: dict) -> dict:
	roles = shared.get(r.name, [])
	return {
		"name": r.name,
		"number": r.report_number,
		"title": r.title,
		"record_type": r.record_type,
		"show_as": r.show_as,
		"owner": r.owner,
		"owner_name": frappe.utils.get_fullname(r.owner),
		"mine": r.owner == frappe.session.user,
		# What the person may do with it, as update and delete decide (only its owner changes it; its owner or a
		# TMS Admin deletes it), so a screen doesn't work the rule out itself.
		"can_edit": r.owner == frappe.session.user,
		"can_delete": r.owner == frappe.session.user or settings.can_manage(),
		"only_me": bool(cint(r.only_me)),
		"roles": [] if cint(r.only_me) else roles,
		"modified": cstr(r.modified),
		"conversation": r.conversation if r.owner == frappe.session.user else None,
	}


def list_reports(cursor: str | None = None, limit: int = 20, search: str | None = None) -> dict:
	"""The reports the person may open, newest first: {items, next_cursor, can_save, shareable_roles}."""
	if not frappe.has_permission(DOCTYPE, "read"):
		raise frappe.PermissionError
	limit = max(1, min(cint(limit) or 20, MAX_LIST))
	start = max(0, cint(cursor))
	filters = [["title", "like", f"%{cstr(search).strip()}%"]] if cstr(search).strip() else []
	rows = frappe.get_list(
		DOCTYPE,
		filters=filters,
		fields=[
			"name",
			"report_number",
			"title",
			"record_type",
			"show_as",
			"owner",
			"only_me",
			"modified",
			"conversation",
		],
		order_by="modified desc, name desc",
		limit_start=start,
		limit_page_length=limit + 1,
	)
	more = len(rows) > limit
	rows = rows[:limit]
	shared = _shared_with([r.name for r in rows])
	return {
		"items": [_row(r, shared) for r in rows],
		"next_cursor": str(start + limit) if more else None,
		"can_save": can_save(),
		"shareable_roles": shareable_roles(),
	}


def open_report(report: str, period: str | None = None) -> dict:
	"""A saved report run now for the person opening it: {report: row, result}. Raises NOT_FOUND for one they can't
	see. `period` (30d, 90d, year) runs it for another rolling range without saving it; INVALID_VALUE otherwise."""
	if not report or not frappe.db.exists(DOCTYPE, report):
		raise VectoError("NOT_FOUND", _("Report not found."))
	doc = frappe.get_doc(DOCTYPE, report)
	if not frappe.has_permission(DOCTYPE, "read", doc):
		raise VectoError("NOT_FOUND", _("Report not found."))
	row = frappe._dict(doc.as_dict())
	spec = json.loads(doc.spec)
	if period:
		if period not in ("30d", "90d", "year") or not spec.get("date_field"):
			raise VectoError("INVALID_VALUE", _("Pick 30d, 90d or year for a report with a date range."))
		spec = {k: v for k, v in spec.items() if k not in ("from", "to")} | {"period": period}
	return {"report": _row(row, {doc.name: [r.role for r in doc.roles]}), "result": run(spec)}


def check_share(doc, method=None) -> None:
	"""DocShare validate: a saved report is shared through its roles only. Frappe applies a share after the role and
	permission hooks, so a share would open an Only Me report, or one to people outside its roles."""
	if doc.share_doctype == DOCTYPE:
		frappe.throw(
			_("A saved report is shared by picking roles in Who Can See It, not with a share."),
			frappe.ValidationError,
		)
