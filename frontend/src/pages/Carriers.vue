<template>
	<!-- Carriers list (brief 0022, canvas board 15): the list framework with compliance badges, filters, sort, group,
	     column settings, paging, a Record Preview and New Carrier. -->
	<div class="flex h-full min-h-0 flex-col">
		<Teleport defer to="#page-actions">
			<Button
				v-if="canCreate"
				variant="solid"
				:label="__('New Carrier')"
				:tooltip="__('New Carrier (N)')"
				@click="newOpen = true"
			/>
		</Teleport>
		<NewCarrierDialog v-if="canCreate" v-model:open="newOpen" @created="onCreated" />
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
				:noun="[__('carrier'), __('carriers')]"
				@refresh="refreshHeld"
				@export="exportSelected"
				@clear="clearSelection"
			/>
			<template v-else>
				<span class="px-1.5 font-semibold">
					{{ __("All Carriers") }}
					<span class="text-label font-normal text-vecto-ink-muted">{{ total }}</span>
				</span>
				<TextInput
					v-model="query"
					type="search"
					:aria-label="__('Search Carriers')"
					:placeholder="__('Search carrier name, MC or USDOT…')"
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
					:fields="CARRIER_FILTER_FIELDS"
					:applied="layout.state.value.filters"
					:view-name="__('All Carriers')"
					@apply="(conditions: Condition[]) => setLayout({ filters: conditions })"
				/>
				<ToolbarMenus
					:sort-fields="CARRIER_SORTS"
					:sorts="layout.state.value.sort"
					:groups="CARRIER_GROUPS"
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
						><b>{{ __("Couldn't load carriers.") }}</b> {{ error.errors[0]?.message }}
						{{ __("Your search is kept.") }}</span
					>
					<Button :label="__('Retry')" @click="fetchPage(page)" />
				</div>
				<template v-else>
					<DataTable
						:columns="columns"
						:rows="rows"
						:row-key="(r: CarrierRow) => r.name"
						:row-label="(r: CarrierRow) => r.carrier_name"
						:sorts="layout.state.value.sort"
						:density="layout.state.value.columns.density"
						:selected="selected"
						:loading="loading && !rows.length"
						:group-of="group?.value"
						:active-key="previewRow?.name ?? null"
						:row-href="carrierHref"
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
									:label="__('Actions for {0}', [row.carrier_name])"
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
						:title="filtered ? __('No Carriers Match') : __('No Carriers Yet')"
						:text="
							filtered
								? __('Try another search or filter.')
								: __('Add a carrier to tender loads to it.')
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
							:label="__('New Carrier')"
							class="mt-2"
							@click="newOpen = true"
						/>
					</EmptyState>
				</template>
			</div>
			<CarrierPreview
				v-if="previewRow && !followed"
				:row="previewRow"
				:overlay="overlayPanels"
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
			:noun="__('Carriers')"
			:has-more="hasMore"
			totals=""
			@page="fetchPage"
		/>
	</div>
</template>

<script setup lang="ts">
import { __ } from "@/translate"
import { computed, ref } from "vue"
import { useRouter } from "vue-router"
import { Button, Dropdown, TextInput, toast } from "frappe-ui"
import ColumnSettings from "@/components/list/ColumnSettings.vue"
import DataTable from "@/components/list/DataTable.vue"
import FilterButton from "@/components/list/FilterButton.vue"
import PagingFooter from "@/components/list/PagingFooter.vue"
import SelectionBar from "@/components/list/SelectionBar.vue"
import ToolbarMenus from "@/components/list/ToolbarMenus.vue"
import CarrierPreview from "@/components/carriers/CarrierPreview.vue"
import NewCarrierDialog from "@/components/carriers/NewCarrierDialog.vue"
import EmptyState from "@/components/EmptyState.vue"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import { resizeColumn } from "@/list/columns"
import type { Condition } from "@/list/filters"
import { useRecordList } from "@/list/useRecordList"
import {
	CARRIER_FILTER_FIELDS,
	CARRIER_GROUPS,
	CARRIER_HIDDEN,
	CARRIER_LIST_PAGE,
	CARRIER_PINNED,
	CARRIER_SORTS,
	carrierColumns,
	carrierSearchArgs,
	upgradeCarrierFilter,
} from "@/modules/carriers"
import { useSession } from "@/stores/session"
import type { CarrierRow } from "@/types"

const router = useRouter()
const session = useSession()
const allColumns = carrierColumns()
const canCreate = computed(() => !!session.boot?.can_create_carrier)
const newOpen = ref(false)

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
	held,
	refreshHeld,
	stale,
} = useRecordList<CarrierRow>({
	doctype: "Carrier",
	title: (r) => r.carrier_name,
	page: CARRIER_LIST_PAGE,
	method: "vecto.api.carrier.search",
	columns: allColumns,
	pinned: CARRIER_PINNED,
	hidden: CARRIER_HIDDEN,
	filterFields: CARRIER_FILTER_FIELDS,
	groups: CARRIER_GROUPS,
	searchArgs: carrierSearchArgs,
	upgradeFilter: upgradeCarrierFilter,
	csvName: "carriers",
	onNew: () => canCreate.value && (newOpen.value = true),
})

// Double-click, Enter or the name opens the Carrier Form; the name is a real link for new tabs.
function openForm(row: CarrierRow) {
	router.push({ name: "carrier", params: { carrierId: row.name } })
}
function carrierHref(row: CarrierRow) {
	return router.resolve({ name: "carrier", params: { carrierId: row.name } }).href
}
function rowMenu(row: CarrierRow) {
	return [
		{ label: __("Open Carrier"), icon: "lucide-maximize-2", onClick: () => openForm(row) },
		{ label: __("Preview"), icon: "lucide-panel-right", onClick: () => preview(row) },
	]
}
function rowActions(row: CarrierRow) {
	return [
		{ label: __("Preview"), icon: "lucide-panel-right", onClick: () => preview(row) },
		{ label: __("Open Carrier"), icon: "lucide-maximize-2", onClick: () => openForm(row) },
		{ label: __("View Loads"), icon: "lucide-truck", onClick: () => viewLoads(row) },
	]
}

// The Loads list filtered to this carrier (a one-off filter for that visit).
function viewLoads(row: CarrierRow) {
	router.push({ name: "loads", query: { carrier: row.name, carrier_title: row.carrier_name } })
}

function onCreated(created: { name: string; title: string }) {
	toast.success(__("{0} created", [created.title]))
	query.value = created.title
	reload()
}
</script>
