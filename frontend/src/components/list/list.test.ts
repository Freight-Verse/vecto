// @vitest-environment happy-dom
import { describe, expect, it, beforeEach, vi } from "vitest"
import { mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import DataTable from "./DataTable.vue"
import ColumnSettings from "./ColumnSettings.vue"
import PagingFooter from "./PagingFooter.vue"
import { defaultState, layoutColumns, type Column } from "@/list/columns"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h: hh } = await import("vue")
	return {
		// Stand-in with the same contract: v-model on a checkbox input, attrs on the input.
		Checkbox: dc({
			inheritAttrs: false,
			props: { modelValue: Boolean, indeterminate: Boolean },
			emits: ["update:modelValue"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					hh("input", {
						...attrs,
						type: "checkbox",
						checked: p.modelValue,
						onChange: () => emit("update:modelValue", !p.modelValue),
					}),
		}),
		Switch: dc({
			inheritAttrs: false,
			props: { modelValue: Boolean, disabled: Boolean },
			emits: ["update:modelValue"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					hh("button", {
						...attrs,
						role: "switch",
						"aria-checked": String(p.modelValue),
						disabled: p.disabled,
						onClick: () => emit("update:modelValue", !p.modelValue),
					}),
		}),
		TabButtons: dc({
			props: { options: Array, modelValue: String },
			emits: ["update:modelValue"],
			setup:
				(p, { emit }) =>
				() =>
					hh(
						"div",
						{ role: "radiogroup" },
						(p.options as { label: string; value: string; disabled?: boolean }[]).map((o) =>
							hh(
								"button",
								{
									role: "radio",
									"aria-checked": String(o.value === p.modelValue),
									disabled: o.disabled,
									onClick: () => emit("update:modelValue", o.value),
								},
								o.label,
							),
						),
					),
		}),
		TextInput: dc({
			inheritAttrs: false,
			props: { modelValue: String },
			emits: ["update:modelValue"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					hh("input", {
						...attrs,
						value: p.modelValue,
						onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
					}),
		}),
		Button: dc({ props: { label: String }, setup: (p) => () => hh("button", p.label) }),
		Tooltip: dc({
			props: { text: String, side: String, disabled: Boolean },
			setup:
				(p, { slots }) =>
				() =>
					hh("div", { "data-tip": p.text }, slots.default?.()),
		}),
	}
})

type Row = { id: string; num: string; status: string; miles: number | null }
const COLS: Column<Row>[] = [
	{ key: "num", label: "Load Number", width: 112, kind: "id", sortField: "load_number", value: (r) => r.num },
	{ key: "status", label: "Status", width: 122, kind: "badge", value: (r) => r.status },
	{
		key: "miles",
		label: "Miles",
		width: 70,
		align: "right",
		kind: "num",
		sortField: "miles",
		value: (r) => r.miles,
	},
]
const ROWS: Row[] = [
	{ id: "a", num: "L-1", status: "Draft", miles: 10 },
	{ id: "b", num: "L-2", status: "Draft", miles: null },
]

function table(extra = {}) {
	return mount(DataTable, {
		props: {
			columns: layoutColumns(COLS, defaultState(COLS, ["num"])),
			rows: ROWS,
			rowKey: (r: Row) => r.id,
			rowLabel: (r: Row) => r.num,
			sorts: [{ field: "miles", dir: "desc" as const }],
			density: "standard" as const,
			selected: new Set(["b"]),
			...extra,
		} as never, // generic component: mount() can't infer Row
	})
}

describe("DataTable", () => {
	beforeEach(() => setActivePinia(createPinia()))

	it("renders headers with aria-sort, pinned columns sticky, and empty cells as —", () => {
		const w = table()
		const ths = w.findAll("thead th")
		expect(ths[1].text()).toBe("Load Number")
		expect(ths[1].attributes("style")).toContain("position: sticky")
		expect(ths[3].attributes("aria-sort")).toBe("descending")
		expect(ths[3].text()).toContain("↓")
		expect(w.findAll("tbody tr")[1].findAll("td")[3].text()).toBe("—")
		expect(w.findAll("tbody tr")[0].attributes("style")).toContain("height: 36px")
	})

	it("sorts on header click (shift adds) and only for sortable columns", async () => {
		const w = table()
		const ths = w.findAll("thead th")
		await ths[1].trigger("click")
		await ths[3].trigger("click", { shiftKey: true })
		await ths[2].trigger("click") // Status: not sortable
		expect(w.emitted("sort")).toEqual([
			["load_number", false],
			["miles", true],
		])
	})

	it("selects rows, marks the selected one, opens on Enter", async () => {
		const w = table()
		const rows = w.findAll("tbody tr")
		expect(rows[1].attributes("aria-selected")).toBe("true")
		await rows[0].find("input").trigger("change")
		expect(w.emitted("toggle")?.[0]?.[0]).toMatchObject({ id: "a" })
		await rows[0].trigger("keydown", { key: "Enter" })
		expect(w.emitted("open-form")?.[0]?.[0]).toMatchObject({ id: "a" })
		await w.find('thead input[type="checkbox"]').trigger("change")
		expect(w.emitted("toggle-all")).toBeTruthy()
	})

	it("shows skeleton rows while loading", () => {
		expect(table({ loading: true }).findAll(".animate-pulse").length).toBeGreaterThan(10)
	})
})

describe("ColumnSettings", () => {
	it("groups pinned and scrolling columns, toggles, pins and changes density", async () => {
		const state = defaultState(COLS, ["num"])
		const w = mount(ColumnSettings, { props: { columns: COLS, state } })
		expect(w.text()).toContain("Pinned")
		expect(w.text()).toContain("3 of 3 shown")
		await w.find('[aria-label="Show Status"]').trigger("click")
		expect(w.emitted("update")?.[0]?.[0]).toMatchObject({ hidden: ["status"] })
		await w.find('[aria-label="Pin Miles"]').trigger("click")
		expect(w.emitted("update")?.[1]?.[0]).toMatchObject({ pinned: ["num", "miles"] })
		await w.find('[role="radio"][aria-checked="false"]').trigger("click")
		expect(w.emitted("update")?.[2]?.[0]).toMatchObject({ density: "standard" })
		await w.find("input").setValue("mil")
		expect(w.findAll('[role="switch"]').length).toBe(1)
	})

	it("is read-only when the role locks the columns", () => {
		const w = mount(ColumnSettings, { props: { columns: COLS, state: defaultState(COLS), locked: true } })
		expect(w.findAll('[role="switch"]').every((s) => s.attributes("disabled") !== undefined)).toBe(true)
	})
})

describe("PagingFooter", () => {
	it("labels the page and pages forward and back", async () => {
		const w = mount(PagingFooter, {
			props: {
				page: 1,
				size: 30,
				shown: 30,
				total: 124,
				noun: "Loads",
				hasMore: true,
				totals: "Page totals",
			},
		})
		expect(w.text()).toContain("Showing 31–60 of 124 Loads")
		expect(w.text()).toContain("Page 2 of 5")
		await w.find('[aria-label="Previous Page"]').trigger("click")
		await w.find('[aria-label="Next Page"]').trigger("click")
		expect(w.emitted("page")).toEqual([[0], [2]])
	})
})
