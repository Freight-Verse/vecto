# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Claim (brief 0044): a cargo claim on a load. The rules live in services/claims.py; the controller names the record
and applies them on every save, also from Desk and the generic tools."""

from frappe.model.document import Document

from vecto.services import claims, guards
from vecto.services.numbering import new_id, next_number


class Claim(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		# Always the next number: one sent with the claim could take a number the sequence hands out later.
		self.claim_number = next_number("Claim")

	def validate(self):
		guards.fixed_after_insert(self, "claim_number")
		claims.validate_claim(self)
