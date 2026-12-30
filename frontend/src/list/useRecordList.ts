import { computed, onBeforeUnmount, onMounted, ref, watch, type Ref } from "vue"
import { useRoute, useRouter } from "vue-router"
import { ApiError, get } from "@/api"
import {
	defaultState,
	layoutColumns,
	nextSort,
	normalizeState,
	type Column,
	type ColumnState,
	type Sort,
} from "@/list/columns"
import { downloadCsv, toCsv } from "@/list/csv"
import type { Condition, FilterField } from "@/list/filters"
import { useListRoute } from "@/list/listRoute"
import { usePageLayout } from "@/list/pageLayout"
import { usePublishRecord } from "@/registry/context"
import { useRefreshModes } from "@/registry/data"
import { useLive } from "@/realtime"
import { useLayout } from "@/stores/layout"
import { OVERLAY_PANELS_BELOW, useBelow } from "@/viewport"

// One record list (Customers, Carriers; brief 0021, 0022): search, filters, sort, group, paging, selection, the
// Record Preview and keyboard, on the list framework. A page passes its module definition and keeps its own markup.
export type RecordListConfig<Row extends { name: string }> = {
	doctype: string // the record type its previewed row gives other blocks
	title: (r: Row) => string | null
	page: string // layout page key, e.g. "carrier-list"
	method: string // the search tool
	columns: Column<Row>[]
	pinned: string[]
	hidden: string[]
	filterFields: FilterField[]
	groups: { key: string; label: string; field: string; value: (r: Row) => string }[]
	searchArgs: (conditions: Condition[]) => Record<string, unknown>
	upgradeFilter?: (condition: Condition) => Condition // a saved filter from an older version, made current
	csvName: string // e.g. "carriers"
	pageSize?: number
	onNew?: () => void // N opens it, when set
}

type ListLayout = { columns: ColumnState; sort: Sort[]; filters: Condition[]; groupBy: string | null }
type SearchResult<Row> = { items: Row[]; total: number; next_cursor: string | null; has_more: boolean }

