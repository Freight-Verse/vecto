// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { defineComponent, h, ref } from "vue"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const Dialog = Object.assign(
		dc({
			props: { open: Boolean },
			setup:
				(p, { slots }) =>
				() =>
					p.open ? h("div", { role: "dialog" }, slots.default?.()) : null,
		}),
		{
			Title: dc({
				setup:
					(_p, { slots }) =>
					() =>
						h("h2", slots.default?.()),
			}),
		},
	)
	return {
		Dialog,
		Button: dc({
			props: { label: String },
			emits: ["click"],
			setup:
				(p, { emit }) =>
				() =>
					h("button", { onClick: () => emit("click") }, p.label),
		}),
	}
})

const post = vi.fn().mockResolvedValue({ ok: true, preview: { changes: [] } })
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	post: (...a: unknown[]) => post(...a),
}))

import WritePreviewDialog from "./WritePreviewDialog.vue"

describe("WritePreviewDialog", () => {
	it("asks for inputs when reused for a write that has them (Billing's two sides)", async () => {
		const withInputs = ref(false)
		const open = ref(false)
		const Host = defineComponent({
			setup: () => () =>
				h(
					WritePreviewDialog,
					{
						open: open.value,
						"onUpdate:open": (v: boolean) => (open.value = v),
						method: "m",
						args: {},
						title: "T",
						confirmLabel: "Confirm",
						label: (f: string) => f,
						show: (_f: string, v: unknown) => String(v),
					},
					withInputs.value ? { default: () => h("input", { "data-test": "bill-no" }) } : {},
				),
		})
		const w = mount(Host)
		open.value = true // first use: no inputs, straight to the preview
		await flushPromises()
		expect(post).toHaveBeenCalledTimes(1)
		open.value = false
		await flushPromises()
		withInputs.value = true
		open.value = true // reused with inputs: the inputs show, no preview yet
		await flushPromises()
		expect(w.find('[data-test="bill-no"]').exists()).toBe(true)
		expect(post).toHaveBeenCalledTimes(1)
	})
})
