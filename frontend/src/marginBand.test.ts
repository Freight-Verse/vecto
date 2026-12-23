// @vitest-environment happy-dom
// Margin bands and counter history (brief 0033 part 2, boards 202–203).
import { describe, expect, it } from "vitest"
import { mount } from "@vue/test-utils"
import { BANDS, counterLines, marginText, type TenderCounter } from "./marginBand"
import MarginBandPill from "./components/loads/MarginBandPill.vue"

const money = (v: number) => `$${v.toLocaleString("en-US")}`
const time = (v: string) => v.slice(11, 16)

describe("marginText", () => {
	it("shows the amount and percent, or a dash", () => {
		expect(marginText(300, 13.04, money)).toBe("$300 · 13.0%")
		expect(marginText(300, null, money)).toBe("$300")
		expect(marginText(null, 10, money)).toBe("—")
	})
})

describe("counterLines", () => {
	const row = (rate: number, side: "Carrier" | "Us", at: string, extra: Partial<TenderCounter> = {}) =>
		({
			rate,
			side,
			countered_at: `2026-12-23 ${at}:00`,
			countered_by: "rhea@example.com",
			notes: null,
			...extra,
		}) as TenderCounter

	it("words the history newest first, with the original offer last", () => {
		const lines = counterLines(
			[
				row(1950, "Us", "09:50", { is_offer: true }),
				row(2100, "Carrier", "10:15", { notes: "Fuel up" }),
				row(2000, "Us", "10:42", { countered_by_title: "Rhea K." }),
			],
			money,
			time,
		)
		expect(lines).toEqual([
			"We countered $2,000 · Rhea K. · 10:42",
			"Carrier countered $2,100 · 10:15 · “Fuel up”",
			"Offered $1,950 · 09:50",
		])
	})

	it("labels a first counter by its side when the tender had no offer", () => {
		expect(counterLines([row(1800, "Carrier", "11:00", { notes: "Asked by phone" })], money, time)).toEqual([
			"Carrier countered $1,800 · 11:00 · “Asked by phone”",
		])
	})
})

describe("MarginBandPill", () => {
	it("shows the band's word, and nothing without a band", () => {
		expect(mount(MarginBandPill, { props: { band: "low" } }).text()).toBe(BANDS.low.label)
		expect(mount(MarginBandPill, { props: { band: "good" } }).classes()).toContain("bg-vecto-success-tint")
		expect(mount(MarginBandPill, { props: { band: null } }).html()).toBe("<!--v-if-->")
	})
})
