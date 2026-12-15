import { describe, expect, it } from "vitest"
import { NAV_ITEMS, initials, navFor, navGroups, profileRole, type NavItem } from "./navigation"

const items: NavItem[] = [
	{ label: "Home", to: "/", icon: "home", exact: true },
	{ label: "Loads", to: "/loads", icon: "loads", section: "Operations" },
	{ label: "Billing Queue", to: "/billing", icon: "loads", section: "Finance", roles: ["TMS Finance"] },
	{ label: "Carriers", to: "/carriers", icon: "carriers", section: "Operations" },
]

describe("navGroups", () => {
	it("lists only built screens today: Home, then Loads and Customers under Operations", () => {
		expect(navGroups(["Dispatcher"]).map((g) => [g.section, g.items.map((i) => i.label)])).toEqual([
			[null, ["Home"]],
			["Operations", ["Loads", "Customers"]],
		])
		expect(NAV_ITEMS.map((i) => i.to)).toEqual(["/", "/loads", "/customers"])
	})

	it("keeps canvas section order and drops sections a role can't see", () => {
		expect(navGroups(["Dispatcher"], items).map((g) => g.section)).toEqual([null, "Operations"])
		expect(navGroups(["TMS Finance"], items).map((g) => g.section)).toEqual([null, "Operations", "Finance"])
		expect(navGroups(["Dispatcher"], items)[1].items.map((i) => i.label)).toEqual(["Loads", "Carriers"])
	})
})

describe("navFor", () => {
	it("finds the item for a route, nested routes included", () => {
		expect(navFor("/", items)?.label).toBe("Home")
		expect(navFor("/loads", items)?.label).toBe("Loads")
		expect(navFor("/loads/L-00042", items)?.label).toBe("Loads")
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
