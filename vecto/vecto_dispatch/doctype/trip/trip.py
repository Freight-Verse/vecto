# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 2 — Trip

from frappe.model.document import Document
from frappe.utils import flt

from vecto.services import guards
from vecto.services.numbering import new_id, next_number


class Trip(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		self.trip_number = self.trip_number or next_number("Trip")

	def validate(self):
		guards.fixed_after_insert(self, "trip_number")
		self.total_miles = sum(flt(row.miles) for row in self.get("loads") or [])
