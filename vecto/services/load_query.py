# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Read models for Load Orders: search and a one-load summary. Permission-scoped to the current user."""

import base64
import json

import frappe
from frappe import _
from frappe.utils import cint, get_url_to_form, getdate

from vecto.exceptions import VectoError
from vecto.services import load_lifecycle
from vecto.services.status import STATUS_CATEGORIES

MAX_LIMIT = 50
SEARCH_FIELDS = [
	"name",
	"status",
	"shipper",
	"origin",
	"destination",
	"pickup_date",
	"delivery_date",
	"assigned_carrier",
]


def search_loads(
	*,
	query: str | None = None,
	status_category: str | None = None,
	shipper: str | None = None,
	carrier: str | None = None,
	pickup_from: str | None = None,
	pickup_to: str | None = None,
	limit: int = 20,
	cursor: str | None = None,
) -> dict:
	"""Load Orders the user can read, newest change first. Returns {items, next_cursor, has_more}."""
	limit = max(1, min(cint(limit) or 20, MAX_LIMIT))
	offset = _decode_cursor(cursor)

	filters = []
	if status_category:
		if status_category not in STATUS_CATEGORIES:
			raise VectoError(
				"UNKNOWN_CATEGORY",
				_("Unknown status category {0}").format(status_category),
				_("Use one of: {0}").format(", ".join(STATUS_CATEGORIES)),
			)
		statuses = frappe.get_all("Load Status", filters={"category": status_category}, pluck="name")
		filters.append(["status", "in", statuses or [""]])
	if shipper:
		filters.append(["shipper", "=", shipper])
	if carrier:
		filters.append(["assigned_carrier", "=", carrier])
	if pickup_from:
		filters.append(["pickup_date", ">=", getdate(pickup_from)])
	if pickup_to:
		filters.append(["pickup_date", "<=", getdate(pickup_to)])
	or_filters = []
	if query:
		like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
		or_filters = [[f, "like", like] for f in ("name", "po_number", "shipper", "origin", "destination")]

	rows = frappe.get_list(
		"Load Order",
		filters=filters,
		or_filters=or_filters,
		fields=SEARCH_FIELDS,
		order_by="modified desc, name desc",
		limit_start=offset,
		limit_page_length=limit + 1,
	)
	has_more = len(rows) > limit
	categories = _categories()
	return {
		"items": [_item(row, categories) for row in rows[:limit]],
		"next_cursor": _encode_cursor(offset + limit) if has_more else None,
		"has_more": has_more,
	}


def get_load(name: str) -> dict:
	"""One Load Order as a summary: lane, stops, totals, recent status history, allowed next statuses."""
	if not frappe.db.exists("Load Order", name):
		raise frappe.DoesNotExistError(_("Load Order {0} not found").format(name))
	if not frappe.has_permission("Load Order", "read", name):
		raise frappe.PermissionError(_("Not permitted to read Load Order {0}").format(name))

	doc = frappe.get_doc("Load Order", name)
	out = _item(doc, _categories())
	out.update(
		{
			"docstatus": doc.docstatus,
			"load_type": doc.load_type,
			"commodity": doc.commodity,
			"weight": doc.weight,
			"pieces": doc.pieces,
			"po_number": doc.po_number,
			"stops": [
				{
					"sequence": s.sequence,
					"stop_type": s.stop_type,
					"location": s.location,
					"scheduled_datetime": s.scheduled_datetime,
					"actual_datetime": s.actual_datetime,
				}
				for s in sorted(doc.stops, key=lambda s: s.sequence or 0)
			],
			"total_sell": doc.total_sell,
			"total_buy": doc.total_buy,
			"margin": doc.margin,
			"currency": frappe.db.get_default("currency"),
			"recent_status_log": [
				{"timestamp": r.timestamp, "status": r.status, "source": r.source, "updated_by": r.updated_by}
				for r in sorted(doc.status_log, key=lambda r: r.timestamp or 0, reverse=True)[:5]
			],
			"allowed_transitions": _allowed(name),
		}
	)
	return out


def _item(row, categories: dict) -> dict:
	return {
		"name": row.name,
		"status": row.status,
		"status_category": categories.get(row.status),
		"shipper": row.shipper,
		"origin": row.origin,
		"destination": row.destination,
		"pickup_date": row.pickup_date,
		"delivery_date": row.delivery_date,
		"assigned_carrier": row.assigned_carrier,
		"url": get_url_to_form("Load Order", row.name),
	}


def _categories() -> dict:
	return dict(frappe.get_all("Load Status", fields=["name", "category"], as_list=True))


def _allowed(name: str) -> list[dict]:
	"""Allowed next statuses, or [] when the user can read but not write the load."""
	if not frappe.has_permission("Load Order", "write", name):
		return []
	return load_lifecycle.allowed_transitions(name)


def _encode_cursor(offset: int) -> str:
	return base64.urlsafe_b64encode(json.dumps({"o": offset}).encode()).decode()


def _decode_cursor(cursor: str | None) -> int:
	if not cursor:
		return 0
	try:
		return max(0, int(json.loads(base64.urlsafe_b64decode(cursor.encode()))["o"]))
	except Exception:
		raise VectoError(
			"INVALID_CURSOR", _("The cursor is not valid"), _("Pass next_cursor from the last page.")
		) from None
