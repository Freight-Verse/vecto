// The Settings screen (brief 0037, board 29): its sections, in the canvas order. Each is a Space page; the section
// list shows the ones the user may open (the Space marks the rest no_access), so no role names live here.
import type { Space, SpacePage } from "@/types"
import type { WriteResult } from "@/writeFlow"
import { TABLE_TD, TABLE_TH } from "@/list/columns"
import { __ } from "@/translate"

// Settings tables look like the lists (canvas `.dt`): edge to edge, the list header and cells, 36 px rows. A table
// first on the page starts right under the top bar, as a list does.
export const TABLE_WRAP = "-mx-4 overflow-auto border-t border-vecto-line first:-mt-3.5 first:border-t-0"
export const TH = TABLE_TH
export const TD = TABLE_TD
export const ROW = "h-9 bg-vecto-raised"

export type SettingsSection = { page: string; label: string; group: string }

export const SETTINGS_SECTIONS: SettingsSection[] = [
	{ page: "settings", label: __("Load Statuses"), group: __("Operations") },
	{ page: "settings-numbers", label: __("Number Formats"), group: __("Operations") },
	{ page: "settings-compliance", label: __("Carrier Compliance"), group: __("Operations") },
	{ page: "settings-documents", label: __("Document Requirements"), group: __("Operations") },
	{ page: "settings-exception-types", label: __("Exception Types"), group: __("Operations") },
	{ page: "settings-exception-reasons", label: __("Exception Reasons"), group: __("Operations") },
	{ page: "settings-claim-statuses", label: __("Claim Statuses"), group: __("Operations") },
	{
		page: "settings-shipment-order-statuses",
		label: __("Shipment Order Statuses"),
		group: __("Operations"),
	},
	{ page: "settings-fuel", label: __("Fuel Surcharge"), group: __("Rating") },
	{ page: "settings-quote-statuses", label: __("Quote Statuses"), group: __("Rating") },
	{ page: "settings-charge-codes", label: __("Charge Codes"), group: __("Finance") },
	{ page: "settings-bill-statuses", label: __("Freight Bill Statuses"), group: __("Finance") },
	{ page: "settings-trading-partners", label: __("Trading Partners"), group: __("Integrations") },
	{ page: "settings-layouts", label: __("Layouts and Locks"), group: __("App") },
	{ page: "settings-vecto", label: __("Vecto Settings"), group: __("App") },
	{ page: "settings-ai-models", label: __("AI Models"), group: __("Vecto AI") },
	{ page: "settings-suggested-actions", label: __("Suggested Actions"), group: __("Vecto AI") },
	{ page: "settings-ai-usage", label: __("AI Usage"), group: __("Vecto AI") },
	{ page: "settings-my-ai-models", label: __("My AI Models"), group: __("Personal") },
	{ page: "settings-my-ai-usage", label: __("My AI Usage"), group: __("Personal") },
]

export type SettingsLink = SettingsSection & { to: string }

const open = (page: SpacePage) => page.blocks.length > 0 && page.blocks.every((b) => b.state !== "no_access")

/** The sections the user may open, grouped, with where each lives. */
export function settingsGroups(space: Space | null): { group: string; links: SettingsLink[] }[] {
	const pages = new Map((space?.pages ?? []).map((p) => [p.id, p]))
	const groups: { group: string; links: SettingsLink[] }[] = []
	for (const section of SETTINGS_SECTIONS) {
		const page = pages.get(section.page)
		if (!page || !open(page)) continue
		const to = page.legacy_path || `/s/${space!.id}/p/${page.slug}`
		let g = groups.find((x) => x.group === section.group)
		if (!g) groups.push((g = { group: section.group, links: [] }))
		g.links.push({ ...section, to })
	}
	return groups
}

/** A preview value as text: on or off, a number, or a dash. */
export function shown(value: unknown): string {
	if (value === true || value === 1) return __("On")
	if (value === false || value === 0) return __("Off")
	if (value === null || value === undefined || value === "") return "—"
	return String(value)
}

/** What a write says it does besides the field changes (a rename moves N loads). */
export function notesOf(result: WriteResult | null | undefined): string[] {
	const notes = (result?.preview as { notifications?: unknown } | null | undefined)?.notifications
	return Array.isArray(notes) ? notes.map(String) : []
}
