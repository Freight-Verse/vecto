import { parseServerTime, siteZoneLabel } from "@/siteTime"
// Cell formatting for lists (brief 0012), matching the canvas: "$2,300", "Mon 14 Dec", "38,000 lb".
import { __ } from "@/translate"

const WEEKDAY = new Intl.DateTimeFormat("en-GB", { weekday: "short" })
const DAY_MONTH = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" })
const DAY_MONTH_UTC = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" })

export function formatMoney(value: number | null | undefined, currency: string | null): string {
	if (value === null || value === undefined) return "—"
	try {
		return new Intl.NumberFormat("en-US", {
			style: "currency",
			currency: currency || "USD",
			maximumFractionDigits: 0,
		}).format(value)
	} catch {
		return Math.round(value).toLocaleString("en-US")
	}
}

// Money for a group of loads, never converted (brief 0018): one amount per currency, largest first,
// "$12,400 · €3,100". With no loads, zero in the fallback currency.
export type CurrencyPart = { currency: string | null; total_sell: number; total_buy: number; margin: number }
export function formatMoneyParts(
	parts: CurrencyPart[] | undefined,
	key: "total_sell" | "total_buy" | "margin",
	fallback: string | null,
): string {
	if (!parts?.length) return formatMoney(0, fallback)
	return parts.map((p) => formatMoney(p[key], p.currency || fallback)).join(" · ")
}

/** Exact money for invoices and balances: the currency's own decimals ($0.49, ¥120), never rounded to whole units. */
export function formatAmount(value: number | null | undefined, currency: string | null): string {
	if (value === null || value === undefined) return "—"
	try {
		return new Intl.NumberFormat("en-US", { style: "currency", currency: currency || "USD" }).format(value)
	} catch {
		return value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
	}
}

/** "2026-12-14" → "Mon 14 Dec". Dates are calendar days; no time zone shift. */
export function formatDay(value: string | null | undefined): string {
	if (!value) return "—"
	const [y, m, d] = value.slice(0, 10).split("-").map(Number)
	if (!y || !m || !d) return value
	const date = new Date(y, m - 1, d)
	return `${WEEKDAY.format(date)} ${DAY_MONTH.format(date)}`
}

/** "2026-12-14" → "14 Dec 2026": a date whose year matters (a rate sheet's dates, boards 67–68). */
export function formatDate(value: string | null | undefined): string {
	if (!value) return "—"
	const [y, m, d] = value.slice(0, 10).split("-").map(Number)
	if (!y || !m || !d) return value
	return `${DAY_MONTH.format(new Date(y, m - 1, d))} ${y}`
}

export function formatNumber(value: number | null | undefined, digits = 0): string {
	if (value === null || value === undefined || value === 0) return value === 0 ? "0" : "—"
	return value.toLocaleString("en-US", { maximumFractionDigits: digits })
}

const UOM_SYMBOL: Record<string, string> = { pound: "lb", kg: "kg", kilogram: "kg", tonne: "t", ton: "t" }

/** "lb" for Pound: the unit's symbol when it is a common one, else its name. */
export function uomSymbol(uom: string | null | undefined): string {
	return uom ? (UOM_SYMBOL[uom.toLowerCase()] ?? uom) : ""
}

/** Weight with its unit symbol when the UOM is a common one. */
export function formatWeight(value: number | null | undefined, uom: string | null | undefined): string {
	if (!value) return "—"
	const symbol = uomSymbol(uom)
	return `${formatNumber(value)}${symbol ? ` ${symbol}` : ""}`
}

export function formatPercent(value: number | null | undefined): string {
	return value === null || value === undefined ? "—" : `${Number(value).toFixed(1)}%`
}

const TIME = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false })

const parse = (value: string): Date | null => parseServerTime(value)

/** "08:30" from "2027-03-14 08:30:00": a wall-clock time as written. */
function wallClock(value: string): string | null {
	const match = /^\d{4}-\d{2}-\d{2}[ T](\d{2}):(\d{2})/.exec(value)
	return match ? `${match[1]}:${match[2]}` : null
}

/** "Mon 14 Dec, 08:00–10:00 CST": a stop window in the facility's local time, with its zone (brief 0018). */
export function formatWindow(
	start: string | null | undefined,
	end: string | null | undefined,
	zone?: string | null,
): string {
	// The server sends the facility's wall clock: its hours and minutes are read as written, never through the
	// browser's zone (a browser in daylight saving time would move 02:30 on its change night to 03:30).
	const from = start ? wallClock(start) : null
	const to = end ? wallClock(end) : null
	if (!from) return "—"
	const suffix = zone ? ` ${zone}` : ""
	const day = formatDay(start)
	if (!to) return `${day}, ${from}${suffix}`
	if (start?.slice(0, 10) === end?.slice(0, 10)) return `${day}, ${from}–${to}${suffix}`
	return `${day}, ${from} – ${formatDay(end)}, ${to}${suffix}`
}

/** Activity times: "10:05" today, else "14 Dec" (the canvas's 46 px column). */
export function formatShortTime(value: string | null | undefined, now: Date = new Date()): string {
	const date = value ? parse(value) : null
	if (!date) return "—"
	return date.toDateString() === now.toDateString() ? TIME.format(date) : DAY_MONTH.format(date)
}

/** A clock time, "12:58". */
export function formatClock(date: Date): string {
	return TIME.format(date)
}

/** A record time: "14 Dec 2026, 08:47". */
export function formatStamp(value: string | null | undefined): string {
	return stamp(value ? parse(value) : null)
}

/** A time typed in a picker, shown as written: "14 Dec 2026, 14:00". The picker and the server both use the site's
 * wall clock, so it isn't moved to the browser's zone. */
export function formatWallStamp(value: string | null | undefined): string {
	// Read straight from the text: a Date in the browser's zone would move 02:30 on its spring-forward night.
	const m = value ? /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(value) : null
	if (!m) return "—"
	const day = DAY_MONTH_UTC.format(new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])))
	const zone = siteZoneLabel(parseServerTime(value) ?? new Date())
	return `${day} ${m[1]}, ${m[4]}:${m[5]}${zone ? ` ${zone}` : ""}`
}

function stamp(date: Date | null): string {
	if (!date) return "—"
	return `${DAY_MONTH.format(date)} ${date.getFullYear()}, ${TIME.format(date)}`
}

/** "Page totals · Revenue $29,600 · CA$500 · Margin …": one amount per currency, largest first, never converted. */
export function pageTotalsByCurrency(
	rows: { currency: string | null; sell: number | null; margin: number | null }[],
	fallback: string | null,
): string {
	if (!rows.length) return ""
	const by = new Map<string, { sell: number; margin: number }>()
	for (const r of rows) {
		const key = r.currency || fallback || "USD"
		const t = by.get(key) ?? { sell: 0, margin: 0 }
		t.sell += r.sell || 0
		t.margin += r.margin || 0
		by.set(key, t)
	}
	const parts = [...by.entries()].sort((a, b) => b[1].sell - a[1].sell)
	const sell = parts.map(([c, t]) => formatMoney(t.sell, c)).join(" · ")
	const margin = parts.map(([c, t]) => formatMoney(t.margin, c)).join(" · ")
	return __("Page totals · Revenue {0} · Margin {1}", [sell, margin])
}
