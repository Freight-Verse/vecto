# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Create and edit customers (brief 0021): one rule set for the SPA, MCP and chat.

Contacts and shipping addresses are sent as the full new list, like a load's stops. Credit limit and payment
terms belong to finance (`customer.can_edit_credit`); everything else follows Shipper write permission. The shared
rules are in `record_edit`.
"""

from vecto.services import record_edit
from vecto.services.customer import can_edit_credit
from vecto.services.record_edit import RecordSpec, Table

SPEC = RecordSpec(
	doctype="Shipper",
	key="customer",
	noun="customer",
	title_field="shipper_name",
	fields=(
		"shipper_name",
		"customer_code",
		"phone",
		"email",
		"billing_address_line_1",
		"billing_city",
		"billing_state",
		"billing_zip",
		"erpnext_customer",
		"portal_user",
		"credit_limit",
		"payment_terms",
	),
	tables={
		"contacts": Table(
			"Shipper Contact Detail", ("contact_name", "phone", "email", "role"), "contact_name"
		),
		"shipping_addresses": Table(
			"Shipper Address Detail",
			("label", "address_line_1", "city", "state", "zip", "is_default"),
			"address_line_1",
			single_default="is_default",
			default_code="DEFAULT_ADDRESS",
		),
	},
	restricted=("credit_limit", "payment_terms"),
	may_restricted=can_edit_credit,
	restricted_message="Only finance can change {0}.",  # translated when shown
	restricted_hint="Ask someone with TMS Finance to change it.",
	conflict_code="CUSTOMER_CHANGED",
)


def create_customer(values: dict, *, dry_run: bool = True) -> dict:
	"""Preview (dry run) or create a customer. Returns {ok, dry_run, replayed, customer, url, preview, errors}."""
	return record_edit.create(SPEC, values, dry_run=dry_run)


def update_customer(name: str, changes: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Preview (dry run) or apply changes. Returns {ok, dry_run, replayed, customer, modified, url, preview, errors}."""
	return record_edit.update(SPEC, name, changes, modified=modified, dry_run=dry_run)
