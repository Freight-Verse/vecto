# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""How Vecto AI shows a Flow Model (brief 0050): display name, tag, note, order, and the roles it's the default for."""

from frappe.model.document import Document

from vecto.services.numbering import new_id


class VectoAIModel(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		from vecto.services.ai_models import validate_model_row

		validate_model_row(self)
