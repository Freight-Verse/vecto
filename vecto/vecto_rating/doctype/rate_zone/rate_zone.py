# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from vecto.services import rate_sheet
from vecto.services.numbering import new_id


class RateZone(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		rate_sheet.validate_zone(self)

	def on_trash(self):
		rate_sheet.check_zone_delete(self)
