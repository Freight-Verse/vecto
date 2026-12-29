# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Cargo claims (OS&D, brief 0044): a claim on a load for damage, shortage or loss, its amounts, who pays, filing with
the carrier by email, the carrier's deadlines and the payments received.

Statuses are the business's own names over five fixed categories (ADR-0006): Collecting Evidence and Under Review
before filing, Filed, Settled and Denied. Before filing the claim's details and lines change; after filing only the
carrier's dates, payments and notes. The rules hold on every save, also from Desk, REST and the generic tools."""

import hashlib
from urllib.parse import quote as encode

import frappe
from frappe import _
from frappe.utils import (
	add_days,
	add_months,
	cint,
	cstr,
	flt,
	get_datetime,
	getdate,
	now_datetime,
	nowdate,
	validate_email_address,
)

from vecto.services import settings
from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.status import category_of as load_category

DOCTYPE = "Claim"
STATUS = "Claim Status"
CATEGORIES = ("Collecting Evidence", "Under Review", "Filed", "Settled", "Denied")
OPEN = ("Collecting Evidence", "Under Review")  # before filing: details and lines change
LIVE = (*OPEN, "Filed")  # a deadline still runs
LOAD_CATEGORIES = ("In Transit", "Delivered", "Billing", "Closed")  # the cargo moved
TYPES = ("Damage", "Shortage", "Loss")
PARTIES = ("Carrier", "Shipper", "Consignee", "Broker", "Other")
KINDS = ("Product", "Salvage", "Freight", "Other")
PAYERS = ("Carrier", "Insurer", "Other")
MONEY = 2
FILE_MONTHS, ACK_DAYS, DECIDE_DAYS = 9, 30, 120  # US carrier claim rules; Settings → Claims
PRINT_FORMAT = "Claim"
MANAGER_ROLES = {"Claims Manager", "TMS Admin", "System Manager"}

DETAIL_FIELDS = (
	"claim_type",
	"what_happened",
	"reported_by",
	"reported_on",
	"responsible_party",
	"responsible_carrier",
	"why",
	"insurer",
	"policy_number",
	"customer_remedy",
	"file_to",
	"notes",
)
CARRIER_FIELDS = ("acknowledged_on", "decided_on", "notes")  # what changes after filing
LINE_FIELDS = ("kind", "description", "amount", "source", "claimed")
AMOUNTS = ("claimed_amount", "salvage_amount", "freight_amount", "net_claim", "paid_amount")
FROM_LOAD = ("carrier", "shipper", "currency")
PLAIN_EDITABLE = {
	"Collecting Evidence": DETAIL_FIELDS,
	"Under Review": DETAIL_FIELDS,
	"Filed": CARRIER_FIELDS,
	"Settled": ("notes",),
	"Denied": ("notes",),
}
FRAMEWORK = {"modified", "modified_by", "idx", "lines", "payments", "status"}
SORTS = {
	"claim_number": "claim_number",
	"status": "status",
	"claim_type": "claim_type",
	"net_claim": "net_claim",
	"filed_on": "filed_on",
	"next_deadline": "next_deadline",
	"creation": "creation",
}


class ClaimError(frappe.ValidationError):
	pass


# --- statuses -----------------------------------------------------------------------------------------------------
def category_of(status: str | None) -> str | None:
	return frappe.db.get_value(STATUS, status, "category") if status else None


def _locked_category(status: str | None) -> str | None:
	"""The status's category as committed now, under a shared lock until this save ends (ClaimStatus.in_use)."""
	if not status:
		return None
	row = _locked_status(status)
	return row[0] if row else None


def _locked_status(status: str | None):
	"""(category, is_active) as committed now, under a shared lock until this save ends."""
	if not status:
		return None
	rows = frappe.db.sql(
		"select category, is_active from `tabClaim Status` where name = %s lock in share mode", (status,)
	)
	return rows[0] if rows else None


def default_status(category: str) -> str:
	"""The default active status of a category, else its first active one."""
	rows = frappe.get_all(
		STATUS,
		filters={"category": category, "is_active": 1},
		fields=["name"],
		order_by="is_default_for_category desc, sequence asc, name asc",
		limit=1,
	)
	if not rows:
		raise ClaimError(_("No active Claim Status in category {0}.").format(_(category)))
	return rows[0].name


def statuses_in(categories) -> list[str]:
	return frappe.get_all(STATUS, filters={"category": ["in", list(categories)]}, pluck="name")


# --- amounts and deadlines ----------------------------------------------------------------------------------------
def apply_amounts(doc) -> None:
	"""Claimed = product and other lines; Salvage comes off; Freight is added; all only for lines marked claimed."""
	sums = {k: 0.0 for k in KINDS}
	for row in doc.get("lines") or []:
		if cint(row.claimed):
			sums[row.kind if row.kind in sums else "Other"] += flt(row.amount, MONEY)
	doc.claimed_amount = flt(sums["Product"] + sums["Other"], MONEY)
	doc.salvage_amount = flt(sums["Salvage"], MONEY)
	doc.freight_amount = flt(sums["Freight"], MONEY)
	doc.net_claim = flt(doc.claimed_amount + doc.freight_amount - doc.salvage_amount, MONEY)
	doc.paid_amount = flt(sum(flt(p.amount, MONEY) for p in doc.get("payments") or []), MONEY)


def limits() -> tuple[int, int, int]:
	"""(file within months, acknowledge within days, decide within days) from Settings → Claims."""
	return (
		settings.int_setting("claim_file_within_months", FILE_MONTHS),
		settings.int_setting("claim_acknowledge_within_days", ACK_DAYS),
		settings.int_setting("claim_decide_within_days", DECIDE_DAYS),
	)


def deadlines(doc, delivery=None, bounds=None) -> dict:
	"""{file_by, acknowledge_by, decide_by}: filing counts from the load's delivery, the carrier's two from filing."""
	months, ack, decide = bounds or limits()
	if delivery is None and doc.load:
		delivery = frappe.db.get_value("Load Order", doc.load, "delivery_date")
	filed = getdate(doc.filed_on) if doc.filed_on else None
	return {
		"file_by": add_months(getdate(delivery), months) if delivery else None,
		"acknowledge_by": add_days(filed, ack) if filed else None,
		"decide_by": add_days(filed, decide) if filed else None,
	}


