# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Carriers (brief 0022): manual compliance, search, one carrier, create and edit.

Compliance is entered by hand; a registry check (brief 0027, `compliance_check`) overwrites authority and safety and
records whether the carrier may operate. Each finding is a reason code; the carrier's Compliance Policy (brief 0030,
`compliance_policy`: its region's, or the default region's when it has none) gives each an action, and the state is
the worst one, worst first:
- `blocked`: a Block reason: status Do Not Use, the registry says the carrier can't operate and its Compliance Region
  is set to Blocked, or a policy rule set to Block; tendering and accepting are refused, with no override;
- `review`: a Review reason; tendering warns, and Carrier Manager or TMS Admin may override with a reason;
- `warning`: only Warn reasons, e.g. insurance or a document that expires within the rule's days;
- `compliant`.
Required documents are the active Carrier Document Types with `is_required`; code reads flags, never type names
(ADR-0006).
"""

import frappe
from frappe import _
from frappe.utils import (
	add_days,
	add_to_date,
	cint,
	cstr,
	date_diff,
	flt,
	fmt_money,
	formatdate,
	get_datetime,
	get_url_to_form,
	getdate,
	now_datetime,
	nowdate,
)

from vecto.exceptions import VectoError
from vecto.services import compliance_policy, load_activity, record_edit
from vecto.services.record_edit import RecordSpec, Table
from vecto.services.sorting import sort_key
from vecto.services.titles import add_titles, like_text

MAX_LIMIT = 50
RECENT_DAYS = 90
STATES = ("compliant", "warning", "review", "blocked")
# Carrier status is a fixed Select on Carrier (brief 0017); these two values have meaning in tendering.
BLOCKED_STATUS, INACTIVE_STATUS = "Do Not Use", "Inactive"
INSURANCE = {
	"auto": ("auto_liability_amount", "auto_liability_expiry"),
	"cargo": ("cargo_insurance_amount", "cargo_insurance_expiry"),
}
INSURANCE_FILTERS = ("expired", "within_30", "next_90")
LAST_CHECK_FILTERS = ("never", "stale")  # no registry check, or one older than the region's freshness window
SORTABLE = {
	"carrier_name",
	"mc_number",
	"dot_number",
	"compliance",
	"insurance_expiry",
	"home_base",
	"loads_90d",
	"on_time_pct",
	"contact_name",
	"last_compliance_check",
}
COMPLIANCE_FIELDS = (
	"authority_status",
	"safety_rating",
	"auto_liability_amount",
	"auto_liability_expiry",
	"cargo_insurance_amount",
	"cargo_insurance_expiry",
)


# Set only by a registry check (`compliance_check.check_carrier`), never by hand or through the edit tools.
REGISTRY_FIELDS = ("allowed_to_operate", "out_of_service", "last_compliance_check", "compliance_region")


def check_registry_fields(doc) -> None:
	"""Carrier validate: the registry fields change only through a check."""
	if doc.flags.registry_update:
		return
	before = doc.get_doc_before_save()
	for name in REGISTRY_FIELDS:
		old = before.get(name) if before else doc.meta.get_field(name).default
		if cstr(old or "") != cstr(doc.get(name) or ""):  # 0, None and "" are all "not set"
			frappe.throw(
				_("{0} is set by the registry check.").format(_(doc.meta.get_label(name))),
				frappe.PermissionError,
				title="FIELD_NOT_EDITABLE",
			)


def can_edit_compliance() -> bool:
	"""Compliance belongs to carrier managers (brief 0022)."""
	return bool({"Carrier Manager", "TMS Admin", "System Manager"} & set(frappe.get_roles()))


# --- compliance ---------------------------------------------------------------------------------------------
def compliance(carrier: str) -> dict:
	"""{state, reasons: [{code, message, field}], insurance: {auto, cargo}, documents: [...]} for one carrier."""
	from vecto.services import compliance_check  # compliance_check imports this module

	_check_read(carrier)
	return {
		**_with_set_by(carrier, compliance_map([carrier])[carrier]),
		**compliance_check.check_summary(carrier),
	}


def _with_set_by(carrier: str, state: dict) -> dict:
	"""One carrier's reasons with the region whose policy set each one and who last set that rule (board 191).
	Only for one carrier's screen and tool: lists don't need it."""
	region = (
		frappe.db.get_value("Carrier", carrier, "compliance_region") or compliance_policy.default_region()
	)
	set_by = compliance_policy.rule_set_by(region) if region else {}
	for r in state["reasons"]:
		if r["code"] in compliance_policy.RULES:
			r["region"] = region
			who = set_by.get(r["code"])
			r["set_by_title"] = who["by_title"] if who else None
			r["set_on"] = who["on"] if who else None
	return state


def compliance_map(
	carriers: list[str],
	changes: dict | None = None,
	*,
	policies: dict | None = None,
	default_region: str | None = None,
) -> dict:
	"""Compliance for several carriers in a few queries. The caller checked read permission on the carriers.
	`changes` ({carrier: {field: value}}) gives the state a write would lead to, for its preview; `policies`
	({region: rules}) and `default_region` give the state a policy change would lead to (brief 0030)."""
	if not carriers:
		return {}
	rows = frappe.get_all(
		"Carrier",
		filters={"name": ["in", carriers]},
		fields=["name", "status", *COMPLIANCE_FIELDS, *REGISTRY_FIELDS],
	)
	for row in rows:
		row.update((changes or {}).get(row.name) or {})
	docs = {}
	for d in frappe.get_all(
		"Carrier Document Detail",
		filters={"parent": ["in", carriers], "parenttype": "Carrier"},
		fields=["parent", "document_type", "file", "expiry_date"],
	):  # child rows of carriers the caller may read
		docs.setdefault(d.parent, []).append(d)
	types = frappe.get_all(
		"Carrier Document Type",
		filters={"is_active": 1},
		fields=["name", "is_required", "has_expiry"],
		order_by="document_type_name asc",
	)
	today = getdate(nowdate())
	default = default_region or compliance_policy.default_region()
	judged_by = {r.name: r.compliance_region or default for r in rows}
	rules = compliance_policy.policies_for(judged_by.values())
	rules.update(policies or {})
	regions = {
		r.name: r
		for r in frappe.get_all(
			"Compliance Region",
			filters={
				"name": ["in", list({r.compliance_region for r in rows if r.compliance_region}) or [""]]
			},
			fields=["name", "regulator", "region_name", "cant_operate_state"],
		)
	}  # configuration: how a registry answer counts, read for every carrier the caller may read
	return {
		r.name: _compliance(
			r,
			docs.get(r.name, []),
			types,
			today,
			rules.get(judged_by[r.name]) or rules[None],
			regions.get(r.compliance_region),
		)
		for r in rows
	}


def _compliance(row, docs: list, types: list, today, rules: dict, region=None) -> dict:
	"""One carrier's state under `rules` (compliance_policy.policies_for). A rule set to Off reports nothing."""
	reasons = []
	cant = "Block" if region and region.cant_operate_state == "Blocked" else "Review"

	def reason(code: str, message: str, field: str | None = None, action: str | None = None):
		action = action or rules[code]["action"]
		if action != "Off":
			entry = {"code": code, "message": message, "field": field, "action": action}
			if code in compliance_policy.RULES:  # set by the policy: the screen names the rule (board 191)
				entry["rule"] = _(compliance_policy.RULES[code].label)
			reasons.append(entry)

	# Fixed rules (brief 0030 decision 3): not policy rows
	if row.status == BLOCKED_STATUS:
		reason("DO_NOT_USE", _("Marked Do Not Use."), "status", "Block")
	elif row.status == INACTIVE_STATUS:
		reason("CARRIER_INACTIVE", _("The carrier is Inactive."), "status", "Review")
	if row.authority_status != "Active":
		reason(
			"AUTHORITY_NOT_ACTIVE",
			_("Operating authority is {0}.").format(_(row.authority_status or "Not Checked")),
			"authority_status",
		)
	if row.safety_rating == "Unsatisfactory":
		reason("SAFETY_UNSATISFACTORY", _("Safety rating is Unsatisfactory."), "safety_rating")
	if row.last_compliance_check:
		source = (region and (region.regulator or region.region_name)) or _("the registry")
		checked = getdate(row.last_compliance_check)
		if row.out_of_service:
			reason(
				"OUT_OF_SERVICE",
				_("Out of service, according to {0} on {1}.").format(source, formatdate(checked)),
				"out_of_service",
				cant,
			)
		if row.allowed_to_operate == "No":
			reason(
				"NOT_ALLOWED_TO_OPERATE",
				_("Not allowed to operate, according to {0} on {1}.").format(source, formatdate(checked)),
				"allowed_to_operate",
				cant,
			)

	insurance = {}
	labels = {"auto": _("Auto liability"), "cargo": _("Cargo insurance")}
	minimum_rule = {"auto": "AUTO_LIABILITY_BELOW_MINIMUM", "cargo": "CARGO_INSURANCE_BELOW_MINIMUM"}
	insurance_days = cint(rules["INSURANCE_EXPIRING"]["days"])
	currency = compliance_policy.carrier_currency()  # amounts and minimums share it (validate_policy)
	for kind, (amount_field, expiry_field) in INSURANCE.items():
		expiry = row.get(expiry_field)
		left = date_diff(expiry, today) if expiry else None
		if expiry is None:
			state = "missing"
			reason("INSURANCE_MISSING", _("{0} has no expiry date.").format(labels[kind]), expiry_field)
		elif left < 0:
			state = "expired"
			reason(
				"INSURANCE_EXPIRED",
				_("{0} expired on {1}.").format(labels[kind], formatdate(expiry)),
				expiry_field,
			)
		elif left <= insurance_days:
			state = "expiring"
			reason(
				"INSURANCE_EXPIRING", _("{0} expires in {1} days.").format(labels[kind], left), expiry_field
			)
		else:
			state = "ok"
		amount, minimum = flt(row.get(amount_field)), flt(rules[minimum_rule[kind]]["amount"])
		if minimum > 0 and amount < minimum:  # no minimum set: the rule reports nothing
			reason(
				minimum_rule[kind],
				_("{0} is {1}, below the {2} minimum.").format(
					labels[kind], fmt_money(amount, currency=currency), fmt_money(minimum, currency=currency)
				)
				if amount
				else _("No {0} amount on file; the minimum is {1}.").format(
					labels[kind].lower(), fmt_money(minimum, currency=currency)
				),
				amount_field,
			)
		insurance[kind] = {
			"amount": row.get(amount_field),
			"expiry": expiry,
			"days_left": left,
			"state": state,
		}

	documents = []
	document_days = cint(rules["DOCUMENT_EXPIRING"]["days"])
	for t in types:
		mine = [d for d in docs if d.document_type == t.name and d.file]
		expiries = [getdate(d.expiry_date) for d in mine if d.expiry_date] if t.has_expiry else []
		latest = max(expiries) if expiries else None
		left = date_diff(latest, today) if latest else None
		if not mine:
			state = "missing" if t.is_required else "not_on_file"
			if t.is_required:
				reason("DOCUMENT_MISSING", _("{0} isn't on file.").format(t.name), "documents")
		elif t.has_expiry and latest and left < 0:
			state = "expired"
			reason(
				"DOCUMENT_EXPIRED", _("{0} expired on {1}.").format(t.name, formatdate(latest)), "documents"
			)
		elif t.has_expiry and latest and left <= document_days:
			state = "expiring"
			reason("DOCUMENT_EXPIRING", _("{0} expires in {1} days.").format(t.name, left), "documents")
		else:
			state = "ok"
		documents.append(
			{
				"type": t.name,
				"required": bool(t.is_required),
				"has_expiry": bool(t.has_expiry),
				"on_file": bool(mine),
				"expiry": latest,
				"state": state,
			}
		)

	actions = {r["action"] for r in reasons}
	state = next(
		(compliance_policy.ACTION_STATE[a] for a in ("Block", "Review", "Warn") if a in actions), "compliant"
	)
	return {
		"state": state,
		"reasons": reasons,
		# Why tendering is refused: the first Block reason (DO_NOT_USE first), or None
		"blocked_by": next((r for r in reasons if r["action"] == "Block"), None),
		"insurance": insurance,
		"documents": documents,
	}


