// Reports (brief 0043 part 2, boards 96 to 99): the four reports' shapes from vecto.api.report.*, the range and
// currency the page sends, and the labels, bar widths and CSV columns the page shows. Every figure comes from the
// server; nothing here adds money up.

import { toCsv } from "@/list/csv"
import { formatAmount, formatDate, formatPercent } from "@/list/format"
import { __ } from "@/translate"
import type { Tone } from "@/list/tones"

export type ReportTab = "margin" | "carriers" | "on_time" | "aging"
export type Period = "30d" | "90d" | "year" | "custom"

export const REPORT_TABS: ReportTab[] = ["margin", "carriers", "on_time", "aging"]
// Reports · From Vecto AI (brief 0052): saved chat answers, beside the four fixed reports.
export type PageTab = ReportTab | "ai"
export const AI_TAB = "ai"
export const PERIODS: Period[] = ["30d", "90d", "year", "custom"]
export const DEFAULT_PERIOD: Period = "90d"

export const METHODS: Record<ReportTab, string> = {
	margin: "vecto.api.report.margin",
	carriers: "vecto.api.report.carriers",
	on_time: "vecto.api.report.on_time",
	aging: "vecto.api.report.aging",
}

export type Share = { pct: number | null; n: number }
export type Head = {
	range: { from: string; to: string; period: string; basis: string }
	currency: string | null
	currencies: { currency: string; count: number }[]
	left_out: { count: number; currencies: string[] }
}

export type MarginReport = Head & {
	kpis: {
		revenue: number
		margin: number
		margin_pct: number | null
		loads: number
		margin_per_load: number | null
	}
	customers: {
		shipper: string | null
		title: string
		loads: number
		revenue: number
		margin: number
		margin_pct: number | null
	}[]
	lanes: {
		origin: string | null
		destination: string | null
		loads: number
		revenue: number
		margin: number
		margin_pct: number | null
	}[]
}

export type Grade = "excellent" | "good" | "watch" | "poor"
export type CarrierRow = {
	carrier: string
	title: string
	loads: number
	on_time_pickup: Share
	on_time_delivery: Share
	tender_acceptance: Share
	check_calls: Share
	cost_per_mile: number | null
	grade: Grade | null
}
export type CarriersReport = Head & {
	kpis: { carriers_used: number; on_time_delivery: Share; tender_acceptance: Share }
	min_loads: number
	limits: { excellent: number; good: number; watch: number }
	carriers: CarrierRow[]
}

export type OnTimeReport = Head & {
	grace_minutes: number
	kpis: {
		on_time_pickup: Share
		on_time_delivery: Share
		late_loads: number
		average_delay_minutes: number | null
	}
	by: "week" | "month"
	series: { start: string; pct: number | null; n: number }[]
	causes: { category: string; count: number }[]
}

export type Bucket = "current" | "1_30" | "31_60" | "61_90" | "over_90"
export const BUCKETS: Bucket[] = ["current", "1_30", "31_60", "61_90", "over_90"]
// over_60 is board 99's 61+ column (61 to 90 and over 90), added up by the server at the currency's precision.
export type AgingCustomer = {
	customer: string | null
	title: string
	total: number
	over_60: number
} & Record<Bucket, number>
export type AgingReport = Head & {
	as_of: string
	company: string
	kpis: {
		open: number
		overdue: number
		overdue_pct: number | null
		days_to_pay: number | null
		over_60: number
		over_60_invoices: number
	}
	buckets: { bucket: Bucket; amount: number }[]
	customers: AgingCustomer[]
}

export type AnyReport = MarginReport | CarriersReport | OnTimeReport | AgingReport

export function tabLabel(tab: ReportTab): string {
	return {
		margin: __("Margin"),
		carriers: __("Carrier Scorecards"),
		on_time: __("On-Time"),
		aging: __("Receivables Aging"),
	}[tab]
}

