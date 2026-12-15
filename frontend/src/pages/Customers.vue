<template>
	<!-- Customers list (brief 0021, canvas boards 45, 116, 117): the Loads list framework with customer columns, credit
	     badges, filters, sort, group, column settings, paging, a Record Preview and New Customer. -->
	<div class="flex h-full min-h-0 flex-col">
		<Teleport defer to="#page-actions">
			<Button
				v-if="canCreate"
				variant="solid"
				:label="__('New Customer')"
				:tooltip="__('New Customer (N)')"
				@click="newOpen = true"
			/>
		</Teleport>
		<NewCustomerDialog v-if="canCreate" v-model:open="newOpen" @created="onCreated" />
		<NewLoadDialog
			v-if="session.boot?.can_create_load"
			v-model:open="newLoadOpen"
			:shipper="newLoadFor"
			@created="onLoadCreated"
		/>
		<div
			role="toolbar"
			:aria-label="__('View Toolbar')"
			class="flex h-10 shrink-0 items-center gap-1.5 border-b border-vecto-line bg-vecto-raised pl-3 pr-2"
		>
			<SelectionBar
				v-if="selected.size"
				:count="selected.size"
				@export="exportSelected"
				@clear="clearSelection"
			/>
			<template v-else>
				<span class="px-1.5 font-semibold">
					{{ __("All Customers") }}
					<span class="text-label font-normal text-vecto-ink-muted">{{ total }}</span>
				</span>
				<TextInput
					v-model="query"
					type="search"
					:aria-label="__('Search Customers')"
					:placeholder="__('Search customer name or code…')"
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
					:fields="CUSTOMER_FILTER_FIELDS"
					:applied="layout.state.value.filters"
					:view-name="__('All Customers')"
					@apply="(conditions: Condition[]) => setLayout({ filters: conditions })"
				/>
				<ToolbarMenus
					:sort-fields="CUSTOMER_SORTS"
					:sorts="layout.state.value.sort"
					:groups="CUSTOMER_GROUPS"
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
					@click="fetchPage(page)"
				>
					<template #icon><VIcon name="refresh" :stroke-width="1.8" /></template>
				</Button>
			</div>
		</div>

		<div class="relative flex min-h-0 flex-1">
			<div class="relative isolate min-h-0 min-w-0 flex-1 overflow-auto bg-vecto-raised">
				<div
					v-if="error"
					role="alert"
					class="m-6 flex items-center gap-3 rounded-4 border border-vecto-danger-tint bg-vecto-danger-tint px-4 py-3.5 text-vecto-danger-ink"
				>
					<span class="flex-1"
						><b>{{ __("Couldn't load customers.") }}</b> {{ error.errors[0]?.message }}
						{{ __("Your search is kept.") }}</span
					>
					<Button :label="__('Retry')" @click="fetchPage(page)" />
				</div>
				<template v-else>
					<DataTable
						:columns="columns"
						:rows="rows"
						:row-key="(r: CustomerRow) => r.name"
						:row-label="(r: CustomerRow) => r.shipper_name"
						:sorts="layout.state.value.sort"
						:density="layout.state.value.columns.density"
						:selected="selected"
						:loading="loading && !rows.length"
						:group-of="group?.value"
						:active-key="previewRow?.name ?? null"
						:row-href="customerHref"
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
								@reset="updateColumns(baseColumns)"
								@close="settingsOpen = false"
							/>
						</template>
						<template #row-actions="{ row }">
							<Dropdown :options="rowActions(row)">
								<IconButton
									:label="__('Actions for {0}', [row.shipper_name])"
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
						:title="filtered ? __('No Customers Match') : __('No Customers Yet')"
						:text="
							filtered
								? __('Try another search or filter.')
								: __('Add your first customer to book loads for them.')
						"
					>
						<Button
							v-if="filtered"
							:label="__('Clear Search and Filters')"
							class="mt-2"
							@click="clearSearch"
						/>
						<Button
							v-else-if="canCreate"
							variant="solid"
							:label="__('New Customer')"
							class="mt-2"
							@click="newOpen = true"
						/>
					</EmptyState>
				</template>
			</div>
			<CustomerPreview
				v-if="previewRow"
				:row="previewRow"
				:overlay="overlayPanels"
				:can-create-load="!!session.boot?.can_create_load"
				@new-load="openNewLoad"
				@view-loads="viewLoads"
				@open="openForm"
				@close="previewRow = null"
			/>
		</div>

		<PagingFooter
			:page="page"
			:size="PAGE_SIZE"
			:shown="rows.length"
			:total="total"
			:noun="__('Customers')"
			:has-more="hasMore"
			totals=""
			@page="fetchPage"
		/>
	</div>