def text_filters(query: str) -> list:
	"""What a carrier is found by, as `or_filters`; shared by the list and Search Everything."""
	like = f"%{like_text(query)}%"
	return [["carrier_name", "like", like], ["mc_number", "like", like], ["dot_number", "like", like]]


def search_carriers(
	*,
	query: str | None = None,
	compliance_state: list[str] | None = None,
	equipment_type: str | None = None,
	home_base: str | None = None,
	insurance: str | None = None,
	last_check: str | None = None,
	sort: list[dict] | None = None,
	limit: int = 20,
	cursor: str | None = None,
) -> dict:
	"""Carriers the user can read with board 15's columns that have data. Returns {items, total, next_cursor,
	has_more}. Compliance is computed for every match so it can be filtered and sorted."""
	from vecto.services import load_query  # load_query → tendering → carrier: import when used

	limit = max(1, min(cint(limit) or 20, MAX_LIMIT))
	offset = load_query._decode_cursor(cursor)
	unknown = [s for s in compliance_state or [] if s not in STATES]
	if (
		unknown
		or (insurance and insurance not in INSURANCE_FILTERS)
		or (last_check and last_check not in LAST_CHECK_FILTERS)
	):
		raise VectoError(
			"INVALID_FILTER",
			_("Unknown filter value {0}").format(", ".join(unknown) or insurance or last_check),
			_("Compliance: {0}. Insurance: {1}. Last check: {2}.").format(
				", ".join(STATES), ", ".join(INSURANCE_FILTERS), ", ".join(LAST_CHECK_FILTERS)
			),
		)
	sort = sort or [{"field": "carrier_name", "dir": "asc"}]
	for part in sort:
		if part.get("field") not in SORTABLE or part.get("dir", "asc") not in ("asc", "desc"):
			raise VectoError(
				"INVALID_SORT",
				_("Can't sort by {0}").format(part.get("field")),
				_("Sort by one of: {0}").format(", ".join(sorted(SORTABLE))),
			)

	filters = {}
	if home_base:
		filters["city"] = home_base
	or_filters = text_filters(query) if query else None
	rows = frappe.get_list(
		"Carrier",
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name",
			"carrier_name",
			"status",
			"mc_number",
			"dot_number",
			"city",
			"state",
			"contact_name",
			"phone",
			"auto_liability_expiry",
			"cargo_insurance_expiry",
			"last_compliance_check",
		],
		limit_page_length=0,
	)
	names = [r.name for r in rows]
	equipment = _equipment(names)
	if equipment_type:
		rows = [r for r in rows if equipment_type in equipment.get(r.name, [])]
	states = compliance_map([r.name for r in rows])
	figures = _figures([r.name for r in rows])
	items = [_list_item(r, states[r.name], equipment.get(r.name, []), figures.get(r.name, {})) for r in rows]
	if compliance_state is not None:
		items = [i for i in items if i["compliance"] in compliance_state]
	if insurance:
		items = [i for i in items if _insurance_matches(i["insurance_expiry"], insurance)]
	if last_check:
		cutoff = _stale_cutoff()  # once per search, not per carrier
		items = [i for i in items if _last_check_matches(i["last_compliance_check"], last_check, cutoff)]
	for part in reversed(sort):
		name, reverse = part["field"], part.get("dir", "asc") == "desc"
		key = (
			(lambda i: STATES.index(i["compliance"]))
			if name == "compliance"
			else (lambda i: sort_key(i.get(name)))
		)
		items.sort(key=key, reverse=reverse)
		items.sort(key=lambda i: i.get(name) in (None, ""))
	page = items[offset : offset + limit]
	has_more = len(items) > offset + limit
	return {
		"items": page,
		"total": len(items),
		"next_cursor": load_query._encode_cursor(offset + limit) if has_more else None,
		"has_more": has_more,
	}


