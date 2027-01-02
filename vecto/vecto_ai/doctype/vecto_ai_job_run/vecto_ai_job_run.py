# Copyright (c) 2027, Freightverse and contributors
# For license information, please see license.txt

"""One run of a scheduled AI job (brief 0053). Only `services.ai_jobs` writes it."""

import frappe
from frappe import _
from frappe.model.document import Document

from vecto.services.numbering import new_id


class VectoAIJobRun(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		if not frappe.flags.vecto_ai_jobs_save:
			frappe.throw(_("Job runs are written by Vecto."), frappe.PermissionError)

	def on_trash(self):
		if not frappe.flags.vecto_ai_jobs_save:
			frappe.throw(_("Job runs are removed by Vecto after 90 days."), frappe.PermissionError)
