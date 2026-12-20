import { describe, expect, it } from "vitest"
import {
	CARRIER_FILTER_FIELDS,
	COMPLIANCE,
	carrierColumns,
	carrierSearchArgs,
	upgradeCarrierFilter,
} from "./carriers"
import { draftChanges, draftOf, emptyRow } from "@/recordDraft"
import type { CarrierRow } from "@/types"

const row: CarrierRow = {
	name: "c1",
	carrier_name: "Coastline Carriers",
	status: "Active",
	mc_number: "MC 123",
	dot_number: "456",
	compliance: "review",
	compliance_reasons: ["W-9 isn't on file."],
	insurance_expiry: "2027-01-05",
	equipment: ["Reefer", "Dry Van"],
	home_base: "Savannah, GA",
	city: "Savannah",
	state: "GA",
	top_lane: "Joliet → Phoenix",
	loads_90d: 5,
	on_time_pct: null,
	contact_name: "Coastline Dispatch",
	phone: "+1 312 555 0132",
	last_compliance_check: null,
	url: "",
}

describe("last FMCSA check (brief 0027)", () => {
	it("is a sortable column that reads Never until a check", () => {
		const col = carrierColumns().find((c) => c.key === "vecto.carrier.list.last_check")!
		expect(col.sortField).toBe("last_compliance_check")
		expect(col.value(row)).toBe("Never")
		expect(col.value({ ...row, last_compliance_check: "2026-12-14 08:47:00" })).toContain("2026")
	})

	it("filters by never or out of date", () => {
		const field = CARRIER_FILTER_FIELDS.find((f) => f.key === "last_check")!
		expect(field.input).toMatchObject({ options: ["never", "stale"] })
		expect(carrierSearchArgs([{ field: "last_check", op: "Is", value: "stale" }])).toEqual({
			last_check: "stale",
		})
	})
})

describe("carrier columns", () => {
	it("have stable namespaced IDs in the board 15 order", () => {
		const cols = carrierColumns()
		expect(cols.every((c) => c.key.startsWith("vecto.carrier.list."))).toBe(true)
		expect(cols.slice(0, 5).map((c) => c.label)).toEqual([
			"Carrier Name",
			"MC Number",
			"USDOT",
			"Compliance",
			"Insurance Expiry",
		])
	})

	it("show compliance with its tone and reasons, equipment as a list, and no on-time until actuals", () => {
		const cols = Object.fromEntries(carrierColumns().map((c) => [c.key.split(".").pop(), c]))
		expect(cols.compliance.value(row)).toBe("Review")
		expect(cols.compliance.tone?.(row)).toBe("warning")
		expect(cols.compliance.title?.(row)).toBe("W-9 isn't on file.")
		expect(cols.equipment.value(row)).toBe("Reefer, Dry Van")
		expect(cols.on_time.value(row)).toBeNull()
		expect(COMPLIANCE.blocked.tone).toBe("danger")
		expect(COMPLIANCE.warning.tone).toBe("warning")
	})
})

describe("upgradeCarrierFilter", () => {
	it("turns a saved Expiring filter into Warning and leaves others alone", () => {
		expect(upgradeCarrierFilter({ field: "compliance", op: "Is", value: ["expiring", "review"] })).toEqual({
			field: "compliance",
			op: "Is",
			value: ["warning", "review"],
		})
		expect(
			upgradeCarrierFilter({ field: "compliance", op: "Is Not", value: ["expiring", "warning"] }).value,
		).toEqual(["warning"])
		const other = { field: "insurance", op: "Is" as const, value: "within_30" }
		expect(upgradeCarrierFilter(other)).toBe(other)
	})
})

describe("carrierSearchArgs", () => {
	it("passes keys, Is Not as the other states (none left: an empty list), and the other filters", () => {
		expect(carrierSearchArgs([{ field: "compliance", op: "Is Not", value: ["blocked"] }])).toEqual({
			compliance: ["compliant", "warning", "review"],
		})
		expect(
			carrierSearchArgs([
				{ field: "compliance", op: "Is Not", value: ["compliant", "warning", "review", "blocked"] },
			]),
		).toEqual({ compliance: [] })
		expect(
			carrierSearchArgs([
				{ field: "equipment", op: "Is", value: "Reefer" },
				{ field: "home_base", op: "Is", value: "Savannah" },
				{ field: "insurance", op: "Is", value: "within_30" },
			]),
		).toEqual({ equipment_type: "Reefer", home_base: "Savannah", insurance: "within_30" })
	})

	it("saves keys and shows labels for compliance and insurance", () => {
		const insurance = CARRIER_FILTER_FIELDS.find((f) => f.key === "insurance")?.input
		expect(insurance).toMatchObject({ kind: "select", options: ["expired", "within_30", "next_90"] })
		expect(insurance && "labels" in insurance && insurance.labels?.within_30).toBe("Within 30 Days")
	})
})

describe("recordDraft", () => {
	const shape = { fields: ["city", "units_total"], tables: { equipment_types: ["equipment_type", "units"] } }
	const record = {
		city: "Savannah",
		units_total: 4,
		equipment_types: [{ name: "e1", equipment_type: "Reefer", units: 4 }],
	}

	it("sends changed fields and a table's full list when any row changed", () => {
		const original = draftOf(record, shape)
		const draft = draftOf(record, shape)
		expect(draftChanges(original, draft, shape)).toEqual({})
		draft.fields.units_total = "4" // the same number typed back is no change
		expect(draftChanges(original, draft, shape)).toEqual({})
		draft.fields.city = "Macon"
		draft.tables.equipment_types.push({
			...emptyRow(shape.tables.equipment_types),
			equipment_type: "Flatbed",
		})
		expect(draftChanges(original, draft, shape)).toEqual({
			city: "Macon",
			equipment_types: [
				{ name: "e1", equipment_type: "Reefer", units: 4 },
				{ equipment_type: "Flatbed", units: null },
			],
		})
	})
})
