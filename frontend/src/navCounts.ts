import { get } from "@/api"

// Counts a sidebar item may show next to its label (the Space's `count`, brief 0046 part 3): what to read, and which
// DocTypes' changes refresh it. A count that can't be read is left out, never shown as 0.
export const NAV_COUNTS: Record<string, { doctypes: string[]; load: () => Promise<number> }> = {
	intake: {
		doctypes: ["Intake Item"],
		load: async () =>
			(await get<{ open_count: number }>("vecto.api.intake.search", { view: "open", limit: 1 })).open_count,
	},
}

/** "Intake · 3": the label with its count, when there is one. */
export function countedLabel(label: string, count: number | undefined): string {
	return count ? `${label} · ${count}` : label
}
