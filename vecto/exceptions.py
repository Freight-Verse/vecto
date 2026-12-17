# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Errors callers act on. Tools turn them into {code, message, hint} (docs/MCP_AND_CHAT.md, rule 8)."""

import frappe


class VectoError(frappe.ValidationError):
	def __init__(self, code: str, message: str, hint: str | None = None):
		super().__init__(message)
		self.code = code
		self.message = message
		self.hint = hint

	def as_dict(self) -> dict:
		return {"code": self.code, "message": self.message, "hint": self.hint}
