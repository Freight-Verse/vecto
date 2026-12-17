# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 1 — Shipper

from frappe.model.document import Document

from vecto.services import customer_edit, record_edit
from vecto.services.numbering import new_id


class Shipper(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		record_edit.check_restricted(customer_edit.SPEC, self)