def get_carrier(name: str) -> dict:
	"""One carrier: details, equipment, compliance, documents, links, summary (90 days), recent loads, activity."""
	from vecto.services import compliance_check  # compliance_check imports this module

	_check_read(name)
	doc = frappe.get_doc("Carrier", name)
	row = frappe._dict(doc.as_dict())
	state = _with_set_by(name, compliance_map([name])[name])
	equipment = add_titles(
		[e.as_dict() for e in doc.equipment_types], {"equipment_type": ("Equipment Type", "equipment_name")}
	)
	figures = _figures([name]).get(name, {})
	return {
		**_list_item(row, state, [e.equipment_type for e in doc.equipment_types], figures),
		"status": doc.status,
		"email": doc.email,
		"address_line_1": doc.address_line_1,
		"address_line_2": doc.address_line_2,
		"zip_code": doc.zip_code,
		"notes": doc.notes,
		"authority_status": doc.authority_status,
		"safety_rating": doc.safety_rating,
		"auto_liability_amount": doc.auto_liability_amount,
		"auto_liability_expiry": doc.auto_liability_expiry,
		"cargo_insurance_amount": doc.cargo_insurance_amount,
		"cargo_insurance_expiry": doc.cargo_insurance_expiry,
		"allowed_to_operate": doc.allowed_to_operate,
		"out_of_service": bool(doc.out_of_service),
		"compliance_detail": {**state, **compliance_check.check_summary(name)},
		"equipment_types": [
			{"name": e.name, "equipment_type": e.equipment_type, "units": e.units, "notes": e.notes}
			for e in equipment
		],
		"documents": [
			{f: d.get(f) for f in ("name", "document_type", "file", "expiry_date", "notes")}
			for d in doc.documents
		],
		"erpnext_supplier": doc.erpnext_supplier,
		"portal_user": doc.portal_user,
		"summary": figures,
		"recent_loads": _recent_loads(name),
		"activity": load_activity.record_activity("Carrier", name, limit=10),
		"modified": cstr(doc.modified),
		"editable": bool(frappe.has_permission("Carrier", "write", name)),
		"can_edit_compliance": can_edit_compliance(),
	}


