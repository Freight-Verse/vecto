import { describe, expect, it } from "vitest"
import {
	auditSearchArgs,
	exportArgs,
	whoLabel,
	AUDIT_GROUPS,
	collectView,
	exportSort,
	changeValue,
	changesCaption,
	durationText,
	fieldLabel,
	jsonText,
	kindText,
	modeLabel,
	modeTone,
	outcomeText,
	parseView,
	recordPath,
	recordText,
	sourceLabel,
	stepText,
} from "./aiAudit"

describe("modes", () => {
	it("tones and labels each mode, and says when a confirm only replayed", () => {
		expect(modeTone({ mode: "Confirmed" })).toBe("success")
		expect(modeTone({ mode: "Preview" })).toBe("warning")
		expect(modeTone({ mode: "Denied" })).toBe("danger")
		expect(modeTone({ mode: "Error" })).toBe("danger")
		expect(modeTone({ mode: "Read" })).toBe("neutral")
		expect(modeTone({ mode: null })).toBe("neutral")
		expect(modeLabel({ mode: "Confirmed", replayed: true })).toBe("Confirmed · Replayed")
		expect(modeLabel({ mode: "Preview", replayed: true })).toBe("Preview")
		expect(modeLabel({ mode: null })).toBe("—")
	})

	it("names each source as the board does, App for Vecto's own screens", () => {
		expect(sourceLabel("chat")).toBe("In-app chat")
		expect(sourceLabel("app")).toBe("App")
		expect(sourceLabel("ai")).toBe("Vecto AI")
		expect(sourceLabel("other")).toBe("other")
		expect(sourceLabel(null)).toBe("—")
	})
})

describe("list", () => {
	it("defaults to All Calls and keeps a known view", () => {
		expect(parseView(undefined)).toBe("all")
		expect(parseView("nope")).toBe("all")
		expect(parseView("denied")).toBe("denied")
	})

	it("sends the view and complete filters only, the tool trimmed", () => {
		expect(
			auditSearchArgs("errors", [
				{ field: "mode", op: "Is", value: "Error" },
				{ field: "tool", op: "Is", value: " vecto_load_get " },
				{ field: "source", op: "Is", value: "" },
				{ field: "user", op: "Is", value: "a@example.com" },
				{ field: "other", op: "Is", value: "x" },
			]),
		).toEqual({ view: "errors", mode: "Error", tool: "vecto_load_get", user: "a@example.com" })
	})

	it("shows a call's record, else how many a list returned", () => {
		const record = { doctype: "Load Order", name: "u1", title: "L-00042" }
		expect(recordText({ record, result_count: 3 })).toBe("L-00042")
		expect(recordText({ record: null, result_count: 12 })).toBe("12 results")
		expect(recordText({ record: null, result_count: 1 })).toBe("1 result")
		expect(recordText({ record: null, result_count: 0 })).toBe("0 results")
		expect(recordText({ record: null, result_count: null })).toBe("—")
		// A refused call's reference can be an internal ID: not shown.
		const raw = { doctype: null, name: null, title: "01a2c6c9-c3f0-7d2a-9b51-6f0e8a4c2d17" }
		expect(recordText({ record: raw, result_count: null })).toBe("—")
	})

	it("shows the time taken, a dash for none", () => {
		expect(durationText(186)).toBe("186 ms")
		expect(durationText(0)).toBe("—")
	})
})

