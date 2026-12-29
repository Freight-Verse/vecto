# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Equipment Type: configurable master for loads and carriers (brief 0014, ADR-0006)."""

from frappe.model.document import Document

from vecto.services import shipment_order


class EquipmentType(Document):
	def validate(self):
		shipment_order.check_equipment(self)
