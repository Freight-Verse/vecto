<template>
	<!-- Claims (brief 0044 part 2, board 83): every claim you can see. Views Open Claims (not settled or denied) and All
	     Claims, the next deadline first; a row or its number opens the claim. New Claim opens one on a load. -->
	<div class="flex h-full min-h-0 flex-col" data-part="vecto.claims.list">
		<Teleport defer to="#page-actions">
			<Button
				v-if="canCreate"
				variant="solid"
				:label="__('New Claim')"
				:tooltip="__('New Claim (N)')"
				@click="newOpen = true"
			/>
		</Teleport>
		<NewClaimDialog v-if="canCreate" v-model:open="newOpen" @created="onCreated" />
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
				:noun="[__('claim'), __('claims')]"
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
							{{ __("{0} Claims", [total]) }}
						</span>
						<VIcon name="chevronDown" :size="12" class="text-vecto-ink-muted" />
					</button>
				</Dropdown>
				<TextInput
					v-model="query"
					type="search"
					:aria-label="__('Search Claims')"
					:placeholder="__('Search claims in this view')"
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
					:sort-fields="CLAIM_SORTS"
					:sorts="layout.state.value.sort"
					:groups="CLAIM_GROUPS"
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
						><b>{{ __("Couldn't load claims.") }}</b> {{ error.errors[0]?.message }}
						{{ __("Your search is kept.") }}</span
					>
					<Button :label="__('Retry')" @click="fetchPage(page)" />
				</div>
				<template v-else>
					<DataTable
						:columns="columns"
						:rows="rows"
						:row-key="(r: ClaimRow) => r.name"
						:row-label="(r: ClaimRow) => r.claim_number"
						:sorts="layout.state.value.sort"
						:density="layout.state.value.columns.density"
						:selected="selected"
						:loading="loading && !rows.length"
						:group-of="group?.value"
						:active-key="null"
						:row-href="claimHref"
						:row-menu="rowMenu"
						@sort="onSort"
						@resize="
							(key: string, w: number) =>
								updateColumns(resizeColumn(layout.state.value.columns, key, w))
						"
						@open="openClaim"
						@open-form="openClaim"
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
									:label="__('Actions for {0}', [row.claim_number])"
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
								? __('No Claims Match')
								: view === 'open'
									? __('No Open Claims')
									: __('No Claims Yet')
						"
						:text="
							filtered
								? __('Try another search or filter.')
								: view === 'open'
									? __(
											'Claims not yet settled or denied show here, the next deadline first. The rest are in All Claims.',
										)
									: __(
											'A claim records cargo damage, shortage or loss on a load: evidence, amounts, who pays and filing with the carrier.',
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
							v-else-if="view === 'open' && total === 0"
							:label="__('View All Claims')"
							class="mt-2"
							@click="setView('all')"
						/>
						<Button
							v-if="!filtered && canCreate"
							variant="solid"
							:label="__('New Claim')"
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
			:noun="__('Claims')"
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
import NewClaimDialog from "@/components/claims/NewClaimDialog.vue"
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
	CLAIM_GROUPS,
	CLAIM_HIDDEN,
	CLAIM_LIST_PAGE,
	CLAIM_PINNED,
	CLAIM_SORTS,
	claimColumns,
	claimFilterFields,
	claimSearchArgs,
	viewLabel,
	type ClaimRow,
	type ClaimView,
} from "@/modules/claims"
import { __ } from "@/translate"

const route = useRoute()
const router = useRouter()
const allColumns = claimColumns()
const filterFields = claimFilterFields()
const newOpen = ref(false)
// The view is in the address (?view=all), so a link or Back opens the same one; Open Claims is the default.
const view = ref<ClaimView>(route.query.view === "all" ? "all" : "open")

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
} = useRecordList<ClaimRow>({
	doctype: "Claim",
	title: (r) => r.claim_number,
	page: CLAIM_LIST_PAGE,
	method: "vecto.api.claim.search",
	columns: allColumns,
	pinned: CLAIM_PINNED,
	hidden: CLAIM_HIDDEN,
	filterFields,
	groups: CLAIM_GROUPS,
	searchArgs: (conditions) => claimSearchArgs(view.value, conditions),
	csvName: "claims",
	onNew: () => canCreate.value && (newOpen.value = true),
})

// The server says whether this user may open claims (Claims Manager, Dispatcher, Account Manager, TMS Admin).
const canCreate = computed(() => !!last.value?.can_create)

const viewOptions = computed(() =>
	(["open", "all"] as ClaimView[]).map((v) => ({
		label: viewLabel(v),
		icon: v === view.value ? "lucide-check" : undefined,
		onClick: () => setView(v),
	})),
)
async function setView(next: ClaimView) {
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
		const next: ClaimView = v === "all" ? "all" : "open"
		if (next === view.value) return
		view.value = next
		clearSelection()
		reload()
	},
)

function openClaim(row: ClaimRow) {
	router.push({ name: "claim", params: { claimRef: row.claim_number } })
}
function claimHref(row: ClaimRow) {
	return router.resolve({ name: "claim", params: { claimRef: row.claim_number } }).href
}
function rowMenu(row: ClaimRow) {
	return [{ label: __("Open Claim"), icon: "lucide-maximize-2", onClick: () => openClaim(row) }]
}

function onCreated(created: { name: string; title: string }) {
	toast.success(__("{0} opened", [created.title]))
	router.push({ name: "claim", params: { claimRef: created.title } })
}
</script>
