# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Compliance Run (brief 0029): one daily re-check of a region, or a Run Now. Only `services.compliance_monitor`
makes and updates one; a Running run is the lock that keeps one run per region."""

import frappe
from frappe import _
from frappe.model.document import Document

from vecto.services.numbering import new_id


class ComplianceRun(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		if not self.flags.via_compliance_monitor:
			frappe.throw(_("Compliance Runs are made by the daily re-check."), frappe.PermissionError)

	def on_trash(self):
		if not self.flags.via_compliance_monitor:
			frappe.throw(_("Compliance Runs can't be deleted."), frappe.PermissionError)
