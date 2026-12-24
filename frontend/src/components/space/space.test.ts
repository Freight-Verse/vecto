// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { h } from "vue"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h: hh } = await import("vue")
	return {
		Button: dc({
			props: { label: String, variant: String },
			emits: ["click"],
			setup:
				(p, { emit, slots, attrs }) =>
				() =>
					hh(
						"button",
						{ onClick: () => emit("click"), "data-variant": p.variant, "data-action": attrs["data-action"] },
						slots.default?.() ?? p.label,
					),
		}),
		Tooltip: dc({
			setup:
				(_p, { slots }) =>
				() =>
					slots.default?.(),
		}),
		toast: { success: vi.fn(), error: vi.fn() },
	}
})
let explode = true
vi.mock("@/registry/core", () => ({
	CORE_COMPONENTS: {
		// Plain render functions (functional components) stand in for registered components.
		"vecto.ok": async () => (props: { greeting?: string }) => h("p", `works ${props.greeting ?? ""}`),
		"vecto.boom": async () => () => {
			if (explode) throw new Error("kaboom")
			return h("p", "recovered")
		},
	},
}))
vi.mock("@/api", async (orig) => ({ ...(await orig<typeof import("@/api")>()), get: vi.fn() }))

import BlockHost from "./BlockHost.vue"
import SpacePage from "@/pages/SpacePage.vue"
import { useSpace } from "@/stores/space"
import type { SpaceBlock } from "@/types"

const block = (component: string, extra: Partial<SpaceBlock> = {}): SpaceBlock => ({
	instance: component,
	component,
	version: "^1.0",
	layout: { x: 0, y: 0, w: 12 },
	config: {},
	bindings: {},
	takes: [],
	state: "ok",
	message: null,
	title: "A Component",
	app: component.split(".")[0],
	component_version: "1.0.0",
	...extra,
})

describe("BlockHost", () => {
	beforeEach(() => {
		explode = true
		setActivePinia(createPinia())
	})

	it("renders the registered component with its block configuration", async () => {
		const w = mount(BlockHost, { props: { block: block("vecto.ok", { config: { greeting: "hi" } }) } })
		await flushPromises()
		expect(w.text()).toContain("works hi")
		expect(w.find("[data-component]").attributes("data-component")).toBe("vecto.ok")
	})

	it("shows the server's states in words, never nothing (boards 217, 217a)", () => {
		const cases: [Partial<SpaceBlock>, string, string][] = [
			[{ state: "no_access" }, "no_access", "No access to A Component"],
			[{ state: "needs_update", component_version: "2.0.0" }, "needs_update", "A Component needs an update"],
			[
				{ state: "unavailable", title: "Live Map", app: "roadwatch" },
				"not_installed",
				"Live Map isn't installed",
			],
		]
		for (const [extra, state, title] of cases) {
			const w = mount(BlockHost, { props: { block: block("vecto.ok", extra) } })
			const box = w.find(`[data-state="${state}"]`)
			expect(box.attributes("role")).toBe("status")
			expect(box.text()).toContain(title)
			expect(box.find('[data-action="retry"]').exists()).toBe(false) // nothing to try again
		}
		const missing = mount(BlockHost, {
			props: { block: block("vecto.ok", { state: "unavailable", app: "roadwatch" }) },
		})
		expect(missing.text()).toContain("comes from the roadwatch app")
	})

	it("says Vecto was updated when the server knows a component this page's code doesn't (board 213)", () => {
		const w = mount(BlockHost, { props: { block: block("vecto.newer") } })
		const box = w.find('[data-state="updated"]')
		expect(box.attributes("role")).toBe("status")
		expect(box.text()).toContain("Vecto was updated")
		expect(box.find('[data-action="reload"]').attributes("data-variant")).toBe("solid")
	})

	it("keeps a failure inside its block; Try Again, then Report Problem first after two (214, 216)", async () => {
		const page = mount({
			render: () => [
				h(BlockHost, { block: block("vecto.boom", { title: "Loads" }) }),
				h(BlockHost, { block: block("vecto.ok") }),
			],
		})
		await flushPromises()
		const alert = () => page.find('[role="alert"]')
		expect(alert().text()).toContain("Loads couldn't load")
		// The raw error only inside Technical Details, folded until opened.
		expect(alert().find("p").text()).not.toContain("kaboom")
		const details = page.find('[data-part="block-state.details"]')
		expect(details.text()).toContain("kaboom")
		expect((details.element as HTMLElement).style.display).toBe("none")
		expect(page.text()).toContain("works") // the other block still renders
		const primary = () => alert().find('[data-variant="solid"]').attributes("data-action")
		expect(primary()).toBe("retry")
		await alert().find('[data-action="retry"]').trigger("click")
		await flushPromises()
		expect(alert().attributes("data-state")).toBe("repeated")
		expect(alert().text()).toContain("Still not working")
		expect(primary()).toBe("report")
		expect(page.find('[data-part="block-state.details"]').text()).toContain("2") // attempts
		explode = false
		await alert().find('[data-action="retry"]').trigger("click")
		await flushPromises()
		expect(page.text()).toContain("recovered")
	})

	it("shows a state as a card that keeps the block's title on a page of cards (board 218)", () => {
		const w = mount(BlockHost, {
			props: { block: block("vecto.ok", { state: "no_access", title: "Carrier Pay" }), card: true },
		})
		expect(w.text()).toContain("Carrier Pay")
		expect(w.find('[data-part="block-state.details"]').exists()).toBe(false)
	})
})

