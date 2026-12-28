// Rate Sheets (brief 0041 part 1b, boards 67, 68, 227–243): a party's lane rates for a date range, and the fuel
// surcharge table (board 69). Pure logic for the list, the sheet page and their dialogs; the server decides every
// match, price, check and what the user may do (services/rate_sheet.py, services/fuel_surcharge.py).
import type { Column } from "@/list/columns"
import { formatAmount, formatDate } from "@/list/format"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import type { Tone } from "@/list/tones"
import { __ } from "@/translate"

// Worked out from the dates on the server: not configurable vocabulary.
export type SheetStatus = "Draft" | "Active" | "Expiring" | "Expired"
export type EndType = "Zip" | "State" | "Zone"
export type RateUnit = "Flat" | "Per Mile" | "Per CWT"

export type RateSheetRow = {
	name: string
	rate_sheet_number: string
	rate_sheet_name: string
	party_type: "Customer" | "Carrier"
	party: string | null
	party_title: string | null
	rate_type: string
	currency: string | null
	effective_date: string | null
	expiry_date: string | null
	is_active: number
	status: SheetStatus
	lines: number
	modified: string
	url: string
}

export type RateLine = {
	name: string
	idx: number
	origin_type: EndType
	origin_value: string
	destination_type: EndType
	destination_value: string
	equipment_type: string
	mode: string
	base_rate: number
	rate_unit: RateUnit
	min_charge: number
	used: number
}

export type OtherSheet = Omit<RateSheetRow, "lines">
export type HistoryEntry = { when: string; text: string; by: string | null }

export type RateSheetDetail = Omit<RateSheetRow, "lines"> & {
	lines: RateLine[]
	line_count: number
	others: OtherSheet[]
	history: HistoryEntry[]
	can_edit: boolean
	can_activate: boolean
	options: { end_type: string[]; rate_unit: string[]; mode: string[] }
}

export type LaneStep = {
	level: EndType
	state: "matched" | "not_used" | "no_line" | "not_checked"
	lane: string
}
export type LaneTest = {
	sheet: string
	currency: string | null
	in_force: boolean
	steps: LaneStep[]
	matched: boolean
	line: { name: string; idx: number; lane: string; rate_unit: RateUnit } | null
	linehaul: number | null
	needs: "miles" | "weight" | "equipment" | "quantity" | null
	min_applied: boolean
	fuel: number | null
	fuel_percent: number | null
	total: number | null
	reason: string | null
	carrier_side: {
		matched: boolean
		sheet: { name: string; rate_sheet_number: string; rate_sheet_name: string } | null
		line: { idx: number } | null
		linehaul: number | null
		fuel: number | null
		total: number | null
		currency: string | null
		reason: string | null
	} | null
}

export const SHEET_LIST_PAGE = "rate-sheets"
const ID = "vecto.rating.rate_sheets."
export const SHEET_PINNED = [`${ID}sheet`]
export const SHEET_HIDDEN: string[] = []

// Draft prices nothing; Expiring is within 30 days of its end (board 67).
export const SHEET_TONE: Record<SheetStatus, Tone> = {
	Draft: "neutral",
	Active: "success",
	Expiring: "warning",
	Expired: "neutral",
}
export function sheetTone(status: SheetStatus | null | undefined): Tone {
	return status ? SHEET_TONE[status] : "neutral"
}

export function sheetColumns(): Column<RateSheetRow>[] {
	return [
		{
			key: `${ID}sheet`,
			label: __("Rate Sheet"),
			width: 100,
			kind: "id",
			sortField: "rate_sheet_number",
			value: (r) => r.rate_sheet_number,
		},
		{
			key: `${ID}name`,
			label: __("Name"),
			width: 210,
			kind: "text",
			sortField: "rate_sheet_name",
			value: (r) => r.rate_sheet_name,
		},
		{
			key: `${ID}status`,
			label: __("Status"),
			width: 106,
			kind: "badge",
			sortField: "status",
			value: (r) => __(r.status),
			tone: (r) => sheetTone(r.status),
		},
		{
			key: `${ID}party_type`,
			label: __("Party Type"),
			width: 106,
			kind: "text",
			sortField: "party_type",
			value: (r) => __(r.party_type),
		},
		{
			key: `${ID}party`,
			label: __("Party"),
			width: 180,
			kind: "text",
			value: (r) => r.party_title,
		},
		{
			key: `${ID}rate_type`,
			label: __("Rate Type"),
			width: 126,
			kind: "text",
			sortField: "rate_type",
			value: (r) => __(r.rate_type),
		},
		{ key: `${ID}lines`, label: __("Lines"), width: 74, align: "right", kind: "num", value: (r) => r.lines },
		{
			key: `${ID}effective`,
			label: __("Effective"),
			width: 116,
			kind: "text",
			sortField: "effective_date",
			value: (r) => (r.effective_date ? formatDate(r.effective_date) : "—"),
		},
		{
			key: `${ID}expires`,
			label: __("Expires"),
			width: 116,
			kind: "text",
			sortField: "expiry_date",
			value: (r) => (r.expiry_date ? formatDate(r.expiry_date) : "—"),
		},
		{ key: `${ID}currency`, label: __("Currency"), width: 84, kind: "mono", value: (r) => r.currency },
	]
}

