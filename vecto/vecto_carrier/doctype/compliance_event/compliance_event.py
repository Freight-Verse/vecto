# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Compliance Event (brief 0029): what changed in a carrier's registry answer between two checks, or (brief 0030)
which policy change moved the carrier's state. Only `services.compliance_monitor` and `services.compliance_policy`
make one; nobody else changes or deletes one."""

import frappe
from frappe import _
from frappe.model.document import Document

from vecto.services.numbering import new_id


class ComplianceEvent(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		if not self.flags.via_compliance_monitor:
			frappe.throw(
				_("Compliance Events are made by a registry check or a policy change."),
				frappe.PermissionError,
			)

	def on_trash(self):
		frappe.throw(_("Compliance Events can't be deleted."), frappe.PermissionError)
