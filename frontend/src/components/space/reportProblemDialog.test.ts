// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const pass = dc({
		setup:
			(_p, { slots }) =>
			() =>
				h("div", slots.default?.()),
	})
	const Dialog = Object.assign(pass, { Title: pass })
	return {
		Dialog,
		Button: dc({
			props: { label: String, loading: Boolean, variant: String },
			emits: ["click"],
			setup:
				(p, { emit, slots }) =>
				() =>
					h("button", { onClick: () => emit("click") }, slots.default?.() ?? p.label),
		}),
		Textarea: dc({
			props: { modelValue: String },
			emits: ["update:modelValue"],
			setup:
				(p, { emit }) =>
				() =>
					h("textarea", {
						value: p.modelValue,
						onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLTextAreaElement).value),
					}),
		}),
		toast: { success: vi.fn(), error: vi.fn() },
	}
})
vi.mock("@/api", async (orig) => ({ ...(await orig<typeof import("@/api")>()), post: vi.fn() }))

import { post } from "@/api"
import ReportProblemDialog from "./ReportProblemDialog.vue"

describe("ReportProblemDialog", () => {
	it("sends the details shown and the note, then gives the reference (boards 215, 215a)", async () => {
		vi.mocked(post).mockResolvedValue({ reference: "ER-0142" })
		const details = { component: "vecto.load.list", attempts: 1 }
		const w = mount(ReportProblemDialog, {
			props: { open: true, rows: [["Component", "vecto.load.list"]], details },
		})
		expect(w.text()).toContain("No record data is included")
		expect(w.text()).toContain("vecto.load.list")
		await w.find("textarea").setValue("  opened Loads from Home  ")
		await w
			.findAll("button")
			.find((b) => b.text() === "Send Report")!
			.trigger("click")
		await flushPromises()
		expect(post).toHaveBeenCalledWith("vecto.api.ui.report_problem", {
			details,
			note: "opened Loads from Home",
		})
		expect(w.emitted("sent")?.[0]).toEqual(["ER-0142"])
		expect(w.emitted("update:open")?.at(-1)).toEqual([false])
	})

	it("keeps the dialog open and says why when sending fails", async () => {
		vi.mocked(post).mockRejectedValue(new Error("You've sent 10 reports in the last hour."))
		const w = mount(ReportProblemDialog, { props: { open: true, rows: [], details: {} } })
		await w
			.findAll("button")
			.find((b) => b.text() === "Send Report")!
			.trigger("click")
		await flushPromises()
		expect(w.find('[role="alert"]').text()).toContain("10 reports")
		expect(w.emitted("sent")).toBeUndefined()
	})
})
