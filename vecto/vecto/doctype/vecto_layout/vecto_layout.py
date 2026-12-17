# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""SPA layout for the App, a Role or a User (brief 0009). Rules live in services/layout.py."""

import frappe
from frappe.model.document import Document

from vecto.services import layout
from vecto.services.numbering import new_id


class VectoLayout(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		layout.validate_row(self)


def get_permission_query_conditions(user=None):
	"""Everyone reads App and Role layouts; User layouts only their owner (admins see all)."""
	user = user or frappe.session.user
	if layout.is_layout_admin(user):
		return ""
	return f"(`tabVecto Layout`.`scope` != 'User' or `tabVecto Layout`.`user` = {frappe.db.escape(user)})"


def has_permission(doc, ptype="read", user=None):
	"""Hooks can only deny: True defers to the role permissions in the DocType."""
	return layout.can_access(doc, ptype, user or frappe.session.user)
