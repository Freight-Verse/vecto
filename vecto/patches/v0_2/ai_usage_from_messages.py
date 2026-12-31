# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0050 part 3: the daily limit and the usage screens count Vecto AI Usage, which deleting a chat keeps. Answers
saved before it recorded their tokens on the message only: each gets its usage row, once."""

import frappe
from frappe.utils import getdate

from vecto.services import ai_keys


def execute():
	if not frappe.db.table_exists("Vecto AI Usage"):
		return
	done = set(frappe.get_all("Vecto AI Usage", pluck="answer"))
	answers = frappe.get_all(
		"Vecto AI Message",
		filters={"role": "assistant"},
		fields=[
			"name",
			"conversation",
			"person",
			"creation",
			"model",
			"own_model",
			"key_kind",
			"input_tokens",
			"output_tokens",
		],
	)
	for m in answers:
		if m.name in done or not ((m.input_tokens or 0) + (m.output_tokens or 0)):
			continue
		own = ai_keys.parse(m.own_model)
		row = frappe.get_doc(
			{
				"doctype": "Vecto AI Usage",
				"person": m.person,
				"day": getdate(m.creation),
				"answer": m.name,
				"conversation": m.conversation,
				"key_kind": "Personal" if own else "Company",
				"model": None if own else m.model,
				"own_model": m.own_model if own else None,
				"input_tokens": m.input_tokens or 0,
				"output_tokens": m.output_tokens or 0,
			}
		)
		row.flags.vecto_chat = True  # the chat service's own save (check_service_save)
		# ignore_permissions: a migration writes for every person (ADR-0007 tool-path writes, brief 0050).
		row.insert(ignore_permissions=True)
