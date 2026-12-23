// Dispatch Board helpers (brief 0036).
import { describe, expect, it } from "vitest"
import {
	dayLabel,
	dueSoon,
	dueText,
	laneMeta,
	LEGEND,
	matchFacts,
	postFacts,
	postPlace,
	STATES,
} from "./dispatch"
import type { CapacityPost, NeedsCarrier } from "./dispatch"

describe("dispatch helpers", () => {
	it("says how soon a pickup is, in the board's words", () => {
		expect(dueText(null)).toBe("")
		expect(dueText(-5)).toBe("Overdue")
		expect(dueText(25)).toBe("in 25 min")
		expect(dueText(19 * 60 + 10)).toBe("in 19 h")
		expect(dueText(25 * 60)).toBe("in 1 d 1 h")
		expect(dueText(48 * 60)).toBe("in 2 d")
		expect([dueSoon(23 * 60), dueSoon(24 * 60), dueSoon(null)]).toEqual([true, false, false])
	})

	it("names today's tab, then the weekday and date", () => {
		expect(dayLabel("2026-12-23", "2026-12-23")).toMatch(/^Today · \S+ 23$/)
		expect(dayLabel("2026-12-24", "2026-12-23")).toMatch(/^\S+ 24$/)
	})

	it("keeps the legend in the board's order, each with a tone", () => {
		expect(LEGEND).toEqual(["no_carrier", "tender_pending", "covered", "dispatched", "problem"])
		expect(STATES.problem.tone).toBe("danger")
	})

	it("builds the row's lines from what's known", () => {
		const row = { shipper_title: "Acme Retail", equipment_type: "Dry Van", miles: 781.4 } as NeedsCarrier
		expect(laneMeta(row)).toBe("Acme Retail · Dry Van · 781 mi")
		expect(laneMeta({ ...row, miles: null, shipper_title: null })).toBe("Dry Van")
		const match = {
			carrier: "c",
			carrier_title: "Ridgeline",
			compliance: "compliant" as const,
			compliance_reasons: [],
			lane_loads: 23,
			on_time_pct: 96.2,
			offer: 1850,
		}
		expect(matchFacts(match)).toBe("96% on time · 23 loads on this lane · Compliant")
		expect(
			matchFacts({ ...match, compliance: "review", compliance_reasons: ["Insurance expires in 9 days"] }),
		).toBe("Insurance expires in 9 days")
	})

	it("describes a truck post", () => {
		const post = {
			empty_city: "Dallas",
			empty_state: "TX",
			equipment_type: "Dry Van",
			trucks: 2,
		} as CapacityPost
		expect(postPlace(post)).toBe("Empty in Dallas, TX")
		expect(postPlace({ ...post, empty_city: null })).toBe("Empty in TX")
		expect(postFacts(post, "Mon 06:00")).toBe("Dry Van · free Mon 06:00 · 2 trucks")
		expect(postFacts({ ...post, trucks: 1, equipment_type: null }, "now")).toBe("free now")
	})
})
