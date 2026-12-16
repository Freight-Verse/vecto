// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { defineComponent, h } from "vue"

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
		"vecto.ok": async () =>
			defineComponent({
				props: { greeting: String },
				render: (p: { greeting?: string }) => h("p", `works ${p.greeting ?? ""}`),
			}),
		"vecto.boom": async () =>
			defineComponent({
				render: () => {
					if (explode) throw new Error("kaboom")
					return h("p", "recovered")
				},
			}),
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
	state: "ok",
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
		expect(blocks.map((b) => b.attributes("data-part"))).toEqual(["block.b1", "block.b2"])
		expect(blocks[1].attributes("style")).toContain("grid-column: 7 / span 6")
		const bySlug = mount(SpacePage, {
			props: { spaceId: "vecto", pageSlug: "loads" },
			global: { stubs: { NotFound: true } },
		})
		expect(bySlug.findAll("[data-component]")).toHaveLength(2)
		const missing = mount(SpacePage, {
			props: { legacyPath: "/gone" },
			global: { stubs: { NotFound: true } },
		})
		expect(missing.find("not-found-stub").exists()).toBe(true)
	})
})
