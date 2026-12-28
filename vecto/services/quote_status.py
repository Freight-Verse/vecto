# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Quote Statuses from the Settings screen (brief 0041), with the same rules as Load Statuses
(`services.status_settings`): names and colors are the business's own over five fixed categories (ADR-0006); a
status that quotes use keeps its category; statuses are turned off, never deleted."""

from frappe import _

from vecto.services import status_settings
from vecto.services.quote import CATEGORIES

FIELDS = ("status_name", "category", "color", "sequence", "is_default_for_category", "is_active")

KIND = status_settings.Kind(
	doctype="Quote Status",
	fields=FIELDS,
	categories=tuple(CATEGORIES),
	used_by="Quote",
	count_key="quotes",
	title=lambda: _("Quote Statuses"),
	follow_note=lambda n: _("{0} quotes move to the new name.").format(n),
	order_note=lambda: _(
		"Quotes keep their status. In a category without a default status, a quote moving into it takes its first "
		"active status in this order."
	),
)


def statuses() -> dict:
	"""Every Quote Status in category order, then sequence: {statuses: [{name, ...fields, quotes, in_use}],
	categories, can_edit}. `quotes` counts the quotes with that status now."""
	return status_settings.statuses(KIND)


def save(status: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Add a status (`status` empty) or change one, preview first. A changed `status_name` renames the status."""
	return status_settings.save(KIND, status, values, modified=modified, dry_run=dry_run)


def reorder(order: list[str], *, dry_run: bool = True) -> dict:
	"""Put the statuses in a new order; a status moves only within its category."""
	return status_settings.reorder(KIND, order, dry_run=dry_run)
