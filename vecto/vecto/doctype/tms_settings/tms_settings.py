# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 1 — TMS Settings

from frappe.model.document import Document

from vecto.services import margin


class TMSSettings(Document):
	def validate(self):
		margin.validate_limits(self)
