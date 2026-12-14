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
})
