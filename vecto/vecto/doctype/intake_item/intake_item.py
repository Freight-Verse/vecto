# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Intake Item (brief 0046 part 2): one incoming email or upload. Only services/intake.py creates or changes one:
a plain save from Desk, REST or the generic tools is refused, so no state, match or result is set outside Intake."""

from frappe.model.document import Document

from vecto.services import intake
from vecto.services.numbering import new_id


class IntakeItem(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		intake.check_plain_save(self)