export function periodLabel(period: Period): string {
	return { "30d": __("30 Days"), "90d": __("90 Days"), year: __("This Year"), custom: __("Custom") }[period]
}

export function isTab(value: unknown): value is ReportTab {
	return REPORT_TABS.includes(value as ReportTab)
}

export function isPeriod(value: unknown): value is Period {
	return PERIODS.includes(value as Period)
}

const DAY = /^\d{4}-\d{2}-\d{2}$/

/** The tool's arguments, or null while a Custom range is missing a date or runs backwards (nothing is sent). */
export function reportArgs(
	period: Period,
	dateFrom: string | null | undefined,
	dateTo: string | null | undefined,
	currency: string | null | undefined,
): Record<string, string> | null {
	const args: Record<string, string> = { period }
	if (period === "custom") {
		if (!dateFrom || !dateTo || !DAY.test(dateFrom) || !DAY.test(dateTo) || dateFrom > dateTo) return null
		args.date_from = dateFrom
		args.date_to = dateTo
	}
	if (currency) args.currency = currency
	return args
}

/** "22 Sep – 20 Dec 2026": the year once when both ends share it. */
export function rangeText(from: string, to: string): string {
	const a = formatDate(from)
	const b = formatDate(to)
	if (from.slice(0, 4) === to.slice(0, 4)) {
		const short = a.replace(/\s\d{4}$/, "")
		return `${short} – ${b}`
	}
	return `${a} – ${b}`
}

/** The line under the tabs: what the figures cover, and what was left out. */
export function headText(tab: ReportTab, report: AnyReport): string {
	const parts: string[] = []
	if (tab === "aging") {
		const aging = report as AgingReport
		parts.push(__("Balances as of {0} from ERPNext", [asOfText(aging.as_of)]))
		parts.push(__("Days to Pay uses {0}", [rangeText(report.range.from, report.range.to)]))
	} else {
		parts.push(rangeText(report.range.from, report.range.to))
		parts.push(__("by delivery date"))
	}
	if (report.currency) parts.push(report.currency)
	if (tab === "aging") parts.push((report as AgingReport).company)
	const out = report.left_out
	if (out.count) {
		parts.push(
			out.count === 1
				? __("1 in {0} left out", [out.currencies.join(", ")])
				: __("{0} in {1} left out", [String(out.count), out.currencies.join(", ")]),
		)
	}
	return parts.join(" · ")
}

/** "28 Dec 2026, 23:15" in the site's offset, as the server stated it. */
export function asOfText(value: string): string {
	const time = value.slice(11, 16)
	return time ? `${formatDate(value)}, ${time}` : formatDate(value)
}

/** The currencies the picker offers: the range's, with the report's own first if the range has none. */
export function currencyOptions(report: Head | null): string[] {
	if (!report) return []
	const list = report.currencies.map((c) => c.currency)
	if (report.currency && !list.includes(report.currency)) list.unshift(report.currency)
	return list
}

/** A bar's width as a share of the largest value, 0 to 100; a value of 0 or less draws nothing. */
export function barWidth(value: number | null | undefined, values: (number | null | undefined)[]): number {
	const top = Math.max(0, ...values.map((v) => Number(v) || 0))
	const v = Number(value) || 0
	if (top <= 0 || v <= 0) return 0
	return Math.max(1, Math.round((v / top) * 1000) / 10) // a sliver stays visible
}

export function shareText(share: Share | null | undefined): string {
	return share ? formatPercent(share.pct) : "—"
}

/** "1 h 48 min", "35 min". */
export function delayText(minutes: number | null | undefined): string {
	if (minutes === null || minutes === undefined) return "—"
	const m = Math.round(minutes)
	if (m < 60) return __("{0} min", [String(m)])
	const h = Math.floor(m / 60)
	const rest = m % 60
	return rest ? __("{0} h {1} min", [String(h), String(rest)]) : __("{0} h", [String(h)])
}

export function gradeLabel(grade: Grade | null): string {
	if (!grade) return "—"
	return { excellent: __("Excellent"), good: __("Good"), watch: __("Watch"), poor: __("Poor") }[grade]
}

