# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""A ready question or change for Vecto AI on a page (brief 0051). The rules live in `services.ai_actions`."""

from frappe.model.document import Document

from vecto.services.numbering import new_id


class VectoAISuggestedAction(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		from vecto.services.ai_actions import validate_action

		validate_action(self)

	def on_trash(self):
		from vecto.services.ai_actions import refuse_default_delete

		refuse_default_delete(self)
