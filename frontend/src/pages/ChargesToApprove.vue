<template>
	<!-- Charges to Approve (brief 0038 part 2, boards 222, 222a): pending charges on the loads the user can see, with
	     why each waits. The list framework's search, filters, sort, columns and paging; a row opens its load's
	     Billing tab, where TMS Finance and TMS Admins approve or reject it. -->
	<div class="flex h-full min-h-0 flex-col" data-part="vecto.charge.pending">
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
				:noun="[__('charge'), __('charges')]"
				@refresh="refreshHeld"
				@export="exportSelected"
				@clear="clearSelection"
			/>
			<template v-else>
				<span class="px-1.5 font-semibold">
					{{ __("Waiting") }}
					<span class="text-label font-normal text-vecto-ink-muted">
						{{ __("{0} Charges", [total]) }}
					</span>
				</span>
				<TextInput
					v-model="query"
					type="search"
					:aria-label="__('Search Charges')"
					:placeholder="__('Search charges in this view')"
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
					:view-name="__('Waiting')"
					@apply="(conditions: Condition[]) => setLayout({ filters: conditions })"
				/>
				<ToolbarMenus
					:sort-fields="PENDING_SORTS"
					:sorts="layout.state.value.sort"
					:groups="PENDING_GROUPS"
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
						><b>{{ __("Couldn't load charges.") }}</b> {{ error.errors[0]?.message }}
						{{ __("Your search is kept.") }}</span
					>
					<Button :label="__('Retry')" @click="fetchPage(page)" />
				</div>
				<template v-else>
					<DataTable
						:columns="columns"
						:rows="rows"
						:row-key="(r: PendingRow) => r.name"
						:row-label="(r: PendingRow) => `${r.load_number} ${r.accessorial}`"
						:sorts="layout.state.value.sort"
						:density="layout.state.value.columns.density"
						:selected="selected"
						:loading="loading && !rows.length"
						:group-of="group?.value"
						:active-key="null"
						:row-href="loadHref"
						:row-menu="rowMenu"
						@sort="onSort"
						@resize="
							(key: string, w: number) =>
								updateColumns(resizeColumn(layout.state.value.columns, key, w))
						"
						@open="openLoad"
						@open-form="openLoad"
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
									:label="__('Actions for {0}', [`${row.load_number} ${row.accessorial}`])"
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
						:title="filtered ? __('No Charges Match') : __('Nothing waiting')"
						:text="
							filtered
								? __('Try another search or filter.')
								: __(
										'Unplanned charges over their automatic limit, or missing a receipt, show up here for TMS Finance and TMS Admins.',
									)
						"
					>
						<Button
							v-if="filtered"
							:label="__('Clear Search and Filters')"
							class="mt-2"
							@click="clearSearch"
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
			:noun="__('Charges')"
			:has-more="hasMore"
			totals=""
			@page="fetchPage"
		/>
	</div>
</template>

<script setup lang="ts">
import { useRouter } from "vue-router"
import { Button, Dropdown, TextInput } from "frappe-ui"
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
	PENDING_GROUPS,
	PENDING_HIDDEN,
	PENDING_LIST_PAGE,
	PENDING_PINNED,
	PENDING_SORTS,
	pendingColumns,
	pendingFilterFields,
	pendingSearchArgs,
	type PendingRow,
} from "@/modules/charges"
import { __ } from "@/translate"

const router = useRouter()
const allColumns = pendingColumns()
const filterFields = pendingFilterFields()

const {
	pageSize: PAGE_SIZE,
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
} = useRecordList<PendingRow>({
	doctype: "Load Order",
	title: (r) => `${r.load_number} ${r.accessorial}`,
	page: PENDING_LIST_PAGE,
	method: "vecto.api.charge.pending",
	columns: allColumns,
	pinned: PENDING_PINNED,
	hidden: PENDING_HIDDEN,
	filterFields,
	groups: PENDING_GROUPS,
	searchArgs: pendingSearchArgs,
	csvName: "charges-to-approve",
})

// A row, Enter or the load number opens the load's Billing tab at its charges.
function openLoad(row: PendingRow) {
	router.push({ name: "load", params: { loadRef: row.load_number, tab: "billing" } })
}
function loadHref(row: PendingRow) {
	return router.resolve({ name: "load", params: { loadRef: row.load_number, tab: "billing" } }).href
}
function rowMenu(row: PendingRow) {
	return [{ label: __("Open Load"), icon: "lucide-maximize-2", onClick: () => openLoad(row) }]
}
</script>
