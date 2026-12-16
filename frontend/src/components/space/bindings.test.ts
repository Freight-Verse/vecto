// @vitest-environment happy-dom
// The two-block page of docs/ui/REGISTRY.md (brief 0024): a list block gives a load, Load Summary shows it.
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { defineComponent, h, ref } from "vue"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h: hh } = await import("vue")
	return {
		Button: dc({
			props: { label: String, route: Object },
			setup:
				(p, { attrs }) =>
				() =>
					hh("button", attrs, p.label),
		}),
	}
})
vi.mock("@/registry/core", async () => {
	const { usePublishRecord } = await import("@/registry/context")
	// Stands in for the Loads list: picking a row publishes it, as the list does with its previewed row.
	const List = defineComponent(() => {
		const picked = ref<string | null>(null)
		const version = ref(0) // a re-read row: the same load, published again
		const { followed } = usePublishRecord(() =>
			version.value >= 0 && picked.value
				? { doctype: "Load Order", name: picked.value, title: picked.value }
				: null,
		)
		const pick = (name: string | null) =>
			h("button", { id: `pick-${name}`, onClick: () => (picked.value = name) }, `${name}`)
		return () =>
			h("div", [
				...["L-1", "L-2", "SECRET", null].map(pick),
				h("button", { id: "reread", onClick: () => (version.value += 1) }),
				picked.value && !followed.value ? h("aside", "own preview") : null,
			])
	})
	return {
		CORE_COMPONENTS: {
			"vecto.load.list": async () => List,
			"vecto.boom": async () => () => {
				throw new Error("kaboom")
			},
			"vecto.load.summary": () => import("@/components/loads/LoadSummary.vue"),
		},
	}
})
vi.mock("@/api", async (orig) => ({ ...(await orig<typeof import("@/api")>()), get: vi.fn() }))

import { ApiError, get } from "@/api"
import SpacePage from "@/pages/SpacePage.vue"
import { useSpace } from "@/stores/space"
import type { SpaceBlock } from "@/types"

const block = (instance: string, component: string, extra: Partial<SpaceBlock> = {}): SpaceBlock => ({
	instance,
	component,
	version: "^1.0",
	layout: { x: 0, y: 0, w: 6 },
	config: {},
	bindings: {},
	takes: [],
	state: "ok",
	message: null,
	title: "Loads",
	app: "vecto",
	component_version: "1.0.0",
	...extra,
})
const summary = (instance: string, extra: Partial<SpaceBlock> = {}) =>
	block(instance, "vecto.load.summary", {
		title: "Load Summary",
		takes: ["Load Order"],
		bindings: { record: { from: "block", instance: "list" } },
		...extra,
	})

async function open(...blocks: SpaceBlock[]) {
	useSpace().space = {
		id: "vecto",
		title: "Vecto",
		is_standard: true,
		modified: "",
		navigation: [],
		pages: [{ id: "dispatch", slug: "dispatch", title: "Dispatch", blocks }],
	}
	const w = mount(SpacePage, {
		props: { spaceId: "vecto", pageSlug: "dispatch" },
		global: { stubs: { NotFound: true } },
	})
	await vi.dynamicImportSettled()
	await flushPromises()
	const pick = async (name: string | null) => {
		await w.find(`#pick-${name}`).trigger("click")
		await vi.dynamicImportSettled()
		await flushPromises()
	}
	return { w, pick, part: (id: string) => w.find(`[data-part="block.${id}"]`) }
}

