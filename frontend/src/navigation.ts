import { ICONS, type IconName } from "@/icons"
import type { Space } from "@/types"
import { __ } from "@/translate"

// The sidebar comes from the Space (ADR-0010, brief 0023): its navigation, already filtered by the server for the
// user's roles and the pages they can use. A page keeps its older URL (/loads) when it has one; otherwise it lives at
// /s/<space>/p/<page>.
export type NavItem = {
	id: string
	label: string
	title?: string // the page's title when it isn't the label: Settings → "Carrier Compliance", for the breadcrumb
	to: string
	paths: string[] // every URL of the page, for the active item and the breadcrumb
	icon: IconName
	section?: string // none: the top group (Home)
	exact?: boolean
	count?: string // a count to show next to the label: a key of NAV_COUNTS
}

const FALLBACK_ICON: IconName = "loads"

/** Sidebar items from a Space, in its order. */
export function navItems(space: Space | null): NavItem[] {
	if (!space) return []
	const pages = new Map(space.pages.map((p) => [p.id, p]))
	return space.navigation.flatMap((group) =>
		group.items.flatMap((item) => {
			const page = pages.get(item.page)
			if (!page) return []
			const spacePath = `/s/${space.id}/p/${page.slug}`
			const to = page.legacy_path || spacePath
			return [
				{
					id: item.id,
					label: __(item.label),
					title: page.title && page.title !== item.label ? __(page.title) : undefined,
					to,
					paths: page.legacy_path ? [page.legacy_path, spacePath] : [spacePath],
					icon: item.icon && item.icon in ICONS ? (item.icon as IconName) : FALLBACK_ICON,
					section: group.section || undefined,
					exact: to === "/",
					...(item.count ? { count: item.count } : {}),
				},
			]
		}),
	)
}

export type NavGroup = { section: string | null; items: NavItem[] }

/** Items grouped by section, in the Space's order; the top group (no section) first. */
export function navGroups(items: NavItem[]): NavGroup[] {
	const groups: NavGroup[] = []
	for (const item of items) {
		const section = item.section ?? null
		let group = groups.find((g) => g.section === section)
		if (!group) groups.push((group = { section, items: [] }))
		group.items.push(item)
	}
	return groups.sort((a, b) => Number(a.section !== null) - Number(b.section !== null))
}

/** The items a group shows (board 196): all of them unless the group is folded; a folded group still shows the
 *  page you are on. The collapsed rail folds the same way. */
export function shownItems(group: NavGroup, folded: string[], active?: string): NavItem[] {
	if (!group.section || !folded.includes(group.section)) return group.items
	return group.items.filter((item) => item.id === active)
}

/** The item a route path belongs to, for the active item and the breadcrumb; nested record paths included. */
export function navFor(path: string, items: NavItem[]): NavItem | undefined {
	const matches = (p: string, exact?: boolean) =>
		exact || p === "/" ? path === p : path === p || path.startsWith(`${p}/`)
	return [...items]
		.flatMap((item) => item.paths.map((p) => ({ item, p })))
		.sort((a, b) => b.p.length - a.p.length)
		.find(({ item, p }) => matches(p, item.exact))?.item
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
