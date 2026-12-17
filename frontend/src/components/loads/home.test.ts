// @vitest-environment happy-dom
// Home (brief 0025): the standard Space's three blocks on one page, with mocked tools.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { createMemoryHistory, createRouter } from "vue-router"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h: hh } = await import("vue")
	const { useRouter } = await import("vue-router")
	return {
		Button: dc({
			props: {
				label: String,
				route: Object,
				icon: String,
				tooltip: String,
				loading: Boolean,
				variant: String,
			},
			setup(p, { attrs }) {
				const router = useRouter()
				return () =>
					p.route
						? hh("a", { ...attrs, href: router.resolve(p.route as never).href }, p.label)
						: hh("button", attrs, p.label)
			},
		}),
	}
})
vi.mock("@/api", async (orig) => ({ ...(await orig<typeof import("@/api")>()), get: vi.fn() }))

import { ApiError, get } from "@/api"
import space from "../../../../vecto/ui/spaces/vecto.json"
import SpacePage from "@/pages/SpacePage.vue"
import { useSpace } from "@/stores/space"
import type { Space } from "@/types"

const OVERVIEW = {
	by_category: [
		{ category: "Draft", count: 3 },
		{ category: "In Transit", count: 14 },
	],
	today: { date: "2026-12-16", pickups: 12, deliveries: 9, at_risk: 2 },
}
const item = (extra: object) => ({
	code: "NO_CARRIER",
	severity: "warning",
	message: "L-1 has no carrier and picks up in 19 h",
	detail: "Dallas → Atlanta · Acme Retail",
	action: "tender",
	load: "uuid-1",
	load_number: "L-1",
	carrier: null,
	carrier_title: null,
	...extra,
})
const ATTENTION = {
	items: [
		item({
			code: "CARRIER_COMPLIANCE",
			severity: "danger",
			message: "Blue Arrow needs a compliance review · on 2 loads",
			action: "carrier",
			load: null,
			load_number: null,
			carrier: "uuid-c",
			carrier_title: "Blue Arrow",
		}),
		item({}),
		item({ code: "NOT_INVOICED", action: "billing", load: "uuid-2", load_number: "L-2" }),
	],
	total: 23,
}

enableAutoUnmount(afterEach)

let answers: Record<string, () => unknown>

async function openHome() {
	// What vecto.api.ui.space adds to the shipped JSON for a user with access.
	useSpace().space = {
		...space,
		is_standard: true,
		modified: "",
		pages: space.pages.map((p) => ({
			...p,
			blocks: p.blocks.map((b) => ({
				...b,
				config: {},
				bindings: {},
				takes: [],
				state: "ok",
				message: null,
				title: b.component,
				app: "vecto",
				component_version: "1.0.0",
			})),
		})),
	} as unknown as Space
	const stub = { template: "<div />" }
	const router = createRouter({
		history: createMemoryHistory(),
		routes: [
			{ path: "/", component: stub },
			{ path: "/loads", component: stub },
			{ path: "/loads/:loadRef/:tab?", name: "load", component: stub },
			{ path: "/carriers/:carrierId/:tab?", name: "carrier", component: stub },
		],
	})
	document.body.innerHTML = '<div id="page-actions"></div>'
	const w = mount(SpacePage, {
		props: { legacyPath: "/" },
		global: { plugins: [router] },
		attachTo: document.body,
	})
	await vi.dynamicImportSettled()
	await flushPromises()
	return { w, part: (id: string) => w.find(`[data-component="vecto.load.${id}"]`) }
}
const methods = () => vi.mocked(get).mock.calls.map((c) => c[0])

describe("Home", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		answers = { "vecto.api.load.overview": () => OVERVIEW, "vecto.api.load.attention": () => ATTENTION }
		vi.mocked(get).mockReset()
		vi.mocked(get).mockImplementation((async (method: string) => answers[method]()) as never)
	})

	it("shows the three blocks with two requests", async () => {
		const { part } = await openHome()
		expect(methods().sort()).toEqual(["vecto.api.load.attention", "vecto.api.load.overview"])
		const tiles = part("categories").findAll("a")
		expect(tiles).toHaveLength(10)
		expect(tiles[5].text()).toBe("In Transit14")
		expect(tiles[5].attributes("href")).toBe("/loads?category=In+Transit")
		expect(tiles[1].text()).toBe("Planning0")
		expect(part("today").text()).toContain("Pickups12")
		expect(part("today").text()).toContain("At Risk2")
	})

	it("links each item to where it is fixed, with the severity in words", async () => {
		const { part } = await openHome()
		const links = part("attention").findAll("a")
		expect(links.map((l) => [l.attributes("aria-label"), l.attributes("href")])).toEqual([
			["Review Carrier: Blue Arrow", "/carriers/uuid-c/compliance"],
			["Open Tender: L-1", "/loads/L-1/tender"],
			["Open Billing: L-2", "/loads/L-2/billing"],
		])
		const text = part("attention").text()
		expect(text).toContain("23 open")
		expect(text).toContain("Showing 3 of 23")
		expect(text).toContain("Urgent:")
	})

	it("says so when nothing needs attention", async () => {
		answers["vecto.api.load.attention"] = () => ({ items: [], total: 0 })
		const { part } = await openHome()
		expect(part("attention").text()).toContain("Nothing needs you right now.")
	})

	it("keeps an error in its own block, with Retry", async () => {
		answers["vecto.api.load.attention"] = () => {
			throw new ApiError([{ code: "BOOM", message: "It broke" }])
		}
		const { part } = await openHome()
		expect(part("attention").find('[role="alert"]').text()).toContain("It broke")
		expect(part("categories").findAll("a")).toHaveLength(10)
		answers["vecto.api.load.attention"] = () => ATTENTION
		await part("attention").find("button").trigger("click")
		await flushPromises()
		expect(part("attention").text()).toContain("23 open")
	})

	it("reads everything again with Refresh and R, but not while typing", async () => {
		await openHome()
		vi.mocked(get).mockClear()
		document.querySelector<HTMLButtonElement>('#page-actions [aria-label="Refresh Page"]')!.click()
		await flushPromises()
		expect(methods()).toHaveLength(2)
		window.dispatchEvent(new KeyboardEvent("keydown", { key: "r" }))
		await flushPromises()
		expect(methods()).toHaveLength(4)
		const input = document.body.appendChild(document.createElement("input"))
		input.dispatchEvent(new KeyboardEvent("keydown", { key: "r", bubbles: true }))
		expect(methods()).toHaveLength(4)
	})

	it("stacks the blocks in reading order on a narrow screen", async () => {
		const real = window.matchMedia
		window.matchMedia = ((query: string) => ({
			matches: query.includes("1023"),
			addEventListener: () => {},
			removeEventListener: () => {},
		})) as never
		const { w } = await openHome()
		window.matchMedia = real
		const blocks = w.findAll("[data-component]")
		expect(blocks.map((b) => b.attributes("data-component"))).toEqual([
			"vecto.load.categories",
			"vecto.load.attention",
			"vecto.load.today",
		])
		expect(blocks.every((b) => !b.attributes("style"))).toBe(true)
	})
})
