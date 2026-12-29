# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Claim Statuses from the Settings screen (brief 0044), with the same rules as Load Statuses
(`services.status_settings`): names and colors are the business's own over five fixed categories (ADR-0006); a
status that claims use keep its category; statuses are turned off, never deleted."""

from frappe import _

from vecto.services import status_settings
from vecto.services.claims import CATEGORIES

FIELDS = ("status_name", "category", "color", "sequence", "is_default_for_category", "is_active")

KIND = status_settings.Kind(
	doctype="Claim Status",
	fields=FIELDS,
	categories=tuple(CATEGORIES),
	used_by="Claim",
	count_key="claims",
	title=lambda: _("Claim Statuses"),
	follow_note=lambda n: _("{0} claims move to the new name.").format(n),
	order_note=lambda: _(
		"Claims keep their status. In a category without a default status, a claim moving into it takes its first "
		"active status in this order."
	),
)


def statuses() -> dict:
	"""Every Claim Status in category order, then sequence: {statuses: [{name, ...fields, claims, in_use}],
	categories, can_edit}. `claims` counts the claims with that status now."""
	return status_settings.statuses(KIND)


def save(status: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Add a status (`status` empty) or change one, preview first. A changed `status_name` renames the status."""
	return status_settings.save(KIND, status, values, modified=modified, dry_run=dry_run)


def reorder(order: list[str], *, dry_run: bool = True) -> dict:
	"""Put the statuses in a new order; a status moves only within its category."""
	return status_settings.reorder(KIND, order, dry_run=dry_run)
