# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 1 — TMS Settings

from frappe.model.document import Document

from vecto.services import ai_extract, ai_jobs, chat, claims, margin, reports


class TMSSettings(Document):
	def validate(self):
		margin.validate_limits(self)
		reports.validate_settings(self)
		claims.validate_settings(self)
		ai_extract.validate_settings(self)
		chat.validate_settings(self)
		ai_jobs.validate_settings(self)

	def on_update(self):
		claims.on_settings_update(self)
