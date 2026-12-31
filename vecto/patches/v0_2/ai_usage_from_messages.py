# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0050 part 3: the daily limit and the usage screens count Vecto AI Usage, which deleting a chat keeps. Answers
saved before it recorded their tokens on the message only: each gets its usage row, once."""

import frappe
from frappe.utils import getdate

from vecto.services import ai_keys

BATCH = 500  # answers per transaction: a patch doesn't commit on its own, and a transaction has a write limit


def execute():
	if not frappe.db.table_exists("Vecto AI Usage"):
		return
	after = ""
	while True:
		# In name order (UUIDv7, time-ordered), one batch at a time; a run stopped halfway resumes, as each answer is
		# copied once.
		answers = frappe.get_all(
			"Vecto AI Message",
			filters={"role": "assistant", "name": (">", after)},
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
			order_by="name asc",
			limit=BATCH,
		)
		if not answers:
			return
		done = set(
			frappe.get_all(
				"Vecto AI Usage", filters={"answer": ("in", [m.name for m in answers])}, pluck="answer"
			)
		)
		for m in answers:
			if m.name not in done and (m.input_tokens or 0) + (m.output_tokens or 0):
				_copy(m)
		after = answers[-1].name
		_commit()


def _copy(m) -> None:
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


def _commit() -> None:
	"""Each batch is kept once written; tests keep theirs in the test's transaction."""
	if not frappe.flags.in_test:
		frappe.db.commit()
