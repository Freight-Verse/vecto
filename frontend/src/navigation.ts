import type { IconName } from "@/icons"
import { __ } from "@/translate"

// The sidebar, from one list (brief 0010). Order and sections follow the Design canvas; an item is listed only
// once its screen exists (DECISION_LOG 2026-12-14). Add an entry here when a screen ships.
export const SECTIONS = ["Operations", "Sales", "Finance", "Admin"] as const
export type Section = (typeof SECTIONS)[number]

export type NavItem = {
	label: string
	to: string
	icon: IconName
	section?: Section // none: the top group (Home, Intake, Vecto AI)
	roles?: string[] // none: every desk user
	exact?: boolean
}

export const NAV_ITEMS: NavItem[] = [
	{ label: __("Home"), to: "/", icon: "home", exact: true },
	{ label: __("Loads"), to: "/loads", icon: "loads", section: "Operations" },
	{ label: __("Customers"), to: "/customers", icon: "customers", section: "Operations" },
]

export type NavGroup = { section: Section | null; items: NavItem[] }

/** The groups a user sees: top group first, then sections in canvas order; empty sections are dropped. */
export function navGroups(roles: string[], items: NavItem[] = NAV_ITEMS): NavGroup[] {
	const allowed = items.filter((item) => !item.roles || item.roles.some((role) => roles.includes(role)))
	const groups: NavGroup[] = [{ section: null, items: allowed.filter((item) => !item.section) }]
	for (const section of SECTIONS)
		groups.push({ section, items: allowed.filter((i) => i.section === section) })
	return groups.filter((group) => group.items.length)
}

/** The section and item a route path belongs to, for the breadcrumb. */
export function navFor(path: string, items: NavItem[] = NAV_ITEMS): NavItem | undefined {
	return [...items]
		.sort((a, b) => b.to.length - a.to.length)
		.find((item) => (item.exact ? path === item.to : path === item.to || path.startsWith(`${item.to}/`)))
}

// The first of these the user has is shown under their name.
const PROFILE_ROLES = ["TMS Admin", "Dispatcher", "Carrier Manager", "TMS Finance", "System Manager"]

export function profileRole(roles: string[]): string | null {
	return PROFILE_ROLES.find((role) => roles.includes(role)) ?? null
}

export function initials(name: string): string {
	const parts = name.trim().split(/\s+/).filter(Boolean)
	return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase() || "?"
}
