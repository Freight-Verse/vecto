# Copyright (c) 2027, Freightverse and contributors
# For license information, please see license.txt

"""A Vecto AI answer saved as a report (brief 0052): the question, not the numbers. The rules live in
`services.ai_reports`; the controller applies them on every save, also from Desk, REST and the generic tools."""

from frappe.model.document import Document

from vecto.services import guards
from vecto.services.numbering import new_id, next_number


class VectoAISavedReport(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		# Always the next number: one sent with the report could take a number the sequence hands out later.
		self.report_number = next_number("Vecto AI Saved Report")

	def validate(self):
		from vecto.services.ai_reports import validate_report

		guards.fixed_after_insert(self, "report_number")
		validate_report(self)
