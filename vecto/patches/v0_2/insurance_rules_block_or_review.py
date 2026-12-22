# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Insurance Missing and Insurance Expired take Block or Review only (DECISION_LOG 2026-12-22): a policy that set them
to Warn or Off goes back to their default, Review. Running it again changes nothing."""

import frappe

from vecto.services import compliance_policy

RULES = ("INSURANCE_MISSING", "INSURANCE_EXPIRED")


def execute():
	row = frappe.qb.DocType("Compliance Policy Rule")
	(
		frappe.qb.update(row)
		.set(row.action, "Review")
		.where(
			(row.parenttype == "Compliance Policy")
			& row.rule.isin(RULES)
			& row.action.notin(compliance_policy.RULES["INSURANCE_EXPIRED"].actions)
		)
		.run()
	)
