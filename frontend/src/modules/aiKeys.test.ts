import { describe, expect, it } from "vitest"
import { firstOn, ownModelNote, turnedOn, unavailableNote } from "./aiKeys"
import { personalChanges } from "./aiModels"

describe("My AI Models (board 132)", () => {
	it("turns on at first only the models the company doesn't give", () => {
		const listed = [
			{ model_id: "a", title: "A", company: true },
			{ model_id: "b", title: "B", company: false },
		]
		expect([...firstOn(listed)]).toEqual(["b"])
		expect(turnedOn(listed, new Set(["b", "a"]))).toEqual(["a", "b"])
	})

	it("says what each switch means", () => {
		expect(ownModelNote({ enabled: true, company: true })).toBe("Shows in My Models")
		expect(ownModelNote({ enabled: false, company: true })).toBe(
			"Hidden: your company already gives you this one",
		)
		expect(ownModelNote({ enabled: false, company: false })).toBe("Hidden")
	})

	it("names the roles the other company models need", () => {
		expect(unavailableNote([])).toBe("")
		expect(unavailableNote([{ roles: ["Ops"] }, { roles: ["Ops"] }])).toBe(
			"2 more company models need the Ops role.",
		)
	})
})

describe("Personal Keys (board 125)", () => {
	const saved = {
		on: false,
		roles: ["Dispatcher"],
		on_failure: "Show the Problem",
		on_failure_options: [],
		people: 0,
	}

	it("sends only what changed", () => {
		expect(
			personalChanges(saved, { on: false, roles: ["Dispatcher"], on_failure: "Show the Problem" }),
		).toEqual({})
		expect(
			personalChanges(saved, { on: true, roles: ["Dispatcher", "Sales"], on_failure: "Show the Problem" }),
		).toEqual({
			on: 1,
			roles: ["Dispatcher", "Sales"],
		})
	})
})
