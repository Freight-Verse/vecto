import { describe, expect, it } from "vitest"
import { pageTotalsText } from "./loads"
import type { LoadRow } from "@/types"

const row = (currency: string | null, total_sell: number, margin: number) =>
	({ currency, total_sell, margin }) as unknown as LoadRow

describe("Loads page totals", () => {
	it("adds up each currency in its own, never one sum in the site currency", () => {
		expect(pageTotalsText([row("USD", 1000, 150), row("EUR", 900, 100)], "USD")).toBe(
			"Page totals · Revenue $1,000 · €900 · Margin $150 · €100",
		)
	})
	it("a page of EUR loads is in EUR on a USD site", () => {
		expect(pageTotalsText([row("EUR", 900, 100), row("EUR", 100, 10)], "USD")).toBe(
			"Page totals · Revenue €1,000 · Margin €110",
		)
	})
	it("a row without a currency counts in the site's", () => {
		expect(pageTotalsText([row(null, 500, 50), row("USD", 500, 50)], "USD")).toBe(
			"Page totals · Revenue $1,000 · Margin $100",
		)
	})
})