</template>

<script setup lang="ts">
import { __ } from "@/translate"
import { computed, onBeforeUnmount, onMounted, ref } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button, Dropdown, TextInput, toast } from "frappe-ui"
import ColumnSettings from "@/components/list/ColumnSettings.vue"
import DataTable from "@/components/list/DataTable.vue"
import FilterButton from "@/components/list/FilterButton.vue"
import PagingFooter from "@/components/list/PagingFooter.vue"
import SelectionBar from "@/components/list/SelectionBar.vue"
import ToolbarMenus from "@/components/list/ToolbarMenus.vue"
import CustomerPreview from "@/components/customers/CustomerPreview.vue"
import NewCustomerDialog from "@/components/customers/NewCustomerDialog.vue"
import NewLoadDialog from "@/components/loads/NewLoadDialog.vue"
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
import type { Condition } from "@/list/filters"
import { usePageLayout } from "@/list/pageLayout"
import {
	CUSTOMER_FILTER_FIELDS,
	CUSTOMER_GROUPS,
	CUSTOMER_HIDDEN,
	CUSTOMER_LIST_PAGE,
	CUSTOMER_PINNED,
	CUSTOMER_SORTS,
	customerColumns,
	customerSearchArgs,
} from "@/modules/customers"
import { useLayout } from "@/stores/layout"
import { useSession } from "@/stores/session"
import { OVERLAY_PANELS_BELOW, useBelow } from "@/viewport"
import type { CustomerRow, CustomerSearchResult } from "@/types"

const PAGE_SIZE = 30

const route = useRoute()
const router = useRouter()
const session = useSession()
const allColumns = customerColumns()
const baseColumns = defaultState(allColumns, CUSTOMER_PINNED, CUSTOMER_HIDDEN)

type ListLayout = { columns: ColumnState; sort: Sort[]; filters: Condition[]; groupBy: string | null }
const layout = usePageLayout<ListLayout>(CUSTOMER_LIST_PAGE, (saved) => ({
	columns: normalizeState(saved?.columns, baseColumns),
	sort: Array.isArray(saved?.sort) ? saved.sort.filter((s) => s && typeof s.field === "string") : [],
	filters: Array.isArray(saved?.filters)
		? saved.filters.filter((c) => CUSTOMER_FILTER_FIELDS.some((f) => f.key === c?.field))
		: [],
	groupBy: CUSTOMER_GROUPS.some((g) => g.key === saved?.groupBy) ? (saved?.groupBy as string) : null,
}))

const query = ref(String(route.query.q || ""))
const rows = ref<CustomerRow[]>([])
const total = ref(0)
const page = ref(0)
const cursors = ref<(string | null)[]>([null])
const hasMore = ref(false)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const selected = ref(new Set<string>())
const selectedRows = new Map<string, CustomerRow>()
const settingsOpen = ref(false)
const filterButton = ref<{ toggle: () => void } | null>(null)
const group = computed(() => CUSTOMER_GROUPS.find((g) => g.key === layout.state.value.groupBy))
const columns = computed(() => layoutColumns(allColumns, layout.state.value.columns))
const filtered = computed(() => !!query.value || layout.state.value.filters.length > 0)

