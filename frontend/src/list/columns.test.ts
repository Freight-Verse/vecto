import { describe, expect, it } from "vitest"
import {
	ariaSort,
	defaultState,
	layoutColumns,
	moveColumn,
	nextSort,
	normalizeState,
	pageInfo,
	resizeColumn,
	tableWidth,
	toggleHidden,
	togglePinned,
	type Column,
} from "./columns"
import { formatDay, formatMoney, formatPercent, formatWeight } from "./format"

const col = (key: string, width = 100): Column<unknown> => ({
	key,
	label: key,
	width,
	kind: "text",
	value: () => "",
})
const cols = [col("a", 112), col("b", 120), col("c", 90), col("d", 80)]
const base = defaultState(cols, ["a"], ["d"])

describe("column state", () => {
	it("lays out pinned columns first with sticky offsets after the checkbox column", () => {
		const out = layoutColumns(cols, togglePinned(base, "c"))
		expect(out.map((c) => [c.key, c.pinned, c.left, c.lastPinned])).toEqual([
			["a", true, 34, false],
			["c", true, 146, true],
			["b", false, 236, false],
		])
		expect(tableWidth(out)).toBe(34 + 40 + 112 + 90 + 120)
	})

	it("hides, shows, reorders and resizes", () => {
		let s = toggleHidden(base, "b")
		expect(layoutColumns(cols, s).map((c) => c.key)).toEqual(["a", "c"])
		s = toggleHidden(s, "d")
		s = moveColumn(s, "d", "a")
		expect(s.order).toEqual(["d", "a", "b", "c"])
		s = resizeColumn(s, "c", 10)
		expect(s.widths.c).toBe(60)
	})

	it("normalizes saved state: drops unknown keys, appends new columns, rejects bad values", () => {
		const saved = {
			order: ["c", "zzz", "a"],
			hidden: ["b", "nope"],
			widths: { a: 200, b: 5, x: 300 },
			density: "huge",
			rowsPerPage: 7,
		}
		const s = normalizeState(saved as never, base)
		expect(s.order).toEqual(["c", "a", "b", "d"])
		expect(s.hidden).toEqual(["b"])
		expect(s.widths).toEqual({ a: 200 })
		expect(s.density).toBe("compact")
		expect(s.rowsPerPage).toBe(30)
		expect(s.pinned).toEqual(["a"])
	})
})

describe("sorting", () => {
	it("click sorts one column asc then desc; shift-click adds a secondary sort", () => {
		let s = nextSort([], "miles", false)
		expect(s).toEqual([{ field: "miles", dir: "asc" }])
		s = nextSort(s, "miles", false)
		expect(s).toEqual([{ field: "miles", dir: "desc" }])
		s = nextSort(s, "margin", true)
		expect(s).toEqual([
			{ field: "miles", dir: "desc" },
			{ field: "margin", dir: "asc" },
		])
		expect(ariaSort(s, "margin")).toBe("ascending")
		expect(ariaSort(s, "status")).toBe("none")
		expect(ariaSort(s)).toBe("none")
	})
})

describe("paging and formats", () => {
	it("labels pages", () => {
		expect(pageInfo(1, 30, 30, 124, "Loads")).toEqual({
			pages: 5,
			label: "Showing 31–60 of 124 Loads",
			pageLabel: "Page 2 of 5",
		})
		expect(pageInfo(0, 30, 0, 0, "Loads").label).toBe("0 Loads")
	})

	it("formats like the canvas", () => {
		expect(formatMoney(2300, "USD")).toBe("$2,300")
		expect(formatMoney(null, "USD")).toBe("—")
		expect(formatDay("2026-12-14")).toBe("Mon 14 Dec")
		expect(formatDay(null)).toBe("—")
		expect(formatWeight(38000, "Pound")).toBe("38,000 lb")
		expect(formatWeight(0, "Pound")).toBe("—")
		expect(formatPercent(19.565)).toBe("19.6%")
	})
})
