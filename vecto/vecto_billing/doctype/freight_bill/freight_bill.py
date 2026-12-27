# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Freight Bill: a carrier's invoice for a load (brief 0040). The rules live in services/freight_bill.py; the
controller names the record and applies them on every save, also from Desk and the generic tools."""

from frappe.model.document import Document

from vecto.services import freight_bill, guards
from vecto.services.numbering import new_id, next_number


class FreightBill(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		# Always the next number: one sent with the bill could take a number the sequence hands out later.
		self.bill_number = next_number("Freight Bill")

	def validate(self):
		guards.fixed_after_insert(self, "bill_number")
		freight_bill.validate_bill(self)

	def on_trash(self):
		freight_bill.check_delete(self)
