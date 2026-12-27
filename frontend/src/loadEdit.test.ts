import { describe, expect, it } from "vitest"
import {
	changesBetween,
	mergeStops,
	newStop,
	refreshedInputs,
	withEdits,
	type Draft,
	type DraftStop,
} from "./loadEdit"

const stop = (name: string, over: Partial<DraftStop> = {}): DraftStop => ({
	...newStop("Pickup"),
	name,
	key: name,
	...over,
})
const names = (stops: DraftStop[]) => stops.map((s) => s.name ?? `new:${s.contact_name}`)

describe("mergeStops: unsaved stop edits after a refresh", () => {
	const original = [stop("S1"), stop("S2")]

	it("keeps a stop someone else added while this user edited another", () => {
		const kept = [stop("S1", { contact_name: "Alice" }), stop("S2")]
		const fresh = [stop("S1"), stop("S2"), stop("S3")]
		const out = mergeStops(original, kept, fresh)
		expect(names(out)).toEqual(["S1", "S2", "S3"])
		expect(out[0].contact_name).toBe("Alice")
	})

	it("applies only the fields this user changed, keeping others' changes to the same stop", () => {
		const kept = [stop("S1", { contact_name: "Alice" }), stop("S2")]
		const fresh = [stop("S1", { contact_phone: "555" }), stop("S2")]
		const out = mergeStops(original, kept, fresh)
		expect([out[0].contact_name, out[0].contact_phone]).toEqual(["Alice", "555"])
	})

	it("a window edited here keeps its own facility, not one someone else picked in another zone", () => {
		const kept = [stop("S1", { window_start: "2026-12-29 08:00" }), stop("S2")]
		const fresh = [stop("S1", { location: "F-LA", contact_phone: "555" }), stop("S2")]
		const out = mergeStops(original, kept, fresh)
		expect([out[0].location, out[0].window_start, out[0].contact_phone]).toEqual([
			null,
			"2026-12-29 08:00",
			"555",
		])
	})

	it("a stop this user removed stays removed; their new stop keeps its place", () => {
		const added = { ...newStop("Delivery"), contact_name: "New" }
		const kept = [added, stop("S2")]
		const fresh = [stop("S1"), stop("S2"), stop("S3")]
		expect(names(mergeStops(original, kept, fresh))).toEqual(["new:New", "S2", "S3"])
	})

	it("a new stop stays after the stop it followed when someone inserts one earlier", () => {
		const added = { ...newStop("Delivery"), contact_name: "C" }
		const out = mergeStops(original, [stop("S1"), stop("S2"), added], [stop("X"), stop("S1"), stop("S2")])
		expect(names(out)).toEqual(["X", "S1", "S2", "new:C"])
	})

	it("a stop someone else removed stays removed, unless this user edited it", () => {
		expect(names(mergeStops(original, [stop("S1"), stop("S2")], [stop("S1")]))).toEqual(["S1"])
		const out = mergeStops(original, [stop("S1"), stop("S2", { contact_name: "Bob" })], [stop("S1")])
		expect(names(out)).toEqual(["S1", "new:Bob"])
	})

	it("this user's reorder wins; others' new stops go at the end", () => {
		const kept = [stop("S2"), stop("S1")]
		const fresh = [stop("S1"), stop("S2"), stop("S3")]
		expect(names(mergeStops(original, kept, fresh))).toEqual(["S2", "S1", "S3"])
	})
})

describe("refreshedInputs: dispatch inputs after someone else saves the load", () => {
	type Inputs = { driver: string | null; vehicle: string | null; trailer: string | null }
	const saved: Inputs = { driver: "D1", vehicle: "V1", trailer: null }
	it("takes the new saved value where this user changed nothing", () => {
		const out = refreshedInputs(saved, saved, { driver: "D2", vehicle: "V1", trailer: "T9" })
		expect(out.values).toEqual({ driver: "D2", vehicle: "V1", trailer: "T9" })
		expect(out.kept).toEqual([])
	})
	it("keeps a driver and trailer this user picked but didn't dispatch", () => {
		const current: Inputs = { driver: "D7", vehicle: "V1", trailer: "TR-1" }
		const out = refreshedInputs(current, saved, { driver: "D1", vehicle: "V2", trailer: null })
		expect(out.values).toEqual({ driver: "D7", vehicle: "V2", trailer: "TR-1" })
		expect(out.kept).toEqual(["driver", "trailer"])
	})
	it("the first load takes the saved values", () => {
		const out = refreshedInputs<Inputs>({ driver: null, vehicle: null, trailer: null }, null, saved)
		expect(out.values).toEqual(saved)
	})
})