export type SheetView = "all" | "active"
export function viewLabel(view: SheetView): string {
	return view === "active" ? __("Active Sheets") : __("All Sheets")
}

export const STATUSES: SheetStatus[] = ["Draft", "Active", "Expiring", "Expired"]

export function sheetFilterFields(): FilterField[] {
	return [
		{
			key: "status",
			label: __("Status"),
			ops: ["Is"],
			input: {
				kind: "select",
				options: STATUSES,
				labels: Object.fromEntries(STATUSES.map((s) => [s, __(s)])),
			},
		},
		{
			key: "party_type",
			label: __("Party Type"),
			ops: ["Is"],
			input: {
				kind: "select",
				options: ["Customer", "Carrier"],
				labels: { Customer: __("Customer"), Carrier: __("Carrier") },
			},
		},
	]
}

/** Search arguments for `vecto.api.rate_sheet.search`; incomplete conditions are ignored. A status filter looks at
 * every sheet, so an Expired one is found from Active Sheets too. */
export function sheetSearchArgs(view: SheetView, conditions: Condition[]): Record<string, unknown> {
	const args: Record<string, unknown> = { view }
	for (const c of conditions.filter(isComplete)) {
		if (c.field === "status" || c.field === "party_type") args[c.field] = c.value
	}
	if (args.status) args.view = "all"
	return args
}

export const SHEET_SORTS: { field: string; label: string }[] = [
	{ field: "rate_sheet_number", label: __("Rate Sheet") },
	{ field: "rate_sheet_name", label: __("Name") },
	{ field: "status", label: __("Status") },
	{ field: "party_type", label: __("Party Type") },
	{ field: "effective_date", label: __("Effective") },
	{ field: "expiry_date", label: __("Expires") },
]

export type SheetGroup = { key: string; label: string; field: string; value: (r: RateSheetRow) => string }
export const SHEET_GROUPS: SheetGroup[] = [
	{ key: "status", label: __("Status"), field: "status", value: (r) => __(r.status) },
	{ key: "party_type", label: __("Party Type"), field: "party_type", value: (r) => __(r.party_type) },
	{ key: "rate_type", label: __("Rate Type"), field: "rate_type", value: (r) => __(r.rate_type) },
]

/** "01 Jan 2026 – 31 Dec 2026"; an open end reads "no end". */
export function datesText(start: string | null | undefined, end: string | null | undefined): string {
	if (!start) return "—"
	return `${formatDate(start)} – ${end ? formatDate(end) : __("no end")}`
}

/** "Customer · Acme Retail"; a Customer sheet with no party is the general tariff. */
export function partyText(s: Pick<RateSheetRow, "party_type" | "party_title">): string {
	return `${__(s.party_type)} · ${s.party_title || __("General Tariff")}`
}

// --- Lines ----------------------------------------------------------------------------------------------------------

/** "$2,000.00", "$2.15" (a per-mile rate keeps its cents). */
export function rateText(line: Pick<RateLine, "base_rate">, currency: string | null): string {
	return formatAmount(line.base_rate, currency)
}

/** Min Charge applies only to Per Mile and Per CWT lines: a Flat rate is the whole linehaul (board 233). */
export function hasMinCharge(unit: string): boolean {
	return unit === "Per Mile" || unit === "Per CWT"
}

export function minChargeText(
	line: Pick<RateLine, "min_charge" | "rate_unit">,
	currency: string | null,
): string {
	return hasMinCharge(line.rate_unit) && line.min_charge > 0 ? formatAmount(line.min_charge, currency) : "—"
}

