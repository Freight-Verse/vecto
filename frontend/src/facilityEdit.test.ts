import { describe, expect, it } from "vitest"
import { facilityChanges, facilityDraft, hoursPayload } from "./facilityEdit"
import type { FacilityDetail } from "@/types"

const facility = {
	name: "f1",
	location_name: "Acme DC",
	customer: "s1",
	customer_title: "Acme Retail",
	time_zone: "America/Chicago",
	latitude: 32.81,
	longitude: -96.88,
	hours: [
		{
			name: "h1",
			day: "Monday",
			receiving_from: "06:00",
			receiving_to: "18:00",
			shipping_from: null,
			shipping_to: null,
		},
	],
	contacts: [{ name: "c1", contact_name: "Dock office", role: null, phone: null, email: null }],
} as unknown as FacilityDetail

describe("facility draft", () => {
	it("has seven days and no changes when nothing was edited", () => {
		const d = facilityDraft(facility)
		expect(d.hours.map((h) => h.day)).toHaveLength(7)
		expect(d.fields.shipper).toBe("s1")
		expect(facilityChanges(facilityDraft(facility), d)).toEqual({})
	})
	it("sends open days only, keeping stored rows", () => {
		const original = facilityDraft(facility)
		const d = facilityDraft(facility)
		d.hours[0].receiving_to = "17:00"
		d.hours[2] = { ...d.hours[2], receiving_from: "07:00", receiving_to: "15:00" }
		d.fields.longitude = -96.9
		expect(facilityChanges(original, d)).toEqual({
			longitude: -96.9,
			hours: [
				{
					name: "h1",
					day: "Monday",
					receiving_from: "06:00",
					receiving_to: "17:00",
					shipping_from: null,
					shipping_to: null,
				},
				{
					day: "Wednesday",
					receiving_from: "07:00",
					receiving_to: "15:00",
					shipping_from: null,
					shipping_to: null,
				},
			],
		})
	})
	it("closing every day sends an empty list", () => {
		const d = facilityDraft(facility)
		d.hours[0].receiving_from = null
		d.hours[0].receiving_to = null
		expect(hoursPayload(d.hours)).toEqual([])
		expect(facilityChanges(facilityDraft(facility), d).hours).toEqual([])
	})
})
