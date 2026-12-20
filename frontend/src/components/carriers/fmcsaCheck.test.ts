import { describe, expect, it } from "vitest"
import { changesText, checkValue, eventLine, lookupQuery, matchValues, phoneWithCountry } from "./fmcsaCheck"
import type { RegistryCheckRow } from "@/types"

const row = (extra: Partial<RegistryCheckRow>): RegistryCheckRow => ({
	snapshot: "s",
	checked_at: "2026-12-19 07:00:00",
	checked_by: null,
	checked_by_title: null,
	result: "Found",
	source: "FMCSA",
	reused_until: null,
	error_message: null,
	changes: [],
	event: null,
	...extra,
})

describe("fmcsaCheck", () => {
	it("reads USDOT unless the number starts with MC", () => {
		expect(lookupQuery(" 2894410 ")).toEqual({ id_type: "dot", value: "2894410" })
		expect(lookupQuery("MC-731552")).toEqual({ id_type: "mc", value: "MC-731552" })
		expect(lookupQuery("mc731552")?.id_type).toBe("mc")
		expect(lookupQuery("  ")).toBeNull()
	})

	it("adds the US country code to a 10-digit phone and keeps anything else", () => {
		expect(phoneWithCountry("(217) 555-0100")).toBe("+1-217-555-0100")
		expect(phoneWithCountry("1 217 555 0100")).toBe("+1-217-555-0100")
		expect(phoneWithCountry("555-0100")).toBe("555-0100")
		expect(phoneWithCountry(null)).toBeNull()
	})

	it("fills New Carrier from a match", () => {
		const values = matchValues({
			dot_number: "99000001",
			mc_number: "9900001",
			legal_name: "Legal LLC",
			dba_name: "Trade Name",
			phone: null,
			address_line_1: "1 Road",
			city: "Tulsa",
			state: "OK",
			zip_code: "74103",
			allowed_to_operate: true,
			authority_status: "Active",
			safety_rating: "Not Rated",
			out_of_service: false,
			existing_carrier: null,
		})
		expect(values).toMatchObject({
			carrier_name: "Legal LLC",
			mc_number: "MC-9900001",
			dot_number: "99000001",
		})
	})

	it("says what each check changed", () => {
		expect(changesText(row({ changes: null }))).toBe("First check")
		expect(changesText(row({}))).toBe("No changes")
		expect(
			changesText(row({ changes: [{ field: "safety_rating", from: "Satisfactory", to: "Conditional" }] })),
		).toBe("Safety Rating: Satisfactory → Conditional")
		expect(changesText(row({ result: "Not Found" }))).toBe("No carrier with this number")
		expect(
			changesText(row({ result: "Error", error_message: "FMCSA refused the request (403)." })),
		).toContain("403")
		expect(checkValue("out_of_service", 1)).toBe("Yes")
		expect(checkValue("authority_status", null)).toBe("—")
	})
})

describe("eventLine", () => {
	it("is null for a check that changed no compliance", () => {
		expect(eventLine(row({}))).toBeNull()
	})
	it("reads the event's message and state change, in the new state's colour", () => {
		const event = {
			name: "e1",
			carrier: "c1",
			region: "US",
			checked_at: "2026-12-20 00:30:00",
			kinds: ["out_of_service"],
			changes: [],
			state_before: "compliant" as const,
			state_after: "blocked" as const,
			message: "FMCSA placed it out of service",
			notified_count: 3,
			snapshot: "s",
		}
		expect(eventLine(row({ event }))).toEqual({
			message: "FMCSA placed it out of service",
			states: "Compliant → Blocked",
			tone: "danger",
		})
		// Recorded before brief 0030 renamed Expiring: reads as Warning, never breaks the history
		const old = { ...event, state_before: "expiring", state_after: "compliant" } as unknown as typeof event
		expect(eventLine(row({ event: old }))?.states).toBe("Warning → Compliant")
		const odd = { ...event, state_after: "unknown" } as unknown as typeof event
		expect(eventLine(row({ event: odd }))).toEqual({ message: event.message, states: "", tone: "neutral" })
	})
})