def next_deadline(doc, category: str | None, dates: dict):
	"""The date that comes next for this claim: filing while it isn't filed, then the carrier's answers."""
	if category in OPEN:
		return dates["file_by"]
	if category == "Filed":  # the earliest of the carrier's answers still due
		due = [
			d
			for d, done in (
				(dates["acknowledge_by"], doc.acknowledged_on),
				(dates["decide_by"], doc.decided_on),
			)
			if d and not done
		]
		return min(due) if due else None
	return None


def refresh_deadlines(load: str | None = None) -> int:
	"""Settings → Claims or a load's delivery date changed: work out the next deadline of each live claim again (of
	one load, or all). Returns how many changed. Runs as the save that changed them, so it reads every claim."""
	filters = {"status": ["in", statuses_in(LIVE) or [""]]}
	if load:
		filters["load"] = load
	rows = frappe.get_all(
		DOCTYPE,
		filters=filters,
		fields=["name", "load", "status", "filed_on", "acknowledged_on", "decided_on", "next_deadline"],
	)
	if not rows:
		return 0
	bounds = limits()
	delivered = dict(
		frappe.get_all(
			"Load Order",
			filters={"name": ["in", list({r.load for r in rows})]},
			fields=["name", "delivery_date"],
			as_list=True,
		)
	)
	categories = dict(frappe.get_all(STATUS, fields=["name", "category"], as_list=True))
	changed = 0
	for row in rows:
		# Locked and read again: a claim settled or acknowledged meanwhile gets its own state's deadline.
		r = frappe.db.get_value(
			DOCTYPE,
			row.name,
			["name", "load", "status", "filed_on", "acknowledged_on", "decided_on", "next_deadline"],
			as_dict=True,
			for_update=True,
		)
		if not r:
			continue
		due = next_deadline(r, categories.get(r.status), deadlines(r, delivered.get(r.load) or "", bounds))
		if cstr(due or "") != cstr(r.next_deadline or ""):
			frappe.db.set_value(
				DOCTYPE,
				r.name,
				{"next_deadline": due, "has_deadline": 1 if due else 0},
				update_modified=False,
			)
			changed += 1
	return changed


SETTINGS = ("claim_file_within_months", "claim_acknowledge_within_days", "claim_decide_within_days")


def validate_settings(doc) -> None:
	"""TMS Settings validate: the claim periods stay in their ranges on every save, also from Desk."""
	from vecto.services.settings import RANGES

	for field in SETTINGS:
		value = doc.get(field)
		if value in (None, ""):
			continue  # never stored: the default applies
		low, high = RANGES[field]
		if not low <= cint(value) <= high:
			frappe.throw(
				_("{0} is from {1} to {2}.").format(_(doc.meta.get_label(field)), low, high), ClaimError
			)


def on_settings_update(doc, method=None) -> None:
	"""TMS Settings saved: a changed claim limit moves the deadlines of open claims."""
	before = doc.get_doc_before_save()
	if before is None or any(cint(doc.get(f)) != cint(before.get(f)) for f in SETTINGS):
		refresh_deadlines()


def on_load_update(doc, method=None) -> None:
	"""A load's delivery date changed: its claims' filing deadline follows."""
	if doc.has_value_changed("delivery_date") and frappe.db.exists(DOCTYPE, {"load": doc.name}):
		refresh_deadlines(doc.name)


# --- validate (every save) ----------------------------------------------------------------------------------------
def validate_claim(doc) -> None:
	"""Claim validate: the rules hold for every save, also from Desk, REST and the generic tools."""
	before = None if doc.is_new() else doc.get_doc_before_save()
	doc.status = doc.status or default_status("Collecting Evidence")
	locked = _locked_status(doc.status)  # category and active as committed now, read under the lock
	if not locked:
		frappe.throw(_("Claim Status {0} not found.").format(doc.status), ClaimError)
	category, active = locked
	if (doc.is_new() or doc.has_value_changed("status")) and not active:
		frappe.throw(_("{0} is turned off in Settings → Claim Statuses.").format(doc.status), ClaimError)
	if doc.flags.vecto_category and category != doc.flags.vecto_category:
		frappe.throw(
			_("{0} was moved to category {1} in Settings just now. Try again.").format(doc.status, category),
			ClaimError,
		)
	if before and not doc.flags.vecto_claim:
		if not doc.flags.ignore_permissions and not can_manage():
			# Opening a claim is for more roles than changing it: a claim shared for writing stays theirs to read.
			frappe.throw(_("Only a Claims Manager changes a claim."), frappe.PermissionError)
		check_plain_edit(doc, before, category)
	if doc.is_new():
		if not doc.flags.vecto_claim:
			reset_plain_insert(doc, category)
		_from_load(doc)
	else:
		for (
			field
		) in FROM_LOAD:  # set from the load once; Desk can't move a claim to another carrier or customer
			doc.set(field, before.get(field))
	if doc.claim_type not in TYPES:
		frappe.throw(_("Claim Type is Damage, Shortage or Loss."), ClaimError)
	if doc.responsible_party and doc.responsible_party not in PARTIES:
		frappe.throw(_("Pick who is responsible."), ClaimError)
	if doc.responsible_party != "Carrier":
		doc.responsible_carrier = None
	elif not doc.responsible_carrier:
		doc.responsible_carrier = doc.carrier
	if doc.file_to:
		doc.file_to = cstr(doc.file_to).strip()
		if any(c in doc.file_to for c in ",; \n") or validate_email_address(doc.file_to) != doc.file_to:
			frappe.throw(_("File To is one email address: {0}").format(doc.file_to), ClaimError)
	for row in doc.get("lines") or []:
		if row.kind not in KINDS:
			frappe.throw(_("Row {0}: pick the line's kind.").format(row.idx), ClaimError)
		if flt(row.amount) < 0:
			frappe.throw(
				_("Row {0}: the amount is 0 or more; salvage comes off on its own.").format(row.idx),
				ClaimError,
			)
		row.amount = flt(row.amount, MONEY)
	for row in doc.get("payments") or []:
		if flt(row.amount, MONEY) <= 0:
			frappe.throw(_("Payment {0}: the amount is more than 0.").format(row.idx), ClaimError)
		if row.payer not in PAYERS:
			frappe.throw(_("Payment {0}: pick who paid.").format(row.idx), ClaimError)
	for field in ("acknowledged_on", "decided_on"):
		if doc.get(field):
			try:
				parsed = getdate(doc.get(field))
			except Exception:
				parsed = None
			if not parsed:
				frappe.throw(
					_("{0} is a date (YYYY-MM-DD).").format(_(doc.meta.get_label(field))), ClaimError
				)
		if doc.get(field) and getdate(doc.get(field)) > getdate(nowdate()):
			frappe.throw(_("{0} is today or earlier.").format(_(doc.meta.get_label(field))), ClaimError)
		if doc.get(field) and doc.filed_on and getdate(doc.get(field)) < getdate(doc.filed_on):
			frappe.throw(
				_("{0} is on or after the filing date.").format(_(doc.meta.get_label(field))), ClaimError
			)
	apply_amounts(doc)
	doc.next_deadline = next_deadline(doc, category, deadlines(doc))
	doc.has_deadline = 1 if doc.next_deadline else 0


