// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { h } from "vue"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h: hh } = await import("vue")
	return {
		Button: dc({
			props: { label: String },
			emits: ["click"],
			setup:
				(p, { emit }) =>
				() =>
					hh("button", { onClick: () => emit("click") }, p.label),
		}),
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
	})

	it("renders the registered component with its block configuration", async () => {
		const w = mount(BlockHost, { props: { block: block("vecto.ok", { config: { greeting: "hi" } }) } })
		await flushPromises()
		expect(w.text()).toContain("works hi")
		expect(w.find("[data-component]").attributes("data-component")).toBe("vecto.ok")
	})

	it("shows the server's states as placeholders, never nothing", () => {
		const cases: [Partial<SpaceBlock>, string][] = [
			[{ state: "no_access" }, "No Access"],
			[{ state: "needs_update", component_version: "2.0.0" }, "Needs an update"],
			[{ state: "unavailable" }, "Component unavailable"],
		]
		for (const [extra, title] of cases) {
			const w = mount(BlockHost, { props: { block: block("vecto.ok", extra) } })
			expect(w.find('[role="status"]').text()).toContain(title)
		}
		// Registered on the server but with no frontend here yet (another app's bundle): unavailable too.
		const other = mount(BlockHost, { props: { block: block("acme.lane.insights") } })
		expect(other.text()).toContain("It comes from acme")
	})

	it("keeps a failure inside its block, with Retry", async () => {
		const page = mount({
			render: () => [
				h(BlockHost, { block: block("vecto.boom") }),
				h(BlockHost, { block: block("vecto.ok") }),
			],
		})
		await flushPromises()
		expect(page.find('[role="alert"]').text()).toContain("kaboom")
		expect(page.text()).toContain("works") // the other block still renders
		explode = false
		await page.find('[role="alert"] button').trigger("click")
		await flushPromises()
		expect(page.text()).toContain("recovered")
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
