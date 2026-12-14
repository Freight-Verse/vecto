# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 2 — Load Order

import frappe
from frappe import _
from frappe.model.document import Document

from vecto.services import guards
from vecto.services.load import (
	append_status_log,
	apply_load_defaults,
	compute_load_totals,
	status_log_row,
	validate_stops,
)
from vecto.services.numbering import new_id, next_number
from vecto.services.status import category_of, default_status


class UseLifecycleError(frappe.ValidationError):
	"""Raised when `status` is changed outside services/load_lifecycle.py (code USE_LIFECYCLE)."""

	code = "USE_LIFECYCLE"


class LoadOrder(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		self.load_number = self.load_number or next_number("Load Order")

	def validate(self):
		self.guard_status()
		guards.status_log_unchanged(self)
		guards.fixed_after_insert(self, "load_number")
		guards.money_unlocked(self)
		apply_load_defaults(self)
		validate_stops(self)
		compute_load_totals(self)
		if self.is_new() or self.has_value_changed("status"):
			append_status_log(self)

	def before_update_after_submit(self):
		self.guard_status()
		guards.status_log_unchanged(self)
		guards.fixed_after_insert(self, "load_number")
		guards.money_unlocked(self)

	def guard_status(self):
		"""New loads start in the Draft category; later changes must come from the lifecycle service."""
		if self.flags.via_lifecycle:
			return
		if self.is_new():
			if not self.status:
				self.status = default_status("Draft")
			elif category_of(self.status) != "Draft":
				throw_use_lifecycle(_("A new Load Order must start in a Draft-category status."))
			return
		if self.has_value_changed("status"):
			throw_use_lifecycle(_("Load Order status can't be edited directly."))

	def before_submit(self):
		if not self.shipper or not self.origin or not self.destination:
			frappe.throw(
				_("Shipper, Origin, and Destination are required"),
				frappe.ValidationError,
			)
		if not self.get("stops"):
			frappe.throw(_("Add at least one Stop before submit"), frappe.ValidationError)

	def on_update_after_submit(self):
		if not self.has_value_changed("status"):
			return
		# Child rows are not persisted by db_update(); insert the log row directly.
		# ignore_permissions: the lifecycle service already checked write on this Load Order (ADR-0006).
		frappe.get_doc(
			{
				"doctype": "Load Status Log",
				"parent": self.name,
				"parenttype": "Load Order",
				"parentfield": "status_log",
				**status_log_row(self),
			}
		).insert(ignore_permissions=True)


def throw_use_lifecycle(message: str):
	frappe.throw(
		message + " " + _("Use vecto.api.load.transition or the Change Status button."),
		UseLifecycleError,
		title=_("Use the lifecycle (USE_LIFECYCLE)"),
	)
