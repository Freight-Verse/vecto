<template>
	<!-- Loads list (brief 0012, canvas board 01): toolbar with search, filters, sort, group and refresh; table with
	     column settings and paging; layout saved per user. Record Preview and the selection bar follow. -->
	<div class="flex h-full min-h-0 flex-col">
		<!-- View Switcher in the header (board 07): List, Report, Kanban and Calendar (brief 0015). -->
		<Teleport defer to="#page-actions">
			<ViewSwitcher :views="VIEWS" :model-value="view" @update:model-value="setView" />
			<Button
				v-if="canCreate"
				variant="solid"
				:label="__('New Load')"
				:tooltip="__('New Load (N)')"
				@click="newLoadOpen = true"
			/>
		</Teleport>
		<NewLoadDialog v-if="canCreate" v-model:open="newLoadOpen" @created="onCreated" />
		<div
			role="toolbar"
			:aria-label="__('View Toolbar')"
			class="flex h-10 shrink-0 items-center gap-1.5 border-b border-vecto-line bg-vecto-raised pl-3 pr-2"
		>
			<SelectionBar
				v-if="selected.size && view === 'list'"
				:count="selected.size"
				:held="live.held.value"
				:pending="live.stale.value"
				:noun="[__('load'), __('loads')]"
				@refresh="live.flush()"
				@export="exportSelected"
				@clear="clearSelection"
			/>
			<template v-else>
				<span class="px-1.5 font-semibold">
					All Loads <span class="text-label font-normal text-vecto-ink-muted">{{ total }}</span>
				</span>
				<TextInput
					id="loads-search"
					v-model="query"
					type="search"
					:aria-label="__('Search Loads')"
					:placeholder="__('Search load, PO, customer, city…')"
					class="w-60"
					@keydown.enter="reload"
				>
					<template #prefix>
						<VIcon name="search" :size="14" :stroke-width="2" class="text-vecto-ink-muted" />
					</template>
				</TextInput>
			</template>
			<span class="flex-1" />
			<div class="flex items-center gap-1.5">
				<FilterButton
					ref="filterButton"
					:fields="LOAD_FILTER_FIELDS"
					:applied="layout.state.value.filters"
					:view-name="__('All Loads')"
					@apply="applyFilters"
				/>
				<ToolbarMenus
					v-if="view === 'list'"
					:sort-fields="LOAD_SORTS"
					:sorts="layout.state.value.sort"
					:groups="LOAD_GROUPS"
					:group-by="layout.state.value.groupBy"
					@sort="onSort"
					@clear-sort="setLayout({ sort: [] })"
					@group="(key) => setLayout({ groupBy: key })"
				/>
				<Button
					variant="ghost"
					:aria-label="__('Refresh')"
					:tooltip="__('Refresh (R)')"
					:loading="loading"
					@click="refresh()"
				>
					<template #icon><VIcon name="refresh" :stroke-width="1.8" /></template>
				</Button>
			</div>
		</div>

		<div class="relative flex min-h-0 flex-1">
			<CalendarView
				v-if="view === 'calendar'"
				ref="calendarView"
				:search-args="searchArgs"
				@open-load="previewByNumber"
			/>
			<KanbanView
				v-else-if="view === 'kanban'"
				ref="kanbanView"
				:search-args="searchArgs"
				:currency="currency"
				:active-key="previewRow?.name ?? null"
				@preview="preview"
				@moved="onMoved"
			/>
			<ReportView
				v-else-if="view === 'report'"
				ref="reportView"
				:search-args="searchArgs"
				:currency="currency"
				:active-key="previewRow?.name ?? null"
				@preview="preview"
			/>
			<div v-else class="relative isolate min-h-0 min-w-0 flex-1 overflow-auto bg-vecto-raised">
				<div
					v-if="error"
					role="alert"
					class="m-6 flex items-center gap-3 rounded-4 border border-vecto-danger-tint bg-vecto-danger-tint px-4 py-3.5 text-vecto-danger-ink"
				>
					<span class="flex-1"
						><b>{{ __("Couldn't load loads.") }}</b> {{ error.errors[0]?.message }} Your search is
						kept.</span
					>
					<Button :label="__('Retry')" @click="fetchPage(page)" />
				</div>
				<template v-else>
					<DataTable
						:columns="columns"
						:rows="rows"
						:row-key="(r: LoadRow) => r.name"
						:row-label="(r: LoadRow) => r.load_number"
						:sorts="layout.state.value.sort"
						:density="layout.state.value.columns.density"
						:selected="selected"
						:loading="loading && !rows.length"
						:group-of="group?.value"
						:row-href="loadHref"
						:active-key="previewRow?.name ?? null"
						:row-menu="rowMenu"
						@sort="onSort"
						@resize="
							(key: string, w: number) =>
								updateColumns(resizeColumn(layout.state.value.columns, key, w))
						"
						@open="preview"
						@open-form="openForm"
						@toggle="toggle"
						@toggle-all="toggleAll"
					>
						<template #settings>
							<IconButton
								:label="__('Column Settings')"
								side="left"
								:pressed="settingsOpen"
								class="!size-crumb"
								@click="settingsOpen = !settingsOpen"
							>
								<VIcon name="gear" :size="15" />
							</IconButton>
							<ColumnSettings
								v-if="settingsOpen"
								:columns="allColumns"
								:state="layout.state.value.columns"
								:locked="layout.locked('columns')"
								@update="updateColumns"
								@reset="resetColumns"
								@close="settingsOpen = false"
							/>
						</template>
						<template #row-actions="{ row }">
							<Dropdown :options="rowActions(row)">
								<IconButton
									:label="__('Actions for {0}', [row.load_number])"
									:tooltip="__('Row Actions')"
									side="left"
									class="!size-6"
								>
									<VIcon name="more" :size="14" :stroke-width="3" />
								</IconButton>
							</Dropdown>
						</template>
					</DataTable>
					<EmptyState
						v-if="!loading && !rows.length"
						:title="__('No Loads Match')"
						:text="__('Try another search or category.')"
					>
						<Button :label="__('Clear Search and Filters')" class="mt-2" @click="clearSearch" />
					</EmptyState>
				</template>
			</div>
			<LoadPreview
				v-if="previewRow && !followed"
				:row="previewRow"
				:currency="currency"
				:overlay="overlayPanels"
				@close="previewRow = null"
			/>
		</div>

		<PagingFooter
			v-if="view === 'list'"
			:page="page"
			:size="PAGE_SIZE"
			:shown="rows.length"
			:total="total"
			:noun="__('Loads')"
			:has-more="hasMore"
			:totals="pageTotals"
			@page="fetchPage"
		/>
	</div>