describe("withEdits: unsaved edits over a fresh load", () => {
	const draft = (po: string, weight: number, stops: DraftStop[]): Draft =>
		({ fields: { po_number: po, weight } as unknown as Draft["fields"], stops }) as Draft

	it("after a save, keeps only the edits typed while the preview was open", () => {
		const before = draft("PO-1", 100, [stop("S1")])
		const kept = draft("PO-2", 250, [stop("S1")]) // PO saved; weight typed during the preview
		const fresh = draft("PO-2", 100, [stop("S1")]) // the load after the save
		const baseline = draft("PO-2", 100, [stop("S1")]) // what the page's original becomes
		const out = withEdits(before, kept, fresh)
		expect(changesBetween(baseline, out)).toEqual({ weight: 250 })
	})

	it("a new stop the save sent isn't added again: the fresh load has it under its name", () => {
		const added = { ...newStop("Delivery"), contact_name: "New" }
		const submitted = draft("PO-1", 100, [stop("S1"), added]) // what the save sent
		const kept = draft("PO-1", 100, [stop("S1", { contact_name: "Ann" }), { ...added }]) // one edit since
		const fresh = draft("PO-1", 100, [stop("S1"), stop("S9", { contact_name: "New" })]) // saved as S9
		const out = withEdits(submitted, kept, fresh)
		expect(names(out.stops)).toEqual(["S1", "S9"])
		expect(out.stops[0].contact_name).toBe("Ann")
	})

	it("an edit to a new stop made while the save preview was open carries over to the saved stop", () => {
		const added = { ...newStop("Delivery"), contact_name: "New" }
		const submitted = draft("PO-1", 100, [stop("S1"), added])
		const kept = draft("PO-1", 100, [stop("S1"), { ...added, contact_phone: "555" }])
		const fresh = draft("PO-1", 100, [stop("S1"), stop("S9", { stop_type: "Delivery", contact_name: "New" })])
		const out = withEdits(submitted, kept, fresh)
		expect(names(out.stops)).toEqual(["S1", "S9"])
		expect([out.stops[1].contact_name, out.stops[1].contact_phone]).toEqual(["New", "555"])
		// removed during the preview: stays removed after the save
		const fresh2 = draft("PO-1", 100, [
			stop("S1"),
			stop("S9", { stop_type: "Delivery", contact_name: "New" }),
		])
		const gone = withEdits(submitted, draft("PO-1", 100, [stop("S1")]), fresh2)
		expect(names(gone.stops)).toEqual(["S1"])
	})

	it("matches the saved new stop by its values when someone else added a stop meanwhile", () => {
		const added = { ...newStop("Delivery"), contact_name: "New" }
		const submitted = draft("PO-1", 100, [stop("S1"), added])
		const kept = draft("PO-1", 100, [stop("S1"), { ...added, contact_phone: "555" }])
		const fresh = draft("PO-1", 100, [
			stop("S1"),
			stop("S8", { contact_name: "Theirs" }),
			stop("S9", { stop_type: "Delivery", contact_name: "New" }),
		])
		const out = withEdits(submitted, kept, fresh)
		expect(names(out.stops)).toEqual(["S1", "S8", "S9"])
		expect(out.stops[2].contact_phone).toBe("555")
	})

	it("a field changed back while the preview was open stays changed back", () => {
		const submitted = draft("PO-B", 100, [stop("S1")]) // previewed A → B
		const kept = draft("PO-A", 100, [stop("S1")]) // then back to A
		const fresh = draft("PO-B", 100, [stop("S1")]) // B was saved
		expect(withEdits(submitted, kept, fresh).fields.po_number).toBe("PO-A")
	})

	it("with no earlier draft it's the fresh one", () => {
		const fresh = draft("PO-9", 1, [stop("S1")])
		expect(withEdits(null, null, fresh)).toBe(fresh)
	})
})
