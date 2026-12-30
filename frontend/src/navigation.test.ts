import { describe, expect, it } from "vitest"
import { initials, navFor, navGroups, navItems, profileRole } from "./navigation"
import { countedLabel } from "./navCounts"
import type { Space } from "./types"

const block = (component: string) => ({
	instance: component,
	component,
	version: "^1.0",
	layout: { x: 0, y: 0, w: 12 },
	config: {},
	bindings: {},
	takes: [],
	state: "ok" as const,
	message: null,
	title: null,
	app: "vecto",
	component_version: "1.0.0",
})
const SPACE: Space = {
	id: "vecto",
	title: "Vecto",
	is_standard: true,
	modified: "",
	navigation: [
		{ section: "Operations", items: [{ id: "n.loads", label: "Loads", icon: "loads", page: "loads" }] },
		{ section: null, items: [{ id: "n.home", label: "Home", icon: "home", page: "home" }] },
		{
			section: "Operations",
			items: [{ id: "n.lanes", label: "Lane Insights", icon: "no-such-icon", page: "lanes" }],
		},
	],
	pages: [
		{ id: "home", slug: "home", title: "Home", legacy_path: "/", blocks: [block("vecto.load.categories")] },
		{ id: "loads", slug: "loads", title: "Loads", legacy_path: "/loads", blocks: [block("vecto.load.list")] },
		{ id: "lanes", slug: "lane-insights", title: "Lane Insights", blocks: [block("acme.lane.insights")] },
	],
}

describe("navItems and navGroups", () => {
	it("build the sidebar from the Space: its order, top group first, a page's older URL kept", () => {
		const items = navItems(SPACE)
		expect(items.map((i) => [i.label, i.to])).toEqual([
			["Loads", "/loads"],
			["Home", "/"],
			["Lane Insights", "/s/vecto/p/lane-insights"],
		])
		expect(navGroups(items).map((g) => [g.section, g.items.map((i) => i.label)])).toEqual([
			[null, ["Home"]],
			["Operations", ["Loads", "Lane Insights"]],
		])
		expect(items[2].icon).toBe("loads") // an unknown icon name falls back
		expect(navItems(null)).toEqual([])
	})
	it("passes a count key through only when the Space names one", () => {
		const space: Space = {
			...SPACE,
			navigation: [
				{
					section: null,
					items: [{ id: "n.i", label: "Intake", icon: "intake", page: "home", count: "intake" }],
				},
			],
		}
		expect(navItems(space)[0].count).toBe("intake")
		expect("count" in navItems(SPACE)[0]).toBe(false)
		expect(countedLabel("Intake", 3)).toBe("Intake · 3")
		expect(countedLabel("Intake", 0)).toBe("Intake")
		expect(countedLabel("Intake", undefined)).toBe("Intake")
	})
	it("keeps a page's title for the breadcrumb when the sidebar calls it something else", () => {
		const space: Space = {
			...SPACE,
			navigation: [{ section: "Admin", items: [{ id: "n.s", label: "Settings", icon: "gear", page: "s" }] }],
			pages: [
				{ id: "s", slug: "s", title: "Carrier Compliance", legacy_path: "/settings/compliance", blocks: [] },
			],
		}
		expect(navItems(space)[0].title).toBe("Carrier Compliance")
		expect(navItems(SPACE)[0].title).toBeUndefined()
	})
})

describe("navFor", () => {
	const items = navItems(SPACE)
	it("finds the item for a route by any of its URLs, nested routes included", () => {
		expect(navFor("/", items)?.label).toBe("Home")
		expect(navFor("/loads", items)?.label).toBe("Loads")
		expect(navFor("/s/vecto/p/loads", items)?.label).toBe("Loads")
		expect(navFor("/loads/L-00042", items)?.label).toBe("Loads")
		expect(navFor("/s/vecto/p/lane-insights", items)?.label).toBe("Lane Insights")
		expect(navFor("/loadsx", items)).toBeUndefined()
		expect(navFor("/nowhere", items)).toBeUndefined()
	})
})

describe("profile", () => {
	it("shows the first TMS role and initials", () => {
		expect(profileRole(["Desk User", "Dispatcher", "TMS Admin"])).toBe("TMS Admin")
		expect(profileRole(["Desk User"])).toBeNull()
		expect(initials("Demo Dispatcher")).toBe("DD")
		expect(initials("anupam")).toBe("A")
		expect(initials("  ")).toBe("?")
	})
})
