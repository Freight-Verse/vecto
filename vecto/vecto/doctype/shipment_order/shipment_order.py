# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Shipment Order (brief 0045): a customer's order split into loads. The rules live in services/shipment_order.py;
the controller names the record and applies them on every save, also from Desk and the generic tools."""

from frappe.model.document import Document

from vecto.services import guards, shipment_order
from vecto.services.numbering import new_id, next_number, number_format, peek, render


class ShipmentOrder(Document):
	def insert(self, *args, **kwargs):
		# Frappe fills a new `currency` from the site default inside insert(), before any hook; the company's
		# currency first, while a missing one is still missing (as Load Order does).
		if not self.get("currency"):
			from vecto.services.rate_sheet import company_currency

			self.currency = company_currency()
		return super().insert(*args, **kwargs)

	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		# Always the next number: one sent with the order could take a number the sequence hands out later. A
		# preview shows the number without using it: a savepoint rollback doesn't give a sequence value back.
		if self.flags.vecto_preview:
			self.shipment_number = render(number_format(self.doctype), peek(self.doctype))
		else:
			self.shipment_number = next_number(self.doctype)

	def validate(self):
		guards.fixed_after_insert(self, "shipment_number")
		shipment_order.validate_order(self)
