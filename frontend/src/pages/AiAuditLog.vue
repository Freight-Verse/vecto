<template>
	<!-- AI Audit Log (brief 0048 part 2, board 94): every call to a Vecto tool, by a person or an AI client. Views
	     All Calls, Changes (confirmed writes), Denied and Errors, the newest first; a row opens the entry. TMS Admins
	     see every call, everyone else their own (the server decides). Export Log saves the selection or the view. -->
	<div class="flex h-full min-h-0 flex-col" data-part="vecto.audit.list">
		<Teleport defer to="#page-actions">
			<Button
				variant="solid"
				:label="__('Export Log')"
				:loading="exporting"
				:disabled="!!error && !selected.size"
				@click="exportLog"
			/>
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
				:noun="[__('call'), __('calls')]"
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
							{{ total === 1 ? __("1 Call") : __("{0} Calls", [total]) }}
						</span>
						<VIcon name="chevronDown" :size="12" class="text-vecto-ink-muted" />
					</button>
				</Dropdown>
				<TextInput
					v-model="query"
					type="search"
					:aria-label="__('Search Calls')"
					:placeholder="__('Search calls in this view')"
					class="w-60"
					@keydown.enter="reload"
				>
					<template #prefix>
						<VIcon name="search" :size="14" :stroke-width="2" class="text-vecto-ink-muted" />
					</template>
				</TextInput>
				<Button
					v-if="chatMessage"
					:label="__('One Vecto AI Answer')"
					icon-right="lucide-x"
					:aria-label="__('Show All Calls, Not Only One Vecto AI Answer')"
					data-part="vecto.audit.chat-filter"
					@click="clearChat"
				/>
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
					:sort-fields="AUDIT_SORTS"
					:sorts="layout.state.value.sort"
					:groups="AUDIT_GROUPS"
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
						><b>{{ __("Couldn't load the AI Audit Log.") }}</b> {{ error.errors[0]?.message }}
						{{ __("Your search is kept.") }}</span
					>
					<Button :label="__('Retry')" @click="fetchPage(page)" />
				</div>
				<template v-else>
					<DataTable
						:columns="columns"
						:rows="rows"
						:row-key="(r: AuditRow) => r.name"
						:row-label="(r: AuditRow) => r.audit_number || r.tool"
						:sorts="layout.state.value.sort"
						:density="layout.state.value.columns.density"
						:selected="selected"
						:loading="loading && !rows.length"
						:group-of="group?.value"
						:active-key="null"
						:row-href="entryHref"
						:row-menu="rowMenu"
						@sort="onSort"
						@resize="
							(key: string, w: number) =>
								updateColumns(resizeColumn(layout.state.value.columns, key, w))
						"
						@open="openEntry"
						@open-form="openEntry"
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
									:label="__('Actions for {0}', [row.audit_number || row.tool])"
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
								? __('No Calls Match')
								: view === 'all'
									? __('No Calls Yet')
									: __('Nothing Here')
						"
						:text="
							filtered
								? __('Try another search or filter.')
								: view === 'all'
									? __(
											'Each call to a Vecto tool shows here: from these screens, the in-app chat, MCP clients and the API.',
										)
									: view === 'log_reads'
										? __('Nobody has searched this log or opened an entry yet.')
										: __('No calls in {0}. The rest are in All Calls.', [viewLabel(view)])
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
							:label="__('View All Calls')"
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
			:noun="__('Calls')"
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
import ColumnSettings from "@/components/list/ColumnSettings.vue"
import DataTable from "@/components/list/DataTable.vue"
import FilterButton from "@/components/list/FilterButton.vue"
import PagingFooter from "@/components/list/PagingFooter.vue"
import SelectionBar from "@/components/list/SelectionBar.vue"
import ToolbarMenus from "@/components/list/ToolbarMenus.vue"
import EmptyState from "@/components/EmptyState.vue"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import { get } from "@/api"
import { resizeColumn } from "@/list/columns"
import { downloadCsv, toCsv } from "@/list/csv"
import type { Condition } from "@/list/filters"
import { useRecordList } from "@/list/useRecordList"
import {
	AUDIT_GROUPS,
	AUDIT_HIDDEN,
	AUDIT_LIST_PAGE,
	AUDIT_PINNED,
	AUDIT_SORTS,
	AUDIT_VIEWS,
	EXPORT_CAP,
	auditColumns,
	collectView,
	auditFilterFields,
	auditSearchArgs,
	parseView,
	viewLabel,
	type AuditPage,
	type AuditRow,
	type AuditView,
} from "@/modules/aiAudit"
import { __ } from "@/translate"

