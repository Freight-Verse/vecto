# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: brief 0036 (Dispatch Board): a carrier's free truck, posted by hand

from frappe.model.document import Document

from vecto.services import dispatch
from vecto.services.numbering import new_id


class CarrierCapacity(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		dispatch.validate_capacity(self)  # trucks at least 1, state trimmed
