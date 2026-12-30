# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""A Vecto AI chat (brief 0049, decision 6): only its person reads it; only the chat service saves it."""

import frappe
from frappe.model.document import Document

from vecto.services.numbering import new_id


class VectoAIConversation(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		from vecto.services.chat import check_service_save

		check_service_save(self)

	def on_trash(self):
		from vecto.services.chat import check_service_save

		check_service_save(self)


def get_permission_query_conditions(user=None):
	"""A person's own chats only, whatever their roles (not even TMS Admins read others')."""
	user = user or frappe.session.user
	return f"`tabVecto AI Conversation`.`person` = {frappe.db.escape(user)}"


def has_permission(doc, ptype="read", user=None):
	user = user or frappe.session.user
	return ptype == "read" and doc.person == user
