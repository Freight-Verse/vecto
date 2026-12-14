// Cell formatting for lists (brief 0012), matching the canvas: "$2,300", "Mon 14 Dec", "38,000 lb".

const WEEKDAY = new Intl.DateTimeFormat("en-GB", { weekday: "short" })
const DAY_MONTH = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" })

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

/** "2026-12-14" → "Mon 14 Dec". Dates are calendar days; no time zone shift. */
export function formatDay(value: string | null | undefined): string {
	if (!value) return "—"
	const [y, m, d] = value.slice(0, 10).split("-").map(Number)
	if (!y || !m || !d) return value
	const date = new Date(y, m - 1, d)
	return `${WEEKDAY.format(date)} ${DAY_MONTH.format(date)}`
}

export function formatNumber(value: number | null | undefined, digits = 0): string {
	if (value === null || value === undefined || value === 0) return value === 0 ? "0" : "—"
	return value.toLocaleString("en-US", { maximumFractionDigits: digits })
}

const UOM_SYMBOL: Record<string, string> = { pound: "lb", kg: "kg", kilogram: "kg", tonne: "t", ton: "t" }

/** Weight with its unit symbol when the UOM is a common one. */
export function formatWeight(value: number | null | undefined, uom: string | null | undefined): string {
	if (!value) return "—"
	const symbol = uom ? (UOM_SYMBOL[uom.toLowerCase()] ?? uom) : ""
	return `${formatNumber(value)}${symbol ? ` ${symbol}` : ""}`
}

export function formatPercent(value: number | null | undefined): string {
	return value === null || value === undefined ? "—" : `${Number(value).toFixed(1)}%`
}
