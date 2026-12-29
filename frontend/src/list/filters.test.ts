import { describe, expect, it } from "vitest"
import { dateRange, fieldChoices, isComplete, valueLabel, type Condition, type FilterField } from "./filters"
import { loadSearchArgs } from "@/modules/loads"

describe("filters", () => {
	it("computes week presets from Monday", () => {
		const wed = new Date(2026, 11, 16)
		expect(dateRange("Today", wed)).toEqual({ from: "2026-12-16", to: "2026-12-16" })
		expect(dateRange("This Week", wed)).toEqual({ from: "2026-12-14", to: "2026-12-20" })
		expect(dateRange("Next Week", new Date(2026, 11, 20))).toEqual({ from: "2026-12-21", to: "2026-12-27" })
		expect(dateRange("Someday", wed)).toBeNull()
	})

	it("labels and completes conditions", () => {
		expect(isComplete({ field: "status_category", op: "Is", value: [] })).toBe(false)
		expect(valueLabel({ field: "customer", op: "Is", value: "uuid", label: "Acme Retail" })).toBe(
			"Acme Retail",
		)
		expect(valueLabel({ field: "status_category", op: "Is", value: ["Draft", "Planning"] })).toBe(
			"Draft, Planning",
		)
	})

	it("turns load conditions into search arguments", () => {
		const today = new Date(2026, 11, 16)
		expect(
			loadSearchArgs(
				[
					{ field: "status_category", op: "Is Not", value: ["Closed", "Cancelled"] },
					{ field: "customer", op: "Is Not", value: "c1", label: "Acme" },
					{ field: "carrier", op: "Is", value: "Unassigned" },
					{ field: "pickup", op: "Is", value: "This Week" },
					{ field: "equipment", op: "Is", value: "Reefer" },
					{ field: "load_type", op: "Is", value: "FTL" },
					{ field: "customer", op: "Is", value: "" }, // incomplete: ignored
				],
				today,
			),
		).toEqual({
			status_category_not: ["Closed", "Cancelled"],
			shipper_not: ["c1"],
			carrier_assigned: false,
			pickup_from: "2026-12-14",
			pickup_to: "2026-12-20",
			equipment_type: "Reefer",
			load_type: "FTL",
		})
		expect(loadSearchArgs([{ field: "carrier", op: "Is", value: "car-9", label: "Ridgeline" }])).toEqual({
			carrier: "car-9",
		})
		expect(loadSearchArgs([{ field: "status_category", op: "Is", value: ["Draft"] }])).toEqual({
			status_category: ["Draft"],
		})
	})
})

describe("fieldChoices", () => {
	const only: FilterField[] = [
		{ key: "carrier", label: "Carrier", ops: ["Is"], input: { kind: "text" } },
		{ key: "notes", label: "Notes", ops: ["Is", "Is Not"], input: { kind: "text" } },
	]
	it("offers an Is-only field once; other rows keep theirs", () => {
		const rows: Condition[] = [{ field: "carrier", op: "Is", value: "a" }]
		expect(fieldChoices(only, rows, -1).map((f) => f.key)).toEqual(["notes"])
		expect(fieldChoices(only, rows, 0).map((f) => f.key)).toEqual(["carrier", "notes"])
	})
})
