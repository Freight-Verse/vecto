<template>
	<!-- Freight Bills (brief 0040 part 2b, boards 208a, 211–211c): carriers' invoices with their audit against the
	     load's agreed carrier side. Views To Review (Received and Disputed) and All Bills; a row opens its Record
	     Preview, Enter or the number its page. Select bills, then Approve Matched; Upload Bill enters a new one. -->
	<div class="flex h-full min-h-0 flex-col" data-part="vecto.billing.freight_bills">
		<Teleport defer to="#page-actions">
			<Button
				v-if="canCreate"
				variant="solid"
				:label="__('Upload Bill')"
				:tooltip="__('New Freight Bill (N)')"
				@click="newOpen = true"
			/>
		</Teleport>
		<NewFreightBillDialog v-if="canCreate" v-model:open="newOpen" @created="onCreated" />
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
				:noun="[__('freight bill'), __('freight bills')]"
				@refresh="refreshHeld"
				@export="exportSelected"
				@clear="clearSelection"
			>
				<Button v-if="canCreate" variant="solid" @click="approving = true">
					{{ __("Approve Matched") }}
				</Button>
			</SelectionBar>
			<template v-else>
				<Dropdown :options="viewOptions">
					<button
						type="button"
						class="flex h-7 items-center gap-1 rounded-3 px-1.5 font-semibold hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
						:aria-label="__('View: {0}', [viewLabel(view)])"
					>
						{{ viewLabel(view) }}
						<span class="text-label font-normal text-vecto-ink-muted">
							{{ __("{0} Freight Bills", [total]) }}
						</span>
						<VIcon name="chevronDown" :size="12" class="text-vecto-ink-muted" />
					</button>
				</Dropdown>
				<TextInput
					v-model="query"
					type="search"
					:aria-label="__('Search Freight Bills')"
					:placeholder="__('Search freight bills in this view')"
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
					:sort-fields="BILL_SORTS"
					:sorts="layout.state.value.sort"
					:groups="BILL_GROUPS"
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
						><b>{{ __("Couldn't load freight bills.") }}</b> {{ error.errors[0]?.message }}
						{{ __("Your search is kept.") }}</span
					>
					<Button :label="__('Retry')" @click="fetchPage(page)" />
				</div>
				<template v-else>
					<DataTable
						:columns="columns"
						:rows="rows"
						:row-key="(r: BillRow) => r.name"
						:row-label="(r: BillRow) => r.bill_number"
						:sorts="layout.state.value.sort"
						:density="layout.state.value.columns.density"
						:selected="selected"
						:loading="loading && !rows.length"
						:group-of="group?.value"
						:active-key="previewRow?.name ?? null"
						:row-href="billHref"
						:row-menu="rowMenu"
						@sort="onSort"
						@resize="
							(key: string, w: number) =>
								updateColumns(resizeColumn(layout.state.value.columns, key, w))
						"
						@open="preview"
						@open-form="openBill"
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
									:label="__('Actions for {0}', [row.bill_number])"
									:tooltip="__('Row Actions')"
									side="left"
									class="!size-6"
								>
									<VIcon name="more" :size="14" :stroke-width="3" />
								</IconButton>
							</Dropdown>
						</template>
					</DataTable>
					<!-- Board 211: nothing waits for review. -->
					<EmptyState
						v-if="!loading && !rows.length"
						:title="
							filtered
								? __('No Freight Bills Match')
								: view === 'to_review'
									? __('Nothing to review.')
									: __('No Freight Bills Yet')
						"
						:text="
							filtered
								? __('Try another search or filter.')
								: view === 'to_review'
									? __(
											'Every carrier bill is approved. New bills show up here when they are entered.',
										)
									: __(
											'Enter a carrier\'s invoice with Upload Bill to check it against the load.',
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
							v-else-if="view === 'to_review'"
							:label="__('View All Bills')"
							class="mt-2"
							@click="setView('all')"
						/>
						<Button
							v-else-if="canCreate"
							variant="solid"
							:label="__('Upload Bill')"
							class="mt-2"
							@click="newOpen = true"
						/>
					</EmptyState>
				</template>
			</div>
			<FreightBillPreview
				v-if="previewRow && !followed"
				:row="previewRow"
				:overlay="overlayPanels"
				@open="openBill"
				@open-load="openLoad"
				@close="previewRow = null"
			/>
		</div>

		<PagingFooter
			:page="page"
			:size="PAGE_SIZE"
			:shown="rows.length"
			:total="total"
			:noun="__('Freight Bills')"
			:has-more="hasMore"
			totals=""
			@page="fetchPage"
		/>
		<ApproveMatchedDialog
			v-if="approving"
			v-model:open="approving"
			:bills="[...selected]"
			@done="onApproved"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button, Dropdown, TextInput, toast } from "frappe-ui"