</template>

<script setup lang="ts">
import { __ } from "@/translate"
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button, Dropdown, TextInput, toast } from "frappe-ui"
import ColumnSettings from "@/components/list/ColumnSettings.vue"
import FilterButton from "@/components/list/FilterButton.vue"
import LoadPreview from "@/components/loads/LoadPreview.vue"
// The Report carries the chart library: load it only when the Report is opened.
const ReportView = defineAsyncComponent(() => import("@/components/loads/ReportView.vue"))
import ViewSwitcher, { type ViewOption } from "@/components/list/ViewSwitcher.vue"
import KanbanView from "@/components/loads/KanbanView.vue"
import NewLoadDialog from "@/components/loads/NewLoadDialog.vue"
// The calendar comes from frappe-ui/experimental: load it only when the Calendar opens.
const CalendarView = defineAsyncComponent(() => import("@/components/loads/CalendarView.vue"))
import SelectionBar from "@/components/list/SelectionBar.vue"
import ToolbarMenus from "@/components/list/ToolbarMenus.vue"
import DataTable from "@/components/list/DataTable.vue"
import PagingFooter from "@/components/list/PagingFooter.vue"
import EmptyState from "@/components/EmptyState.vue"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import { ApiError, get } from "@/api"
import {
	defaultState,
	layoutColumns,
	nextSort,
	normalizeState,
	resizeColumn,
	type ColumnState,
	type Sort,
} from "@/list/columns"
import { downloadCsv, toCsv } from "@/list/csv"
import { openInNewTab } from "@/links"
import { usePublishRecord } from "@/registry/context"
import { useRefreshModes } from "@/registry/data"
import { useLive } from "@/realtime"
import { listBusy } from "@/list/useRecordList"
import { useListRoute } from "@/list/listRoute"
import { usePageLayout } from "@/list/pageLayout"
import type { Condition } from "@/list/filters"
import {
	LOAD_FILTER_FIELDS,
	LOAD_GROUPS,
	LOAD_HIDDEN,
	LOAD_LIST_PAGE,
	LOAD_PINNED,
	LOAD_SORTS,
	loadColumns,
	loadSearchArgs,
	pageTotalsText,
} from "@/modules/loads"
import { useLayout } from "@/stores/layout"
import { useSession } from "@/stores/session"
import { OVERLAY_PANELS_BELOW, useBelow } from "@/viewport"
import { STATUS_CATEGORIES, type LoadRow, type SearchResult } from "@/types"