def _check_read(name: str) -> None:
	if not name or not frappe.db.exists("Carrier", name):
		raise frappe.DoesNotExistError(_("Carrier {0} not found").format(name))
	if not frappe.has_permission("Carrier", "read", name):
		raise frappe.PermissionError(_("Not permitted to read carrier {0}").format(name))


def _equipment(carriers: list[str]) -> dict:
	out = {}
	for e in frappe.get_all(
		"Carrier Equipment Type Detail",
		filters={"parent": ["in", carriers or [""]], "parenttype": "Carrier"},
		fields=["parent", "equipment_type"],
		order_by="idx asc",
	):  # child rows of carriers the caller read through get_list
		out.setdefault(e.parent, []).append(e.equipment_type)
	return out


def figures(carriers: list[str]) -> dict:
	"""Per carrier: loads in the last 90 days, on-time %, top lanes (as on the carrier list)."""
	return _figures(carriers)


def _figures(carriers: list[str]) -> dict:
	"""Per carrier, from loads the user may read picked up in the last 90 days (up to today): loads, on-time % (null
	until deliveries record actual times), top lane."""
	empty = {c: {"loads_90d": 0, "on_time_pct": None, "top_lane": None, "top_lanes": []} for c in carriers}
	# A role that keeps carriers but doesn't read loads (Carrier Manager) still gets the carrier screens.
	if not carriers or not frappe.has_permission("Load Order", "read"):
		return empty
	loads = add_titles(
		frappe.get_list(
			"Load Order",
			filters={
				"assigned_carrier": ["in", carriers],
				"pickup_date": ["between", [add_days(nowdate(), -RECENT_DAYS), nowdate()]],
			},
			fields=["name", "assigned_carrier", "origin", "destination"],
			limit_page_length=0,
		)
	)
	stops = frappe.get_all(
		"Load Stop Detail",
		filters={
			"parent": ["in", [l.name for l in loads] or [""]],
			"parenttype": "Load Order",
			"stop_type": "Delivery",
			"actual_datetime": ["is", "set"],
			"window_end": ["is", "set"],
		},
		fields=["parent", "actual_datetime", "window_end"],
	)  # child rows of loads already read through get_list
	by_load = {l.name: l.assigned_carrier for l in loads}
	out = {c: {"loads_90d": 0, "on_time": [0, 0], "lanes": {}} for c in carriers}
	for l in loads:
		f = out[l.assigned_carrier]
		f["loads_90d"] += 1
		if l.origin and l.destination:
			lane = f"{l.origin_title} → {l.destination_title}"
			f["lanes"][lane] = f["lanes"].get(lane, 0) + 1
	for s in stops:
		f = out[by_load[s.parent]]
		f["on_time"][1] += 1
		f["on_time"][0] += 1 if s.actual_datetime <= s.window_end else 0
	for f in out.values():
		on_time, total = f.pop("on_time")
		f["on_time_pct"] = round(on_time / total * 100, 1) if total else None
		lanes = sorted(f.pop("lanes").items(), key=lambda kv: -kv[1])
		f["top_lane"] = lanes[0][0] if lanes else None
		f["top_lanes"] = [{"lane": lane, "loads": n} for lane, n in lanes[:3]]
	return out


