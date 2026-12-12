# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Invariants enforced below every door: Desk, REST and Frappe's /api/v2/mcp generic tools (ADR-0007 §6).

Frappe's `update_doc` applies the posted data with `doc.update()` (child tables are replaced wholesale) and
doesn't enforce `read_only`, so each guard compares the document with the saved version.
"""

import frappe
from frappe import _
from frappe.utils import flt, get_datetime

from vecto.services.status import category_of

MONEY_FIELDS = ("sell_rate", "buy_rate", "fsc_sell", "fsc_buy")
ACCESSORIAL_FIELDS = ("accessorial", "description", "quantity", "rate", "billable_to")
STATUS_LOG_FIELDS = ("timestamp", "status", "updated_by", "notes", "source", "idempotency_key")
MONEY_LOCKED_CATEGORIES = ("Billing", "Closed")


class GuardError(frappe.ValidationError):
	code = "GUARD"


class StatusLogAppendOnly(GuardError):
	code = "STATUS_LOG_APPEND_ONLY"


class NumberFixed(GuardError):
	code = "NUMBER_FIXED"


class MoneyLocked(GuardError):
	code = "MONEY_LOCKED"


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
	"""Once a load is in Billing or Closed, its rates and accessorials can't change."""
	before = doc.get_doc_before_save()
	if not before or category_of(before.status) not in MONEY_LOCKED_CATEGORIES:
		return
	changed = [f for f in MONEY_FIELDS if flt(doc.get(f)) != flt(before.get(f))]
	if bool(doc.get("rate_override")) != bool(before.get("rate_override")):
		changed.append("rate_override")
	if _rows(doc.get("accessorials"), ACCESSORIAL_FIELDS) != _rows(
		before.get("accessorials"), ACCESSORIAL_FIELDS
	):
		changed.append("accessorials")
	if changed:
		_fail(
			MoneyLocked,
			_("Rates are locked once a load is in Billing. Changed: {0}").format(", ".join(changed)),
		)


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
	if field == "timestamp":
		return str(get_datetime(value))
	if field in ("quantity", "rate"):
		return str(flt(value))
	return str(value)
