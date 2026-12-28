# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from vecto.services import exceptions


class ExceptionReason(Document):
	def validate(self):
		exceptions.check_reason(self)

	def on_trash(self):
		exceptions.check_reason_delete(self)
