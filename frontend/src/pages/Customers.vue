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
				:held="held"
				:pending="stale"
				:noun="[__('customer'), __('customers')]"
				@refresh="refreshHeld"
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
				v-if="previewRow && !followed"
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
import { computed, ref } from "vue"
import { useRouter } from "vue-router"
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
import { resizeColumn } from "@/list/columns"
import type { Condition } from "@/list/filters"
import { useRecordList } from "@/list/useRecordList"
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
import { useSession } from "@/stores/session"
import type { CustomerRow } from "@/types"

const router = useRouter()
const session = useSession()
const allColumns = customerColumns()
const canCreate = computed(() => !!session.boot?.can_create_customer)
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
} = useRecordList<CustomerRow>({
	doctype: "Shipper",
	title: (r) => r.shipper_name,
	page: CUSTOMER_LIST_PAGE,
	method: "vecto.api.customer.search",
	columns: allColumns,
	pinned: CUSTOMER_PINNED,
	hidden: CUSTOMER_HIDDEN,
	filterFields: CUSTOMER_FILTER_FIELDS,
	groups: CUSTOMER_GROUPS,
	searchArgs: customerSearchArgs,
	csvName: "customers",
	onNew: () => canCreate.value && (newOpen.value = true),
})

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
</script>