export const GRADE_TONE: Record<Grade, Tone> = {
	excellent: "success",
	good: "success",
	watch: "warning",
	poor: "danger",
}

export function bucketLabel(bucket: Bucket): string {
	return {
		current: __("Current"),
		"1_30": __("1–30 days"),
		"31_60": __("31–60 days"),
		"61_90": __("61–90 days"),
		over_90: __("Over 90"),
	}[bucket]
}

/** A cause is an Exception Reason category; its name is stored data, so only "No Reason" is the app's own. */
export function causeLabel(category: string): string {
	return category === "No Reason" ? __("No Reason") : __(category)
}

export function laneText(row: { origin: string | null; destination: string | null }): string {
	return `${row.origin || __("Unknown")} → ${row.destination || __("Unknown")}`
}

/** The x-axis label of an on-time bar: "12 Oct" for a week, "Oct 2026" for a month. */
export function seriesLabel(start: string, by: "week" | "month"): string {
	const day = formatDate(start)
	if (by === "week") return day.replace(/\s\d{4}$/, "")
	return day.replace(/^\d{1,2}\s/, "")
}

type CsvColumn<Row> = { label: string; value: (row: Row) => unknown }
export type CsvExport = { name: string; csv: string }

function sheet<Row>(name: string, columns: CsvColumn<Row>[], rows: Row[]): CsvExport {
	return { name, csv: toCsv(columns, rows) }
}

/** What Export writes for each report: the tables on screen, with plain numbers. */
export function csvFor(tab: ReportTab, report: AnyReport): CsvExport {
	const money = (v: number | null) => (v === null || v === undefined ? "" : v)
	const pct = (s: Share) => (s.pct === null ? "" : s.pct)
	if (tab === "margin") {
		// Both tables on screen, one after the other: a Table column says which each row is from.
		const r = report as MarginReport
		type Row = {
			table: string
			name: string
			loads: number
			revenue: number
			margin: number
			margin_pct: number | null
		}
		const rows: Row[] = [
			...r.customers.map((c) => ({ table: __("Customer"), name: c.title, ...c })),
			...r.lanes.map((l) => ({ table: __("Lane"), name: laneText(l), ...l })),
		]
		return sheet<Row>(
			"margin",
			[
				{ label: __("Table"), value: (x) => x.table },
				{ label: __("Name"), value: (x) => x.name },
				{ label: __("Loads"), value: (x) => x.loads },
				{ label: __("Revenue"), value: (x) => money(x.revenue) },
				{ label: __("Margin"), value: (x) => money(x.margin) },
				{ label: __("Margin %"), value: (x) => (x.margin_pct === null ? "" : x.margin_pct) },
				{ label: __("Currency"), value: () => r.currency },
			],
			rows,
		)
	}
	if (tab === "carriers") {
		const r = report as CarriersReport
		return sheet<CarrierRow>(
			"carrier-scorecards",
			[
				{ label: __("Carrier"), value: (x) => x.title },
				{ label: __("Loads"), value: (x) => x.loads },
				{ label: __("On-Time Pickup %"), value: (x) => pct(x.on_time_pickup) },
				{ label: __("On-Time Delivery %"), value: (x) => pct(x.on_time_delivery) },
				{ label: __("Tender Accept %"), value: (x) => pct(x.tender_acceptance) },
				{ label: __("Check Calls %"), value: (x) => pct(x.check_calls) },
				{ label: __("Cost / Mile"), value: (x) => money(x.cost_per_mile) },
				{ label: __("Currency"), value: () => r.currency },
				{ label: __("Overall"), value: (x) => gradeLabel(x.grade) },
			],
			r.carriers,
		)
	}
	if (tab === "on_time") {
		const r = report as OnTimeReport
		return sheet<OnTimeReport["series"][number]>(
			"on-time",
			[
				{ label: r.by === "week" ? __("Week Starting") : __("Month Starting"), value: (x) => x.start },
				{ label: __("On-Time Delivery %"), value: (x) => (x.pct === null ? "" : x.pct) },
				{ label: __("Deliveries"), value: (x) => x.n },
			],
			r.series,
		)
	}
	const r = report as AgingReport
	return sheet<AgingCustomer>(
		"receivables-aging",
		[
			{ label: __("Customer"), value: (x) => x.title },
			// The columns on screen: 61 to 90 and over 90 together as 61+.
			{ label: __("Current"), value: (x) => x.current },
			{ label: __("1–30"), value: (x) => x["1_30"] },
			{ label: __("31–60"), value: (x) => x["31_60"] },
			{ label: __("61+"), value: (x) => x.over_60 },
			{ label: __("Total"), value: (x) => x.total },
			{ label: __("Currency"), value: () => r.currency },
		],
		r.customers,
	)
}

