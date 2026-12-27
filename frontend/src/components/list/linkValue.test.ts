// @vitest-environment happy-dom
import { beforeEach, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { defineComponent, h, type PropType } from "vue"

const get = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (...a: unknown[]) => get(...a),
}))
// The picker's own logic: Combobox stands in as a stub that shows its options.
vi.mock("frappe-ui", () => ({
	Combobox: defineComponent({
		name: "Combobox",
		props: { options: { type: Array as PropType<{ label: string }[]>, default: () => [] } },
		emits: ["update:query", "update:open"],
		setup: (props) => () =>
			h(
				"ul",
				props.options.map((o) => h("li", o.label)),
			),
	}),
}))

import LinkValue from "./LinkValue.vue"

beforeEach(() => get.mockReset())

const labels = (w: ReturnType<typeof mount>) => w.findAll("li").map((li) => li.text())

it("an older search answering last doesn't replace the newer one", async () => {
	const w = mount(LinkValue, {
		props: { label: "Customer", doctype: "Shipper", titleField: "title", modelValue: "" },
	})
	let older!: (v: unknown) => void
	get.mockImplementationOnce(() => new Promise((resolve) => (older = resolve)))
	get.mockResolvedValueOnce([{ name: "S2", title: "Acme Corp" }])
	const combobox = w.getComponent({ name: "Combobox" })
	combobox.vm.$emit("update:open", true) // "Ac"
	combobox.vm.$emit("update:open", true) // "Acme"
	await flushPromises()
	older([{ name: "S1", title: "Ace Freight" }])
	await flushPromises()
	expect(labels(w)).toEqual(["Acme Corp"])
})

it("another scope drops the old choices and a search still going", async () => {
	const w = mount(LinkValue, {
		props: {
			label: "Driver",
			doctype: "TMS Driver",
			titleField: "full_name",
			modelValue: "",
			filters: { carrier: "C1" },
		},
	})
	let late!: (v: unknown) => void
	get.mockResolvedValueOnce([{ name: "D1", full_name: "Ana" }])
	const combobox = w.getComponent({ name: "Combobox" })
	combobox.vm.$emit("update:open", true)
	await flushPromises()
	expect(labels(w)).toEqual(["Ana"])
	get.mockImplementationOnce(() => new Promise((resolve) => (late = resolve)))
	combobox.vm.$emit("update:open", true)
	await w.setProps({ filters: { carrier: "C2" } })
	expect(labels(w)).toEqual([])
	late([{ name: "D1", full_name: "Ana" }])
	await flushPromises()
	expect(labels(w)).toEqual([])
})

it("an equal filter object made again on a re-render keeps the choices", async () => {
	const w = mount(LinkValue, {
		props: {
			label: "Driver",
			doctype: "TMS Driver",
			titleField: "full_name",
			modelValue: "",
			filters: { carrier: "C1" },
		},
	})
	get.mockResolvedValueOnce([{ name: "D1", full_name: "Ana" }])
	w.getComponent({ name: "Combobox" }).vm.$emit("update:open", true)
	await flushPromises()
	await w.setProps({ filters: { carrier: "C1" } })
	expect(labels(w)).toEqual(["Ana"])
})
