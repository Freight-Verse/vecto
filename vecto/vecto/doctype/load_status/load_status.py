# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 2 — Load Status (Link master for Load Order.status)

import frappe
from frappe import _
from frappe.model.document import Document


class LoadStatus(Document):
	def validate(self):
		self.customer_label = self.customer_label or self.status_name
		self.carrier_label = self.carrier_label or self.status_name
		if self.billable_cancellation and self.category != "Cancelled":
			frappe.throw(_("Billable Cancellation is only allowed on a Cancelled-category status."))
		if self.is_default_for_category and not self.is_active:
			frappe.throw(_("An inactive status can't be the default for its category."))
		if self.is_default_for_category:
			other = frappe.db.get_value(
				"Load Status",
				{"category": self.category, "is_default_for_category": 1, "name": ["!=", self.name]},
				"name",
			)
			if other:
				frappe.throw(
					_("{0} is already the default for category {1}. Clear it there first.").format(
						other, self.category
					)
				)
		if not self.is_new():
			before = self.get_doc_before_save()
			if before and before.is_active and (not self.is_active or before.category != self.category):
				self.ensure_category_keeps_active(before.category)

	def on_trash(self):
		if self.is_active:
			self.ensure_category_keeps_active(self.category)

	def ensure_category_keeps_active(self, category):
		others = frappe.db.count(
			"Load Status", {"category": category, "is_active": 1, "name": ["!=", self.name]}
		)
		if not others:
			frappe.throw(_("{0} is the last active status in category {1}.").format(self.name, category))