def _list_item(row, state: dict, equipment: list[str], figures: dict) -> dict:
	expiries = [d for d in (row.auto_liability_expiry, row.cargo_insurance_expiry) if d]
	return {
		"name": row.name,
		"carrier_name": row.carrier_name,
		"status": row.status,
		"mc_number": row.mc_number,
		"dot_number": row.dot_number,
		"compliance": state["state"],
		"compliance_reasons": [r["message"] for r in state["reasons"]],
		"insurance_expiry": min(getdate(d) for d in expiries) if expiries else None,
		"equipment": equipment,
		"home_base": ", ".join(p for p in (row.city, row.state) if p) or None,
		"city": row.city,
		"state": row.state,
		"top_lane": figures.get("top_lane"),
		"loads_90d": figures.get("loads_90d", 0),
		"on_time_pct": figures.get("on_time_pct"),
		"contact_name": row.contact_name,
		"phone": row.phone,
		"last_compliance_check": row.get("last_compliance_check"),
		"url": get_url_to_form("Carrier", row.name),
	}


def _insurance_matches(expiry, wanted: str) -> bool:
	if not expiry:
		return wanted == "expired"  # no expiry date counts as not covered
	left = date_diff(expiry, nowdate())
	return {"expired": left < 0, "within_30": 0 <= left <= 30, "next_90": 0 <= left <= 90}[wanted]


