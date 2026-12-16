# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""A Space of the Vecto app (ADR-0010, brief 0023). Rules live in services/ui_spaces.py."""

import json

import frappe
from frappe import _
from frappe.model.document import Document

from vecto.services import ui_spaces
from vecto.services.numbering import new_id


class VectoSpace(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		# Standard Spaces change only through the migrate sync, so the app's JSON stays the source (ADR-0010 §11).
		standard = self.is_standard or (not self.is_new() and self.get_doc_before_save().is_standard)
		if standard and not self.flags.syncing_standard:
			frappe.throw(
				_("{0} is a standard Space shipped by {1}; it can't be changed here.").format(
					self.title, self.app
				)
			)
		definition = json.loads(self.definition) if isinstance(self.definition, str) else self.definition
		problems = ui_spaces.validate_space(definition, f"Space {self.space_id}")
		if problems:
			frappe.throw("<br>".join(problems), title=_("Invalid Space"))
		if definition.get("id") != self.space_id:
			frappe.throw(_("The definition's id must be {0}.").format(self.space_id))

	def on_trash(self):
		if self.is_standard and not self.flags.syncing_standard:
			frappe.throw(_("{0} is a standard Space; remove it from its app instead.").format(self.title))
