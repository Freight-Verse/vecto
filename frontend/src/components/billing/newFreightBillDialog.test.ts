// @vitest-environment happy-dom
import { flushPromises, mount } from "@vue/test-utils"
import { describe, expect, it, vi } from "vitest"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const pass = dc({
		setup:
			(_p, { slots }) =>
			() =>
				h("div", slots.default?.()),
	})
	const FileUploader = dc({
		name: "FileUploader",
		props: { validateFile: Function, fileTypes: [String, Array] },
		emits: ["success", "failure"],
		setup: () => () => h("div"),
	})
	return { Button: pass, DatePicker: pass, FileUploader, Select: pass, TextInput: pass }
})
vi.mock("@/api", async () => {
	class ApiError extends Error {
		errors: unknown[]
		constructor(errors: unknown[]) {
			super("refused")
			this.errors = errors
		}
	}
	return { ApiError, get: vi.fn().mockResolvedValue({ codes: [] }), post: vi.fn().mockResolvedValue(null) }
})
vi.mock("@/stores/session", () => ({ useSession: () => ({ boot: { currency: "USD" } }) }))

import { ApiError, post } from "@/api"
import NewFreightBillDialog from "./NewFreightBillDialog.vue"

const stubs = {
	WritePreviewDialog: { props: ["pin"], template: "<div><slot /></div>" },
	LinkValue: true,
	BillLinesPreview: true,
}

// Open the dialog, pick a load and upload a PDF for it, then close it after Confirm started, or after a refusal.
async function closeAfter(outcome: "confirming" | "refused" | "gateway") {
	vi.mocked(post).mockClear()
	const w = mount(NewFreightBillDialog, { props: { open: false }, global: { stubs } })
	await w.setProps({ open: true })
	await flushPromises()
	const links = w.findAllComponents({ name: "LinkValue" })
	links[1].vm.$emit("update:modelValue", "load-1", "L-10224")
	await flushPromises()
	w.findComponent({ name: "FileUploader" }).vm.$emit("success", {
		name: "file-1",
		file_url: "/private/files/inv.pdf",
	})
	const dialog = w.findComponent(stubs.WritePreviewDialog)
	dialog.vm.$emit("confirming")
	if (outcome === "refused")
		dialog.vm.$emit("settled", Object.assign(new ApiError([]), { result: { ok: false } }))
	if (outcome === "gateway") dialog.vm.$emit("settled", new ApiError([])) // a 502: the bill may be saved
	await w.setProps({ open: false })
	await flushPromises()
	return vi.mocked(post).mock.calls.filter(([m]) => m === "frappe.client.delete")
}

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

	it("keeps the PDF when closed while Confirm runs: the bill may have it", async () => {
		expect(await closeAfter("confirming")).toEqual([])
	})

	it("keeps the PDF after a gateway error: the outcome is unknown", async () => {
		expect(await closeAfter("gateway")).toEqual([])
	})

	it("deletes the PDF when the bill was refused and the dialog closes", async () => {
		expect(await closeAfter("refused")).toEqual([
			["frappe.client.delete", { doctype: "File", name: "file-1" }],
		])
	})

	it("takes only an invoice file and says why another is refused", async () => {
		const w = mount(NewFreightBillDialog, { props: { open: false }, global: { stubs } })
		await w.setProps({ open: true })
		await flushPromises()
		w.findAllComponents({ name: "LinkValue" })[1].vm.$emit("update:modelValue", "load-1", "L-10224")
		await flushPromises()
		const uploader = w.findComponent({ name: "FileUploader" })
		const check = uploader.props("validateFile") as (f: File) => string | null
		expect(check(new File(["x"], "Invoice.PDF"))).toBeNull()
		const refused = check(new File(["x"], "invoice.docx"))
		expect(refused).toBe("Attach the carrier's invoice as a PDF or an image.")
		uploader.vm.$emit("failure", refused)
		await flushPromises()
		expect(w.find('[role="alert"]').text()).toBe(refused)
		uploader.vm.$emit("failure", new Error("File too large"))
		await flushPromises()
		expect(w.find('[role="alert"]').text()).toBe("Couldn't attach the file: File too large")
	})

	it("confirms with the bill date the preview showed, not a later today", async () => {
		const w = mount(NewFreightBillDialog, { props: { open: true }, global: { stubs } })
		await flushPromises()
		const pin = w.findComponent(stubs.WritePreviewDialog).props("pin") as (r: unknown) => unknown
		expect(pin({ bill: { bill_date: "2026-12-24" } })).toEqual({ bill_date: "2026-12-24" })
	})
})
