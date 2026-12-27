# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Freight Bill Status: configurable names over five fixed categories (brief 0040, ADR-0006)."""

import frappe
from frappe import _
from frappe.model.document import Document

from vecto.services import status_settings


class FreightBillStatus(Document):
	def validate(self):
		before = None if self.is_new() else self.get_doc_before_save()
		if before and before.category != self.category and self.in_use():
			# The rules use the category (ADR-0006): moving it would move every bill with this status past its guards.
			frappe.throw(
				_("{0} is used by freight bills: its category stays {1}. Add a new status instead.").format(
					self.name, before.category
				)
			)
		if self.is_default_for_category and not self.is_active:
			frappe.throw(_("An inactive status can't be the default for its category."))
		if self.is_default_for_category:
			other = status_settings.other_default(self.doctype, self.name, self.category)
			if other:
				frappe.throw(
					_("{0} is already the default for {1}. Clear it there first.").format(
						other, self.category
					)
				)
		if not self.is_new():
			before = before or self.get_doc_before_save()
			if before and before.is_active and (not self.is_active or before.category != self.category):
				self.ensure_category_keeps_active(before.category)

	def in_use(self) -> bool:
		"""Read as committed now, with this status locked first: a bill saved with it meanwhile (it holds a shared
		lock on the status, freight_bill._locked_category) either finished before this read or waits for this save."""
		frappe.db.get_value(self.doctype, self.name, "name", for_update=True)
		return bool(
			frappe.db.sql(
				"select name from `tabFreight Bill` where status = %s limit 1 lock in share mode",
				(self.name,),
			)
		)

	def on_trash(self):
		if self.is_active:
			self.ensure_category_keeps_active(self.category)

	def before_rename(self, old, new, merge=False):
		status_settings.refuse_merge(self.doctype, merge)

	def ensure_category_keeps_active(self, category):
		# A bill moving into this category takes its first active status (freight_bill.default_status).
		status_settings.keep_one_active(self.doctype, self.name, category)