/** "75247", "TX", "Texas Triangle": a line end as typed, checked by its type (board 233). Null when valid. */
export function endError(type: string, value: string): string | null {
	const v = value.trim()
	if (!v) return __("Required")
	if (type === "Zip" && !/^\d{5}$/.test(v)) return __("5 digits, like 75247.")
	if (type === "State" && !/^[A-Za-z]{2}$/.test(v)) return __("2-letter state code, like TX.")
	return null
}

export function endHelp(type: string): string {
	if (type === "Zip") return __("5 digits, like 75247.")
	if (type === "State") return __("2-letter state code, like TX.")
	return __("A rate zone's name, like Texas Triangle.")
}

/** The value as the server stores it: a state upper case, others trimmed. */
export function cleanEnd(type: string, value: string): string {
	const v = value.trim()
	return type === "State" ? v.toUpperCase() : v
}

// 2,100, 2100.50 or 2.15, with an optional leading $: commas only between groups of three.
const AMOUNT = /^\$?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$/

/** "2,100.50" → 2100.5; blank or anything else is null. */
export function parseRate(text: string): number | null {
	const clean = text.trim()
	if (!AMOUNT.test(clean)) return null
	const value = Number(clean.replace(/[$,]/g, ""))
	return Number.isFinite(value) ? value : null
}

export type LineDraft = {
	origin_type: string
	origin_value: string
	destination_type: string
	destination_value: string
	equipment_type: string
	mode: string
	rate_unit: string
	base_rate: string
	min_charge: string
}

export function lineDraft(line?: RateLine | null, mode = "FTL"): LineDraft {
	return {
		origin_type: line?.origin_type ?? "Zip",
		origin_value: line?.origin_value ?? "",
		destination_type: line?.destination_type ?? "State",
		destination_value: line?.destination_value ?? "",
		equipment_type: line?.equipment_type ?? "",
		mode: line?.mode ?? mode,
		rate_unit: line?.rate_unit ?? "Flat",
		base_rate: line ? String(line.base_rate) : "",
		min_charge: line && hasMinCharge(line.rate_unit) && line.min_charge ? String(line.min_charge) : "",
	}
}

/** Why the line can't be previewed yet, per field; empty when it can (the server checks again). */
export function lineErrors(d: LineDraft): Partial<Record<keyof LineDraft, string>> {
	const out: Partial<Record<keyof LineDraft, string>> = {}
	const origin = endError(d.origin_type, d.origin_value)
	if (origin) out.origin_value = origin
	const destination = endError(d.destination_type, d.destination_value)
	if (destination) out.destination_value = destination
	if (!d.equipment_type) out.equipment_type = __("Required")
	if (!d.mode) out.mode = __("Required")
	const rate = parseRate(d.base_rate)
	if (rate === null || rate <= 0) out.base_rate = __("A rate above 0")
	if (hasMinCharge(d.rate_unit) && d.min_charge.trim() && parseRate(d.min_charge) === null)
		out.min_charge = __("A number, or empty")
	return out
}

/** The values for `vecto.api.rate_sheet.save_line`. */
export function lineValues(d: LineDraft): Record<string, unknown> {
	return {
		origin_type: d.origin_type,
		origin_value: cleanEnd(d.origin_type, d.origin_value),
		destination_type: d.destination_type,
		destination_value: cleanEnd(d.destination_type, d.destination_value),
		equipment_type: d.equipment_type,
		mode: d.mode,
		base_rate: parseRate(d.base_rate) ?? 0,
		rate_unit: d.rate_unit,
		min_charge: hasMinCharge(d.rate_unit) ? (parseRate(d.min_charge) ?? 0) : 0,
	}
}

/** "Rate per Mile ($)", "Rate per CWT ($)", "Flat Rate ($)" (board 233). */
export function rateLabel(unit: string, currency: string | null): string {
	const symbol = currencySymbol(currency)
	if (unit === "Per Mile") return __("Rate per Mile ({0})", [symbol])
	if (unit === "Per CWT") return __("Rate per CWT ({0})", [symbol])
	return __("Flat Rate ({0})", [symbol])
}

export function currencySymbol(currency: string | null): string {
	if (!currency) return ""
	try {
		const part = new Intl.NumberFormat("en-US", {
			style: "currency",
			currency,
			currencyDisplay: "narrowSymbol",
		})
			.formatToParts(0)
			.find((p) => p.type === "currency")
		return part?.value ?? currency
	} catch {
		return currency
	}
}

// --- Test a Lane (board 68) ------------------------------------------------------------------------------------------

export type LaneEnd = { zip: string; state: string }

