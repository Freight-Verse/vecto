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
		Button: dc({
			props: { label: String, icon: String },
			setup:
				(p, { slots }) =>
				() =>
					hh("button", [p.label, slots.default?.()]),
		}),
		ContextMenu: dc({
			name: "ContextMenu",
			props: { options: Array },
			setup:
				(_p, { slots }) =>
				() =>
					slots.default?.(),
		}),
		Dropdown: dc({
			name: "Dropdown",
			props: { options: Array, align: String },
			setup:
				(_p, { slots }) =>
				() =>
					hh("div", slots.default?.()),
		}),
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

describe("DataTable groups", () => {
	beforeEach(() => setActivePinia(createPinia()))

	it("starts a header row for each group and collapses one", async () => {
		const rows: Row[] = [
			{ id: "a", num: "L-1", status: "Draft", miles: 1 },
			{ id: "b", num: "L-2", status: "Draft", miles: 2 },
			{ id: "c", num: "L-3", status: "Covered", miles: 3 },
		]
		const w = mount(DataTable, {
			props: {
				columns: layoutColumns(COLS, defaultState(COLS)),
				rows,
				rowKey: (r: Row) => r.id,
				rowLabel: (r: Row) => r.num,
				sorts: [],
				density: "compact",
				selected: new Set(),
				groupOf: (r: Row) => r.status,
			} as never,
		})
		const headers = w.findAll("tbody tr.bg-vecto-surface")
		expect(headers.map((h) => h.text())).toEqual(["Draft 2", "Covered 1"])
		await w.find('[aria-label="Collapse Draft"]').trigger("click")
		const hidden = w
			.findAll("tbody tr[aria-selected]")
			.filter((r) => (r.element as HTMLElement).style.display === "none")
		expect(hidden.length).toBe(2)
	})
})

describe("ToolbarMenus", () => {
	it("marks the current sort and group and emits choices", async () => {
		const { default: ToolbarMenus } = await import("./ToolbarMenus.vue")
		const w = mount(ToolbarMenus, {
			props: {
				sortFields: [
					{ field: "margin", label: "Margin" },
					{ field: "pickup_date", label: "Pickup Date" },
				],
				sorts: [{ field: "margin", dir: "desc" as const }],
				groups: [{ key: "status", label: "Status" }],
				groupBy: "status",
			},
		})
		const [sortMenu, groupMenu] = w.findAllComponents({ name: "Dropdown" })
		const sortOptions = sortMenu.props("options") as {
			group?: string
			options?: { label: string; onClick: () => void }[]
		}[]
		expect(sortOptions[0].options!.map((o) => o.label)).toEqual(["Margin  ↓", "Pickup Date"])
		sortOptions[0].options![1].onClick()
		expect(w.emitted("sort")?.[0]).toEqual(["pickup_date", false])
		const groupOptions = groupMenu.props("options") as {
			label?: string
			options?: { label: string; icon?: string }[]
			onClick?: () => void
		}[]
		expect(groupOptions[0].options!.map((o) => o.label)).toEqual(["Status"]) // no "None"
		expect(groupOptions[0].options![0].icon).toBe("lucide-check")
		expect(groupOptions[1].label).toBe("Clear Grouping")
		groupOptions[1].onClick!()
		expect(w.emitted("group")?.[0]).toEqual([null])
	})
})

describe("LoadPreview", () => {
	beforeEach(() => setActivePinia(createPinia()))

	it("shows the load's lane, money and activity, and asks to close or open", async () => {
		vi.stubGlobal(
			"fetch",
			vi.fn().mockResolvedValue({
				ok: true,
				json: async () => ({
					message: {
						allowed_transitions: [{ status: "Delivered" }],
						recent_status_log: [{ timestamp: "2026-12-13 10:00:00", status: "In Transit", source: "System" }],
					},
				}),
			}),
		)
		const { default: LoadPreview } = await import("@/components/loads/LoadPreview.vue")
		const row = {
			name: "x",
			load_number: "L-00193",
			status: "In Transit",
			shipper_title: "Summit Retail Group",
			origin_title: "Riverside DC",
			destination_title: "Summit Retail DC",
			pickup_date: "2026-12-14",
			delivery_date: "2026-12-16",
			assigned_carrier_title: null,
			equipment_type: "Reefer",
			weight: 23000,
			weight_uom: "Pound",
			total_sell: 4420,
			total_buy: 3590,
			margin: 830,
			margin_pct: 18.78,
			dispatcher_title: "Demo Dispatcher",
			po_number: "DEMO-1046",
		}
		const w = mount(LoadPreview, { props: { row, currency: "USD", overlay: false } as never })
		await new Promise((r) => setTimeout(r))
		const text = w.text()
		expect(text).toContain("Summit Retail Group · Reefer · 23,000 lb")
		expect(text).toContain("Pickup · Mon 14 Dec")
		expect(text).toContain("Not Covered")
		expect(text).toContain("$830 · 18.8%")
		expect(text).toContain("Status set to In Transit (System)")
		await w.find('[aria-label="Close Preview"]').trigger("click")
		expect(w.emitted("close")).toBeTruthy()

		// Moved elsewhere (e.g. on the Kanban): a new status refetches the summary for the same load.
		const calls = (fetch as unknown as { mock: { calls: unknown[] } }).mock.calls.length
		await w.setProps({ row: { ...row, status: "Delivered" } } as never)
		await new Promise((r) => setTimeout(r))
		expect((fetch as unknown as { mock: { calls: unknown[] } }).mock.calls.length).toBe(calls + 1)
	})
})
