# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from vecto.services import rate_sheet
from vecto.services.numbering import new_id, next_number


class RateSheet(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		self.rate_sheet_number = next_number("Rate Sheet")

	def validate(self):
		rate_sheet.validate_sheet(self)
