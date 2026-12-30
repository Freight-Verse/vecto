<template>
	<!-- EDI Messages (brief 0047 part 2, board 90): X12 messages with trading partners. Views Needs Attention (a 204
	     waiting for its 990, an error, a rejection), All, Inbound and Outbound, the newest first; a row opens the
	     message. Trading Partners opens their settings. -->
	<div class="flex h-full min-h-0 flex-col" data-part="vecto.edi.list">
		<Teleport defer to="#page-actions">
			<Button variant="solid" :label="__('Trading Partners')" @click="openPartners" />
		</Teleport>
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
				:noun="[__('message'), __('messages')]"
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
							{{ total === 1 ? __("1 Message") : __("{0} Messages", [total]) }}
						</span>
						<VIcon name="chevronDown" :size="12" class="text-vecto-ink-muted" />
					</button>
				</Dropdown>
				<TextInput
					v-model="query"
					type="search"
					:aria-label="__('Search Messages')"
					:placeholder="__('Search messages in this view')"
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
					:sort-fields="EDI_SORTS"
					:sorts="layout.state.value.sort"
					:groups="EDI_GROUPS"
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
						><b>{{ __("Couldn't load EDI messages.") }}</b> {{ error.errors[0]?.message }}
						{{ __("Your search is kept.") }}</span
					>
					<Button :label="__('Retry')" @click="fetchPage(page)" />
				</div>
				<template v-else>
					<DataTable
						:columns="columns"
						:rows="rows"
						:row-key="(r: EdiRow) => r.name"
						:row-label="(r: EdiRow) => r.message_number"
						:sorts="layout.state.value.sort"
						:density="layout.state.value.columns.density"
						:selected="selected"
						:loading="loading && !rows.length"
						:group-of="group?.value"
						:active-key="null"
						:row-href="messageHref"
						:row-menu="rowMenu"
						@sort="onSort"
						@resize="
							(key: string, w: number) =>
								updateColumns(resizeColumn(layout.state.value.columns, key, w))
						"
						@open="openMessage"
						@open-form="openMessage"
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
									:label="__('Actions for {0}', [row.message_number])"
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
						:title="
							filtered
								? __('No Messages Match')
								: view === 'attention'
									? __('Nothing Needs Attention')
									: __('No EDI Messages Yet')
						"
						:text="
							filtered
								? __('Try another search or filter.')
								: view === 'attention'
									? __(
											'Load tenders waiting for a 990, messages with an error and rejected ones show here. The rest are in All Messages.',
										)
									: __(
											'X12 load tenders (204), answers (990), status updates (214), invoices (210) and acknowledgements (997) with your trading partners show here.',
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
							v-else-if="view !== 'all'"
							:label="__('View All Messages')"
							class="mt-2"
							@click="setView('all')"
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
			:noun="__('Messages')"
			:has-more="hasMore"
			totals=""
			@page="fetchPage"
		/>
	</div>
</template>

<script setup lang="ts">
import { ref, watch, computed } from "vue"
import { useRoute, useRouter } from "vue-router"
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
	EDI_GROUPS,
	EDI_HIDDEN,
	EDI_LIST_PAGE,
	EDI_PINNED,
	EDI_SORTS,
	EDI_VIEWS,
	ediColumns,
	ediFilterFields,
	ediSearchArgs,
	parseView,
	viewLabel,
	type EdiRow,
	type EdiView,
} from "@/modules/edi"
import { __ } from "@/translate"

const route = useRoute()
const router = useRouter()
const allColumns = ediColumns()
const filterFields = ediFilterFields()
// The view is in the address (?view=all), so a link or Back opens the same one; Needs Attention is the default.
const view = ref<EdiView>(parseView(route.query.view))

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
} = useRecordList<EdiRow>({
	doctype: "EDI Message",
	title: (r) => r.message_number,
	page: EDI_LIST_PAGE,
	method: "vecto.api.edi.search",
	columns: allColumns,
	pinned: EDI_PINNED,
	hidden: EDI_HIDDEN,
	filterFields,
	groups: EDI_GROUPS,
	searchArgs: (conditions) => ediSearchArgs(view.value, conditions),
	csvName: "edi-messages",
})

const viewOptions = computed(() =>
	EDI_VIEWS.map((v) => ({
		label: viewLabel(v),
		icon: v === view.value ? "lucide-check" : undefined,
		onClick: () => setView(v),
	})),
)
async function setView(next: EdiView) {
	if (next === view.value) return
	view.value = next
	await router.replace({ query: { ...route.query, view: next === "attention" ? undefined : next } })
	clearSelection()
	reload()
}
// Back, Forward or a link can change the view without the menu.
watch(
	() => route.query.view,
	(v) => {
		const next = parseView(v)
		if (next === view.value) return
		view.value = next
		clearSelection()
		reload()
	},
)

function openMessage(row: EdiRow) {
	router.push({ name: "edi-message", params: { messageRef: row.message_number } })
}
function messageHref(row: EdiRow) {
	return router.resolve({ name: "edi-message", params: { messageRef: row.message_number } }).href
}
function rowMenu(row: EdiRow) {
	return [{ label: __("Open Message"), icon: "lucide-maximize-2", onClick: () => openMessage(row) }]
}
function openPartners() {
	router.push({ name: "settings-trading-partners" })
}
</script>
