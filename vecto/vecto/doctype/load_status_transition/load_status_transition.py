# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load Status Transition (brief 0034): who may move a load from one status to another and what it needs first.
Checked by `services.load_lifecycle` on every path; validated by `services.transition_rules`."""

from frappe.model.document import Document

from vecto.services import transition_rules
from vecto.services.numbering import new_id


class LoadStatusTransition(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		transition_rules.validate_rule(self)
