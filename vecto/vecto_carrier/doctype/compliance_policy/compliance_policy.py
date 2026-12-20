# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Compliance Policy (brief 0030): one per Compliance Region, its rules as rows. Edited in the SPA's Carrier
Compliance screen (`services.compliance_policy.update_policy`) or in Desk; both go through the same checks."""

from frappe.model.document import Document

from vecto.services import compliance_policy
from vecto.services.numbering import new_id


class CompliancePolicy(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		compliance_policy.validate_policy(self)
