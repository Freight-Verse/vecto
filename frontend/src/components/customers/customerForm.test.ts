// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const input = dc({
		inheritAttrs: false,
		props: { modelValue: [String, Number, Boolean] },
		emits: ["update:modelValue"],
		setup:
			(p, { attrs, emit }) =>
			() =>
				h("input", {
					...attrs,
					value: p.modelValue ?? "",
					onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
				}),
	})
	return {
		TextInput: input,
		Checkbox: input,
		Combobox: input,
		Button: dc({
			props: { label: String },
			emits: ["click"],
			setup:
				(p, { emit, attrs }) =>
				() =>
					h("button", { ...attrs, onClick: () => emit("click") }, p.label),
		}),
	}
})

import CustomerCreditTab from "./CustomerCreditTab.vue"
import EditableRows from "@/components/form/EditableRows.vue"
import type { CustomerCredit } from "@/types"

const credit: CustomerCredit = {
	currency: "USD",
	limit: 9500,
	open_loads: 5000,
	unpaid_invoices: 3768,
	used: 8768,
	available: 732,
	percent: 92.3,
	status: "near",
	warning_percent: 90,
	open_load_count: 4,
	other_currency_loads: 1,
	other_currency_invoices: 0,
}

describe("CustomerCreditTab", () => {
	it("shows the stat cards, the meter and what other currencies leave out", () => {
		const w = mount(CustomerCreditTab, {
			props: { credit, paymentTerms: "Net 45", editable: false, fieldErrors: {}, draft: null },
		})
		expect(w.text()).toContain("$9,500")
		expect(w.text()).toContain("$732")
		expect(w.find('[role="meter"]').attributes("aria-valuenow")).toBe("92")
		expect(w.text()).toContain("In other currencies, not included: loads 1, invoices 0.")
		expect(w.text()).toContain("Only finance can change")
		expect(w.find("input").exists()).toBe(false)
	})

	it("lets finance edit the limit in the draft", async () => {
		const draft = {
			fields: { credit_limit: 9500, payment_terms: "Net 45" },
			contacts: [],
			shipping_addresses: [],
		}
		const w = mount(CustomerCreditTab, {
			props: { credit, paymentTerms: "Net 45", editable: true, fieldErrors: {}, draft: draft as never },
		})
		await w.find("#c-credit_limit").setValue("12000")
		expect(draft.fields.credit_limit).toBe(12000)
	})
})

describe("EditableRows", () => {
	const columns = [
		{ key: "contact_name", label: "Name", width: "50%", required: true },
		{ key: "role", label: "Role", width: "50%" },
	]
	it("edits rows in place and emits add and remove", async () => {
		const rows = [{ key: "r1", contact_name: "Dana Ortiz", role: null }]
		const w = mount(EditableRows, {
			props: {
				part: "p",
				title: "Contacts",
				addLabel: "Add Contact",
				empty: "None",
				columns,
				rows,
				saved: [],
				rowErrors: {},
			},
		})
		await w.find('input[aria-label="Role, row 1"]').setValue("Dispatch")
		expect(rows[0].role).toBe("Dispatch")
		await w
			.findAll("button")
			.find((b) => b.text() === "Add Contact")!
			.trigger("click")
		await w.find('button[aria-label="Remove row 1"]').trigger("click")
		expect(w.emitted("add")).toHaveLength(1)
		expect(w.emitted("remove")?.[0]).toEqual([0])
	})

	it("is read-only without a draft", () => {
		const w = mount(EditableRows, {
			props: {
				part: "p",
				title: "Contacts",
				addLabel: "Add Contact",
				empty: "None",
				columns,
				rows: null,
				saved: [{ contact_name: "Dana Ortiz", role: "Dispatch" }],
				rowErrors: {},
			},
		})
		expect(w.find("input").exists()).toBe(false)
		expect(w.text()).toContain("Dana Ortiz")
		expect(w.text()).not.toContain("Add Contact")
	})
})
