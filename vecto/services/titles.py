# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Display names for links to UUID-named records (ADR-0008): one query per doctype, no N+1."""

import frappe

LOAD_LINKS = {
	"shipper": ("Shipper", "shipper_name"),
	"origin": ("TMS Location", "location_name"),
	"destination": ("TMS Location", "location_name"),
	"assigned_carrier": ("Carrier", "carrier_name"),
	"assigned_driver": ("TMS Driver", "driver_name"),
	"assigned_vehicle": ("TMS Vehicle", "plate_number"),
}


def add_titles(rows: list, links: dict = LOAD_LINKS) -> list:
	"""For each link field present in the rows, add `<field>_title` with the linked record's name.

	Reads titles without a per-user check: they are the display names of records the caller can already
	see referenced on a row they were allowed to read.
	"""
	wanted: dict[tuple[str, str], set] = {}
	for field, target in links.items():
		ids = {row.get(field) for row in rows if row.get(field)}
		if ids:
			wanted.setdefault(target, set()).update(ids)
	titles = {
		target: dict(
			frappe.get_all(
				target[0], filters={"name": ["in", list(ids)]}, fields=["name", target[1]], as_list=True
			)
		)
		for target, ids in wanted.items()
	}
	for row in rows:
		for field, target in links.items():
			if field in row:
				row[f"{field}_title"] = titles.get(target, {}).get(row.get(field))
	return rows


def like_text(text: str) -> str:
	"""`text` for a LIKE filter, with its own wildcards literal. Add `%` where anything may follow or precede."""
	return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def ids_matching(doctype: str, title_field: str, text: str, limit: int = 200) -> list[str]:
	"""IDs whose display name contains `text` (LIKE wildcards in `text` are literal)."""
	return frappe.get_all(
		doctype, filters={title_field: ["like", f"%{like_text(text)}%"]}, pluck="name", limit=limit
	)
