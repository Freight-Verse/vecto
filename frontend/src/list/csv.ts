// Export Selected (brief 0012, canvas board 09): the visible columns of the chosen rows as CSV, as shown on screen.

// A spreadsheet runs a cell that starts with = + - @ (or a tab or return), even after spaces or control characters:
// such text gets a leading apostrophe, so it opens as text. A plain amount ("-$71.00", "+CA$20", "-12.5%") stays as is.
const FORMULA = /^[\s\x00-\x1f]*[=+\-@\t\r]/
const AMOUNT = /^[+-]?[A-Z]{0,3}[$€£¥₹]?\s?[\d.,]+%?$/

function cell(value: unknown): string {
	let text = value === null || value === undefined ? "" : String(value)
	if (typeof value === "string" && FORMULA.test(text) && !AMOUNT.test(text)) text = `'${text}`
	return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

export function toCsv<Row>(columns: { label: string; value: (row: Row) => unknown }[], rows: Row[]): string {
	const lines = [columns.map((c) => cell(c.label)).join(",")]
	for (const row of rows) lines.push(columns.map((c) => cell(c.value(row))).join(","))
	return lines.join("\r\n") + "\r\n"
}

/** Hand the CSV to the browser as a file. A BOM keeps Excel reading UTF-8 (₹, é…) correctly. */
export function downloadCsv(filename: string, csv: string) {
	const url = URL.createObjectURL(new Blob(["﻿", csv], { type: "text/csv;charset=utf-8" }))
	const a = Object.assign(document.createElement("a"), { href: url, download: filename })
	a.click()
	URL.revokeObjectURL(url)
}
