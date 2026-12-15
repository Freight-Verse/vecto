// Customer Form editing (brief 0021): a draft of the customer's details, contacts and shipping addresses, and the
// changes it makes. Save previews with vecto.api.customer.update, then commits with one key (createRecordSave).
import { createRecordSave } from "@/loadEdit"
import type { CustomerAddress, CustomerContact, CustomerDetail } from "@/types"

export const CUSTOMER_FIELDS = [
	"shipper_name",
	"customer_code",
	"phone",
	"email",
	"billing_address_line_1",
	"billing_city",
	"billing_state",
	"billing_zip",
	"credit_limit",
	"payment_terms",
] as const
export type CustomerField = (typeof CUSTOMER_FIELDS)[number]
// Finance owns these; the server refuses them for others (NOT_PERMITTED_FIELD).
export const FINANCE_FIELDS: CustomerField[] = ["credit_limit", "payment_terms"]

type Row<T> = T & { key: string }
export type CustomerDraft = {
	fields: Record<CustomerField, string | number | null>
	contacts: Row<CustomerContact>[]
	shipping_addresses: Row<CustomerAddress>[]
}
export const CONTACT_FIELDS = ["contact_name", "role", "phone", "email"] as const
export const ADDRESS_FIELDS = ["label", "address_line_1", "city", "state", "zip", "is_default"] as const

let seq = 0
const newKey = () => `new-${++seq}`

export function customerDraft(c: CustomerDetail): CustomerDraft {
	const fields = Object.fromEntries(
		CUSTOMER_FIELDS.map((f) => [f, (c as unknown as Record<string, string | number | null>)[f] ?? null]),
	) as CustomerDraft["fields"]
	return {
		fields,
		contacts: c.contacts.map((r) => ({ ...r, key: r.name ?? newKey() })),
		shipping_addresses: c.shipping_addresses.map((r) => ({ ...r, key: r.name ?? newKey() })),
	}
}

export function newContact(): Row<CustomerContact> {
	return { key: newKey(), contact_name: null, role: null, phone: null, email: null }
}
export function newAddress(): Row<CustomerAddress> {
	return {
		key: newKey(),
		label: null,
		address_line_1: null,
		city: null,
		state: null,
		zip: null,
		is_default: 0,
	}
}

function same(a: unknown, b: unknown): boolean {
	const norm = (v: unknown) => (v === "" || v === undefined || v === null ? null : String(v))
	return norm(a) === norm(b)
}

function rowsChanged<T extends { key: string; name?: string }>(
	before: T[],
	after: T[],
	fields: readonly string[],
): boolean {
	return (
		before.length !== after.length ||
		after.some(
			(r, i) =>
				r.name !== before[i]?.name ||
				fields.some(
					(f) => !same((r as Record<string, unknown>)[f], (before[i] as Record<string, unknown>)[f]),
				),
		)
	)
}

function payload<T extends { key: string; name?: string }>(rows: T[], fields: readonly string[]) {
	return rows.map((r) => {
		const out: Record<string, unknown> = r.name ? { name: r.name } : {}
		for (const f of fields) {
			const v = (r as Record<string, unknown>)[f]
			out[f] = v === "" ? null : v
		}
		return out
	})
}

/** The `changes` for vecto.api.customer.update: changed fields, and a full list for any table that changed. */
export function customerChanges(original: CustomerDraft, draft: CustomerDraft): Record<string, unknown> {
	const changes: Record<string, unknown> = {}
	for (const f of CUSTOMER_FIELDS)
		if (!same(original.fields[f], draft.fields[f]))
			changes[f] = draft.fields[f] === "" ? null : draft.fields[f]
	if (rowsChanged(original.contacts, draft.contacts, CONTACT_FIELDS))
		changes.contacts = payload(draft.contacts, CONTACT_FIELDS)
	if (rowsChanged(original.shipping_addresses, draft.shipping_addresses, ADDRESS_FIELDS))
		changes.shipping_addresses = payload(draft.shipping_addresses, ADDRESS_FIELDS)
	return changes
}

export function createCustomerSave(customer: string) {
	return createRecordSave("vecto.api.customer.update", { customer_id: customer }, "CUSTOMER_CHANGED")
}
