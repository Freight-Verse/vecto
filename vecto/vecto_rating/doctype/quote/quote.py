# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Quote (brief 0041): a price for one load on a lane. The rules live in services/quote.py; the controller names the
record and applies them on every save, also from Desk and the generic tools."""

from frappe.model.document import Document

from vecto.services import guards, quote
from vecto.services.numbering import new_id, next_number


class Quote(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		# Always the next number: one sent with the quote could take a number the sequence hands out later.
		self.quote_number = next_number("Quote")

	def validate(self):
		guards.fixed_after_insert(self, "quote_number")
		quote.validate_quote(self)
