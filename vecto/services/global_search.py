# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Search Everything (brief 0026): loads, carriers and customers by the text people know them by.

Plain "contains" matching with the same text filters as each list, so a list opened with the same text shows the
same records. Best matches come first, and the order decides which records are returned: each step below is its own
limited query, so an exact match is never cut off by records that only contain the text.
"""

from collections.abc import Callable
from dataclasses import dataclass

import frappe
from frappe import _
from frappe.utils import cint

from vecto.exceptions import VectoError
from vecto.services import carrier, customer, load_query
from vecto.services.titles import add_titles, like_text

MIN_QUERY = 2
MAX_LIMIT = 20


def search_everything(query: str, limit: int = 5) -> dict:
	"""{query, groups: [{type, items: [{id, title, subtitle, note, tone}], total}]}, up to `limit` items per type.

	Groups come in the order load, carrier, customer. A type the user can't read, or without a match, has no group.
	"""
	query = (query or "").strip()
	if len(query) < MIN_QUERY:
		raise VectoError("QUERY_TOO_SHORT", _("Type at least {0} characters.").format(MIN_QUERY))
	limit = cint(limit)
	if not 1 <= limit <= MAX_LIMIT:
		raise VectoError("INVALID_LIMIT", _("The limit must be between 1 and {0}.").format(MAX_LIMIT))
	groups = []
	for kind in KINDS:
		if not frappe.has_permission(kind.doctype, "read"):
			continue
		matches = kind.text_filters(query)
		total = _count(kind.doctype, matches)
		if total:
			rows = _best(kind, query, matches, limit)
			groups.append({"type": kind.type, "items": kind.items(rows), "total": total})
	return {"query": query, "groups": groups}


def _count(doctype: str, matches: list) -> int:
	return cint(frappe.get_list(doctype, or_filters=matches, fields=[{"COUNT": "name", "as": "n"}])[0].n)


def _best(kind: Kind, query: str, matches: list, limit: int) -> list:
	"""The first `limit` matches: a known field is the text, starts with it, contains it, then any other match."""
	text = like_text(query)
	steps = [[[f, "like", like] for f in kind.known_by] for like in (text, f"{text}%", f"%{text}%")]
	rows = []
	for or_filters in (*steps, matches):
		if len(rows) >= limit:
			break
		rows += frappe.get_list(
			kind.doctype,
			filters=[["name", "not in", [r.name for r in rows]]] if rows else None,
			or_filters=or_filters,
			fields=["name", *kind.fields],
			order_by=f"`tab{kind.doctype}`.`modified` desc, `tab{kind.doctype}`.`name` desc",
			limit_page_length=limit - len(rows),
		)
	return rows


def _load_items(rows: list) -> list[dict]:
	colors = dict(frappe.get_all("Load Status", fields=["name", "color"], as_list=True))
	return [
		{
			"id": r.name,
			"title": r.load_number or r.name,
			"subtitle": " · ".join(
				filter(
					None, [" → ".join(filter(None, [r.origin_title, r.destination_title])), r.shipper_title]
				)
			)
			or None,
			"note": r.status,
			"tone": (colors.get(r.status) or "Gray").lower(),
		}
		for r in add_titles(rows)
	]


def _carrier_items(rows: list) -> list[dict]:
	states = carrier.compliance_map([r.name for r in rows])
	return [
		{
			"id": r.name,
			"title": r.carrier_name,
			"subtitle": f"MC {r.mc_number}"
			if r.mc_number
			else (f"USDOT {r.dot_number}" if r.dot_number else None),
			"note": states[r.name]["state"],
			"tone": states[r.name]["state"],
		}
		for r in rows
	]


def _customer_items(rows: list) -> list[dict]:
	# The count is about loads, so it needs read access to them.
	can_read = frappe.has_permission("Load Order", "read")
	counts = customer.open_load_counts([r.name for r in rows]) if can_read else {}

	def note(name: str) -> str | None:
		if not can_read:
			return None
		count = counts.get(name, 0)
		return _("1 open load") if count == 1 else _("{0} open loads").format(count)

	return [
		{
			"id": r.name,
			"title": r.shipper_name,
			"subtitle": r.customer_code or None,
			"note": note(r.name),
			"tone": None,
		}
		for r in rows
	]


@dataclass(frozen=True)
class Kind:
	type: str
	doctype: str
	known_by: tuple[str, ...]  # the fields an exact or prefix match is judged on
	fields: tuple[str, ...]
	text_filters: Callable[[str], list]
	items: Callable[[list], list[dict]]


KINDS = (
	Kind(
		"load",
		"Load Order",
		("load_number", "po_number"),
		("load_number", "status", "shipper", "origin", "destination"),
		load_query.text_filters,
		_load_items,
	),
	Kind(
		"carrier",
		"Carrier",
		("carrier_name", "mc_number", "dot_number"),
		("carrier_name", "mc_number", "dot_number"),
		carrier.text_filters,
		_carrier_items,
	),
	Kind(
		"customer",
		"Shipper",
		("shipper_name", "customer_code"),
		("shipper_name", "customer_code"),
		customer.text_filters,
		_customer_items,
	),
)
