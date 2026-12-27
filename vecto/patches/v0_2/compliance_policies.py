# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0030: every Compliance Region gets its Compliance Policy, US becomes the default region, and the site's
insurance warning days (TMS Settings, now removed) move into the two expiring rules, and Compliance Events that say
`expiring` say `warning`, the state's new name. A policy or default someone
already set is kept. The stored warning days are deleted at the end, so running the patch again changes nothing."""

import frappe
from frappe.utils import cint

from vecto.install import create_default_compliance_policies
from vecto.services import compliance_policy

EXPIRING = ("INSURANCE_EXPIRING", "DOCUMENT_EXPIRING")


def execute():
	# The field left the DocType, so read the stored value directly. None: never set, keep the default (30).
	singles = frappe.qb.DocType("Singles")
	stored = (
		frappe.qb.from_(singles)
		.select(singles.value)
		.where((singles.doctype == "TMS Settings") & (singles.field == "insurance_warning_days"))
		.run()
	)
	create_default_compliance_policies()
	if stored and stored[0][0] not in (None, ""):
		days = cint(stored[0][0])
		for name in frappe.get_all("Compliance Policy", pluck="name"):
			doc = frappe.get_doc("Compliance Policy", name)
			for row in doc.rules:
				# Still the default: made by install or a region insert, before anyone could choose other days
				if row.rule in EXPIRING and cint(row.days) == compliance_policy.RULES[row.rule].days:
					row.days = days
			doc.flags.via_policy_service = True  # the patch moves a setting; nobody changed a rule
			doc.save(ignore_permissions=True)  # patch, runs as Administrator
	frappe.db.delete("Singles", {"doctype": "TMS Settings", "field": "insurance_warning_days"})
	# The state Expiring is now Warning: events recorded before keep reading as a known state
	event = frappe.qb.DocType("Compliance Event")
	for field in ("state_before", "state_after"):
		frappe.qb.update(event).set(event[field], "warning").where(event[field] == "expiring").run()
