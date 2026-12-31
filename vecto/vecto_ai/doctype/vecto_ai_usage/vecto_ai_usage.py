# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Tokens one Vecto AI answer used on one key (brief 0050 part 3): only its person reads it in Desk; only the chat
service writes it, and nobody deletes it, so deleting a chat keeps what it used."""

import frappe
from frappe import _
from frappe.model.document import Document

from vecto.services.numbering import new_id


class VectoAIUsage(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		from vecto.services.chat import check_service_save

		check_service_save(self)

	def on_trash(self):
		frappe.throw(
			_("AI usage is kept: it's what the daily limit and AI Usage count."), frappe.PermissionError
		)


def get_permission_query_conditions(user=None):
	user = user or frappe.session.user
	return f"`tabVecto AI Usage`.`person` = {frappe.db.escape(user)}"


def has_permission(doc, ptype="read", user=None):
	user = user or frappe.session.user
	return ptype == "read" and doc.person == user