async function fetchPage(target: number) {
	if (target < 0 || target >= cursors.value.length) return
	loading.value = true
	error.value = null
	// Group By keeps a group's rows together: its field sorts first.
	const sort = [
		...(group.value ? [{ field: group.value.field, dir: "asc" }] : []),
		...layout.state.value.sort.filter((s) => s.field !== group.value?.field),
	]
	try {
		const result = await get<CustomerSearchResult>("vecto.api.customer.search", {
			query: query.value,
			...customerSearchArgs(layout.state.value.filters),
			sort: sort.length ? sort : undefined,
			cursor: cursors.value[target],
			limit: PAGE_SIZE,
		})
		rows.value = result.items
		// The open preview shows the refetched figures (credit changes when a load is created).
		const fresh = previewRow.value && result.items.find((r) => r.name === previewRow.value?.name)
		if (fresh) previewRow.value = fresh
		total.value = result.total
		hasMore.value = result.has_more
		page.value = target
		cursors.value = [...cursors.value.slice(0, target + 1), result.next_cursor]
	} catch (e) {
		error.value = e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	} finally {
		loading.value = false
	}
}

function reload() {
	router.replace({ query: query.value ? { q: query.value } : {} })
	cursors.value = [null]
	clearSelection()
	previewRow.value = null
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

function onSort(field: string, add: boolean) {
	setLayout({ sort: nextSort(layout.state.value.sort, field, add) })
}

function updateColumns(next: ColumnState) {
	if (layout.locked("columns")) return
	layout.state.value = { ...layout.state.value, columns: next }
}

function toggle(row: CustomerRow) {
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
	const picked = [...selected.value].map((n) => selectedRows.get(n)).filter((r): r is CustomerRow => !!r)
	downloadCsv(`customers-${new Date().toISOString().slice(0, 10)}.csv`, toCsv(columns.value, picked))
}

// Click opens the Record Preview; one side panel at a time, as on Loads.
const shellLayout = useLayout()
const overlayPanels = useBelow(OVERLAY_PANELS_BELOW)
const previewRow = ref<CustomerRow | null>(null)
function preview(row: CustomerRow) {
	previewRow.value = row
	if (shellLayout.chat.open && !shellLayout.locked("chat.open")) shellLayout.set("chat.open", false)
}

// Double-click, Enter or the name opens the Customer Form; the name is a real link for new tabs.
function openForm(row: CustomerRow) {
	router.push({ name: "customer", params: { customerId: row.name } })
}
function customerHref(row: CustomerRow) {
	return router.resolve({ name: "customer", params: { customerId: row.name } }).href
}
function rowMenu(row: CustomerRow) {
	return [
		{ label: __("Open Customer"), icon: "lucide-maximize-2", onClick: () => openForm(row) },
		{ label: __("Preview"), icon: "lucide-panel-right", onClick: () => preview(row) },
	]
}

function rowActions(row: CustomerRow) {
	return [
		{ label: __("Preview"), icon: "lucide-panel-right", onClick: () => preview(row) },
		{ label: __("Open Customer"), icon: "lucide-maximize-2", onClick: () => openForm(row) },
		{ label: __("View Loads"), icon: "lucide-truck", onClick: () => viewLoads(row) },
	]
}

// The Loads list filtered to this customer (a one-off filter, as Home's category links).
function viewLoads(row: CustomerRow) {
	router.push({ name: "loads", query: { customer: row.name, customer_title: row.shipper_name } })
}

const canCreate = computed(() => !!session.boot?.can_create_customer)
const newOpen = ref(false)
function onCreated(created: { customer: string; shipper_name: string }) {
	toast.success(__("{0} created", [created.shipper_name]))
	query.value = created.shipper_name
	reload()
}

// New Load from the preview starts with this customer chosen.
const newLoadOpen = ref(false)
const newLoadFor = ref<{ name: string; title: string } | null>(null)
function openNewLoad(row: CustomerRow) {
	newLoadFor.value = { name: row.name, title: row.shipper_name }
	newLoadOpen.value = true
}
function onLoadCreated(created: { load: string; load_number: string }, openForm: boolean) {
	if (openForm) router.push({ name: "load", params: { loadRef: created.load_number } })
	else toast.success(__("{0} created as Draft", [created.load_number]))
	fetchPage(page.value)
}

// R refreshes, F opens the filters and N adds a customer, unless the user is typing.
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
	else if ((event.key === "n" || event.key === "N") && canCreate.value) newOpen.value = true
	else if (event.key === "f" || event.key === "F") filterButton.value?.toggle()
}

onMounted(async () => {
	window.addEventListener("keydown", onKey)
	await layout.load()
	fetchPage(0)
})
onBeforeUnmount(() => window.removeEventListener("keydown", onKey))
</script>
