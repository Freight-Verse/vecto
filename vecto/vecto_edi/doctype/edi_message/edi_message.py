# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""EDI Message (brief 0047): one X12 transaction set in or out. It changes only through services/edi.py."""

from frappe.model.document import Document

from vecto.services import edi
from vecto.services.numbering import new_id, next_number


class EDIMessage(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		self.message_number = next_number("EDI Message")

	def validate(self):
		edi.check_service_write(self)
