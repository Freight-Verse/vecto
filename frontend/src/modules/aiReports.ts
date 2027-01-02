// Vecto AI table and chart answers, saved as reports (brief 0052, board 185). Every figure is the server's
// (vecto.api.ai_reports.*): this module only shapes it for the chat card, the Save as Report dialog and
// Reports · From Vecto AI.
import { formatAmount, formatDate, formatNumber } from "@/list/format"
import { __ } from "@/translate"

export type ReportSpec = {
	doctype: string
	filters: [string, string, unknown][]
	date_field?: string
	period?: "30d" | "90d" | "year" | "custom"
	from?: string
	to?: string
	group_by?: string
	date_group?: "day" | "week" | "month"
	measure: "count" | "sum" | "avg"
	measure_field?: string
	show_as: "table" | "bar"
}

export type ReportRow = {
	key: string | null
	label: string
	value: number | null
	count: number
	currency: string | null
	unit: string | null
}

export type ReportDescription = { data: string; period: string; grouped_by: string; measure: string }

export type ReportResult = {
	spec: ReportSpec
	rows: ReportRow[]
	left_out: number
	total: number
	show_as: "table" | "bar"
	description: ReportDescription
	columns: { key: string; label: string }[]
	currencies: string[]
	units: string[]
	// The days counted, and by which date field (its label); null without a date range.
	range: { from: string; to: string; field?: string } | null
}

// The chat's card: a report result, as the answer stored it.
export type ReportPart = ReportResult & { type: "report" }

export type SavedReport = {
	name: string
	number: string
	title: string
	record_type: string
	show_as: "table" | "bar"
	owner: string
	owner_name: string
	mine: boolean
	can_edit: boolean // only its owner changes it
	can_delete: boolean // its owner or a TMS Admin
	only_me: boolean
	roles: string[]
	modified: string
	conversation: string | null
}

export type SavedReportList = {
	items: SavedReport[]
	next_cursor: string | null
	can_save: boolean
	shareable_roles: string[]
}

export const RUN = "vecto.api.ai_reports.run"
export const SEARCH = "vecto.api.ai_reports.search"
export const GET = "vecto.api.ai_reports.get"
export const SAVE = "vecto.api.ai_reports.save"
export const UPDATE = "vecto.api.ai_reports.update"
export const DELETE = "vecto.api.ai_reports.delete"

export const ROLLING = ["30d", "90d", "year"] as const

/** A row's value as it reads: a count as a whole number, money in its currency, a weight with its unit. */
export function valueText(row: ReportRow, measure: ReportSpec["measure"]): string {
	if (row.value === null || row.value === undefined) return "—"
	if (measure === "count") return formatNumber(row.value)
	if (row.currency) return formatAmount(row.value, row.currency)
	const number = formatNumber(row.value, 3)
	return row.unit ? `${number} ${row.unit}` : number
}

// How many currencies and units the rows carry, a row without one counted too: `currencies` and `units` list only the
// ones that are set, but a row with none is a group of its own.
const kinds = (rows: ReportRow[], key: "currency" | "unit") => new Set(rows.map((r) => r[key] ?? "")).size

/** A row's label, with its currency or unit when the rows have more than one: "Northwind · CAD". */
export function rowLabel(row: ReportRow, result: Pick<ReportResult, "rows">): string {
	const key = kinds(result.rows, "currency") > 1 ? "currency" : kinds(result.rows, "unit") > 1 ? "unit" : null
	if (!key) return row.label
	const unit = row[key] || (key === "currency" ? __("No Currency") : __("No Unit"))
	return `${row.label} · ${unit}`
}

/** The bar list's rows (BarList): the label, the value the bar is scaled by, and the value as text. Bars of different
 * currencies or units would compare unlike things, so BarList is fed one result, and the labels say which. */
export function barRows(result: ReportResult): { label: string; value: number; text: string }[] {
	return result.rows.map((r) => ({
		label: rowLabel(r, result),
		value: r.value ?? 0,
		text: valueText(r, result.spec.measure),
	}))
}