const PAGE_SIZE = 30 // canvas: "Rows per Page 30"

const route = useRoute()
const router = useRouter()
const session = useSession()
const currency = session.boot?.currency ?? null
const allColumns = loadColumns(currency)
const baseColumns = defaultState(allColumns, LOAD_PINNED, LOAD_HIDDEN)

// The module's views (brief 0015); the choice is saved with the list layout and kept in the URL (?view=).
const VIEWS: ViewOption[] = [
	{ key: "list", label: __("List View"), icon: "viewList", ready: true },
	{ key: "report", label: __("Report View"), icon: "viewReport", ready: true },
	{ key: "kanban", label: __("Kanban View"), icon: "viewKanban", ready: true },
	{ key: "calendar", label: __("Calendar View"), icon: "viewCalendar", ready: true },
]
const isView = (v: unknown): v is string => VIEWS.some((x) => x.ready && x.key === v)

type ListLayout = {
	columns: ColumnState
	sort: Sort[]
	filters: Condition[]
	groupBy: string | null
	view: string
}
const layout = usePageLayout<ListLayout>(LOAD_LIST_PAGE, (saved) => ({
	view: isView(saved?.view) ? (saved?.view as string) : "list",
	columns: normalizeState(saved?.columns, baseColumns),
	sort: Array.isArray(saved?.sort) ? saved.sort.filter((s) => s && typeof s.field === "string") : [],
	filters: Array.isArray(saved?.filters)
		? saved.filters.filter((c) => LOAD_FILTER_FIELDS.some((f) => f.key === c?.field))
		: [],
	groupBy: LOAD_GROUPS.some((g) => g.key === saved?.groupBy) ? (saved?.groupBy as string) : null,
}))

const query = ref(String(route.query.q || ""))
const rows = ref<LoadRow[]>([])
const total = ref(0)
const page = ref(0)
const cursors = ref<(string | null)[]>([null]) // the cursor for each page reached so far
const hasMore = ref(false)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const selected = ref(new Set<string>())
const selectedRows = new Map<string, LoadRow>() // rows picked on any page, for Export Selected
const settingsOpen = ref(false)
const refreshModes = useRefreshModes() // what keeps the list current, as its block allows (brief 0031)
const filterButton = ref<{ toggle: () => void } | null>(null)
const group = computed(() => LOAD_GROUPS.find((g) => g.key === layout.state.value.groupBy))

const columns = computed(() => layoutColumns(allColumns, layout.state.value.columns))
const view = computed(() => layout.state.value.view)
type LoadsView = { reload: (quiet?: boolean) => void; busy?: () => boolean }
const reportView = ref<LoadsView | null>(null)
const kanbanView = ref<LoadsView | null>(null)
const calendarView = ref<LoadsView | null>(null)
// What the list searches with; the Report uses the same, so switching views keeps search and filters.
const searchArgs = computed(() => ({
	query: appliedQuery.value,
	...loadSearchArgs(layout.state.value.filters),
}))
const appliedQuery = ref(String(route.query.q || ""))
const pageTotals = computed(() => (rows.value.length ? pageTotalsText(rows.value, currency) : ""))

let lookup = 0 // the latest calendar preview lookup (previewByNumber); start() drops one on its way
let latest = 0 // an older answer arriving later never replaces a newer one
// quiet: someone else changed a load (brief 0031). The rows, selection and preview stay while it reads, and a network
// failure leaves them as they were.
async function fetchPage(target: number, quiet = false) {
	if (target < 0 || target >= cursors.value.length) return
	const mine = ++latest
	if (!quiet) {
		loading.value = true
		error.value = null
	}
	try {
		const result = await get<SearchResult>("vecto.api.load.search", {
			query: query.value,
			...loadSearchArgs(layout.state.value.filters),
			sort: layout.state.value.sort.length ? layout.state.value.sort : undefined,
			group_by: group.value?.field,
			cursor: cursors.value[target],
			limit: PAGE_SIZE,
		})
		if (mine !== latest) return
		rows.value = result.items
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
		if (mine === latest && !quiet) loading.value = false
	}
}

