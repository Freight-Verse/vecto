# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""EDI Partner (brief 0047): an X12 trading partner. The rules live in services/edi.py."""

from frappe.model.document import Document

from vecto.services import edi
from vecto.services.numbering import new_id


class EDIPartner(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		edi.validate_partner(self)