export function useRecordList<Row extends { name: string }>(config: RecordListConfig<Row>) {
	const pageSize = config.pageSize ?? 30
	const route = useRoute()
	const router = useRouter()
	const baseColumns = defaultState(config.columns, config.pinned, config.hidden)
	const layout = usePageLayout<ListLayout>(config.page, (saved) => ({
		columns: normalizeState(saved?.columns, baseColumns),
		sort: Array.isArray(saved?.sort) ? saved.sort.filter((s) => s && typeof s.field === "string") : [],
		filters: Array.isArray(saved?.filters)
			? saved.filters
					.filter((c) => config.filterFields.some((f) => f.key === c?.field))
					.map((c) => config.upgradeFilter?.(c) ?? c)
			: [],
		groupBy: config.groups.some((g) => g.key === saved?.groupBy) ? (saved?.groupBy as string) : null,
	}))

	const query = ref(String(route.query.q || ""))
	/** The search, filters and order the rows on screen were read with (null before the first read), for an export
	 * that matches the table: a typed search, a new view or filter takes effect only once its read succeeds. */
	const shownSearch = ref<Record<string, unknown> | null>(null)
	const rows = ref([]) as Ref<Row[]>
	const total = ref(0)
	// The whole last answer: a page reads its own extra keys (the Billing Queue's can_invoice).
	const last = ref<SearchResult<Row> & Record<string, unknown>>()
	const page = ref(0)
	const cursors = ref<(string | null)[]>([null])
	const hasMore = ref(false)
	const loading = ref(false)
	const error = ref<ApiError | null>(null)
	const selected = ref(new Set<string>())
	const selectedRows = new Map<string, Row>()
	const settingsOpen = ref(false)
	const filterButton = ref<{ toggle: () => void } | null>(null)
	const previewRow = ref(null) as Ref<Row | null>
	const { followed } = usePublishRecord(() => {
		const row = previewRow.value
		return row && { doctype: config.doctype, name: row.name, title: config.title(row) }
	})
	const group = computed(() => config.groups.find((g) => g.key === layout.state.value.groupBy))
	const columns = computed(() => layoutColumns(config.columns, layout.state.value.columns))
	const filtered = computed(() => !!query.value || layout.state.value.filters.length > 0)

	let latest = 0 // an older answer arriving later never replaces a newer one
	// quiet: someone else changed a record (brief 0031). The rows stay on screen while it reads and if the network
	// fails; the selection and the open preview stay too.
	async function fetchPage(target: number, quiet = false) {
		if (target < 0 || target >= cursors.value.length) return
		const mine = ++latest
		if (!quiet) {
			loading.value = true
			error.value = null
		}
		// Group By keeps a group's rows together: its field sorts first.
		const sort = [
			...(group.value ? [{ field: group.value.field, dir: "asc" }] : []),
			...layout.state.value.sort.filter((s) => s.field !== group.value?.field),
		]
		const search = {
			query: query.value,
			...config.searchArgs(layout.state.value.filters),
			sort: sort.length ? sort : undefined,
		}
		// A cursor belongs to the search it came from: a different search (typed, then Next or Refresh) starts over.
		if (target > 0 && shownSearch.value && JSON.stringify(shownSearch.value) !== JSON.stringify(search)) {
			cursors.value = [null]
			target = 0
			page.value = 0 // so Retry after a failed read asks for this page, not one whose cursor is gone
		}
		try {
			const result = await get<SearchResult<Row> & Record<string, unknown>>(config.method, {
				...search,
				cursor: cursors.value[target],
				limit: pageSize,
			})
			if (mine !== latest) return
			rows.value = result.items
			shownSearch.value = search
			last.value = result
			error.value = null // a read that worked, quiet or not, clears the last one's failure
			// Picked rows on this page export as they are now; picks on other pages stay as last seen.
			for (const row of result.items) if (selectedRows.has(row.name)) selectedRows.set(row.name, row)
			// The open preview shows the refetched row.
			const fresh = previewRow.value && result.items.find((r) => r.name === previewRow.value?.name)
			if (fresh) previewRow.value = fresh
			total.value = result.total
			hasMore.value = result.has_more
			page.value = target
			cursors.value = [...cursors.value.slice(0, target + 1), result.next_cursor]
		} catch (e) {
			if (mine !== latest || (quiet && !(e instanceof ApiError))) return
			error.value = e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
		} finally {
			// The latest read settles the list, even a quiet one that replaced a foreground read.
			if (mine === latest) loading.value = false
		}
	}

	// Changes to the list's records read the page again, unless the user is working on it (decision 3): rows picked, a
	// dialog or the column settings open. Then the list waits, and catches up when they're done.
	const modes = useRefreshModes()
	const live = useLive(
		() => layout.ready.value && fetchPage(page.value, true),
		() => ({
			doctypes: [config.doctype],
			modes,
			// A read already going (first load, paging, R) finishes first; the change is read after it.
			busy: () => loading.value || listBusy(selected.value.size, settingsOpen.value),
		}),
	)

	function reload() {
		// Keep the page's own parameters (a list's view, for example). See All (all=1) and New (new=1) were for one visit.
		router.replace({ query: { ...route.query, q: query.value || undefined, all: undefined, new: undefined } })
		start()
	}

	function start() {
		cursors.value = [null]
		page.value = 0 // so Retry after a failed first read asks for this page, not one whose cursor is gone
		clearSelection()
		previewRow.value = null
		fetchPage(0)
	}

	/** Every match for a text (See All in Search Everything): the saved filters are set aside for this visit. */
	function showAll(text: string) {
		query.value = text
		layout.applyOnce({ filters: [] })
		start()
	}

	// ?new=1 arrives while the page is still being set up: wait for the first answer, which says whether this user
	// may create, then ask the page (it reads its own can_create).
	const wantNew = ref(false)
	const { asked } = useListRoute({
		search(text, all) {
			if (!layout.ready.value)
				query.value = text // the first load reads the link
			else if (all) showAll(text)
			else if (text !== query.value) {
				query.value = text
				reload()
			}
		},
		create: () => (wantNew.value = true),
	})
	watch(
		() => wantNew.value && !!last.value,
		(ready) => {
			if (!ready) return
			wantNew.value = false
			config.onNew?.()
		},
	)

	function setLayout(patch: Partial<ListLayout>) {
		if (Object.keys(patch).some((k) => layout.locked(k))) return
		layout.state.value = { ...layout.state.value, ...patch }
		reload()
	}

	function clearSearch() {
		query.value = ""
		setLayout({ filters: [] })
	}

	const onSort = (field: string, add: boolean) =>
		setLayout({ sort: nextSort(layout.state.value.sort, field, add) })

	function updateColumns(next: ColumnState) {
		if (layout.locked("columns")) return
		layout.state.value = { ...layout.state.value, columns: next }
	}

	function toggle(row: Row) {
		const next = new Set(selected.value)
		if (next.has(row.name)) {
			next.delete(row.name)
			selectedRows.delete(row.name)
		} else {
			next.add(row.name)
			selectedRows.set(row.name, row)
		}
		selected.value = next
	}

	function toggleAll() {
		const all = rows.value.every((r) => selected.value.has(r.name))
		const next = new Set(selected.value)
		for (const r of rows.value) {
			if (all) {
				next.delete(r.name)
				selectedRows.delete(r.name)
			} else {
				next.add(r.name)
				selectedRows.set(r.name, r)
			}
		}
		selected.value = next
	}

	function clearSelection() {
		selected.value = new Set()
		selectedRows.clear()
	}

	function exportSelected() {
		const picked = [...selected.value].map((n) => selectedRows.get(n)).filter((r): r is Row => !!r)
		downloadCsv(
			`${config.csvName}-${new Date().toISOString().slice(0, 10)}.csv`,
			toCsv(columns.value, picked),
		)
	}

	// Click opens the Record Preview; one side panel at a time, as on Loads.
	const shellLayout = useLayout()
	const overlayPanels = useBelow(OVERLAY_PANELS_BELOW)
	function preview(row: Row) {
		previewRow.value = row
		if (followed.value) return // another block shows it; no side panel opens here
		if (shellLayout.chat.open && !shellLayout.locked("chat.open")) shellLayout.set("chat.open", false)
	}

	// R refreshes, F opens the filters and N adds a record, unless the user is typing.
	function onKey(event: KeyboardEvent) {
		const el = event.target as HTMLElement | null
		if (
			event.metaKey ||
			event.ctrlKey ||
			event.altKey ||
			(el && ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName))
		)
			return
		if (event.key === "Escape" && previewRow.value) {
			if (!document.querySelector('[role="menu"], [role="dialog"]')) previewRow.value = null
		} else if (event.key === "r" || event.key === "R") fetchPage(page.value)
		else if ((event.key === "n" || event.key === "N") && config.onNew) config.onNew()
		else if (event.key === "f" || event.key === "F") filterButton.value?.toggle()
	}

	onMounted(async () => {
		window.addEventListener("keydown", onKey)
		await layout.load()
		if (asked().all) showAll(asked().query)
		else fetchPage(0)
	})
	onBeforeUnmount(() => window.removeEventListener("keydown", onKey))

	return {
		pageSize,
		last,
		stale: live.stale,
		/** Records changed while the list waits (board 194), and reading them now; the selection stays. */
		held: live.held,
		refreshHeld: live.flush,
		baseColumns,
		layout,
		query,
		shownSearch,
		rows,
		total,
		page,
		hasMore,
		loading,
		error,
		selected,
		settingsOpen,
		filterButton,
		previewRow,
		followed,
		group,
		columns,
		filtered,
		overlayPanels,
		fetchPage,
		reload,
		setLayout,
		clearSearch,
		onSort,
		updateColumns,
		toggle,
		toggleAll,
		clearSelection,
		exportSelected,
		preview,
	}
}

/** The user is in the middle of something a list refresh would disturb (brief 0031 decision 3). */
export function listBusy(selectedCount: number, panelOpen: boolean): boolean {
	return selectedCount > 0 || panelOpen || !!document.querySelector('[role="dialog"]')
}
