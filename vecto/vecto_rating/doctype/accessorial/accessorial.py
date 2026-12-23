# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Accessorial: a charge code (brief 0038, ADR-0006: configurable). Rules read its flags, never its name."""

from frappe.model.document import Document

from vecto.services import charges


class Accessorial(Document):
	def validate(self):
		charges.check_code(self)
