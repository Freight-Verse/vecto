import { __ } from "@/translate"
import type { Tone } from "@/list/tones"
// List framework (brief 0012): column definitions and the per-user column state. Pure logic, no Vue.

export type ColumnKind = "id" | "badge" | "text" | "money" | "num" | "mono" | "muted" | "percent"

export type Column<Row> = {
	key: string
	label: string
	width: number // canvas default, px
	align?: "left" | "right"
	kind: ColumnKind
	sortField?: string // server sort field; absent: not sortable
	value: (row: Row) => string | number | null | undefined
	title?: (row: Row) => string // tooltip text when different from the cell
	tone?: (row: Row) => Tone // a "badge" column with its own tone (credit); without it, a Load Status badge
}

export type Density = "compact" | "standard" | "comfortable"
export const ROW_HEIGHT: Record<Density, number> = { compact: 30, standard: 36, comfortable: 44 }
export const MIN_WIDTH = 60
// Canvas `.dt th` / `.dt td`: the list table's header and cell, shared by every table that should look like a list.
export const TABLE_TH =
	"sticky top-0 h-8 select-none overflow-hidden text-ellipsis whitespace-nowrap border-b border-vecto-line bg-vecto-surface px-2 py-0 text-left text-meta font-medium text-vecto-ink-muted"
export const TABLE_TD = "overflow-hidden text-ellipsis whitespace-nowrap border-b border-vecto-line px-2 py-0"
export const SELECT_WIDTH = 34
export const ACTIONS_WIDTH = 40

export type ColumnState = {
	order: string[] // every column key, in display order
	hidden: string[]
	pinned: string[]
	widths: Record<string, number>
	density: Density
	rowsPerPage: number
}

export function defaultState(
	columns: { key: string }[],
	pinned: string[] = [],
	hidden: string[] = [],
): ColumnState {
	return {
		order: columns.map((c) => c.key),
		hidden,
		pinned,
		widths: {},
		density: "compact",
		rowsPerPage: 30,
	}
}

/** Saved state on top of the defaults: unknown keys dropped, new columns appended, values checked. */
export function normalizeState(saved: Partial<ColumnState> | undefined, base: ColumnState): ColumnState {
	const known = new Set(base.order)
	const order = (saved?.order ?? []).filter((k) => known.has(k))
	for (const k of base.order) if (!order.includes(k)) order.push(k)
	const keep = (list: unknown) => (Array.isArray(list) ? list.filter((k): k is string => known.has(k)) : [])
	const widths: Record<string, number> = {}
	for (const [k, w] of Object.entries(saved?.widths ?? {}))
		if (known.has(k) && typeof w === "number" && w >= MIN_WIDTH) widths[k] = Math.round(w)
	const density = saved?.density && saved.density in ROW_HEIGHT ? saved.density : base.density
	const rows = [20, 30, 50].includes(Number(saved?.rowsPerPage))
		? Number(saved?.rowsPerPage)
		: base.rowsPerPage
	return {
		order,
		hidden: saved?.hidden ? keep(saved.hidden) : base.hidden,
		pinned: saved?.pinned ? keep(saved.pinned) : base.pinned,
		widths,
		density,
		rowsPerPage: rows,
	}
}

export type LaidOutColumn<Row> = Column<Row> & {
	w: number
	pinned: boolean
	left: number
	lastPinned: boolean
}

/** Visible columns, pinned first (in order), with their widths and sticky left offsets. */
export function layoutColumns<Row>(columns: Column<Row>[], state: ColumnState): LaidOutColumn<Row>[] {
	const byKey = new Map(columns.map((c) => [c.key, c]))
	const visible = state.order
		.filter((k) => byKey.has(k) && !state.hidden.includes(k))
		.map((k) => byKey.get(k) as Column<Row>)
	const pinned = visible.filter((c) => state.pinned.includes(c.key))
	const rest = visible.filter((c) => !state.pinned.includes(c.key))
	let left = SELECT_WIDTH
	return [...pinned, ...rest].map((c, i) => {
		const isPinned = i < pinned.length
		const w = state.widths[c.key] ?? c.width
		const out = { ...c, w, pinned: isPinned, left, lastPinned: isPinned && i === pinned.length - 1 }
		if (isPinned) left += w
		return out
	})
}

export function tableWidth(cols: { w: number }[]): number {
	return SELECT_WIDTH + ACTIONS_WIDTH + cols.reduce((sum, c) => sum + c.w, 0)
}

export function toggleHidden(state: ColumnState, key: string): ColumnState {
	const hidden = state.hidden.includes(key) ? state.hidden.filter((k) => k !== key) : [...state.hidden, key]
	return { ...state, hidden }
}

export function togglePinned(state: ColumnState, key: string): ColumnState {
	const pinned = state.pinned.includes(key) ? state.pinned.filter((k) => k !== key) : [...state.pinned, key]
	return { ...state, pinned }
}

/** Move `key` to where `target` is (drag and drop, or keyboard up/down). */
export function moveColumn(state: ColumnState, key: string, target: string): ColumnState {
	if (key === target) return state
	const order = state.order.filter((k) => k !== key)
	order.splice(
		order.indexOf(target) + (state.order.indexOf(key) < state.order.indexOf(target) ? 1 : 0),
		0,
		key,
	)
	return { ...state, order }
}

export function resizeColumn(state: ColumnState, key: string, width: number): ColumnState {
	return { ...state, widths: { ...state.widths, [key]: Math.max(MIN_WIDTH, Math.round(width)) } }
}

// --- sorting -------------------------------------------------------------------------------------------

export type Sort = { field: string; dir: "asc" | "desc" }

/** Click sorts by one column (asc, then desc); shift-click adds or flips a secondary sort. */
export function nextSort(sorts: Sort[], field: string, add: boolean): Sort[] {
	const current = sorts.find((s) => s.field === field)
	const flipped: Sort = { field, dir: current?.dir === "asc" ? "desc" : "asc" }
	if (!add) return [flipped]
	return current ? sorts.map((s) => (s.field === field ? flipped : s)) : [...sorts, { field, dir: "asc" }]
}

export function ariaSort(sorts: Sort[], field?: string): "ascending" | "descending" | "none" {
	const s = field ? sorts.find((x) => x.field === field) : undefined
	return s ? (s.dir === "asc" ? "ascending" : "descending") : "none"
}

// --- paging --------------------------------------------------------------------------------------------

/** "Showing 1–30 of 124 Loads" and "Page 1 of 5" for a page index (0-based). */
export function pageInfo(page: number, size: number, shown: number, total: number, noun: string) {
	const pages = Math.max(1, Math.ceil(total / size))
	const from = shown ? page * size + 1 : 0
	return {
		pages,
		label: shown
			? __("Showing {0}–{1} of {2} {3}", [from, page * size + shown, total, noun])
			: __("0 {0}", [noun]),
		pageLabel: __("Page {0} of {1}", [page + 1, pages]),
	}
}
