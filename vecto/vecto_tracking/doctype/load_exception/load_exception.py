# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Exception (brief 0042): a load at risk. The rules live in services/exceptions.py; the controller names the
record and applies them on every save, also from Desk and the generic tools."""

from frappe.model.document import Document

from vecto.services import exceptions, guards
from vecto.services.numbering import new_id, next_number


class LoadException(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		self.exception_number = next_number("Load Exception")

	def validate(self):
		guards.fixed_after_insert(self, "exception_number")
		exceptions.validate_exception(self)
