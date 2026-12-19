# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 1 — Carrier

from frappe.model.document import Document

from vecto.services import carrier, record_edit
from vecto.services.numbering import new_id


class Carrier(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		carrier.check_registry_fields(self)
		if not self.flags.registry_update:  # a registry check may set authority and safety (brief 0027)
			record_edit.check_restricted(carrier.SPEC, self)