def _from_load(doc) -> None:
	"""A new claim takes the load's carrier, customer and currency; the cargo has to have moved."""
	load = frappe.db.get_value(
		"Load Order", doc.load, ["name", "status", "assigned_carrier", "shipper", "currency"], as_dict=True
	)
	if not load:
		frappe.throw(_("Load {0} not found.").format(doc.load), ClaimError)
	if not doc.flags.ignore_permissions and not frappe.has_permission("Load Order", "read", load.name):
		frappe.throw(_("You can't read this load."), frappe.PermissionError)
	if load_category(load.status) not in LOAD_CATEGORIES:
		frappe.throw(
			_("{0} is {1}: a claim is opened once the cargo moved (In Transit or later).").format(
				frappe.db.get_value("Load Order", load.name, "load_number"), load.status
			),
			ClaimError,
		)
	doc.carrier, doc.shipper, doc.currency = load.assigned_carrier, load.shipper, load.currency
	doc.responsible_party = doc.responsible_party or "Carrier"
	if (
		not doc.file_to
		and doc.carrier
		and (doc.flags.ignore_permissions or frappe.has_permission("Carrier", "read", doc.carrier))
	):
		doc.file_to = frappe.db.get_value("Carrier", doc.carrier, "email")
	doc.reported_on = doc.reported_on or now_datetime()


def check_plain_edit(doc, before, moved_to: str | None) -> None:
	"""A saved claim changed without Vecto's actions: before filing its details and lines may change, after filing the
	carrier's dates and notes; the status only within its category. Payments, filing and the decision come from the
	actions. Anything else is refused, naming the fields."""
	category = category_of(before.status)
	allowed = set(PLAIN_EDITABLE.get(category, ())) | FRAMEWORK
	refused = [
		f.fieldname
		for f in doc.meta.fields
		if f.fieldname not in allowed
		and f.fieldname not in AMOUNTS
		and f.fieldname not in FROM_LOAD
		and f.fieldname not in ("next_deadline", "has_deadline")  # worked out again
		and f.fieldtype not in ("Section Break", "Column Break", "Tab Break", "Table")
		and cstr(doc.get(f.fieldname)) != cstr(before.get(f.fieldname))
	]
	if moved_to != category:
		refused.append("status")
	if category not in OPEN and _rows(doc.get("lines"), LINE_FIELDS) != _rows(
		before.get("lines"), LINE_FIELDS
	):
		refused.append("lines")
	if _rows(doc.get("payments"), PAYMENT_FIELDS) != _rows(before.get("payments"), PAYMENT_FIELDS):
		refused.append("payments")
	if refused:
		labels = ", ".join(dict.fromkeys(_(doc.meta.get_label(f)) for f in refused))
		frappe.throw(
			_("{0} is {1}: {2} can't be changed here. Use the claim's actions in Vecto.").format(
				doc.claim_number, before.status, labels
			),
			ClaimError,
		)


def reset_plain_insert(doc, category: str | None) -> None:
	"""A claim inserted without Vecto (Desk, REST, the generic tools) starts before filing, with no payments."""
	if category not in OPEN:
		frappe.throw(_("A new claim starts before filing; File moves it in Vecto."), ClaimError)
	for field in ("filed_on", "acknowledged_on", "decided_on", "settled_on", "denied_reason"):
		doc.set(field, None)
	doc.set("payments", [])


PAYMENT_FIELDS = ("paid_on", "amount", "payer", "reference")


def _rows(rows, fields) -> list:
	return [
		tuple(
			flt(r.get(f), MONEY) if f == "amount" else cint(r.get(f)) if f == "claimed" else cstr(r.get(f))
			for f in fields
		)
		for r in rows or []
	]


# --- reads --------------------------------------------------------------------------------------------------------
def is_staff(user: str | None = None) -> bool:
	"""Claims are for staff: a Website User is refused even when a claim is shared with them (Frappe grants a share's
	access without a role, so `check_share` keeps claims from being shared with them)."""
	user = user or frappe.session.user
	return user == "Administrator" or frappe.get_cached_value("User", user, "user_type") == "System User"


def _system_user() -> bool:
	return is_staff()


def check_share(doc, method=None) -> None:
	"""DocShare validate: a claim is shared only with staff, never with everyone. Frappe applies a share after the
	role and permission hooks, so this is where a Website User is kept out of Frappe's own reads of a claim."""
	if doc.share_doctype != DOCTYPE:
		return
	if cint(doc.everyone):
		frappe.throw(
			_("A claim isn't shared with everyone: share it with the people who work it."), ClaimError
		)
	if doc.user and not is_staff(doc.user):
		frappe.throw(_("A claim is shared only with staff (System Users)."), ClaimError)


def claim_url(number: str | None) -> str | None:
	return f"/vecto/claims/{encode(number, safe='')}" if number else None


def _titles(doctype: str, field: str, names) -> dict:
	names = [n for n in set(names) if n]
	if not names or not frappe.has_permission(doctype, "read"):
		return {}
	# Only records this user may read: a claim doesn't reveal a hidden carrier's or customer's name.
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


