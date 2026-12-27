# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Invariants enforced below every door: Desk, REST and Frappe's /api/v2/mcp generic tools (ADR-0007 §6).

Frappe's `update_doc` applies the posted data with `doc.update()` (child tables are replaced wholesale) and
doesn't enforce `read_only`, so each guard compares the document with the saved version.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, getdate

from vecto.services.status import category_of

MONEY_FIELDS = ("sell_rate", "buy_rate", "fsc_sell", "fsc_buy")
# Typed in, not computed, when the load has a rate override.
OVERRIDE_FIELDS = ("total_sell", "total_buy", "margin", "margin_pct")
ACCESSORIAL_FIELDS = ("accessorial", "description", "quantity", "rate", "carrier_rate", "billable_to")
STATUS_LOG_FIELDS = ("timestamp", "status", "updated_by", "notes", "source", "idempotency_key")
MONEY_LOCKED_CATEGORIES = ("Billing", "Closed")
# Details and stops can be edited until the load is dispatched (ADR-0009).
DETAILS_EDITABLE_CATEGORIES = ("Draft", "Planning", "Tendering", "Covered")
DETAIL_FIELDS = (
	"shipper",
	"po_number",
	"load_type",
	"commodity",
	"weight",
	"weight_uom",
	"pieces",
	"dispatcher",
	"equipment_type",
	"miles",
	"currency",
)
# Locked at dispatch with the details; not in DETAIL_FIELDS, which the load editor also uses as its allow-list.
DETAIL_LOCKED_FIELDS = (*DETAIL_FIELDS, "pickup_date", "delivery_date")
STOP_FIELDS = (
	"stop_type",
	"location",
	"window_start",
	"window_end",
	"contact_name",
	"contact_phone",
	"appointment_status",
	"instructions",
)
# Locked at dispatch with the stop's details; not in STOP_FIELDS, which the load editor also uses as its allow-list
# (the planned time follows the window there, converted from the facility's zone).
STOP_LOCKED_FIELDS = (*STOP_FIELDS, "scheduled_datetime")


class GuardError(frappe.ValidationError):
	code = "GUARD"


class StatusLogAppendOnly(GuardError):
	code = "STATUS_LOG_APPEND_ONLY"


class NumberFixed(GuardError):
	code = "NUMBER_FIXED"


class MoneyLocked(GuardError):
	code = "MONEY_LOCKED"


class DetailsLocked(GuardError):
	code = "DETAILS_LOCKED"


class CarrierFromTender(GuardError):
	code = "CARRIER_FROM_TENDER"


def _fail(exc: type[GuardError], message: str):
	frappe.throw(message, exc, title=exc.code)


def fixed_after_insert(doc, fieldname: str) -> None:
	"""A document number can't change once the document exists."""
	if doc.is_new():
		return
	before = doc.get_doc_before_save()
	if before and before.get(fieldname) and doc.get(fieldname) != before.get(fieldname):
		_fail(NumberFixed, _("{0} can't be changed once it is set.").format(doc.meta.get_label(fieldname)))


def status_log_unchanged(doc) -> None:
	"""The status log is written by the lifecycle only: callers can't add, edit, reorder or remove rows.

	Runs before the lifecycle appends its row in `validate`, so at this point the table must equal the saved
	rows exactly (and be empty on a new document).
	"""
	before = doc.get_doc_before_save()
	saved = _rows(before.get("status_log") if before else [], STATUS_LOG_FIELDS, with_name=True)
	posted = _rows(doc.get("status_log"), STATUS_LOG_FIELDS, with_name=True)
	if posted != saved:
		_fail(StatusLogAppendOnly, _("The status log is written by the load lifecycle and can't be edited."))


def money_unlocked(doc) -> None:
	"""Once a load is in Billing or Closed, its rates, accessorials and overridden totals can't change."""
	before = doc.get_doc_before_save()
	if not before or category_of(before.status) not in MONEY_LOCKED_CATEGORIES:
		return
	fields = MONEY_FIELDS + (OVERRIDE_FIELDS if cint(before.get("rate_override")) else ())
	changed = [f for f in fields if flt(doc.get(f)) != flt(before.get(f))]
	if cint(doc.get("rate_override")) != cint(before.get("rate_override")):  # "0" from an API call is off
		changed.append("rate_override")
	# The charges service adds unplanned charges and approves them after billing (brief 0038); nothing else may.
	if not doc.flags.get("vecto_charges") and _rows(doc.get("accessorials"), ACCESSORIAL_FIELDS) != _rows(
		before.get("accessorials"), ACCESSORIAL_FIELDS
	):
		changed.append("accessorials")
	if changed:
		_fail(
			MoneyLocked,
			_("Rates are locked once a load is in Billing. Changed: {0}").format(", ".join(changed)),
		)


def details_editable(status: str | None) -> bool:
	return category_of(status) in DETAILS_EDITABLE_CATEGORIES


def details_unlocked(doc) -> None:
	"""From Dispatched on, a load's details and stops are fixed (ADR-0009); actual times still record."""
	before = doc.get_doc_before_save()
	if not before or details_editable(before.status):
		return
	changed = [f for f in DETAIL_LOCKED_FIELDS if _normalise(f, doc.get(f)) != _normalise(f, before.get(f))]
	if _rows(_by_sequence(doc.get("stops")), ("sequence", *STOP_LOCKED_FIELDS), with_name=True) != _rows(
		_by_sequence(before.get("stops")), ("sequence", *STOP_LOCKED_FIELDS), with_name=True
	):
		changed.append("stops")
	if changed:
		_fail(
			DetailsLocked,
			_("Load details are locked once a load is dispatched. Changed: {0}").format(", ".join(changed)),
		)


def _by_sequence(rows) -> list:
	return sorted(rows or [], key=lambda r: (r.get("sequence") or 0, r.get("idx") or 0))


def _rows(rows, fields, with_name=False) -> list[tuple]:
	"""Comparable rows. Desk posts values back as strings, so normalise datetimes and numbers."""
	out = []
	for row in rows or []:
		values = tuple(_normalise(f, row.get(f)) for f in fields)
		out.append(((row.get("name") or "",) if with_name else ()) + values)
	return out


def _normalise(field: str, value) -> str:
	if value in (None, ""):
		return ""
	if field in ("timestamp", "window_start", "window_end", "scheduled_datetime"):
		return str(get_datetime(value))
	if field in ("pickup_date", "delivery_date"):
		return str(getdate(value))
	if field in ("quantity", "rate", "weight", "miles", "pieces", "sequence"):
		return str(flt(value))
	return str(value)


def carrier_from_tender(doc) -> None:
	"""A load's carrier is set by accepting a tender, never by editing the load (G4, brief 0017)."""
	if doc.flags.get("via_tender"):
		return
	before = doc.get_doc_before_save()
	old = before.get("assigned_carrier") if before else None
	if (doc.get("assigned_carrier") or None) != (old or None):
		_fail(CarrierFromTender, _("A load's carrier is set by accepting a tender. Use Tender and Dispatch."))
