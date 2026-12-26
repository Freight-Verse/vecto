# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Statuses from the Settings screen (brief 0037). The rules are shared with Freight Bill Statuses in
`services.status_settings`: names, colors and labels are the business's own; rules read the fixed category
(ADR-0006); a status that loads use keeps its category; statuses are turned off, never deleted."""

from frappe import _

from vecto.services import status_settings
from vecto.services.status import STATUS_CATEGORIES as CATEGORIES

FIELDS = (
	"status_name",
	"category",
	"color",
	"sequence",
	"is_default_for_category",
	"is_active",
	"billable_cancellation",
	"customer_label",
	"carrier_label",
	"description",
)

KIND = status_settings.Kind(
	doctype="Load Status",
	fields=FIELDS,
	categories=tuple(CATEGORIES),
	used_by="Load Order",
	count_key="loads",
	title=lambda: _("Load Statuses"),
	follow_note=lambda n: _("{0} loads move to the new name; their history keeps it too.").format(n),
	order_note=lambda: _(
		"Loads keep their status; lists, the Status field and Change Status show the new order."
	),
)


def statuses() -> dict:
	"""Every Load Status in category order, then sequence: {statuses: [{name, ...fields, loads, in_use}],
	categories, can_edit}. `loads` counts the loads with that status now."""
	return status_settings.statuses(KIND)


def save(status: str | None, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Add a status (`status` empty) or change one, preview first. A changed `status_name` renames the status."""
	return status_settings.save(KIND, status, values, modified=modified, dry_run=dry_run)


def reorder(order: list[str], *, dry_run: bool = True) -> dict:
	"""Put the statuses in a new order (boards 29a, 29b); a status moves only within its category."""
	return status_settings.reorder(KIND, order, dry_run=dry_run)
