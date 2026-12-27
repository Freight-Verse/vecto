// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const input = dc({
		inheritAttrs: false,
		props: { modelValue: [String, Number], options: Array },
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
		TextInput: input,
		DatePicker: input,
		TabButtons: input,
		Combobox: input,
		Button: dc({
			props: { label: String, loading: Boolean, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit }) =>
				() =>
					h("button", { onClick: () => emit("click") }, p.label),
		}),
	}
})
const post = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	post: (...a: unknown[]) => post(...a),
	get: (...a: unknown[]) => get(...a),
}))
const get = vi.fn()

import NewLoadDialog from "./NewLoadDialog.vue"
import { ApiError } from "@/api"

describe("NewLoadDialog", () => {
	beforeEach(() => {
		// Load Type options come from the boot data (the Load Order field's configured options).
		window.vecto_boot = { load_types: ["FTL", "LTL", "Partial"], stop_types: ["Pickup", "Delivery"] } as never
		setActivePinia(createPinia())
		post.mockReset()
		get.mockReset()
	})

	it("warns about the chosen customer's credit, fetched again on every opening", async () => {
		get.mockResolvedValue({ status: "near", percent: 93 })
		const w = mount(NewLoadDialog, { props: { open: true, shipper: { name: "s-1", title: "Acme" } } })
		await flushPromises()
		expect(w.find('[role="status"]').text()).toContain("93% of the credit limit")
		get.mockResolvedValue({ status: "over", percent: 104 })
		await w.setProps({ open: false })
		await w.setProps({ open: true })
		await flushPromises()
		expect(get).toHaveBeenCalledTimes(2)
		expect(w.find('[role="status"]').text()).toContain("104%")
	})

	it("shows the server's field errors with a summary and creates nothing", async () => {
		post.mockRejectedValueOnce(
			new ApiError([
				{ code: "REQUIRED", message: "Customer is required.", field: "shipper" } as never,
				{ code: "REQUIRED", message: "Origin is required.", field: "origin" } as never,
			]),
		)
		const w = mount(NewLoadDialog, { props: { open: true } })
		await w
			.findAll("button")
			.find((b) => b.text() === "Create Load")!
			.trigger("click")
		await flushPromises()
		expect(w.find('[role="alert"]').text()).toContain("2 fields need attention")
		expect(w.text()).toContain("Customer is required.")
		expect(post).toHaveBeenCalledTimes(1) // the dry run only
		expect(w.emitted("created")).toBeUndefined()
	})

	it("checks, then creates once with one key, even on a double click", async () => {
		post.mockImplementation(async (_m: string, args: Record<string, unknown>) =>
			args.dry_run ? { ok: true } : { ok: true, load: "id-9", load_number: "L-00200" },
		)
		const w = mount(NewLoadDialog, { props: { open: true } })
		const create = w.findAll("button").find((b) => b.text() === "Create Load")!
		await Promise.all([create.trigger("click"), create.trigger("click")])
		await flushPromises()
		const commits = post.mock.calls.filter((c) => c[1].dry_run === false)
		expect(commits).toHaveLength(1)
		expect(commits[0][1].idempotency_key).toBeTruthy()
		expect(commits[0][1].load_type).toBe("FTL")
		expect(w.emitted("created")?.[0]).toEqual([{ load: "id-9", load_number: "L-00200" }, false])
	})

	it("Cancel while the check runs creates nothing", async () => {
		let release!: () => void
		post.mockImplementation((_m: string, args: Record<string, unknown>) =>
			args.dry_run
				? new Promise((resolve) => (release = () => resolve({ ok: true })))
				: Promise.resolve({ ok: true, load: "id-9", load_number: "L-00200" }),
		)
		const w = mount(NewLoadDialog, { props: { open: true } })
		await w
			.findAll("button")
			.find((b) => b.text() === "Create Load")!
			.trigger("click")
		await w.setProps({ open: false }) // Cancel while the preview is out
		release()
		await flushPromises()
		expect(post.mock.calls.filter((c) => c[1].dry_run === false)).toHaveLength(0)
		expect(w.emitted("created")).toBeUndefined()
	})

	it("retries a lost answer with the same key, so the server replays instead of creating twice", async () => {
		let commits = 0
		post.mockImplementation(async (_m: string, args: Record<string, unknown>) => {
			if (args.dry_run) return { ok: true }
			commits++
			if (commits === 1) throw new TypeError("Failed to fetch") // created, but the answer never came
			return { ok: true, load: "id-9", load_number: "L-00200", replayed: true }
		})
		const w = mount(NewLoadDialog, { props: { open: true } })
		const create = w.findAll("button").find((b) => b.text() === "Create Load")!
		await create.trigger("click")
		await flushPromises()
		await create.trigger("click")
		await flushPromises()
		const keys = post.mock.calls.filter((c) => c[1].dry_run === false).map((c) => c[1].idempotency_key)
		expect(keys).toHaveLength(2)
		expect(keys[0]).toBe(keys[1])
	})
})
