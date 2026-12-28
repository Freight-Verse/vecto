<template>
	<!-- Rate Sheets (brief 0041 part 1b, boards 67, 227–231): each party's lane rates for a date range. Views All
	     Sheets and Active Sheets (pricing today); a row or its number opens the sheet. New Rate Sheet makes a Draft.
	     No access is the block's own state (board 230). -->
	<div class="flex h-full min-h-0 flex-col" data-part="vecto.rating.rate_sheets">
		<Teleport defer to="#page-actions">
			<Button
				v-if="canCreate"
				variant="solid"
				:label="__('New Rate Sheet')"
				:tooltip="__('New Rate Sheet (N)')"
				@click="newOpen = true"
			/>
		</Teleport>
		<NewRateSheetDialog v-if="canCreate" v-model:open="newOpen" @created="onCreated" />
		<div
			role="toolbar"
			:aria-label="__('View Toolbar')"
			class="flex h-10 shrink-0 items-center gap-1.5 border-b border-vecto-line bg-vecto-raised pl-3 pr-2"
		>
			<SelectionBar
				v-if="selected.size"
				:count="selected.size"
				:held="held"
				:pending="stale"
				:noun="[__('rate sheet'), __('rate sheets')]"
				@refresh="refreshHeld"
				@export="exportSelected"
				@clear="clearSelection"
			/>
			<template v-else>
				<Dropdown :options="viewOptions">
					<button
						type="button"
						class="flex h-7 items-center gap-1 rounded-3 px-1.5 font-semibold hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
						:aria-label="__('View: {0}', [viewLabel(view)])"
					>
						{{ viewLabel(view) }}
						<span class="text-label font-normal text-vecto-ink-muted">
							{{ __("{0} Rate Sheets", [total]) }}
						</span>
						<VIcon name="chevronDown" :size="12" class="text-vecto-ink-muted" />
					</button>
				</Dropdown>
				<TextInput
					v-model="query"
					type="search"
					:aria-label="__('Search Rate Sheets')"
					:placeholder="__('Search rate sheets in this view')"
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
					:fields="filterFields"
					:applied="layout.state.value.filters"
					:view-name="viewLabel(view)"
					@apply="(conditions: Condition[]) => setLayout({ filters: conditions })"
				/>
				<ToolbarMenus
					:sort-fields="SHEET_SORTS"
					:sorts="layout.state.value.sort"
					:groups="SHEET_GROUPS"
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
						><b>{{ __("Couldn't load rate sheets.") }}</b> {{ error.errors[0]?.message }}
						{{ __("Your search is kept.") }}</span
					>
					<Button :label="__('Retry')" @click="fetchPage(page)" />
				</div>
				<template v-else>
					<DataTable
						:columns="columns"
						:rows="rows"
						:row-key="(r: RateSheetRow) => r.name"
						:row-label="(r: RateSheetRow) => r.rate_sheet_number"
						:sorts="layout.state.value.sort"
						:density="layout.state.value.columns.density"
						:selected="selected"
						:loading="loading && !rows.length"
						:group-of="group?.value"
						:active-key="null"
						:row-href="sheetHref"
						:row-menu="rowMenu"
						@sort="onSort"
						@resize="
							(key: string, w: number) =>
								updateColumns(resizeColumn(layout.state.value.columns, key, w))
						"
						@open="openSheet"
						@open-form="openSheet"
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
							<Dropdown :options="rowMenu(row)">
								<IconButton
									:label="__('Actions for {0}', [row.rate_sheet_number])"
									:tooltip="__('Row Actions')"
									side="left"
									class="!size-6"
								>
									<VIcon name="more" :size="14" :stroke-width="3" />
								</IconButton>
							</Dropdown>
						</template>
					</DataTable>
					<!-- Board 227: no sheets yet; a search or filter with no match. -->
					<EmptyState
						v-if="!loading && !rows.length"
						:title="
							filtered
								? __('No Rate Sheets Match')
								: view === 'active'
									? __('No Sheet Is Pricing Today')
									: __('No Rate Sheets Yet')
						"
						:text="
							filtered
								? __('Try another search or filter.')
								: view === 'active'
									? __('Activate a Draft, or look at All Sheets.')
									: __(
											'A rate sheet holds one customer\'s or carrier\'s rates by lane, for a date range. Quotes and new loads price from it.',
										)
						"
					>
						<Button
							v-if="filtered"
							:label="__('Clear Search and Filters')"
							class="mt-2"
							@click="clearSearch"
						/>
						<Button
							v-else-if="view === 'active'"
							:label="__('View All Sheets')"
							class="mt-2"
							@click="setView('all')"
						/>
						<Button
							v-else-if="canCreate"
							variant="solid"
							:label="__('New Rate Sheet')"
							class="mt-2"
							@click="newOpen = true"
						/>
					</EmptyState>
				</template>
			</div>
		</div>

		<PagingFooter
			:page="page"
			:size="PAGE_SIZE"
			:shown="rows.length"
			:total="total"
			:noun="__('Rate Sheets')"
			:has-more="hasMore"
			totals=""
			@page="fetchPage"
		/>
	</div>