function reload() {
	router.replace({
		query: { ...(query.value && { q: query.value }), ...(view.value !== "list" && { view: view.value }) },
	})
	start()
}

function start() {
	appliedQuery.value = query.value
	cursors.value = [null]
	clearSelection()
	previewRow.value = null
	lookup++ // a calendar lookup still on its way doesn't open a preview in the new view
	fetchPage(0)
}

function clearSearch() {
	query.value = ""
	setLayout({ filters: [] })
}

function setLayout(patch: Partial<ListLayout>) {
	if (Object.keys(patch).some((k) => layout.locked(k))) return
	layout.state.value = { ...layout.state.value, ...patch }
	reload()
}

function applyFilters(conditions: Condition[]) {
	setLayout({ filters: conditions })
}

function currentView(): LoadsView | null {
	if (view.value === "report") return reportView.value
	if (view.value === "kanban") return kanbanView.value
	if (view.value === "calendar") return calendarView.value
	return null
}

function refresh(quiet = false) {
	const other = currentView()
	if (other) other.reload(quiet)
	else fetchPage(page.value, quiet)
}

// A change to any load reads the current view again, unless the user is working on it (decision 3): loads picked, a
// dialog or the column settings open, a card being dragged. Then it waits and catches up when they're done; with loads
// picked the selection bar says how many changed and Refresh reads them now, keeping the selection (board 194).
const live = useLive(
	() => layout.ready.value && refresh(true),
	() => ({
		doctypes: ["Load Order"],
		modes: refreshModes,
		busy: () =>
			loading.value || listBusy(selected.value.size, settingsOpen.value) || !!currentView()?.busy?.(),
	}),
)

function setView(next: string) {
	if (!isView(next) || next === view.value || layout.locked("view")) return
	setLayout({ view: next })
}

function onSort(field: string, add: boolean) {
	setLayout({ sort: nextSort(layout.state.value.sort, field, add) })
}

function updateColumns(next: ColumnState) {
	if (layout.locked("columns")) return
	layout.state.value = { ...layout.state.value, columns: next }
}

function resetColumns() {
	updateColumns(baseColumns)
}

