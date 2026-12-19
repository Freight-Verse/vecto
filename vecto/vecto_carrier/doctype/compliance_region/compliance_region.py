# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Compliance Region (brief 0027): a region whose carrier registry Vecto checks. Configuration, edited in Desk."""

import frappe
from frappe import _
from frappe.model.document import Document


class ComplianceRegion(Document):
	def before_insert(self):
		self.region_code = (
			(self.region_code or "").strip().upper()
		)  # before naming: the code is the record name

	def validate(self):
		if self.enabled and self.provider != "Manual" and not (self.web_key or self._stored_key()):
			frappe.throw(
				_("Enter the web key before enabling {0}.").format(self.region_name or self.region_code)
			)

	def _stored_key(self) -> bool:
		return not self.is_new() and bool(self.get_password("web_key", raise_exception=False))