/** The test's arguments; null until both ends have a valid zip or state and equipment is chosen. */
export function laneArgs(
	sheet: string,
	origin: LaneEnd,
	destination: LaneEnd,
	equipment: string,
	mode: string,
	miles: string,
	weight: string,
): Record<string, unknown> | null {
	const end = (e: LaneEnd, prefix: string) => {
		const zip = e.zip.trim()
		const state = e.state.trim().toUpperCase()
		if (zip && !/^\d{5}$/.test(zip)) return null
		if (state && !/^[A-Z]{2}$/.test(state)) return null
		if (!zip && !state) return null
		return { [`${prefix}_zip`]: zip || undefined, [`${prefix}_state`]: state || undefined }
	}
	const o = end(origin, "origin")
	const d = end(destination, "destination")
	if (!o || !d || !equipment) return null
	const args: Record<string, unknown> = { name: sheet, ...o, ...d, equipment_type: equipment, mode }
	const m = parseRate(miles)
	if (m !== null && m > 0) args.miles = m
	const w = parseRate(weight)
	if (w !== null && w > 0) args.weight = w
	return args
}

export function stepTitle(step: LaneStep): string {
	return { Zip: __("Zip line"), State: __("State line"), Zone: __("Zone line") }[step.level]
}

/** "No line for 75247 → 30308", "Matched TX → GA", "Not checked" (board 68). */
export function stepText(step: LaneStep): string {
	if (step.state === "matched") return __("Matched {0}", [step.lane])
	if (step.state === "not_used") return __("Matched {0}; a more specific line wins", [step.lane])
	if (step.state === "no_line") return step.lane ? __("No line for {0}", [step.lane]) : __("No line")
	return __("Not checked")
}

/** Why there is no price: the server's reason, or what is still needed. */
export function needsText(needs: LaneTest["needs"]): string | null {
	if (needs === "miles") return __("Enter the lane's miles: this line prices per mile.")
	if (needs === "weight") return __("Enter the weight: this line prices per CWT.")
	if (needs === "equipment") return __("Pick the equipment.")
	if (needs === "quantity") return __("The amount comes out at 0: check the miles or weight.")
	return null
}

// --- Import Lines (boards 237, 238) -----------------------------------------------------------------------------------

export type ImportRow = {
	row: number
	kind: "new" | "update" | "same" | "error"
	line_idx: number | null
	old_rate: number | null
	error: string | null
	origin_type: string | null
	origin_value: string | null
	destination_type: string | null
	destination_value: string | null
	equipment_type: string | null
	mode: string | null
	// A row refused for an error keeps the file's own text, which may not be a number.
	base_rate: number | string | null
	rate_unit: string | null
	min_charge: number | string | null
}
export type ImportResult = {
	ok: boolean
	rows?: ImportRow[]
	counts?: { new: number; update: number; same: number; error: number }
	removed?: { idx: number; lane: string; base_rate: number; rate_unit: string }[]
	columns?: Record<string, string> // field → the header it matched
	notes?: string[]
	errors: { code: string; message: string; hint?: string | null }[]
	[key: string]: unknown
}

/** "Updates line 1: $2,100.00 → $2,150.00", "Same as line 2", "New line", or the row's error (board 237). */
/** An import row's amount: a number as money, the file's own text as it was, nothing as a dash. */
export function rowAmount(value: number | string | null | undefined, currency: string | null): string {
	if (value === null || value === undefined || value === "") return "—"
	return typeof value === "number" ? formatAmount(value, currency) : value
}

export function importResultText(r: ImportRow, currency: string | null): string {
	if (r.kind === "error") return r.error || __("Error")
	if (r.kind === "same") return __("Same as line {0}", [r.line_idx ?? "?"])
	if (r.kind === "update")
		return __("Updates line {0}: {1} → {2}", [
			r.line_idx ?? "?",
			formatAmount(r.old_rate, currency),
			rowAmount(r.base_rate, currency),
		])
	return __("New line")
}

export function importTone(kind: ImportRow["kind"]): Tone {
	return { new: "success", update: "info", same: "neutral", error: "danger" }[kind] as Tone
}

/** What the import writes: new and changed lines (same rows change nothing). */
export function importCount(counts: ImportResult["counts"]): number {
	return counts ? counts.new + counts.update : 0
}

/** "Import 35 Lines", "Import 35 Lines, Skip 3" (board 238). */
export function importLabel(counts: ImportResult["counts"]): string {
	const n = importCount(counts)
	const lines = n === 1 ? __("Import 1 Line") : __("Import {0} Lines", [n])
	return counts?.error ? __("{0}, Skip {1}", [lines, counts.error]) : lines
}

