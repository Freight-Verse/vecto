// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const pass = dc({
		setup:
			(_p, { slots }) =>
			() =>
				h("div", slots.default?.()),
	})
	return {
		Dialog: Object.assign(pass, { Title: pass }),
		Button: dc({
			props: { label: String, disabled: Boolean, loading: Boolean, variant: String },
			emits: ["click"],
			setup:
				(p, { emit, slots }) =>
				() =>
					h("button", { disabled: p.disabled, onClick: () => emit("click") }, slots.default?.() ?? p.label),
		}),
	}
})
vi.mock("@/api", async (orig) => ({ ...(await orig<typeof import("@/api")>()), post: vi.fn() }))

import { ApiError, post } from "@/api"
import ApproveMatchedDialog from "./ApproveMatchedDialog.vue"

const preview = {
	ok: true,
	dry_run: true,
	replayed: false,
	results: [],
	errors: [],
	preview: {
		approve: [
			{
				bill: "a",
				bill_number: "FB-0413",
				carrier_title: "Ridgeline Freight",
				amount: 1850,
				currency: "USD",
				modified: "m-a",
			},
			{
				bill: "b",
				bill_number: "FB-0411",
				carrier_title: "Lone Star Haulers",
				amount: 2950,
				currency: "USD",
				modified: "m-b",
			},
		],
		skip: [{ bill: "c", bill_number: "FB-0412", code: "NOT_MATCHED", reason: "Fuel Surcharge Over Agreed" }],
	},
}

describe("ApproveMatchedDialog", () => {
	beforeEach(() => vi.mocked(post).mockReset())

	it("previews, approves only what the preview listed with one key, then shows the result (211c, 211a)", async () => {
		vi.mocked(post)
			.mockResolvedValueOnce(preview)
			.mockResolvedValueOnce({
				...preview,
				dry_run: false,
				results: [
					{ bill: "a", bill_number: "FB-0413", ok: true, purchase_invoice: "PINV-0288", errors: [] },
					{
						bill: "b",
						bill_number: "FB-0411",
						ok: false,
						purchase_invoice: null,
						errors: [{ code: "VALIDATION", message: "ERPNext refused it" }],
					},
				],
			})
		const w = mount(ApproveMatchedDialog, { props: { open: true, bills: ["a", "b", "c"] } })
		await flushPromises()
		const text = () => w.text().replace(/\s+/g, " ")
		const row = (number: string) =>
			w
				.findAll("li")
				.find((li) => li.text().startsWith(number))
				?.findAll("span")[1]
				.text()
		expect(text()).toContain("Will Approve · 2")
		expect(row("FB-0413")).toBe("Ridgeline Freight · $1,850.00")
		expect(row("FB-0412")).toBe("Needs review on the bill")
		const previewKey = (vi.mocked(post).mock.calls[0][1] as Record<string, unknown>).idempotency_key
		expect(previewKey).toBeTruthy()
		expect(vi.mocked(post).mock.calls[0]).toEqual([
			"vecto.api.freight_bill.approve_matched",
			{ bills: ["a", "b", "c"], dry_run: true, idempotency_key: previewKey },
		])
		await w
			.findAll("button")
			.find((b) => b.text() === "Approve 2 Bills")!
			.trigger("click")
		await flushPromises()
		const commit = vi.mocked(post).mock.calls[1][1] as Record<string, unknown>
		expect(commit).toMatchObject({ bills: ["a", "b"], dry_run: false }) // c, skipped, is never sent
		expect(commit).toMatchObject({ versions: { a: "m-a", b: "m-b" } }) // each bill as it was previewed
		expect(commit).toMatchObject({ amounts: { a: 1850, b: 2950 } }) // and at the amounts it showed
		expect(commit.idempotency_key).toBe(previewKey) // the preview's key, so the audit links them
		expect(text()).toContain("1 approved, 2 skipped")
		expect(row("FB-0413")).toBe("Ridgeline Freight · $1,850.00 · PINV-0288")
		expect(text()).toContain("ERPNext refused it")
		expect(w.emitted("done")?.[0]).toEqual([1])
	})

	it("lists why each bill is skipped when none can be approved", async () => {
		const none = {
			...preview,
			ok: false,
			preview: { approve: [], skip: preview.preview.skip },
			errors: [{ code: "NOTHING_TO_APPROVE", message: "None of these bills can be approved as matched." }],
		}
		vi.mocked(post).mockRejectedValueOnce(new ApiError(none.errors, none))
		const w = mount(ApproveMatchedDialog, { props: { open: true, bills: ["c"] } })
		await flushPromises()
		expect(w.text()).toContain("Will Skip · 1")
		expect(w.text()).toContain("Needs review on the bill")
		expect(w.find('[role="alert"]').exists()).toBe(false) // the skip list says why
		const button = w.findAll("button").find((b) => b.text().startsWith("Approve"))!
		expect(button.attributes("disabled")).toBeDefined()
	})

	it("shows each bill's reason when every bill fails at Confirm", async () => {
		const failedRun = {
			...preview,
			ok: false,
			dry_run: false,
			preview: { approve: [], skip: [] },
			errors: [],
			results: [
				{
					bill: "a",
					bill_number: "FB-0413",
					ok: false,
					errors: [{ code: "RECORD_CHANGED", message: "FB-0413 changed since the preview." }],
				},
				{
					bill: "b",
					bill_number: "FB-0411",
					ok: false,
					errors: [{ code: "VALIDATION", message: "Supplier is on hold." }],
				},
			],
		}
		vi.mocked(post).mockResolvedValueOnce(preview).mockRejectedValueOnce(new ApiError([], failedRun))
		const w = mount(ApproveMatchedDialog, { props: { open: true, bills: ["a", "b", "c"] } })
		await flushPromises()
		await w
			.findAll("button")
			.find((b) => b.text() === "Approve 2 Bills")!
			.trigger("click")
		await flushPromises()
		expect(w.find('[role="alert"]').text()).toBe("No bill was approved.")
		expect(w.text()).toContain("Couldn't Approve · 2")
		expect(w.text()).toContain("FB-0413 changed since the preview.")
		expect(w.text()).toContain("Supplier is on hold.")
	})

	it("says so when nothing is approved at Confirm, with the skips the run found", async () => {
		const gone = {
			...preview,
			ok: false,
			dry_run: false,
			preview: {
				approve: [],
				skip: [
					{ bill: "a", bill_number: "FB-0413", code: "NOT_OPEN", reason: "approved" },
					{ bill: "b", bill_number: "FB-0411", code: "NOT_OPEN", reason: "approved" },
				],
			},
			errors: [{ code: "NOTHING_TO_APPROVE", message: "None of these bills can be approved as matched." }],
		}
		vi.mocked(post).mockResolvedValueOnce(preview).mockRejectedValueOnce(new ApiError(gone.errors, gone))
		const w = mount(ApproveMatchedDialog, { props: { open: true, bills: ["a", "b", "c"] } })
		await flushPromises()
		await w
			.findAll("button")
			.find((b) => b.text() === "Approve 2 Bills")!
			.trigger("click")
		await flushPromises()
		expect(w.find('[role="alert"]').text()).toContain("None of these bills can be approved as matched.")
		expect(w.text()).toContain("Will Skip · 3")
		expect(w.text()).toContain("Already approved or posted")
	})
})