describe("SpacePage", () => {
	beforeEach(() => setActivePinia(createPinia()))

	it("finds the page by its older URL or its slug, and lays blocks on the 12-column grid", async () => {
		useSpace().space = {
			id: "vecto",
			title: "Vecto",
			is_standard: true,
			modified: "",
			navigation: [],
			pages: [
				{
					id: "loads",
					slug: "loads",
					title: "Loads",
					legacy_path: "/loads",
					blocks: [
						block("vecto.ok", { instance: "b2", layout: { x: 6, y: 0, w: 6 } }),
						block("vecto.ok", { instance: "b1", layout: { x: 0, y: 0, w: 6 } }),
						block("vecto.ok", { instance: "b3", layout: { x: 6, y: 1, w: 6, h: 2 } }),
					],
				},
			],
		}
		const legacy = mount(SpacePage, {
			props: { legacyPath: "/loads" },
			global: { stubs: { NotFound: true } },
		})
		await flushPromises()
		const blocks = legacy.findAll("[data-component]")
		expect(blocks.map((b) => b.attributes("data-part"))).toEqual(["block.b1", "block.b2", "block.b3"])
		expect(blocks[2].attributes("style")).toContain("grid-row: 2 / span 2") // its own row, not beside b2
		expect(blocks[1].attributes("style")).toContain("grid-column: 7 / span 6")
		expect(blocks[1].attributes("style")).toContain("grid-row: 1 / span 1")
		const bySlug = mount(SpacePage, {
			props: { spaceId: "vecto", pageSlug: "loads" },
			global: { stubs: { NotFound: true } },
		})
		expect(bySlug.findAll("[data-component]")).toHaveLength(3)
		const missing = mount(SpacePage, {
			props: { legacyPath: "/gone" },
			global: { stubs: { NotFound: true } },
		})
		expect(missing.find("not-found-stub").exists()).toBe(true)
	})
})

describe("useSpace", () => {
	beforeEach(() => setActivePinia(createPinia()))

	it("keeps the latest Space asked for, even when an older answer arrives later", async () => {
		const { get } = await import("@/api")
		const answers: Record<string, (v: unknown) => void> = {}
		vi.mocked(get).mockImplementation(
			(_m, args) =>
				new Promise((resolve) => (answers[String((args as { space: string }).space)] = resolve)) as never,
		)
		const store = useSpace()
		const first = store.load("vecto")
		const second = store.load("night-shift") // navigated on before the first answered
		answers["night-shift"]({ id: "night-shift", pages: [] })
		await second
		answers.vecto({ id: "vecto", pages: [] })
		await first
		expect(store.space?.id).toBe("night-shift")
		expect(store.loading).toBe(false)
	})
})
