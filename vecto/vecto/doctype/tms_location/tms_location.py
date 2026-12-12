# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 1 — TMS Location

from frappe.model.document import Document

from vecto.services.numbering import new_id


class TMSLocation(Document):
	def autoname(self):
		self.name = new_id()
