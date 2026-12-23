// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		toast,
		Button: dc({
			props: { label: String },
			emits: ["click"],
			setup:
				(p, { emit }) =>
				() =>
					h("button", { onClick: () => emit("click") }, p.label),
		}),
		Dropdown: dc({
			setup:
				(_p, { slots }) =>
				() =>
					h("div", slots.default?.()),
		}),
	}
})
vi.mock("vue-router", () => ({ useRouter: () => ({ push: vi.fn() }) }))
const get = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (...a: unknown[]) => get(...a),
}))

import KanbanView from "./KanbanView.vue"
import { useSession } from "@/stores/session"

const card = (name: string, status: string) => ({
	name,
	load_number: name,
	status,
	origin_title: "A",
	destination_title: "B",
	pickup_date: "2026-12-14",
	total_sell: 100,
	assigned_carrier_title: null,
})

describe("KanbanView", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		useSession().statuses = [
			{ name: "Quoting", color: "Blue", category: "Planning", sequence: 20, is_active: 1 },
			{ name: "Draft", color: "Gray", category: "Draft", sequence: 10, is_active: 1 },
			{ name: "Old", color: "Gray", category: "Draft", sequence: 15, is_active: 0 },
			{ name: "Delivered", color: "Green", category: "Delivered", sequence: 60, is_active: 1 },
		]
		get.mockReset()
		get.mockImplementation(async (method: string, args: Record<string, unknown>) => {
			if (method === "vecto.api.load.summary")
				return { groups: [{ key: "Draft", count: 1, total_sell: 100 }] }
			if (method === "vecto.api.load.search")
				return {
					items: (args.status as string[])[0] === "Draft" ? [card("L-1", "Draft")] : [],
					next_cursor: null,
				}
			return {
				name: "L-1",
				load_number: "L-1",
				status: "Draft",
				allowed_transitions: [{ status: "Quoting", category: "Planning" }],
				blocked_transitions: [{ category: "Delivered", reason: "A load can skip at most one category." }],
			}
		})
	})

	async function setup() {
		const w = mount(KanbanView, {
			props: { searchArgs: { query: "x" }, currency: "USD" },
			global: {
				stubs: {
					ChangeStatusDialog: {
						name: "ChangeStatusDialog",
						props: ["open", "initialStatus", "load"],
						template: "<div data-dialog :data-open='open' :data-to='initialStatus' />",
					},
				},
			},
		})
		await flushPromises()
		return w
	}

	async function dragTo(w: Awaited<ReturnType<typeof setup>>, column: string) {
		await w.find("button[draggable]").trigger("dragstart")
		await flushPromises()
		await w.find(`section[aria-label="${column}"]`).trigger("drop")
		await flushPromises()
	}

	it("has a column per active status in sequence order, with counts and sums", async () => {
		const w = await setup()
		expect(w.findAll("section").map((s) => s.attributes("aria-label"))).toEqual([
			"Draft",
			"Quoting",
			"Delivered",
		])
		expect(w.find('section[aria-label="Draft"]').text()).toContain("$100")
		expect(w.find('section[aria-label="Quoting"]').text()).toContain("No loads")
	})

	it("reloads the cards when a status is renamed", async () => {
		const w = await setup()
		const session = useSession()
		session.statuses = session.statuses.map((s) => (s.name === "Draft" ? { ...s, name: "New" } : s))
		get.mockImplementation(async (method: string, args: Record<string, unknown>) => {
			if (method === "vecto.api.load.summary") return { groups: [{ key: "New", count: 1, total_sell: 100 }] }
			return { items: (args.status as string[])[0] === "New" ? [card("L-1", "New")] : [], next_cursor: null }
		})
		await flushPromises()
		expect(w.find('section[aria-label="New"]').text()).toContain("L-1")
	})

	it("refuses a move with the server's reason and changes nothing", async () => {
		const w = await setup()
		await dragTo(w, "Delivered")
		expect(w.find('[role="status"]').text()).toContain("A load can skip at most one category.")
		expect(toast.error).toHaveBeenCalled()
		expect(w.find("[data-dialog]").exists()).toBe(false)
	})

	it("opens the Change Status preview with the target status for an allowed move", async () => {
		const w = await setup()
		await dragTo(w, "Quoting")
		const dialog = w.find("[data-dialog]")
		expect(dialog.attributes("data-open")).toBe("true")
		expect(dialog.attributes("data-to")).toBe("Quoting")

		// After Confirm, the page hears which load moved, so an open Record Preview can refresh.
		w.findComponent({ name: "ChangeStatusDialog" }).vm.$emit("done", { to_status: "Quoting" })
		await flushPromises()
		expect(w.emitted("moved")?.[0]).toEqual(["L-1", "Quoting"])
	})
})
