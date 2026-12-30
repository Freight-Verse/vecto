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
import CreateInvoicesDialog from "./CreateInvoicesDialog.vue"

const preview = {
	ok: true,
	dry_run: true,
	replayed: false,
	results: [],
	errors: [],
	preview: {
		create: [
			{
				load: "a",
				load_number: "L-00110",
				customer: "acme",
				party: "Acme Retail",
				customer_title: "Acme Retail",
				amount: 1090,
				currency: "USD",
				submit: false,
			},
			{
				load: "b",
				load_number: "L-00048",
				customer: "brightline",
				party: "Brightline Home",
				customer_title: "Brightline Home",
				amount: 1740,
				currency: "USD",
				submit: false,
			},
		],
		skip: [{ load: "c", load_number: "L-00086", code: "NO_POD", reason: "no POD", invoice: null }],
	},
}

describe("CreateInvoicesDialog", () => {
	beforeEach(() => vi.mocked(post).mockReset())

	it("previews, then creates with one key and shows what was created, failed and skipped (210b, 210a)", async () => {
		vi.mocked(post)
			.mockResolvedValueOnce(preview)
			.mockResolvedValueOnce({
				...preview,
				dry_run: false,
				results: [
					{ load: "a", load_number: "L-00110", ok: true, invoice: "SINV-0413", errors: [] },
					{
						load: "b",
						load_number: "L-00048",
						ok: false,
						invoice: null,
						errors: [{ code: "VALIDATION", message: "ERPNext refused it" }],
					},
				],
			})
		const w = mount(CreateInvoicesDialog, { props: { open: true, loads: ["a", "b", "c"] } })
		await flushPromises()
		const text = () => w.text().replace(/\s+/g, " ")
		const row = (number: string) =>
			w
				.findAll("li")
				.find((li) => li.text().startsWith(number))
				?.findAll("span")[1]
				.text()
		expect(text()).toContain("preview, nothing has changed yet")
		expect(text()).toContain("Will Create · 2")
		expect(row("L-00110")).toBe("Acme Retail · $1,090.00 · new draft Sales Invoice")
		expect(text()).toContain("Will Skip · 1")
		expect(row("L-00086")).toBe("No POD received")
		const previewKey = (vi.mocked(post).mock.calls[0][1] as Record<string, unknown>).idempotency_key
		expect(previewKey).toBeTruthy()
		expect(vi.mocked(post).mock.calls[0]).toEqual([
			"vecto.api.billing.create_invoices",
			{ loads: ["a", "b", "c"], dry_run: true, idempotency_key: previewKey },
		])
		await w
			.findAll("button")
			.find((b) => b.text() === "Create 2 Invoices")!
			.trigger("click")
		await flushPromises()
		const commit = vi.mocked(post).mock.calls[1][1] as Record<string, unknown>
		expect(commit).toMatchObject({
			loads: ["a", "b"],
			// what the preview showed: a load that changed since is refused, not invoiced unseen
			expected: {
				a: { amount: 1090, currency: "USD", customer: "acme", party: "Acme Retail", submit: false },
				b: { amount: 1740, currency: "USD", customer: "brightline", party: "Brightline Home", submit: false },
			},
			dry_run: false,
		}) // only what the preview will create
		expect(commit.idempotency_key).toBe(previewKey) // the preview's key, so the audit links them
		expect(text()).toContain("1 created, 2 skipped")
		expect(row("L-00110")).toBe("Acme Retail · $1,090.00 · SINV-0413 Draft")
		expect(text()).toContain("Couldn't Create · 1")
		expect(text()).toContain("ERPNext refused it")
		expect(w.emitted("done")?.[0]).toEqual([1])
	})

	it("lists a load skipped by the run itself, such as one invoiced since the preview", async () => {
		vi.mocked(post)
			.mockResolvedValueOnce(preview)
			.mockResolvedValueOnce({
				...preview,
				dry_run: false,
				preview: {
					create: [preview.preview.create[0]],
					skip: [
						{
							load: "b",
							load_number: "L-00048",
							code: "ALREADY_INVOICED",
							reason: "x",
							invoice: "SINV-0420",
						},
						...preview.preview.skip,
					],
				},
				results: [{ load: "a", load_number: "L-00110", ok: true, invoice: "SINV-0413", errors: [] }],
			})
		const w = mount(CreateInvoicesDialog, { props: { open: true, loads: ["a", "b", "c"] } })
		await flushPromises()
		await w
			.findAll("button")
			.find((b) => b.text() === "Create 2 Invoices")!
			.trigger("click")
		await flushPromises()
		const text = w.text().replace(/\s+/g, " ")
		expect(text).toContain("1 created, 2 skipped")
		expect(text).toContain("Already invoiced · SINV-0420")
	})

	it("creates only what the preview listed, even if a skipped load became ready since", async () => {
		vi.mocked(post)
			.mockResolvedValueOnce(preview)
			.mockResolvedValueOnce({
				...preview,
				dry_run: false,
				preview: { create: preview.preview.create, skip: [] },
				results: [
					{ load: "a", load_number: "L-00110", ok: true, invoice: "SINV-0413", errors: [] },
					{ load: "b", load_number: "L-00048", ok: true, invoice: "SINV-0414", errors: [] },
				],
			})
		const w = mount(CreateInvoicesDialog, { props: { open: true, loads: ["a", "b", "c"] } })
		await flushPromises()
		await w
			.findAll("button")
			.find((b) => b.text() === "Create 2 Invoices")!
			.trigger("click")
		await flushPromises()
		expect((vi.mocked(post).mock.calls[1][1] as { loads: string[] }).loads).toEqual(["a", "b"])
		const text = w.text().replace(/\s+/g, " ")
		expect(text).toContain("2 created, 1 skipped") // c, skipped in the preview, is still reported
		expect(text).toContain("No POD received")
	})

	it("asks again when reopened for other loads before the last preview came back", async () => {
		let answer: (v: unknown) => void = () => {}
		vi.mocked(post)
			.mockImplementationOnce(() => new Promise((res) => (answer = res)))
			.mockResolvedValueOnce({ ...preview, preview: { create: [preview.preview.create[1]], skip: [] } })
		const w = mount(CreateInvoicesDialog, { props: { open: true, loads: ["a", "b", "c"] } })
		await w.setProps({ open: false })
		await w.setProps({ open: true, loads: ["b"] })
		answer(preview) // the first selection's preview arrives late
		await flushPromises()
		expect(vi.mocked(post).mock.calls.map((c) => (c[1] as { loads: string[] }).loads)).toEqual([
			["a", "b", "c"],
			["b"],
		])
		const button = w.findAll("button").find((b) => b.text().startsWith("Create"))!
		expect(button.text()).toBe("Create 1 Invoice")
		expect(button.attributes("disabled")).toBeUndefined()
	})

	it("offers nothing to create when every load is skipped", async () => {
		// As the server answers it: ok false, so post() rejects, with the preview still in the answer.
		const none = {
			...preview,
			ok: false,
			preview: { create: [], skip: preview.preview.skip },
			errors: [{ code: "NOTHING_TO_INVOICE", message: "None of these loads can be invoiced now." }],
		}
		vi.mocked(post).mockRejectedValueOnce(new ApiError(none.errors, none))
		const w = mount(CreateInvoicesDialog, { props: { open: true, loads: ["c"] } })
		await flushPromises()
		expect(w.text()).toContain("Will Skip · 1")
		expect(w.text()).toContain("No POD received")
		const button = w.findAll("button").find((b) => b.text().startsWith("Create"))!
		expect(button.attributes("disabled")).toBeDefined()
		expect(w.find('[role="alert"]').exists()).toBe(false) // the skip list says why
	})
})
