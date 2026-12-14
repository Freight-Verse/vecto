# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Status categories and the fixed category guards (ADR-0006).

Status names are user data and can be renamed; code only knows these categories.
"""

import frappe
from frappe import _

from vecto.exceptions import VectoError

STATUS_CATEGORIES = (
	"Draft",
	"Planning",
	"Tendering",
	"Covered",
	"Dispatched",
	"In Transit",
	"Delivered",
	"Billing",
	"Closed",
	"Cancelled",
)

# Forward order of the main path; Cancelled is a side branch.
_ORDER = {category: i for i, category in enumerate(STATUS_CATEGORIES[:-1])}
_BACKWARD_ALLOWED = {("Tendering", "Planning"), ("Covered", "Planning")}
_CANCELLABLE_FROM = {"Draft", "Planning", "Tendering", "Covered", "Dispatched"}


class LifecycleError(VectoError):
	"""A lifecycle rule failed."""


def error(code: str, message: str, hint: str | None = None) -> dict:
	return {"code": code, "message": message, "hint": hint}


def get_status(status: str | None) -> frappe._dict | None:
	"""Category and flags of a Load Status.

	Load Status is configuration vocabulary every load user needs to read, so this reads it without a
	per-user permission check; callers check permission on the Load Order itself.
	"""
	if not status:
		return None
	return frappe.db.get_value(
		"Load Status",
		status,
		["name", "category", "is_active", "is_default_for_category", "billable_cancellation", "color"],
		as_dict=True,
	)


def category_of(status: str) -> str | None:
	row = get_status(status)
	return row.category if row else None


def default_status(category: str) -> str:
	"""Name of the active default status for a category; raises STATUS_NOT_CONFIGURED if none."""
	if category not in STATUS_CATEGORIES:
		raise LifecycleError("UNKNOWN_CATEGORY", _("Unknown status category {0}").format(category))
	name = frappe.db.get_value(
		"Load Status",
		{"category": category, "is_default_for_category": 1, "is_active": 1},
		"name",
	)
	if not name:
		raise LifecycleError(
			"STATUS_NOT_CONFIGURED",
			_("No active default Load Status for category {0}").format(category),
			_("Mark one active Load Status in category {0} as Is Default For Category.").format(category),
		)
	return name


def check_category_move(
	from_category: str,
	to_category: str,
	*,
	from_billable_cancellation: bool = False,
	undo_billing: bool = False,
) -> dict | None:
	"""Apply the fixed guards. None if the move is allowed, else a CATEGORY_GUARD error.

	`undo_billing`: the load's Sales Invoice was cancelled, so it goes back from Billing to where it was (Delivered,
	or Cancelled for a billable cancellation). Only the billing service passes it (brief 0020)."""

	def guard(message):
		return error(
			"CATEGORY_GUARD", message, _("Allowed moves follow the fixed category order (ADR-0006).")
		)

	if from_category == to_category:
		return None  # guard 4: same-category moves

	if undo_billing and from_category == "Billing" and to_category in ("Delivered", "Cancelled"):
		return None

	if from_category == "Cancelled":
		if to_category == "Billing" and from_billable_cancellation:
			return None  # guard 3: TONU path
		return guard(_("A cancelled load can only move to Billing, from a billable cancellation status."))

	if to_category == "Cancelled":
		if from_category in _CANCELLABLE_FROM:
			return None
		return guard(_("A load can't be cancelled once it is {0}.").format(from_category))

	if to_category == "Billing" and from_category != "Delivered":
		return guard(_("Billing is reachable only from Delivered."))
	if to_category == "Closed" and from_category != "Billing":
		return guard(_("Closed is reachable only from Billing."))

	step = _ORDER[to_category] - _ORDER[from_category]
	if step < 0:
		if (from_category, to_category) in _BACKWARD_ALLOWED:
			return None
		return guard(_("A load can't move back from {0} to {1}.").format(from_category, to_category))
	if step > 2:
		return guard(
			_("A load can skip at most one category: {0} to {1} skips more.").format(
				from_category, to_category
			)
		)
	return None
