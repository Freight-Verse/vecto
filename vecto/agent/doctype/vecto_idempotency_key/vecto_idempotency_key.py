# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Committed write-tool results keyed by (user, scope, key). Written only by services/idempotency.py."""

import frappe
from frappe import _
from frappe.model.document import Document

from vecto.services.numbering import new_id


class VectoIdempotencyKey(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		if not self.flags.via_idempotency_service:
			frappe.throw(_("Vecto Idempotency Keys are written by the system only."), frappe.PermissionError)

	def on_trash(self):
		frappe.throw(_("Vecto Idempotency Keys expire on their own."), frappe.PermissionError)


def on_doctype_update():
	frappe.db.add_unique(
		"Vecto Idempotency Key", ["user", "scope", "idempotency_key"], constraint_name="unique_user_scope_key"
	)


def has_permission(doc, ptype="read", user=None):
	"""Deny everything but read. Hooks can only deny: True defers read to the role permissions."""
	return ptype == "read"
