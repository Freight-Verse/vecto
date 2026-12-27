import { describe, expect, it } from "vitest"
import { toCsv } from "./csv"

describe("toCsv", () => {
	it("writes a header and quotes commas, quotes and newlines", () => {
		const cols = [
			{ label: "Load Number", value: (r: { n: string; c: string | null }) => r.n },
			{ label: "Customer", value: (r: { n: string; c: string | null }) => r.c },
		]
		expect(
			toCsv(cols, [
				{ n: "L-1", c: 'Acme, "Retail"' },
				{ n: "L-2", c: null },
			]),
		).toBe('Load Number,Customer\r\nL-1,"Acme, ""Retail"""\r\nL-2,\r\n')
	})

	it("opens a cell that would run as a formula as text; amounts stay numbers", () => {
		const cols = [{ label: "V", value: (r: { v: unknown }) => r.v }]
		const out = (v: unknown) => toCsv(cols, [{ v }]).split("\r\n")[1]
		expect(out("=1+1")).toBe("'=1+1")
		expect(out("  @SUM(A1)")).toBe("'  @SUM(A1)")
		expect(out("\t=cmd")).toBe("'\t=cmd")
		expect(out("-2+3+cmd|' /C calc'!A0")).toBe("'-2+3+cmd|' /C calc'!A0")
		expect(out("+cmd")).toBe("'+cmd")
		expect(out("-$71.00")).toBe("-$71.00")
		expect(out("+CA$20")).toBe("+CA$20")
		expect(out("-12.5%")).toBe("-12.5%")
		expect(out(-71)).toBe("-71")
		expect(out("Acme")).toBe("Acme")
	})
})
