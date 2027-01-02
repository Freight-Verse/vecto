# Copyright (c) 2027, Freightverse and contributors
# For license information, please see license.txt

"""A scheduled AI job (brief 0053). The rules live in `services.ai_jobs`; the controller applies them on every
save, also from Desk, REST and the generic tools."""

from frappe.model.document import Document

from vecto.services import guards
from vecto.services.numbering import new_id, next_number


class VectoAIJob(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		self.job_number = next_number("Vecto AI Job")

	def validate(self):
		from vecto.services.ai_jobs import validate_job

		guards.fixed_after_insert(self, "job_number")
		validate_job(self)

	def on_trash(self):
		from vecto.services.ai_jobs import delete_runs

		delete_runs(self.name)
