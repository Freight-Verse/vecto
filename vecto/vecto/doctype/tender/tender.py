# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 2 — Tender

import frappe
from frappe.model.document import Document
from frappe.utils import add_to_date, now_datetime

from vecto.services import guards, tendering
from vecto.services.numbering import new_id, next_number


class Tender(Document):
	def autoname(self):
		self.name = new_id()

	def before_insert(self):
		self.tender_number = self.tender_number or next_number("Tender")

	def validate(self):
		guards.fixed_after_insert(self, "tender_number")
		tendering.keep_currency(self)
		if not self.flags.via_tendering:
			tendering.check_plain_edit(
				self
			)  # Desk, REST, MCP's generic tools: only the notes of a saved tender
		tendering.check_compliance(self)
		if not self.expiry_datetime:
			self.expiry_datetime = add_to_date(now_datetime(), hours=2)
		tendering.check_answer(self)
		tendering.set_open_key(self)
		if self.has_value_changed("status") and self.status in ("Accepted", "Rejected"):
			self.response_datetime = now_datetime()
			if not self.responded_by:
				self.responded_by = frappe.session.user


def hand_over_open_key(doc, method=None):
	tendering.hand_over_open_key(doc)


def give_up_open_key(doc, method=None):
	tendering.hand_over_open_key(doc, deleted=True)


def sync_load_order_status(doc, method=None):
	"""When a Tender becomes Accepted, the tender service assigns its carrier and covers the load (brief 0017)."""
	if doc.status == "Accepted" and doc.load_order and doc.has_value_changed("status"):
		tendering.on_accepted(doc)
