// @vitest-environment happy-dom
// The Dispatch Board's side panel keeps only the latest answer (Codex, #250).
import { describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const pass = dc({
		setup:
			(_p, { slots }) =>
			() =>
				h("div", slots.default?.()),
	})
	return {
		Button: dc({ props: { label: String }, setup: (p) => () => h("button", p.label) }),
		TabButtons: pass,
		Textarea: pass,
		Select: pass,
		toast: { success: vi.fn() },
	}
})

const pending: Record<string, (value: unknown) => void> = {}
const post = (carrier: string, city: string) => ({
	capacity: carrier,
	carrier,
	carrier_title: carrier,
	compliance: "compliant",
	compliance_reasons: [],
	equipment_type: null,
	trucks: 1,
	empty_city: city,
	empty_state: "TX",
	free_from: "2026-12-23 06:00:00",
	posted: "2026-12-23 05:00:00",
	notes: null,
	modified: "m",
	fits: [],
	near: [],
})
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (method: string, args: { mine?: number }) =>
		method === "vecto.api.capacity.search"
			? new Promise((resolve) => (pending[args.mine ? "mine" : "all"] = resolve))
			: Promise.resolve({ day: "2026-12-23", drivers: [], vehicles: [], can_plan: false }),
}))

import DispatchSidePanel from "./DispatchSidePanel.vue"

describe("DispatchSidePanel", () => {
	it("ignores an older answer that arrives after a scope switch", async () => {
		setActivePinia(createPinia())
		const w = mount(DispatchSidePanel, {
			props: { day: "2026-12-23", mine: false, canTender: true, loads: [] },
			global: {
				stubs: { RouterLink: true, ToneBadge: true, NewRecordDialog: true, WritePreviewDialog: true },
			},
		})
		await w.setProps({ mine: true })
		pending.mine({ day: "2026-12-23", items: [post("Mine Only Haulers", "Austin")], can_post: true })
		await flushPromises()
		pending.all({ day: "2026-12-23", items: [post("Everyone Freight", "Boston")], can_post: true })
		await flushPromises()
		const text = w.find('[data-part="vecto.dispatch.posts"]').text()
		expect(text).toContain("Empty in Austin, TX")
		expect(text).not.toContain("Boston")
	})
})
