# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""A person's own model provider key (brief 0050 decision 3): only its person reads it, even TMS Admins and System
Managers can't; only the Vecto AI service saves or deletes it."""

import frappe
from frappe.model.document import Document

from vecto.services.numbering import new_id


class VectoAIPersonalKey(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		from vecto.services.ai_keys import check_service_save

		check_service_save(self)

	def on_trash(self):
		from vecto.services.ai_keys import check_service_save

		check_service_save(self)


def on_doctype_update():
	# One key per person and provider: two first saves at once can't both insert.
	frappe.db.add_unique(
		"Vecto AI Personal Key", ["person", "provider_kind"], constraint_name="personal_key_person_kind"
	)


def get_permission_query_conditions(user=None):
	"""A person's own keys only, whatever their roles."""
	user = user or frappe.session.user
	return f"`tabVecto AI Personal Key`.`person` = {frappe.db.escape(user)}"


def has_permission(doc, ptype="read", user=None):
	user = user or frappe.session.user
	return ptype == "read" and doc.person == user
