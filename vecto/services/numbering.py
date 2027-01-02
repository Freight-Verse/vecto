# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Record IDs (UUIDv7) and human document numbers (Load, Tender, Trip, Freight Bill, Rate Sheet, Quote, Load Exception, Claim, Shipment Order, EDI Message, Vecto Tool Call, Vecto AI Saved Report, Vecto AI Job) from database sequences (ADR-0008).

Records use a UUID as their ID. The number people read comes from a MariaDB SEQUENCE: `nextval` holds no
row lock until commit, unlike Frappe's naming series (`tabSeries ... FOR UPDATE`), so concurrent inserts
don't queue or deadlock. A rolled-back insert leaves a gap; numbers never repeat.
"""

from uuid import uuid7

import frappe
from frappe import scrub
from frappe.database.sequence import create_sequence, get_next_val
from frappe.utils import cint, nowdate

SEQUENCE_SLUG = "_number_seq"
DEFAULT_FORMATS = {
	"Load Order": {"prefix": "L-", "digits": 5, "suffix": ""},
	"Tender": {"prefix": "T-", "digits": 5, "suffix": ""},
	"Trip": {"prefix": "TR-", "digits": 5, "suffix": ""},
	"Freight Bill": {"prefix": "FB-", "digits": 4, "suffix": ""},
	"Rate Sheet": {"prefix": "RS-", "digits": 4, "suffix": ""},
	"Quote": {"prefix": "Q-", "digits": 4, "suffix": ""},
	"Load Exception": {"prefix": "X-", "digits": 4, "suffix": ""},
	"Claim": {"prefix": "CL-", "digits": 4, "suffix": ""},
	"Shipment Order": {"prefix": "SO-", "digits": 4, "suffix": ""},
	"EDI Message": {"prefix": "EDI-", "digits": 5, "suffix": ""},
	"Vecto Tool Call": {"prefix": "A-", "digits": 5, "suffix": ""},
	"Vecto AI Saved Report": {"prefix": "AIR-", "digits": 5, "suffix": ""},
	"Vecto AI Job": {"prefix": "AIJ-", "digits": 5, "suffix": ""},
}


def new_id() -> str:
	"""A record ID: UUIDv7, time-ordered, stored as text so it works on every MariaDB Frappe supports.

	Frappe's built-in "UUID" naming needs MariaDB's native uuid type (10.7+); Frappe itself supports 10.6.
	Switching later is a column change: these values are valid UUIDs (ADR-0008).
	"""
	return str(uuid7())


def next_number(doctype: str) -> str:
	"""The next formatted number for a document type, e.g. "L-00042"."""
	fmt = number_format(doctype)
	return render(fmt, _next_value(doctype))


def number_format(doctype: str) -> dict:
	"""The format from TMS Settings → Document Numbers, else the default."""
	row = frappe.db.get_value(
		"TMS Number Format",
		{"parent": "TMS Settings", "parenttype": "TMS Settings", "document_type": doctype},
		["prefix", "digits", "suffix"],
		as_dict=True,
	)
	default = DEFAULT_FORMATS[doctype]
	if not row:
		return dict(default)
	return {
		"prefix": row.prefix or "",
		"digits": cint(row.digits) or default["digits"],
		"suffix": row.suffix or "",
	}


def render(fmt: dict, value: int, today: str | None = None) -> str:
	"""Apply prefix, zero padding and suffix; {YYYY}, {YY} and {MM} become today's date parts."""
	today = today or nowdate()
	tokens = {"{YYYY}": today[:4], "{YY}": today[2:4], "{MM}": today[5:7]}

	def fill(text: str) -> str:
		for token, part in tokens.items():
			text = text.replace(token, part)
		return text

	return f"{fill(fmt['prefix'])}{value:0{fmt['digits']}d}{fill(fmt['suffix'])}"


def peek(doctype: str) -> int:
	"""The value the next record of `doctype` gets, without using it. The sequences have no cache (ADR-0008), so
	`next_not_cached_value` is exactly the next one."""
	if doctype not in DEFAULT_FORMATS:
		raise ValueError(doctype)
	# The table name comes from DEFAULT_FORMATS, never from input; a sequence name can't be a query parameter.
	table = scrub(doctype + SEQUENCE_SLUG)
	return cint(frappe.db.sql(f"select next_not_cached_value from `{table}`")[0][0])


def _next_value(doctype: str) -> int:
	return cint(get_next_val(doctype, slug=SEQUENCE_SLUG))


def ensure_sequences() -> None:
	"""Create the number sequences if missing. Runs from install and migrate: CREATE SEQUENCE is DDL, and
	DDL commits the open transaction, so it must never run in the middle of a document save."""
	for doctype in DEFAULT_FORMATS:
		create_sequence(doctype, slug=SEQUENCE_SLUG, check_not_exists=True, start_value=1)