const route = useRoute()
const router = useRouter()
const allColumns = auditColumns()
const filterFields = auditFilterFields()
// The view is in the address (?view=denied), so a link or Back opens the same one; All Calls is the default.
const view = ref<AuditView>(parseView(route.query.view))
// One Vecto AI answer's calls, from a chat's tool steps (?chat=<answer>); cleared with its chip.
const chatMessage = computed(() => (typeof route.query.chat === "string" && route.query.chat) || null)

const {
	pageSize: PAGE_SIZE,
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
} = useRecordList<AuditRow>({
	doctype: "Vecto Tool Call",
	title: (r) => r.audit_number || r.tool,
	page: AUDIT_LIST_PAGE,
	method: "vecto.api.tool_audit.search",
	columns: allColumns,
	pinned: AUDIT_PINNED,
	hidden: AUDIT_HIDDEN,
	filterFields,
	groups: AUDIT_GROUPS,
	searchArgs: (conditions) => auditSearchArgs(view.value, conditions, chatMessage.value),
	csvName: "ai-audit-log",
})

const viewOptions = computed(() =>
	AUDIT_VIEWS.map((v) => ({
		label: viewLabel(v),
		icon: v === view.value ? "lucide-check" : undefined,
		onClick: () => setView(v),
	})),
)
async function setView(next: AuditView) {
	if (next === view.value) return
	view.value = next
	await router.replace({ query: { ...route.query, view: next === "all" ? undefined : next } })
	clearSelection()
	reload()
}
watch(chatMessage, () => {
	clearSelection()
	reload()
})
function clearChat() {
	void router.replace({ query: { ...route.query, chat: undefined } })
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

function openEntry(row: AuditRow) {
	router.push({ name: "ai-audit-entry", params: { entryRef: row.audit_number || row.name } })
}
function entryHref(row: AuditRow) {
	return router.resolve({ name: "ai-audit-entry", params: { entryRef: row.audit_number || row.name } }).href
}
function rowMenu(row: AuditRow) {
	return [{ label: __("Open Entry"), icon: "lucide-maximize-2", onClick: () => openEntry(row) }]
}

// Export Log: the picked rows, else the whole view as filtered and sorted (up to EXPORT_CAP rows), from one snapshot
// of the log. The search, sort and columns are taken once: a change during the export must not join the old cursor.
const exporting = ref(false)
async function exportLog() {
	if (selected.value.size) return exportSelected()
	exporting.value = true
	try {
		const args = shownSearch.value // what the table shows, not a search, view or filter still being read
		if (!args || error.value) return // the view's read failed: the last rows aren't what it asks for
		const cols = columns.value
		const { rows: out, capped } = await collectView((cursor) =>
			get<AuditPage>("vecto.api.tool_audit.search", { ...args, cursor, limit: 50 }),
		)
		downloadCsv(`ai-audit-log-${new Date().toISOString().slice(0, 10)}.csv`, toCsv(cols, out))
		if (capped)
			toast.warning(
				__("Exported the first {0} calls. Filter the view to export the rest.", [EXPORT_CAP]),
			)
	} catch (e) {
		toast.error(__("Couldn't export the log: {0}", [e instanceof Error ? e.message : String(e)]))
	} finally {
		exporting.value = false
	}
}
</script>