function toggle(row: LoadRow) {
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

function clearSelection() {
	selected.value = new Set()
	selectedRows.clear()
}

function exportSelected() {
	const rows = [...selected.value].map((name) => selectedRows.get(name)).filter((r): r is LoadRow => !!r)
	const stamp = new Date().toISOString().slice(0, 10)
	downloadCsv(`loads-${stamp}.csv`, toCsv(columns.value, rows))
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

// Click opens the Record Preview (canvas board 03); double-click or Enter opens the load page.
const shellLayout = useLayout()
const overlayPanels = useBelow(OVERLAY_PANELS_BELOW)
const previewRow = ref<LoadRow | null>(null)
// The previewed load is this block's selected record, for blocks bound to it (brief 0024).
const { followed } = usePublishRecord(
	() =>
		previewRow.value && {
			doctype: "Load Order",
			name: previewRow.value.name,
			title: previewRow.value.load_number,
		},
)

function preview(row: LoadRow) {
	previewRow.value = row
	if (followed.value) return // another block shows it; no side panel opens here
	// One side panel at a time: the assistant makes room unless a role keeps it open.
	if (shellLayout.chat.open && !shellLayout.locked("chat.open")) shellLayout.set("chat.open", false)
}

// Calendar events carry the load number: find the load's row and open its Record Preview. Only the latest lookup
// lands: another selection, closing the preview or changing the view since drops an answer still on its way.
watch(previewRow, () => lookup++)
async function previewByNumber(loadNumber: string) {
	const mine = ++lookup
	try {
		const result = await get<SearchResult>("vecto.api.load.search", { query: loadNumber, limit: 5 })
		if (mine !== lookup) return
		const row = result.items.find((r) => r.load_number === loadNumber)
		if (row) preview(row)
	} catch {
		/* the preview is a convenience; the calendar stays usable */
	}
}

// New Load (brief 0016): the dialog creates a Draft; then the list shows it in the Record Preview, or the form opens.
const canCreate = computed(() => !!session.boot?.can_create_load)
const newLoadOpen = ref(false)
function onCreated(created: { load: string; load_number: string }, openForm: boolean) {
	if (openForm) {
		router.push({ name: "load", params: { loadRef: created.load_number } })
		return
	}
	toast.success(__("{0} created as Draft", [created.load_number]))
	refresh()
	previewByNumber(created.load_number)
}

// A Kanban move changed this load's status: the open preview shows the new status and refetches its summary.
function onMoved(name: string, toStatus: string) {
	if (previewRow.value?.name === name) previewRow.value = { ...previewRow.value, status: toStatus }
}

function openForm(row: LoadRow, changeStatus = false) {
	router.push({
		name: "load",
		params: { loadRef: row.load_number || row.name },
		...(changeStatus && { query: { action: "change-status" } }),
	})
}

// The load page's URL, so rows can open in a new tab and be copied as links.
function loadHref(row: LoadRow) {
	return router.resolve({ name: "load", params: { loadRef: row.load_number || row.name } }).href
}

// Right-click menu: Open in New Tab and Copy Link come from the table; these sit between them.
function rowMenu(row: LoadRow) {
	return [
		{ label: __("Open Load"), icon: "lucide-maximize-2", onClick: () => openForm(row) },
		{ label: __("Preview"), icon: "lucide-panel-right", onClick: () => preview(row) },
	]
}

function rowActions(row: LoadRow) {
	return [
		{ label: __("Preview"), icon: "lucide-panel-right", onClick: () => preview(row) },
		{ label: __("Open Load"), icon: "lucide-maximize-2", onClick: () => openForm(row) },
		{
			label: __("Open in New Tab"),
			icon: "lucide-external-link",
			onClick: () => openInNewTab(loadHref(row)),
		},
	]
}

// Every match for a text (See All in Search Everything), as a list: the saved filters and view are set aside for
// this visit.
function showAll(text: string) {
	query.value = text
	layout.applyOnce({ filters: [], view: "list" })
	start()
}

const { asked } = useListRoute({
	search(text, all) {
		if (!layout.ready.value)
			query.value = appliedQuery.value = text // the first load reads the link
		else if (all) showAll(text)
		else if (text !== query.value) {
			query.value = text
			reload()
		}
	},
	create: () => canCreate.value && (newLoadOpen.value = true),
})

// Home links here with ?category=X and Customers with ?customer=ID&customer_title=Name: show those loads (a
// one-off filter, not saved).
function categoryFromRoute(): Condition[] | null {
	const category = String(route.query.category || "")
	if ((STATUS_CATEGORIES as readonly string[]).includes(category))
		return [{ field: "status_category", op: "Is", value: [category] }]
	// A carrier's View Loads: the same, by assigned carrier (brief 0022).
	const carrier = String(route.query.carrier || "")
	if (carrier)
		return [
			{
				field: "carrier",
				op: "Is",
				value: carrier,
				label: String(route.query.carrier_title || carrier),
			},
		]
	const customer = String(route.query.customer || "")
	if (customer)
		return [
			{
				field: "customer",
				op: "Is",
				value: customer,
				label: String(route.query.customer_title || customer),
			},
		]
	return null
}

// R refreshes and F opens the filters (canvas board 05), unless the user is typing.
function onKey(event: KeyboardEvent) {
	const el = event.target as HTMLElement | null
	if (
		event.metaKey ||
		event.ctrlKey ||
		event.altKey ||
		(el && ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName))
	)
		return
	// Esc closes the top layer only: an open menu or dialog first, the preview after.
	if (event.key === "Escape" && previewRow.value) {
		if (!document.querySelector('[role="menu"], [role="dialog"]')) previewRow.value = null
	} else if (event.key === "r" || event.key === "R") refresh()
	else if ((event.key === "n" || event.key === "N") && canCreate.value) newLoadOpen.value = true
	else if (event.key === "f" || event.key === "F") filterButton.value?.toggle()
}

onMounted(async () => {
	window.addEventListener("keydown", onKey)
	await layout.load()
	if (asked().all) return showAll(asked().query)
	const fromRoute = categoryFromRoute()
	// A link's filter applies to this visit only; the user's saved filters stay as they were.
	if (fromRoute) layout.applyOnce({ filters: fromRoute })
	// A link with ?view= opens that view (and remembers it, as choosing it would).
	if (isView(route.query.view) && route.query.view !== view.value)
		layout.state.value = { ...layout.state.value, view: route.query.view }
	fetchPage(0)
})
onBeforeUnmount(() => window.removeEventListener("keydown", onKey))
</script>