/** Whether bars can be compared: one currency and one unit at most, and no value below zero (a bar can't show a
 * loss). Otherwise the card shows the table. */
export function comparable(result: ReportResult): boolean {
	return (
		kinds(result.rows, "currency") <= 1 &&
		kinds(result.rows, "unit") <= 1 &&
		result.rows.every((r) => (r.value ?? 0) >= 0)
	)
}

export function periodLabel(period: string | undefined): string {
	if (period === "30d") return __("Last 30 Days, Rolling")
	if (period === "90d") return __("Last 90 Days, Rolling")
	if (period === "year") return __("This Year, Rolling")
	return __("Fixed Dates")
}

/** "20 Nov – 19 Dec 2026", the year once when both days are in it. */
export function rangeText(range: { from: string; to: string } | null): string {
	if (!range) return ""
	const to = formatDate(range.to)
	let from = formatDate(range.from)
	if (range.from.slice(0, 4) === range.to.slice(0, 4)) from = from.replace(/ \d{4}$/, "")
	return `${from} – ${to}`
}

/** When an answer's rows were counted, as the card shows them later: "4 Dec 2026 – 2 Jan 2027 by Creation". A
 * rolling range's words ("the last 30 days") would describe other days once the chat is reopened. */
export function countedText(result: Pick<ReportResult, "range" | "description">): string {
	if (!result.range) return result.description.period
	const days = rangeText(result.range)
	return result.range.field ? __("{0} by {1}", [days, result.range.field]) : days
}

/** The spec Save sends: the answer's own, or, with Fixed Dates picked, the days it counted. */
export function specToSave(result: ReportResult, rolling: boolean, showAs: "table" | "bar"): ReportSpec {
	const spec: ReportSpec = { ...result.spec, show_as: showAs }
	if (!spec.date_field || rolling || !result.range) return spec
	return { ...spec, period: "custom", from: result.range.from, to: result.range.to }
}

export function isRolling(spec: ReportSpec): boolean {
	return !!spec.period && (ROLLING as readonly string[]).includes(spec.period)
}

/** Who can see a saved report, as the list reads. */
export function whoText(report: Pick<SavedReport, "only_me" | "roles" | "mine">): string {
	if (report.only_me) return report.mine ? __("Only You") : __("Only Its Owner")
	return report.roles.map((r) => __(r)).join(", ")
}

const PREVIEW_LABELS: Record<string, () => string> = {
	title: () => __("Report"),
	where: () => __("Where"),
	who_can_see: () => __("Who can see it"),
	source: () => __("Source"),
	period: () => __("Date Range"),
	show_as: () => __("Show As"),
}

export function previewLabel(field: string): string {
	return PREVIEW_LABELS[field]?.() ?? field
}

export function previewValue(field: string, value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	if (field === "show_as") return value === "bar" ? __("Bar Chart") : __("Table")
	return String(value)
}

/** The description's lines as board 185 lists them. */
export function descriptionRows(d: ReportDescription): { label: string; value: string }[] {
	return [
		{ label: __("Data"), value: d.data },
		{ label: __("Period"), value: d.period },
		{ label: __("Grouped By"), value: d.grouped_by },
		{ label: __("Measure"), value: d.measure },
	]
}

/** The chat's report title: what it measures, and by what. */
export function reportHeading(result: ReportResult): string {
	const { measure, grouped_by } = result.description
	return result.spec.group_by ? __("{0} by {1}", [measure, grouped_by]) : measure
}

/** A report name to start from: the heading, cut to the 140 characters a name may have. */
export function suggestedName(result: ReportResult): string {
	return reportHeading(result).slice(0, 140)
}

export function reportsUrl(report?: string): { path: string; query: Record<string, string> } {
	return { path: "/reports", query: report ? { tab: "ai", report } : { tab: "ai" } }
}
