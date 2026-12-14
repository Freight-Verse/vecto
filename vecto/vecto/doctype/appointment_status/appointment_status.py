# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Appointment Status: configurable names over four fixed categories (brief 0014, ADR-0006)."""

import frappe
from frappe import _
from frappe.model.document import Document

APPOINTMENT_CATEGORIES = ("Not Needed", "Needed", "Requested", "Confirmed")


class AppointmentStatus(Document):
	def validate(self):
		if self.is_default_for_category and not self.is_active:
			frappe.throw(_("An inactive status can't be the default for its category."))
		if self.is_default_for_category:
			other = frappe.db.get_value(
				"Appointment Status",
				{"category": self.category, "is_default_for_category": 1, "name": ["!=", self.name]},
			)
			if other:
				frappe.throw(
					_("{0} is already the default for {1}. Clear it there first.").format(
						other, self.category
					)
				)
