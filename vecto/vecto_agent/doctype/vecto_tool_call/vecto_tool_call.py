# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Audit row for every Vecto tool call. Insert-only (ADR-0007 §6): no role can write or delete one."""

import frappe
from frappe.model.document import Document

from vecto.services.numbering import new_id

AUDITORS = {"System Manager", "TMS Admin"}


class VectoToolCall(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		from vecto.services.tool_audit import prepare

		prepare(self)

	def validate(self):
		if not self.is_new():
			frappe.throw(frappe._("Vecto Tool Call rows can't be changed."), frappe.PermissionError)

	def on_trash(self):
		frappe.throw(frappe._("Vecto Tool Call rows can't be deleted."), frappe.PermissionError)


def get_permission_query_conditions(user=None):
	"""Non-auditors see only their own calls."""
	user = user or frappe.session.user
	if AUDITORS & set(frappe.get_roles(user)):
		return ""
	return f"`tabVecto Tool Call`.`user` = {frappe.db.escape(user)}"


def has_permission(doc, ptype="read", user=None):
	user = user or frappe.session.user
	if ptype != "read":
		return False
	return bool(AUDITORS & set(frappe.get_roles(user))) or doc.user == user
