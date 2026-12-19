# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Compliance Snapshot (brief 0027): one registry check of a carrier. Insert-only, like Vecto Tool Call: only
`services.compliance_check` inserts one, and nobody changes or deletes one."""

import frappe
from frappe import _
from frappe.model.document import Document

from vecto.services.numbering import new_id


class ComplianceSnapshot(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		if not self.flags.via_compliance_check:
			frappe.throw(_("Compliance Snapshots are made by a registry check."), frappe.PermissionError)

	def validate(self):
		if not self.is_new():
			frappe.throw(_("Compliance Snapshots can't be changed."), frappe.PermissionError)

	def on_trash(self):
		frappe.throw(_("Compliance Snapshots can't be deleted."), frappe.PermissionError)