describe("an entry", () => {
	it("says how the call ended and what kind it was", () => {
		expect(outcomeText({ mode: "Confirmed", replayed: false, outcome: "OK" })).toBe("Confirmed · OK")
		expect(outcomeText({ mode: "Denied", replayed: false, outcome: "Role cannot approve" })).toBe(
			"Denied · Role cannot approve",
		)
		expect(kindText({ read_only: true, dry_run: false })).toBe("Read") // a refused read too
		expect(kindText({ read_only: false, dry_run: true })).toBe("Write · preview only")
		expect(kindText({ read_only: false, dry_run: false })).toBe("Write · needs confirmation")
	})

	it("labels fields and values in What Changed", () => {
		expect(fieldLabel("assigned_carrier")).toBe("Assigned Carrier")
		expect(fieldLabel(undefined)).toBe("—")
		expect(changeValue(null)).toBe("—")
		expect(changeValue("")).toBe("—")
		expect(changeValue(0)).toBe("0")
		expect(changeValue(false)).toBe("false")
		expect(changeValue({ a: 1 })).toBe('{"a":1}')
	})

	it("captions the changes with their record and where they came from", () => {
		const record = { doctype: "Load Order", name: "u1", title: "L-00042" }
		expect(changesCaption({ record, dry_run: false })).toBe("Load Order L-00042 · from the confirmed call")
		expect(changesCaption({ record: null, dry_run: true })).toBe("from the preview, nothing saved")
	})

	it("formats arguments and results, and says when nothing was kept", () => {
		expect(jsonText({ load: "L-00042" })).toBe('{\n  "load": "L-00042"\n}')
		expect(jsonText('{"ok":true}')).toBe('{\n  "ok": true\n}')
		expect(jsonText("<withheld: 12 chars>")).toBe("<withheld: 12 chars>")
		expect(jsonText(null)).toBeNull()
		expect(jsonText("")).toBeNull()
	})

	it("describes each step of the chain", () => {
		const step = { replayed: false, status: "Success" }
		expect(stepText({ ...step, mode: "Preview", dry_run: true })).toBe("dry_run: true · nothing saved")
		expect(stepText({ ...step, mode: "Confirmed", dry_run: false })).toBe("dry_run: false · saved")
		expect(stepText({ ...step, mode: "Confirmed", dry_run: false, replayed: true })).toBe(
			"dry_run: false · replayed, not saved again",
		)
		expect(stepText({ ...step, mode: "Denied", dry_run: false })).toBe("dry_run: false · refused")
		expect(stepText({ ...step, mode: "Read", dry_run: false })).toBe("read only")
	})

	it("links a record to its screen by number, and nothing for a DocType without one", () => {
		expect(recordPath({ doctype: "Load Order", name: "u1", title: "L-00042" })).toBe("/loads/L-00042")
		expect(recordPath({ doctype: "Claim", name: "u2", title: "CL 1/2" })).toBe("/claims/CL%201%2F2")
		expect(recordPath({ doctype: "ToDo", name: "u3", title: "x" })).toBeNull()
		expect(recordPath(null)).toBeNull()
	})
})

describe("Export Log", () => {
	it("sorts the grouped field first, as the list shows it", () => {
		expect(
			exportSort("mode", [
				{ field: "time", dir: "desc" },
				{ field: "mode", dir: "desc" },
			]),
		).toEqual([
			{ field: "mode", dir: "asc" },
			{ field: "time", dir: "desc" },
		])
		expect(exportSort(undefined, [{ field: "time", dir: "desc" }])).toEqual([{ field: "time", dir: "desc" }])
	})

	it("reads every page with the previous page's cursor, up to the cap", async () => {
		const asked: (string | null)[] = []
		const page = async (cursor: string | null) => {
			asked.push(cursor)
			const n = asked.length
			return {
				items: [{ name: `r${n}a` }, { name: `r${n}b` }] as never[],
				next_cursor: `c${n}`,
				has_more: n < 3,
			}
		}
		const all = await collectView(page)
		expect(asked).toEqual([null, "c1", "c2"])
		expect(all.rows.map((r) => r.name)).toEqual(["r1a", "r1b", "r2a", "r2b", "r3a", "r3b"])
		expect(all.capped).toBe(false)
		asked.length = 0
		const capped = await collectView(page, 3)
		expect(capped.rows).toHaveLength(3)
		expect(capped.capped).toBe(true)
	})
})

describe("recordPath for masters", () => {
	it("links carriers, customers and facilities by their ID", () => {
		const id = "01a2c6c9-c3f0-7d2a-9b51-6f0e8a4c2d17"
		expect(recordPath({ doctype: "Carrier", name: id, title: "Swift Haul" })).toBe(`/carriers/${id}`)
		expect(recordPath({ doctype: "Shipper", name: id, title: "Acme" })).toBe(`/customers/${id}`)
		expect(recordPath({ doctype: "TMS Location", name: id, title: "Dock 4" })).toBe(`/facilities/${id}`)
		expect(recordPath({ doctype: "Carrier", name: null, title: "Swift Haul" })).toBeNull()
	})
})

describe("grouping by Who", () => {
	it("keeps two accounts with one full name apart", () => {
		const who = AUDIT_GROUPS.find((g) => g.key === "user")!
		const a = who.value({ user: "a@x.com", user_name: "Sam Lee" } as never)
		const b = who.value({ user: "b@x.com", user_name: "Sam Lee" } as never)
		expect(a).not.toBe(b)
		expect(whoLabel({ user: "Guest", user_name: "Guest" })).toBe("Guest")
		expect(whoLabel({ user: null as never, user_name: null as never })).toBe("—")
	})
})

describe("exportArgs", () => {
	it("uses the applied search and the grouped order", () => {
		const args = exportArgs({ applied: "load", view: "errors", filters: [], groupField: "mode", sort: [] })
		expect(args).toMatchObject({ query: "load", view: "errors", sort: [{ field: "mode", dir: "asc" }] })
		expect(
			exportArgs({ applied: undefined, view: "all", filters: [], groupField: undefined, sort: [] }),
		).toMatchObject({ query: "", sort: undefined })
	})
})