def _stale_cutoff():
	"""Checks before this are out of date: the region's freshness window (0 means every check is), 24 hours without
	a region."""
	from vecto.integrations.compliance import registry

	region = registry.region_for("dot")
	hours = cint(region.freshness_hours) if region else 24
	return add_to_date(now_datetime(), hours=-max(hours, 0))


def _last_check_matches(checked_at, wanted: str, cutoff) -> bool:
	if not checked_at:
		return True  # never checked is also out of date
	if wanted == "never":
		return False
	return get_datetime(checked_at) <= cutoff


def _recent_loads(carrier: str) -> list[dict]:
	from vecto.services import load_query  # load_query → tendering → carrier: import when used

	if not frappe.has_permission("Load Order", "read"):
		return []  # a carrier manager without load access sees the carrier, not its loads
	return load_query.search_loads(carrier=carrier, sort=[{"field": "pickup_date", "dir": "desc"}], limit=10)[
		"items"
	]


# --- create and edit -----------------------------------------------------------------------------------------
SPEC = RecordSpec(
	doctype="Carrier",
	key="carrier",
	noun="carrier",
	title_field="carrier_name",
	fields=(
		"carrier_name",
		"status",
		"mc_number",
		"dot_number",
		"contact_name",
		"phone",
		"email",
		"address_line_1",
		"address_line_2",
		"city",
		"state",
		"zip_code",
		"erpnext_supplier",
		"portal_user",
		"notes",
		*COMPLIANCE_FIELDS,
	),
	tables={
		"equipment_types": Table(
			"Carrier Equipment Type Detail", ("equipment_type", "units", "notes"), "equipment_type"
		),
		"documents": Table(
			"Carrier Document Detail", ("document_type", "file", "expiry_date", "notes"), "document_type"
		),
	},
	restricted=("status", *COMPLIANCE_FIELDS),
	may_restricted=lambda: can_edit_compliance(),  # looked up when called
	restricted_message="Only carrier managers can change {0}.",  # translated when shown
	restricted_hint="Ask a Carrier Manager or TMS Admin to change it.",
	conflict_code="CARRIER_CHANGED",
)


