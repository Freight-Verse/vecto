# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Event: one thing that happened on a load (brief 0042). The rules live in services/tracking.py; the controller
names the row and applies them on every save, also from Desk and the generic tools."""

from frappe.model.document import Document

from vecto.services import tracking
from vecto.services.numbering import new_id


class LoadEvent(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		tracking.validate_event(self)
