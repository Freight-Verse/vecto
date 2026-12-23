// Margin bands and counter offers (brief 0033, boards 202–203). The server works out each band from the TMS Settings
// limits; this module only names them and words a tender's counter history.
import { __ } from "@/translate"

export type MarginBand = "low" | "fair" | "good"
export type TenderCounter = {
	rate: number
	side: "Carrier" | "Us"
	countered_at: string | null
	countered_by: string | null
	countered_by_title?: string | null
	notes: string | null
	is_offer?: boolean // the tender's original offer, recorded with its first counter
}

export const BANDS: Record<MarginBand, { label: string; classes: string }> = {
	low: { label: __("Low"), classes: "bg-vecto-warning-tint text-vecto-warning-ink" },
	fair: { label: __("Fair"), classes: "text-vecto-ink-secondary shadow-inset-line" },
	good: { label: __("Good"), classes: "bg-vecto-success-tint text-vecto-success-ink" },
}

/** "$300 · 13.0%" for a margin and its percent, or "—". */
export function marginText(
	margin: number | null | undefined,
	pct: number | null | undefined,
	money: (v: number) => string,
): string {
	if (margin == null) return "—"
	return pct == null ? money(margin) : `${money(margin)} · ${Number(pct).toFixed(1)}%`
}

/** The history newest first (board 202): "We countered $2,000 · Rhea K. · 10:42 · “note”". The original offer, when
 * the tender had one, is the row the server marks `is_offer`. */
export function counterLines(
	counters: TenderCounter[],
	money: (v: number) => string,
	time: (v: string) => string,
): string[] {
	return counters
		.map((c) => {
			const what = c.is_offer
				? __("Offered {0}", [money(c.rate)])
				: c.side === "Us"
					? __("We countered {0}", [money(c.rate)])
					: __("Carrier countered {0}", [money(c.rate)])
			const by = c.side === "Us" && !c.is_offer ? c.countered_by_title || c.countered_by : null
			return [what, by, c.countered_at ? time(c.countered_at) : null, c.notes ? `“${c.notes}”` : null]
				.filter(Boolean)
				.join(" · ")
		})
		.reverse()
}
