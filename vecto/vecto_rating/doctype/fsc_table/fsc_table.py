# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from vecto.services import fuel_surcharge
from vecto.services.numbering import new_id


class FSCTable(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		fuel_surcharge.validate_table(self)
