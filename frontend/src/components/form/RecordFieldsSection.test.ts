// @vitest-environment happy-dom
// A details card where the stage allows only some fields (brief 0045: owner and notes after a split).
import { describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"
import RecordFieldsSection from "./RecordFieldsSection.vue"

// Stand-ins for Frappe UI's inputs: a plain input that keeps the attributes it's given.
vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const input = dc({
		setup:
			(_p, { attrs }) =>
			() =>
				h("input", attrs),
	})
	return { DatePicker: input, Select: input, Textarea: input, TextInput: input }
})
vi.mock("@/components/list/LinkValue.vue", () => ({ default: { render: () => null } }))

describe("RecordFieldsSection", () => {
	it("takes input only for the fields it may edit and shows the others", () => {
		const w = mount(RecordFieldsSection, {
			props: {
				id: "t",
				title: "Order Details",
				grid: "grid-cols-2",
				fields: [
					{ key: "customer_po", label: "Customer PO" },
					{ key: "notes", label: "Notes" },
				],
				record: { customer_po: "NW-1", notes: "" },
				editable: true,
				editableKeys: new Set(["notes"]),
				fieldErrors: {},
				draft: { fields: { customer_po: "NW-1", notes: "" }, tables: {} },
			},
		})
		expect(w.find("#r-notes").element.tagName).toBe("INPUT")
		expect(w.find("#r-customer_po").element.tagName).toBe("DIV")
		expect(w.find("#r-customer_po").text()).toBe("NW-1")
	})
})