def create_carrier(values: dict, *, dry_run: bool = True) -> dict:
	"""Preview (dry run) or create a carrier. Returns {ok, dry_run, replayed, carrier, url, preview, errors}."""
	return record_edit.create(SPEC, values, dry_run=dry_run)


def update_carrier(name: str, changes: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Preview (dry run) or apply changes. Returns {ok, dry_run, replayed, carrier, modified, url, preview, errors}."""
	return record_edit.update(SPEC, name, changes, modified=modified, dry_run=dry_run)


# --- Settings: Document Requirements (brief 0037), carrier documents ------------------------------------------------
DOCUMENT_TYPE_FIELDS = ("is_required", "has_expiry", "is_active", "description")
DOCUMENT_TYPE_SPEC = RecordSpec(
	doctype="Carrier Document Type",
	key="document_type",
	noun="document type",
	title_field="document_type_name",
	fields=("document_type_name", *DOCUMENT_TYPE_FIELDS),
)
# The name is the record's ID: set when it is added; turn a type off and add another to change it.
DOCUMENT_TYPE_EDIT_SPEC = RecordSpec(
	doctype="Carrier Document Type",
	key="document_type",
	noun="document type",
	title_field="document_type_name",
	fields=DOCUMENT_TYPE_FIELDS,
)


def document_types() -> dict:
	"""{document_types: [{name, document_type_name, is_required, has_expiry, is_active, description, modified,
	carriers (carriers with one on file)}], can_edit}."""
	from vecto.services import settings

	rows = frappe.get_list(
		"Carrier Document Type",
		fields=["name", "document_type_name", "modified", *DOCUMENT_TYPE_FIELDS],
		order_by="document_type_name asc",
		limit_page_length=0,
	)
	held = frappe.get_all(
		"Carrier Document Detail",
		filters={"parenttype": "Carrier", "document_type": ["in", [r.name for r in rows] or [""]]},
		fields=["document_type", "parent"],
		distinct=True,
	)  # how many carriers hold each type: counts only, for the admin deciding whether to require it
	counts: dict = {}
	for h in held:
		counts.setdefault(h.document_type, set()).add(h.parent)
	return {
		"document_types": [
			{**r, "modified": str(r.modified), "carriers": len(counts.get(r.name, ()))} for r in rows
		],
		"can_edit": settings.can_manage() and bool(frappe.has_permission("Carrier Document Type", "write")),
	}


def save_document_type(
	name: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True
) -> dict:
	"""Add a carrier document type (`name` empty) or change one, preview first. TMS Admin or System Manager."""
	from vecto.services import settings
	from vecto.services.load_edit import _error

	if not settings.can_manage():
		return {
			"ok": False,
			"dry_run": bool(dry_run),
			"replayed": False,
			"document_type": name or None,
			"modified": None,
			"url": None,
			"preview": None,
			"errors": [
				_error(
					"NOT_PERMITTED",
					_("You can't change document requirements."),
					_("Ask a TMS Admin or System Manager."),
				)
			],
		}
	if name:
		return record_edit.update(DOCUMENT_TYPE_EDIT_SPEC, name, values, modified=modified, dry_run=dry_run)
	return record_edit.create(DOCUMENT_TYPE_SPEC, values, dry_run=dry_run)
