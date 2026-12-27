# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 1 — TMS Vehicle

from frappe.model.document import Document

from vecto.services.numbering import new_id


class TMSVehicle(Document):
	def autoname(self):
		self.name = new_id()

	def before_rename(self, old, new, merge=False):
		from vecto.services import dispatch

		if merge:
			dispatch.check_merge("vehicle", old, new)

	def after_rename(self, old, new, merge=False):
		from vecto.services import dispatch

		dispatch.rekey_trips("vehicle", old, new)