/** The key of what a report answers: the tab and its arguments. Null while a custom range is incomplete. */
// What each report reads, so the page refreshes when it changes. Aging and Days to Pay come from ERPNext's
// invoices, payments and journal entries; the other tabs from loads, tenders, check calls and exceptions.
const LOAD_DOCTYPES = ["Load Order", "Tender", "Load Event", "Load Exception"]
const AGING_DOCTYPES = ["Sales Invoice", "Payment Entry", "Journal Entry"]

export function watchedDoctypes(tab: ReportTab): string[] {
	return tab === "aging" ? AGING_DOCTYPES : LOAD_DOCTYPES
}

// Live changes can arrive faster than a slow report answers. A refresh for the report already being fetched doesn't
// start another request (which would drop the one in flight); it runs once after that one answers.
export function refreshGate() {
	let inFlight: string | null = null
	let again = false
	return {
		// false: this report is being fetched already, and one more fetch is queued for after it.
		start(key: string | null): boolean {
			if (key !== null && key === inFlight) {
				again = true
				return false
			}
			inFlight = key
			again = false
			return true
		},
		// Called when the current request is done; true means fetch once more.
		finish(): boolean {
			inFlight = null
			const queued = again
			again = false
			return queued
		},
	}
}

// The page's picks as the URL holds them, so a link or Back to another report shows that report.
export function picksFromQuery(query: Record<string, unknown>) {
	const text = (key: string) => (typeof query[key] === "string" ? (query[key] as string) : undefined)
	return {
		tab: isTab(query.tab) ? query.tab : ("margin" as ReportTab),
		ai: query.tab === AI_TAB,
		report: text("report"),
		period: isPeriod(query.period) ? query.period : DEFAULT_PERIOD,
		from: text("from"),
		to: text("to"),
		currency: text("currency") ?? null,
	}
}

// Whether any period has a measured delivery; a period with deliveries but no arrival times has n = 0. 0% counts.
export function hasMeasured(series: { n: number }[]): boolean {
	return series.some((s) => s.n > 0)
}

// The export's file name: the range for reports over a range; for aging, the day its balances are from, since they
// are today's balances whatever range is picked.
export function exportFileName(tab: ReportTab, report: AnyReport, name: string): string {
	if (tab === "aging") return `${name}-as-of-${(report as AgingReport).as_of.slice(0, 10)}.csv`
	return `${name}-${report.range.from}-${report.range.to}.csv`
}

export function reportKey(tab: ReportTab, args: object | null): string | null {
	return args ? JSON.stringify([tab, args]) : null
}

/** The report to show and export: only one that answers what is picked now, never the previous pick's. */
export function currentReport<T>(
	report: T | null,
	shownKey: string | null,
	wantedKey: string | null,
): T | null {
	return report && wantedKey !== null && shownKey === wantedKey ? report : null
}

/** A money cell: an empty bucket shows a dash, as on board 99. */
export function moneyOrDash(value: number | null | undefined, currency: string | null): string {
	return value ? formatAmount(value, currency) : "—"
}