import ApproveMatchedDialog from "@/components/billing/ApproveMatchedDialog.vue"
import FreightBillPreview from "@/components/billing/FreightBillPreview.vue"
import NewFreightBillDialog from "@/components/billing/NewFreightBillDialog.vue"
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
	BILL_GROUPS,
	BILL_HIDDEN,
	BILL_LIST_PAGE,
	BILL_PINNED,
	BILL_SORTS,
	billColumns,
	billFilterFields,
	billSearchArgs,
	viewLabel,
	type BillRow,
	type BillView,
} from "@/modules/freightBills"
import { __ } from "@/translate"

const route = useRoute()
const router = useRouter()
const allColumns = billColumns()
const filterFields = billFilterFields()
const newOpen = ref(false)
const approving = ref(false)
// The view is in the address (?view=all), so a link or Back opens the same one.
const view = ref<BillView>(route.query.view === "all" ? "all" : "to_review")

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
} = useRecordList<BillRow>({
	doctype: "Freight Bill",
	title: (r) => r.bill_number,
	page: BILL_LIST_PAGE,
	method: "vecto.api.freight_bill.search",
	columns: allColumns,
	pinned: BILL_PINNED,
	hidden: BILL_HIDDEN,
	filterFields,
	groups: BILL_GROUPS,
	searchArgs: (conditions) => billSearchArgs(view.value, conditions),
	csvName: "freight-bills",
	onNew: () => canCreate.value && (newOpen.value = true),
})

// The server says whether this user may enter and approve bills (TMS Finance, TMS Admin).
const canCreate = computed(() => !!last.value?.can_create)

const viewOptions = computed(() =>
	(["to_review", "all"] as BillView[]).map((v) => ({
		label: viewLabel(v),
		icon: v === view.value ? "lucide-check" : undefined,
		onClick: () => setView(v),
	})),
)
async function setView(next: BillView) {
	if (next === view.value) return
	view.value = next
	await router.replace({ query: { ...route.query, view: next === "all" ? "all" : undefined } })
	clearSelection()
	reload()
}
// Back, Forward or a link can change the view without the menu.
watch(
	() => route.query.view,
	(v) => {
		const next: BillView = v === "all" ? "all" : "to_review"
		if (next === view.value) return
		view.value = next
		clearSelection()
		reload()
	},
)

function openBill(row: BillRow) {
	router.push({ name: "freight-bill", params: { billRef: row.bill_number } })
}
function billHref(row: BillRow) {
	return router.resolve({ name: "freight-bill", params: { billRef: row.bill_number } }).href
}
function openLoad(row: BillRow) {
	if (row.load_number) router.push({ name: "load", params: { loadRef: row.load_number, tab: "billing" } })
}
function rowMenu(row: BillRow) {
	return [
		{ label: __("Open Freight Bill"), icon: "lucide-maximize-2", onClick: () => openBill(row) },
		{ label: __("Preview"), icon: "lucide-panel-right", onClick: () => preview(row) },
		...(row.load_number
			? [{ label: __("Open Load"), icon: "lucide-truck", onClick: () => openLoad(row) }]
			: []),
	]
}

function onCreated(created: { name: string; bill_number: string }) {
	toast.success(__("{0} entered", [created.bill_number]))
	router.push({ name: "freight-bill", params: { billRef: created.bill_number } })
}
function onApproved(count: number) {
	if (count) {
		clearSelection()
		void fetchPage(page.value)
	}
}
</script>