</template>

<script setup lang="ts">
import { ref, watch, computed } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button, Dropdown, TextInput, toast } from "frappe-ui"
import NewRateSheetDialog from "@/components/rating/NewRateSheetDialog.vue"
import ColumnSettings from "@/components/list/ColumnSettings.vue"
import DataTable from "@/components/list/DataTable.vue"
import FilterButton from "@/components/list/FilterButton.vue"
import PagingFooter from "@/components/list/PagingFooter.vue"
import SelectionBar from "@/components/list/SelectionBar.vue"
import ToolbarMenus from "@/components/list/ToolbarMenus.vue"
import EmptyState from "@/components/EmptyState.vue"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import { resizeColumn } from "@/list/columns"
import type { Condition } from "@/list/filters"
import { useRecordList } from "@/list/useRecordList"
import {
	SHEET_GROUPS,
	SHEET_HIDDEN,
	SHEET_LIST_PAGE,
	SHEET_PINNED,
	SHEET_SORTS,
	sheetColumns,
	sheetFilterFields,
	sheetSearchArgs,
	viewLabel,
	type RateSheetRow,
	type SheetView,
} from "@/modules/rateSheets"
import { __ } from "@/translate"

const route = useRoute()
const router = useRouter()
const allColumns = sheetColumns()
const filterFields = sheetFilterFields()
const newOpen = ref(false)
// The view is in the address (?view=active), so a link or Back opens the same one.
const view = ref<SheetView>(route.query.view === "active" ? "active" : "all")

const {
	pageSize: PAGE_SIZE,
	last,
	baseColumns,
	layout,
	query,
	rows,
	total,
	page,
	hasMore,
	loading,
	error,
	selected,
	settingsOpen,
	filterButton,
	group,
	columns,
	filtered,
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
	held,
	refreshHeld,
	stale,
} = useRecordList<RateSheetRow>({
	doctype: "Rate Sheet",
	title: (r) => r.rate_sheet_number,
	page: SHEET_LIST_PAGE,
	method: "vecto.api.rate_sheet.search",
	columns: allColumns,
	pinned: SHEET_PINNED,
	hidden: SHEET_HIDDEN,
	filterFields,
	groups: SHEET_GROUPS,
	searchArgs: (conditions) => sheetSearchArgs(view.value, conditions),
	csvName: "rate-sheets",
	onNew: () => canCreate.value && (newOpen.value = true),
})

// The server says whether this user may create sheets (Account Manager, TMS Admin).
const canCreate = computed(() => !!last.value?.can_create)

const viewOptions = computed(() =>
	(["all", "active"] as SheetView[]).map((v) => ({
		label: viewLabel(v),
		icon: v === view.value ? "lucide-check" : undefined,
		onClick: () => setView(v),
	})),
)
async function setView(next: SheetView) {
	if (next === view.value) return
	view.value = next
	await router.replace({ query: { ...route.query, view: next === "active" ? "active" : undefined } })
	clearSelection()
	reload()
}
// Back, Forward or a link can change the view without the menu.
watch(
	() => route.query.view,
	(v) => {
		const next: SheetView = v === "active" ? "active" : "all"
		if (next === view.value) return
		view.value = next
		clearSelection()
		reload()
	},
)

function openSheet(row: RateSheetRow) {
	router.push({ name: "rate-sheet", params: { sheetRef: row.rate_sheet_number } })
}
function sheetHref(row: RateSheetRow) {
	return router.resolve({ name: "rate-sheet", params: { sheetRef: row.rate_sheet_number } }).href
}
function rowMenu(row: RateSheetRow) {
	return [{ label: __("Open Rate Sheet"), icon: "lucide-maximize-2", onClick: () => openSheet(row) }]
}

function onCreated(created: { rate_sheet_number: string }) {
	toast.success(__("{0} created as a Draft", [created.rate_sheet_number]))
	router.push({ name: "rate-sheet", params: { sheetRef: created.rate_sheet_number } })
}
</script>