def resolve(ref: str) -> str | None:
	"""A claim's name from its name or its number."""
	if not ref:
		return None
	if frappe.db.exists(DOCTYPE, ref):
		return ref
	return frappe.db.get_value(DOCTYPE, {"claim_number": ref}, "name")


def search(
	*,
	query: str | None = None,
	status: str | None = None,
	category: str | None = None,
	carrier: str | None = None,
	shipper: str | None = None,
	load: str | None = None,
	view: str | None = None,
	sort: list | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""Claims this user may read: {items, total, next_cursor, has_more, can_create}. `view` "open" keeps claims not yet
	settled or denied; the default order is the next deadline first, then the newest."""
	if not _system_user() or not frappe.has_permission(DOCTYPE, "read"):
		raise frappe.PermissionError(_("Not permitted to read claims"))
	filters = {}
	if category:
		if category not in CATEGORIES:
			raise frappe.ValidationError(_("Unknown claim status category {0}").format(category))
		filters["status"] = ["in", statuses_in([category]) or [""]]
	for field, value in (("status", status), ("carrier", carrier), ("shipper", shipper)):
		if value:
			filters[field] = value
	if load:
		filters["load"] = frappe.db.get_value("Load Order", {"load_number": load}, "name") or load
	if view == "open":
		keep = statuses_in(LIVE)
		if status:
			keep = [status] if status in keep else []
		if category:
			keep = [k for k in keep if k in statuses_in([category])]
		filters["status"] = ["in", keep or [""]]
	elif status and category:
		filters["status"] = ["in", [status] if status in statuses_in([category]) else [""]]
	or_filters = None
	text = cstr(query).strip()
	if text:
		like = f"%{text}%"
		or_filters = {"claim_number": ["like", like]}
		for doctype, field, link in (
			("Load Order", "load_number", "load"),
			("Carrier", "carrier_name", "carrier"),
			("Shipper", "shipper_name", "shipper"),
		):
			if not frappe.has_permission(doctype, "read"):
				continue  # matched by what the reader may see; the claim number still finds it
			found = frappe.get_list(
				doctype, filters={field: ["like", like]}, pluck="name", limit_page_length=0
			)
			if found:
				or_filters[link] = ["in", found]
	order = []
	for s in sort or []:
		field = SORTS.get(cstr((s or {}).get("field")))
		if not field:
			raise frappe.ValidationError(_("Can't sort claims by {0}").format(cstr((s or {}).get("field"))))
		order.append(f"`tab{DOCTYPE}`.`{field}` {'asc' if cstr(s.get('dir')).lower() == 'asc' else 'desc'}")
	if not order:  # the next deadline first; claims without one after them
		order.append(f"`tab{DOCTYPE}`.`has_deadline` desc, `tab{DOCTYPE}`.`next_deadline` asc")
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
			"claim_number",
			"status",
			"claim_type",
			"load",
			"carrier",
			"shipper",
			"currency",
			"net_claim",
			"paid_amount",
			"filed_on",
			"next_deadline",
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
	loads = _titles("Load Order", "load_number", [r.load for r in rows])
	carriers = _titles("Carrier", "carrier_name", [r.carrier for r in rows])
	shippers = _titles("Shipper", "shipper_name", [r.shipper for r in rows])
	info = _status_info([r.status for r in rows])
	return [
		{
			"name": r.name,
			"claim_number": r.claim_number,
			"status": r.status,
			"status_category": (info.get(r.status) or {}).get("category"),
			"status_color": (info.get(r.status) or {}).get("color"),
			"claim_type": r.claim_type,
			"load": r.load,
			"load_number": loads.get(r.load),
			"carrier": r.carrier,
			"carrier_title": carriers.get(r.carrier),
			"shipper": r.shipper,
			"shipper_title": shippers.get(r.shipper),
			"currency": r.currency,
			"net_claim": flt(r.net_claim, MONEY),
			"paid_amount": flt(r.paid_amount, MONEY),
			"filed_on": cstr(r.filed_on) if r.filed_on else None,
			"next_deadline": cstr(r.next_deadline) if r.next_deadline else None,
			"url": claim_url(r.claim_number),
		}
		for r in rows
	]


def get(ref: str) -> dict:
	"""One claim: details, lines, amounts, payments, who pays, progress, deadlines, attachments and actions."""
	name = resolve(ref)
	if not name:
		raise frappe.DoesNotExistError(_("Claim {0} not found").format(ref))
	if not _system_user() or not frappe.has_permission(DOCTYPE, "read", name):
		raise frappe.PermissionError(_("Not permitted to read claim {0}").format(ref))
	return shape(frappe.get_doc(DOCTYPE, name))


def claim_files(name: str) -> list[dict]:
	"""The claim's photos and documents, oldest first."""
	rows = frappe.get_all(
		"File",
		filters={"attached_to_doctype": DOCTYPE, "attached_to_name": name, "is_folder": 0},
		fields=["name", "file_name", "file_url", "creation", "file_size", "content_hash"],
		order_by="creation asc, name asc",
	)
	images = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic")
	return [
		{
			"name": r.name,
			"file_name": r.file_name,
			"file_url": r.file_url,
			"is_image": cstr(r.file_name).lower().endswith(images),
			"created": cstr(r.creation),
			"file_size": cint(r.file_size),
			"content_hash": r.content_hash,
		}
		for r in rows
	]


def progress(doc, files: list[dict], category: str | None) -> list[dict]:
	"""Board 84's steps: each with the date it happened, None while it hasn't."""
	steps = [
		("reported", _("Reported"), doc.reported_on or doc.creation),
		("evidence", _("Evidence Collected"), files[0]["created"] if files else None),
		("filed", _("Filed With Carrier"), doc.filed_on),
		("acknowledged", _("Carrier Acknowledged"), doc.acknowledged_on),
	]
	if category == "Denied":
		steps.append(("denied", _("Denied"), doc.decided_on or doc.modified))
	else:
		steps.append(("settled", _("Settled"), doc.settled_on))
	return [
		{"step": k, "label": label, "on": cstr(on) if on else None, "done": bool(on)}
		for k, label, on in steps
	]


def actions(doc, category: str | None) -> list[str]:
	if not (can_manage() and frappe.has_permission(DOCTYPE, "write", doc.name)):
		return []
	return {
		"Collecting Evidence": ["save", "file"],
		"Under Review": ["save", "file"],
		"Filed": ["save", "record_payment", "settle", "deny"],
		"Denied": ["reopen"],
	}.get(category, [])


def shape(doc) -> dict:
	info = _status_info([doc.status]).get(doc.status) or {}
	category = info.get("category")
	files = claim_files(doc.name) if doc.name and not doc.is_new() else []
	dates = deadlines(doc)
	insured = insurance(doc)
	out = {f: doc.get(f) for f in DETAIL_FIELDS}
	out["reported_on"] = cstr(doc.reported_on) if doc.reported_on else None
	out.update(
		{
			"name": doc.name,
			"claim_number": doc.claim_number,
			"status": doc.status,
			"status_category": category,
			"status_color": info.get("color"),
			"load": doc.load,
			"load_number": _titles("Load Order", "load_number", [doc.load]).get(doc.load),
			"carrier": doc.carrier,
			"carrier_title": _titles("Carrier", "carrier_name", [doc.carrier]).get(doc.carrier),
			"shipper": doc.shipper,
			"shipper_title": _titles("Shipper", "shipper_name", [doc.shipper]).get(doc.shipper),
			"responsible_carrier_title": _titles("Carrier", "carrier_name", [doc.responsible_carrier]).get(
				doc.responsible_carrier
			),
			"currency": doc.currency,
			"lines": [
				{
					"name": r.name,
					"idx": r.idx,
					**{f: r.get(f) for f in LINE_FIELDS},
					"amount": flt(r.amount, MONEY),
				}
				for r in doc.get("lines") or []
			],
			"payments": [
				{
					"name": r.name,
					"idx": r.idx,
					"paid_on": cstr(r.paid_on),
					"amount": flt(r.amount, MONEY),
					"payer": r.payer,
					"reference": r.reference,
				}
				for r in doc.get("payments") or []
			],
			**{f: flt(doc.get(f), MONEY) for f in AMOUNTS},
			"insurance_limit": insured["limit"],
			"insurance_currency": insured["currency"],
			"over_insurance": insured["over"],
			"filed_on": cstr(doc.filed_on) if doc.filed_on else None,
			"acknowledged_on": cstr(doc.acknowledged_on) if doc.acknowledged_on else None,
			"decided_on": cstr(doc.decided_on) if doc.decided_on else None,
			"settled_on": cstr(doc.settled_on) if doc.settled_on else None,
			"denied_reason": doc.denied_reason,
			"deadlines": {k: cstr(v) if v else None for k, v in dates.items()},
			"next_deadline": cstr(doc.next_deadline) if doc.next_deadline else None,
			"rules": dict(zip(("file_months", "acknowledge_days", "decide_days"), limits(), strict=True)),
			"progress": progress(doc, files, category),
			"attachments": files,
			"modified": cstr(doc.modified),
			"can_edit": category in OPEN
			and can_manage()
			and bool(frappe.has_permission(DOCTYPE, "write", doc.name)),
			"actions": actions(doc, category) if doc.name and not doc.is_new() else [],
			"url": claim_url(doc.claim_number),
		}
	)
	return out


# --- writes -------------------------------------------------------------------------------------------------------
def _result(dry_run: bool) -> dict:
	return {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"preview": None,
		"errors": [],
		"warnings": [],
		"claim": None,
	}


def _refuse(result: dict, code: str, message: str, hint: str | None = None, field: str | None = None) -> dict:
	result["errors"] = [_error(code, message, hint, field=field)]
	return result


def _open(ref: str, result: dict, modified: str | None):
	"""The claim locked for a change, or None with the error in `result`."""
	name = resolve(ref)
	if not name:
		_refuse(result, "NOT_FOUND", _("Claim {0} not found.").format(ref))
		return None
	# The role as well as the record's permission: a claim shared with someone for writing doesn't let them file it,
	# record money or decide it (brief 0044: Claims Managers work claims).
	if not (_system_user() and can_manage() and frappe.has_permission(DOCTYPE, "write", name)):
		_refuse(result, "NOT_PERMITTED", _("You can't change this claim."), _("Ask a Claims Manager."))
		return None
	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		_refuse(
			result,
			"RECORD_CHANGED",
			_("Someone changed {0} since you opened it.").format(doc.claim_number),
			_("Reload the claim and make your change again."),
		)
		return None
	return doc


def _check_values(values: dict, category: str | None) -> list[dict]:
	allowed = (
		set(DETAIL_FIELDS) | {"lines", "status"}
		if category in OPEN or category is None
		else set(CARRIER_FIELDS)
	)
	if category is None:
		allowed.add("load")
	errors = []
	for field in sorted(set(values) - allowed):
		if field in set(DETAIL_FIELDS) | {"lines", "status", "load"}:
			errors.append(
				_error(
					"NOT_EDITABLE",
					_("After filing, only the carrier's dates and notes change."),
					field=field,
				)
			)
		else:
			errors.append(_error("UNKNOWN_FIELD", _("Unknown field {0}.").format(field), field=field))
	if values.get("claim_type") and values["claim_type"] not in TYPES:
		errors.append(_error("INVALID", _("Claim Type is Damage, Shortage or Loss."), field="claim_type"))
	if values.get("responsible_party") and values["responsible_party"] not in PARTIES:
		errors.append(_error("INVALID", _("Pick who is responsible."), field="responsible_party"))
	if "status" in values and values["status"] and category_of(values["status"]) not in OPEN:
		errors.append(
			_error(
				"INVALID",
				_("Before filing, a claim is Collecting Evidence or Under Review; File moves it on."),
				field="status",
			)
		)
	lines = values.get("lines")
	if lines is not None and not isinstance(lines, list | tuple):
		errors.append(_error("INVALID", _("Lines are a list of rows."), field="lines"))
		lines = []
	for i, row in enumerate(lines or [], start=1):
		row = row or {}
		if not isinstance(row, dict):
			errors.append(
				_error(
					"INVALID",
					_("Line {0}: a row has a description, kind and amount.").format(i),
					field="lines",
				)
			)
			continue
		if not cstr(row.get("description")).strip():
			errors.append(_error("INVALID", _("Line {0}: add a description.").format(i), field="lines"))
		if row.get("kind", "Product") not in KINDS:
			errors.append(_error("INVALID", _("Line {0}: pick the kind.").format(i), field="lines"))
		try:
			amount = float(row.get("amount"))
		except TypeError, ValueError:
			amount = -1
		if amount < 0:
			errors.append(_error("INVALID", _("Line {0}: the amount is 0 or more.").format(i), field="lines"))
	return errors


def save(name: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Open a claim on a load (`name` empty, `values.load` set) or change one, preview first. Before filing:
	DETAIL_FIELDS, `status` (Collecting Evidence or Under Review) and `lines` (every line: kind, description, amount,
	source, claimed). After filing: the carrier's dates and notes."""
	result = _result(dry_run)
	values = dict(values or {})
	if name:
		doc = _open(name, result, modified)
		if not doc:
			return result
		category = category_of(doc.status)
		if category not in LIVE:
			return _refuse(
				result,
				"NOT_EDITABLE",
				_("{0} is {1}: it no longer changes here.").format(doc.claim_number, doc.status),
			)
	else:
		if not _system_user() or not frappe.has_permission(DOCTYPE, "create"):
			return _refuse(result, "NOT_PERMITTED", _("You can't open claims."))
		load = values.get("load")
		load = frappe.db.get_value("Load Order", {"load_number": load}, "name") or load if load else None
		if not load or not frappe.db.exists("Load Order", load):
			return _refuse(result, "NOT_FOUND", _("Pick the load the claim is for."), field="load")
		if not frappe.has_permission("Load Order", "read", load):
			return _refuse(result, "NOT_PERMITTED", _("You can't read this load."), field="load")
		values["load"] = load
		doc = frappe.new_doc(DOCTYPE)
		category = None
	errors = _check_values(values, category)
	if errors:
		result["errors"] = errors
		return result
	tracked = (*DETAIL_FIELDS, *CARRIER_FIELDS, "status", "load", "net_claim")
	old = {f: doc.get(f) for f in tracked}
	old_lines = _rows(doc.get("lines"), LINE_FIELDS)
	for field, value in values.items():
		if field == "lines":
			doc.set("lines", [])
			for row in value or []:
				doc.append(
					"lines",
					{
						"kind": row.get("kind") or "Product",
						"description": cstr(row.get("description")).strip(),
						"amount": flt(row.get("amount"), MONEY),
						"source": cstr(row.get("source")).strip() or None,
						"claimed": 1 if row.get("claimed") is None else cint(row.get("claimed")),
					},
				)
		else:
			doc.set(field, None if value == "" else value)
	if values.get("status"):
		doc.flags.vecto_category = category_of(values["status"])
	doc.flags.vecto_claim = True
	mark = realtime_mark()
	frappe.db.savepoint("vecto_claim_save")
	try:
		doc.insert() if doc.is_new() else doc.save()
	except frappe.PermissionError:
		rollback_quietly("vecto_claim_save", mark)
		frappe.clear_last_message()
		return _refuse(result, "NOT_PERMITTED", _("This claim links a record you can't use."))
	except (frappe.ValidationError, frappe.LinkValidationError) as e:
		rollback_quietly("vecto_claim_save", mark)
		frappe.clear_last_message()
		return _refuse(result, "VALIDATION", cstr(e) or _("The claim couldn't be saved."))
	changes = [
		field_change(DOCTYPE, doc.name if name else None, f, old[f], doc.get(f))
		for f in tracked
		if cstr(old[f] if old[f] is not None else "") != cstr(doc.get(f) if doc.get(f) is not None else "")
		and not (f == "net_claim" and flt(old[f], MONEY) == flt(doc.get(f), MONEY))
	]
	if _rows(doc.get("lines"), LINE_FIELDS) != old_lines:
		changes.append(
			field_change(
				DOCTYPE, doc.name if name else None, "lines", len(old_lines), len(doc.get("lines") or [])
			)
		)
	if name and not changes:
		rollback_quietly("vecto_claim_save", mark)
		return _refuse(result, "NO_CHANGE", _("Nothing to change."))
	result.update(ok=True, preview=preview(changes=changes), warnings=_warnings(doc), claim=shape(doc))
	if dry_run:
		rollback_quietly("vecto_claim_save", mark)
		if not name:
			result["claim"]["name"] = result["claim"]["claim_number"] = result["claim"]["url"] = None
	return result


def insurance(doc) -> dict:
	"""The carrier's cargo insurance limit, in the company's currency, for a user who may read the carrier; compared
	with the net claim only when the claim is in that currency (Vecto never converts)."""
	if not doc.carrier or not frappe.has_permission("Carrier", "read", doc.carrier):
		return {"limit": None, "currency": None, "over": False}
	from vecto.services.rate_sheet import company_currency

	limit = frappe.db.get_value("Carrier", doc.carrier, "cargo_insurance_amount")
	currency = company_currency()
	if limit is None:
		return {"limit": None, "currency": currency, "over": False}
	same = bool(currency) and currency == doc.currency
	return {
		"limit": flt(limit, MONEY),
		"currency": currency,
		"over": same and bool(limit) and flt(doc.net_claim, MONEY) > flt(limit, MONEY),
	}


def _warnings(doc) -> list[str]:
	if insurance(doc)["over"]:
		return [_("The net claim is above the carrier's cargo insurance limit.")]
	return []


def _act(result: dict, doc, before: dict, dry_run: bool, after=None, notifications=None) -> dict:
	"""Save the claim as an action set it, inside a savepoint; a dry run rolls back. `after` runs once it saved."""
	doc.flags.vecto_claim = True
	mark = realtime_mark()
	frappe.db.savepoint("vecto_claim_action")
	try:
		doc.save()
		extra = after() if after else None
	except frappe.PermissionError:
		rollback_quietly("vecto_claim_action", mark)
		frappe.clear_last_message()
		return _refuse(result, "NOT_PERMITTED", _("You can't do this for this claim."))
	except frappe.ValidationError as e:
		rollback_quietly("vecto_claim_action", mark)
		frappe.clear_last_message()
		return _refuse(result, "VALIDATION", cstr(e) or _("The claim couldn't be saved."))
	changes = [
		field_change(DOCTYPE, doc.name, f, before[f], doc.get(f))
		for f in before
		if cstr(before[f] if before[f] is not None else "")
		!= cstr(doc.get(f) if doc.get(f) is not None else "")
	]
	result.update(ok=True, preview=preview(changes=changes, notifications=notifications), claim=shape(doc))
	result.setdefault("warnings", [])
	if extra:
		result.update(extra)
	if dry_run:
		rollback_quietly("vecto_claim_action", mark)
	return result


def _move(doc, category: str) -> None:
	doc.status = default_status(category)
	doc.flags.vecto_category = category


def _snapshot(doc, fields) -> dict:
	return {f: doc.get(f) for f in fields}


# File with carrier (board 85) --------------------------------------------------------------------------------------
def _email(doc) -> tuple[str, str]:
	"""The default subject and body: the claim, the load, the amount and what is attached."""
	load = frappe.db.get_value("Load Order", doc.load, "load_number")
	amount = frappe.format_value(doc.net_claim, {"fieldtype": "Currency", "options": "currency"}, doc)
	subject = _("Cargo claim {0}: load {1}, {2}").format(doc.claim_number, load, amount)
	lines = [
		_("Hello,"),
		"",
		_("We file a {0} claim for load {1} for {2}.").format(_(doc.claim_type).lower(), load, amount),
	]
	if doc.what_happened:
		lines += ["", cstr(doc.what_happened)]
	lines += ["", _("The claim form and supporting documents are attached. Please acknowledge this claim.")]
	return subject, "\n".join(lines)


def _token(*parts) -> str:
	return hashlib.sha256("\x1f".join(cstr(p) for p in parts).encode()).hexdigest()[:16]


def _outgoing_account() -> bool:
	"""Frappe can send this claim's email: the account it would pick (by DocType, then the default)."""
	from frappe.email.doctype.email_account.email_account import EmailAccount

	try:
		sender = frappe.db.get_value("User", frappe.session.user, "email")
		return bool(EmailAccount.find_outgoing(match_by_email=sender, match_by_doctype=DOCTYPE))
	except Exception:
		return False


def _queued(communication: str | None) -> bool:
	"""An Email Queue row was made for this Communication: the email will go out."""
	return bool(communication) and bool(frappe.db.exists("Email Queue", {"communication": communication}))


def _print_format_ready() -> bool:
	return bool(frappe.db.exists("Print Format", {"name": PRINT_FORMAT, "doc_type": DOCTYPE, "disabled": 0}))


def claim_html(doc) -> str:
	"""The claim form from the Claim print format itself, never Frappe's print chooser."""
	html = frappe.db.get_value(
		"Print Format", {"name": PRINT_FORMAT, "doc_type": DOCTYPE, "disabled": 0}, "html"
	)
	if not html:
		frappe.throw(_("The Claim print format is missing or disabled."), ClaimError)
	return frappe.render_template(html, {"doc": doc})


def _pdf(page: str) -> bytes:
	from frappe.utils.pdf import get_pdf

	return get_pdf(page)


def file(
	ref: str,
	*,
	subject: str | None = None,
	message: str | None = None,
	attachments: list[str] | None = None,
	confirm: str | None = None,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Email the claim to the carrier with the claim form PDF and the picked attachments, then move it to Filed. Codes:
	NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, NOT_FILEABLE, NO_AMOUNT, NO_RECIPIENT, NO_RESPONSIBLE, NO_WHY,
	BAD_ATTACHMENT,
	NO_PRINT_FORMAT, NO_EMAIL_ACCOUNT, PREVIEW_CHANGED, VALIDATION. The dry run returns `confirm`; the commit needs it
	and is refused when the recipient, text, amount or attachments changed since. The claim is Filed only once the
	email is queued: if that fails, nothing is saved."""
	result = _result(dry_run)
	doc = _open(ref, result, modified)
	if not doc:
		return result
	if not frappe.has_permission("Load Order", "read", doc.load):
		# The email and the form name the load: only someone who may read it files the claim.
		return _refuse(result, "NOT_PERMITTED", _("You can't read this claim's load."), field="load")
	if category_of(doc.status) not in OPEN:
		return _refuse(
			result,
			"NOT_FILEABLE",
			_("{0} is {1}: it was filed already.").format(doc.claim_number, doc.status),
		)
	if flt(doc.net_claim, MONEY) <= 0:
		return _refuse(
			result,
			"NO_AMOUNT",
			_("The claim has no amount to file."),
			_("Add the claimed lines."),
			field="lines",
		)
	if not doc.responsible_party:
		return _refuse(result, "NO_RESPONSIBLE", _("Pick who is responsible."), field="responsible_party")
	if not doc.file_to:
		return _refuse(
			result, "NO_RECIPIENT", _("Enter the carrier's claims email in File To."), field="file_to"
		)
	overridden = doc.responsible_party != "Carrier" or doc.responsible_carrier != doc.carrier
	if overridden and not cstr(doc.why).strip():
		return _refuse(
			result,
			"NO_WHY",
			_("Say why someone other than the load's carrier is responsible."),
			field="why",
		)
	files = {f["name"]: f for f in claim_files(doc.name)}
	picked = list(dict.fromkeys(attachments or []))
	unknown = [a for a in picked if a not in files]
	if unknown:
		return _refuse(
			result,
			"BAD_ATTACHMENT",
			_("Only the claim's own photos and documents are attached."),
			field="attachments",
		)
	if not _print_format_ready():
		return _refuse(
			result,
			"NO_PRINT_FORMAT",
			_("The Claim print format is missing or disabled."),
			_("Ask a System Manager to enable it."),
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
	before = _snapshot(doc, ("status", "filed_on", "next_deadline"))
	page = claim_html(doc)
	# The attachments as they are now: a file replaced or renamed in place changes its hash or name.
	sent = [f"{a}:{files[a]['file_name']}:{files[a]['file_url']}:{files[a]['content_hash']}" for a in picked]
	token = _token(
		doc.name, doc.modified, doc.file_to, subject, body, doc.currency, doc.net_claim, page, *sent
	)
	result["confirm"] = token
	result["email"] = {
		"to": doc.file_to,
		"subject": subject,
		"message": body,
		"attachments": [f"{doc.claim_number}.pdf", *(files[a]["file_name"] for a in picked)],
	}
	if not dry_run and cstr(confirm) != token:
		return _refuse(
			result,
			"PREVIEW_CHANGED",
			_("The email, amount or attachments are no longer what the preview showed."),
			_("Preview the email again, then file with its confirm value."),
		)
	_move(doc, "Filed")
	doc.filed_on = now_datetime()

	def mail():
		if dry_run:
			return None
		from frappe.core.doctype.communication.email import make

		# The claim form goes on the email (its Communication) only: it isn't evidence, so it isn't one of the claim's
		# photos and documents.
		form = {"fname": f"{doc.claim_number}.pdf", "fcontent": _pdf(page)}
		out = make(
			doctype=DOCTYPE,
			name=doc.name,
			content=frappe.utils.escape_html(body).replace("\n", "<br>"),
			subject=subject,
			recipients=doc.file_to,
			send_email=True,
			attachments=[form, *picked],
		)
		comm = out.get("name")
		skipped = {e.strip().lower() for e in cstr(out.get("emails_not_sent_to")).split(",") if e.strip()}
		if not _queued(comm) or doc.file_to.lower() in skipped:
			# Frappe answers with a Communication even when nothing is queued (an unsubscribed address): unfiled.
			raise ClaimError(
				_("The email to {0} wasn't queued, so the claim stays unfiled.").format(doc.file_to)
			)
		return {"communication": comm}

	return _act(
		result,
		doc,
		before,
		dry_run,
		after=mail,
		notifications=[_("{0} gets the claim by email.").format(doc.file_to)],
	)


# Payments and the decision -----------------------------------------------------------------------------------------
def record_payment(
	ref: str,
	*,
	amount,
	paid_on: str | None = None,
	payer: str = "Carrier",
	reference: str | None = None,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Record money received on a filed claim. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, NOT_FILED, INVALID,
	VALIDATION. The preview warns when the payments go above the net claim."""
	result = _result(dry_run)
	doc = _open(ref, result, modified)
	if not doc:
		return result
	if category_of(doc.status) != "Filed":
		return _refuse(result, "NOT_FILED", _("Payments are recorded on a filed claim."))
	try:
		value = float(amount)
	except TypeError, ValueError:
		value = 0
	if flt(value, MONEY) <= 0:
		return _refuse(result, "INVALID", _("The amount is more than 0."), field="amount")
	if payer not in PAYERS:
		return _refuse(result, "INVALID", _("Pick who paid: Carrier, Insurer or Other."), field="payer")
	try:
		day = getdate(paid_on) if paid_on else getdate(nowdate())
	except Exception:
		day = None
	if not day:
		return _refuse(result, "INVALID", _("Enter the payment date as YYYY-MM-DD."), field="paid_on")
	if day > getdate(nowdate()):
		return _refuse(result, "INVALID", _("The payment date is today or earlier."), field="paid_on")
	before = _snapshot(doc, ("paid_amount",))
	doc.append(
		"payments",
		{
			"paid_on": day,
			"amount": flt(value, MONEY),
			"payer": payer,
			"reference": cstr(reference).strip() or None,
		},
	)
	out = _act(result, doc, before, dry_run)
	if out["ok"] and flt(doc.paid_amount, MONEY) > flt(doc.net_claim, MONEY):
		out["warnings"] = [_("Payments are above the net claim.")]
	return out


def settle(ref: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Close a filed claim as settled: the carrier paid or agreed. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
	NOT_FILED, VALIDATION. The preview warns when the payments are below the net claim."""
	result = _result(dry_run)
	doc = _open(ref, result, modified)
	if not doc:
		return result
	if category_of(doc.status) != "Filed":
		return _refuse(result, "NOT_FILED", _("Only a filed claim is settled."))
	before = _snapshot(doc, ("status", "settled_on", "decided_on", "next_deadline"))
	_move(doc, "Settled")
	doc.settled_on = nowdate()
	doc.decided_on = doc.decided_on or nowdate()
	out = _act(result, doc, before, dry_run)
	if out["ok"] and flt(doc.paid_amount, MONEY) < flt(doc.net_claim, MONEY):
		out["warnings"] = [_("Payments are below the net claim: settle for less?")]
	return out


def deny(ref: str, *, reason: str, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Close a filed claim as denied by the carrier, with the reason. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
	NOT_FILED, NO_REASON, VALIDATION."""
	result = _result(dry_run)
	doc = _open(ref, result, modified)
	if not doc:
		return result
	if category_of(doc.status) != "Filed":
		return _refuse(result, "NOT_FILED", _("Only a filed claim is denied."))
	if not cstr(reason).strip():
		return _refuse(result, "NO_REASON", _("Say why the carrier denied it."), field="reason")
	before = _snapshot(doc, ("status", "denied_reason", "decided_on", "next_deadline"))
	_move(doc, "Denied")
	doc.denied_reason = cstr(reason).strip()
	doc.decided_on = doc.decided_on or nowdate()
	return _act(result, doc, before, dry_run)


def reopen(ref: str, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Move a denied claim back to Under Review, to correct it and file again: the filing and the carrier's dates are
	cleared, payments stay. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED, NOT_DENIED, VALIDATION."""
	result = _result(dry_run)
	doc = _open(ref, result, modified)
	if not doc:
		return result
	if category_of(doc.status) != "Denied":
		return _refuse(result, "NOT_DENIED", _("Only a denied claim is reopened."))
	fields = ("status", "filed_on", "acknowledged_on", "decided_on", "denied_reason", "next_deadline")
	before = _snapshot(doc, fields)
	_move(doc, "Under Review")
	for field in fields[1:-1]:
		doc.set(field, None)
	return _act(result, doc, before, dry_run)


def can_manage(user: str | None = None) -> bool:
	"""Claims Managers, TMS Admins and System Managers work claims."""
	user = user or frappe.session.user
	return user == "Administrator" or bool(MANAGER_ROLES & set(frappe.get_roles(user)))
