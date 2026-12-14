# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Load and clear demo data from TMS Settings (brief 0019). Admin actions, not agent tools: no @vecto_tool."""

import frappe

from vecto.services import demo


@frappe.whitelist(methods=["POST"])
def load() -> dict:
	"""Load the fictional US demo set. System Manager or TMS Admin. Returns {ok, batch, counts, errors}."""
	return demo.load_demo()


@frappe.whitelist(methods=["POST"])
def clear() -> dict:
	"""Remove exactly the records Load Demo Data created; linked ones are kept and listed. Returns {ok, deleted,
	kept}."""
	return demo.clear_demo()
