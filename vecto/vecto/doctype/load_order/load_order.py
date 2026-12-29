# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 2 — Load Order

import frappe
from frappe import _
from frappe.model.document import Document

from vecto.services import charges, claims, guards, shipment_order
from vecto.services.load import (
	append_status_log,
	apply_lane_from_stops,
	apply_load_defaults,
	compute_load_totals,
	default_currency,
	validate_stops,
)
from vecto.services.load_edit import check_dispatch
from vecto.services.numbering import new_id, next_number
from vecto.services.status import category_of, default_status


class UseLifecycleError(frappe.ValidationError):
	"""Raised when `status` is changed outside services/load_lifecycle.py (code USE_LIFECYCLE)."""

	code = "USE_LIFECYCLE"


class LoadOrder(Document):
	def insert(self, *args, **kwargs):
		# Frappe fills a new `currency` from the site default inside insert(), before any hook; choose the customer's
		# first, while a missing currency is still missing (brief 0018).
		if not self.get("currency"):
			self.currency = default_currency(self.shipper)
		return super().insert(*args, **kwargs)

	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		self.load_number = self.load_number or next_number("Load Order")

	def validate(self):
		self.guard_status()
		guards.status_log_unchanged(self)
		guards.fixed_after_insert(self, "load_number")
		guards.money_unlocked(self)
		guards.details_unlocked(self)
		guards.carrier_from_tender(self)
		shipment_order.check_load_link(self)  # set by Split only (brief 0045)
		check_dispatch(self)
		apply_load_defaults(self)
		validate_stops(self)
		apply_lane_from_stops(self)
		charges.classify(self)
		compute_load_totals(self)
		if self.is_new() or self.has_value_changed("status"):
			append_status_log(self)

	def on_update(self):
		charges.sync_approved(self)
		claims.on_load_update(self)  # a new delivery date moves its claims' filing deadline
		shipment_order.on_load_update(self)  # its shipment order follows (brief 0045)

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


def throw_use_lifecycle(message: str):
	frappe.throw(
		message + " " + _("Use vecto.api.load.transition or the Change Status button."),
		UseLifecycleError,
		title=_("Use the lifecycle (USE_LIFECYCLE)"),
	)