const CSV_HEAD = [
	"Row",
	"Origin Type",
	"Origin",
	"Destination Type",
	"Destination",
	"Equipment",
	"Mode",
	"Base Rate",
	"Unit",
	"Min Charge",
	"Error",
]

// A cell a spreadsheet would run as a formula starts with a quote, so opening the file can't run anything.
function cell(value: unknown): string {
	let text = value === null || value === undefined ? "" : String(value)
	if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`
	return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

/** The rows with an error, with the error in a new column (board 238's Download Rows With Errors). */
export function errorRowsCsv(rows: ImportRow[]): string {
	const lines = rows
		.filter((r) => r.kind === "error")
		.map((r) =>
			[
				r.row,
				r.origin_type,
				r.origin_value,
				r.destination_type,
				r.destination_value,
				r.equipment_type,
				r.mode,
				r.base_rate,
				r.rate_unit,
				r.min_charge,
				r.error,
			]
				.map(cell)
				.join(","),
		)
	return [CSV_HEAD.map(cell).join(","), ...lines].join("\r\n")
}

/** The import template: the columns Import Lines reads, with one example row. */
export function templateCsv(): string {
	return [
		CSV_HEAD.slice(1, -1).join(","),
		["Zip", "75247", "State", "GA", "Dry Van", "FTL", "2000", "Flat", ""].join(","),
	].join("\r\n")
}

// --- Fuel Surcharge (board 69) ------------------------------------------------------------------------------------

export type FuelRow = {
	idx: number
	diesel_price_low: number
	diesel_price_high: number
	surcharge_rate: number
	current: boolean
}
export type FuelData = {
	table: {
		name: string
		table_name: string
		effective_date: string | null
		is_active: number
		modified: string
		rows: FuelRow[]
	} | null
	tables: { name: string; table_name: string; is_active: number; modified: string }[]
	fuel: {
		table_name: string | null
		price: number | null
		price_date: string | null
		source: string | null
		percent: number | null
		reason: string | null
	}
	prices: { price_date: string; price: number; source: string | null }[]
	next_update: string | null
	loads_using: number
	can_edit: boolean
	can_enter_price: boolean
}

export type BandDraft = { low: string; high: string; rate: string }

/** "$3.71 / gal": diesel prices keep three decimals when they have them. */
export function dieselText(price: number | null | undefined): string {
	if (price === null || price === undefined) return "—"
	const digits = Math.round(price * 1000) % 10 ? 3 : 2
	return `$${price.toFixed(digits)}`
}

/** "16%", "13.5%". */
export function percentText(value: number | null | undefined): string {
	if (value === null || value === undefined) return "—"
	return `${Number(value.toFixed(2))}%`
}

/** Bands as numbers, or the first problem (the server checks overlaps again). */
export function bandRows(bands: BandDraft[]): {
	rows: { diesel_price_low: number; diesel_price_high: number; surcharge_rate: number }[]
	error: string | null
} {
	const rows = []
	for (const [i, b] of bands.entries()) {
		const low = parseRate(b.low)
		const high = parseRate(b.high)
		const rate = parseRate(b.rate)
		if (low === null || high === null || rate === null)
			return { rows: [], error: __("Row {0}: enter the diesel from, to and surcharge.", [i + 1]) }
		if (high < low) return { rows: [], error: __("Row {0}: Diesel To is below Diesel From.", [i + 1]) }
		rows.push({ diesel_price_low: low, diesel_price_high: high, surcharge_rate: rate })
	}
	const sorted = [...rows].sort((a, b) => a.diesel_price_low - b.diesel_price_low)
	for (let i = 1; i < sorted.length; i++)
		if (sorted[i].diesel_price_low <= sorted[i - 1].diesel_price_high)
			return { rows: [], error: __("Two rows overlap: each diesel price falls in one row.") }
	return { rows: sorted, error: null }
}

/** Bar heights (0–1) for the last weeks' diesel prices, oldest first (board 69). */
export function priceBars(prices: FuelData["prices"]): { date: string; price: number; height: number }[] {
	const list = [...prices].sort((a, b) => a.price_date.localeCompare(b.price_date))
	if (!list.length) return []
	const max = Math.max(...list.map((p) => p.price))
	const min = Math.min(...list.map((p) => p.price))
	// From 40% for the lowest week to 100% for the highest, so small weekly moves still show.
	return list.map((p) => ({
		date: p.price_date,
		price: p.price,
		height: max === min ? 1 : 0.4 + (0.6 * (p.price - min)) / (max - min),
	}))
}