describe("blocks bound to each other", () => {
	beforeEach(() => {
		document.body.innerHTML = '<div id="page-actions"></div>' // the header's slot for page actions
		setActivePinia(createPinia())
		vi.mocked(get).mockReset()
		vi.mocked(get).mockImplementation((async (_m: string, args: { load: string }) => {
			if (args.load === "SECRET") throw new ApiError([{ code: "PermissionError", message: "Not permitted" }])
			return {
				name: args.load,
				load_number: args.load,
				status: "Booked",
				shipper_title: `Customer of ${args.load}`,
				currency: "USD",
				total_sell: 2000,
				total_buy: 1500,
				margin: 500,
				margin_pct: 25,
			}
		}) as never)
	})

	it("shows the load picked in the list, then another, then the empty state", async () => {
		const { part, pick } = await open(block("list", "vecto.load.list"), summary("s1"))
		expect(part("s1").text()).toContain("No Load Selected")
		expect(part("s1").text()).toContain("Pick a load in Loads")
		expect(get).not.toHaveBeenCalled()
		await pick("L-1")
		expect(part("s1").text()).toContain("Customer of L-1")
		expect(part("s1").text()).toContain("$500 · 25.0%")
		await pick("L-2")
		expect(part("s1").text()).toContain("Customer of L-2")
		expect(part("s1").text()).not.toContain("L-1")
		await pick(null)
		expect(part("s1").text()).toContain("No Load Selected")
	})

	it("leaves the list's own preview to the block that follows it, and keeps it otherwise", async () => {
		const bound = await open(block("list", "vecto.load.list"), summary("s1"))
		await bound.pick("L-1")
		expect(bound.w.find("aside").exists()).toBe(false)
		const alone = await open(block("list", "vecto.load.list"))
		await alone.pick("L-1")
		expect(alone.w.find("aside").exists()).toBe(true)
		const denied = await open(block("list", "vecto.load.list"), summary("s1", { state: "no_access" }))
		await denied.pick("L-1")
		expect(denied.w.find("aside").exists()).toBe(true)
	})

	it("shows the list's own preview while the block that follows it can't show the load", async () => {
		const { w, pick } = await open(block("list", "vecto.load.list"), summary("s1"))
		await pick("SECRET") // refused while running: the block's state from the server is still ok
		expect(w.find("aside").exists()).toBe(true)
		await pick("L-1")
		expect(w.find("aside").exists()).toBe(false)
		// A component that crashes, and one with no frontend here.
		for (const component of ["vecto.boom", "acme.lane.insights"]) {
			const page = await open(block("list", "vecto.load.list"), summary("s1", { component }))
			await page.pick("L-1")
			expect(page.w.find("aside").exists()).toBe(true)
		}
	})

	it("reads the load again when the list re-reads it", async () => {
		const { w, pick } = await open(block("list", "vecto.load.list"), summary("s1"))
		await pick("L-1")
		await w.find("#reread").trigger("click")
		await flushPromises()
		expect(get).toHaveBeenCalledTimes(2)
	})

	it("makes one request for two blocks showing the same load", async () => {
		const { part, pick } = await open(block("list", "vecto.load.list"), summary("s1"), summary("s2"))
		await pick("L-1")
		expect(part("s1").text()).toContain("Customer of L-1")
		expect(part("s2").text()).toContain("Customer of L-1")
		expect(get).toHaveBeenCalledTimes(1)
	})

	it("shows No Access for a load the viewer can't read, and recovers with the next one", async () => {
		const { part, pick } = await open(block("list", "vecto.load.list"), summary("s1"))
		await pick("SECRET")
		expect(part("s1").find('[data-state="no_access"]').exists()).toBe(true)
		expect(part("s1").text()).not.toContain("SECRET")
		await pick("L-1")
		expect(part("s1").text()).toContain("Customer of L-1")
	})

	it("shows a fixed record, and needs_context with the server's reason in place", async () => {
		const { part } = await open(
			summary("fixed", {
				bindings: { record: { from: "record", doctype: "Load Order", name: "L-7" } },
			}),
			summary("broken", { state: "needs_context", message: "This block needs a Load." }),
		)
		expect(part("fixed").text()).toContain("Customer of L-7")
		expect(part("broken").find('[data-state="needs_context"]').text()).toContain("This block needs a Load.")
	})
})
