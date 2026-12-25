// @vitest-environment happy-dom
import { flushPromises, mount } from "@vue/test-utils"
import { describe, expect, it, vi } from "vitest"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const pass = dc({ setup: (_p, { slots }) => () => h("div", slots.default?.()) })
	return { Button: pass, DatePicker: pass, FileUploader: pass, Select: pass, TextInput: pass }
})
vi.mock("@/api", () => ({ get: vi.fn().mockResolvedValue({ codes: [] }), post: vi.fn() }))
vi.mock("@/stores/session", () => ({ useSession: () => ({ boot: { currency: "USD" } }) }))

import NewFreightBillDialog from "./NewFreightBillDialog.vue"

describe("NewFreightBillDialog", () => {
	// The list page mounts it closed; the open watcher runs at once and must not touch state declared later.
	it("mounts closed without an error", async () => {
		const errors: unknown[] = []
		mount(NewFreightBillDialog, {
			props: { open: false },
			global: {
				stubs: { WritePreviewDialog: true, LinkValue: true, BillLinesPreview: true },
				config: { errorHandler: (e) => void errors.push(e) },
			},
		})
		await flushPromises()
		expect(errors).toEqual([])
	})
})
