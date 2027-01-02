<template>
	<!-- Reports · From Vecto AI (brief 0052): chat answers saved as reports. Built from the Reports page's pieces; no
	     board of its own. The list; opening one runs it now, with the viewer's permissions, and a date range switch
	     to look at other days without saving them. Its owner renames it, changes who sees it or deletes it, each with
	     a preview. -->
	<div class="flex min-h-0 flex-col" data-part="vecto.reports.ai">
		<!-- An open report -->
		<div v-if="report" class="min-h-0 flex-1 overflow-auto p-4" :aria-busy="opening">
			<div class="mx-auto flex max-w-4xl flex-col gap-3">
				<div class="flex flex-wrap items-center gap-2">
					<Button
						variant="ghost"
						icon-left="lucide-arrow-left"
						:label="__('All Reports')"
						data-part="vecto.reports.ai.back"
						@click="report = null"
					/>
					<span class="flex-1" />
					<template v-if="opened">
						<Dropdown
							v-if="opened.report.can_edit || opened.report.can_delete"
							:options="actions(opened.report)"
						>
							<Button
								:label="__('Actions')"
								icon-right="lucide-chevron-down"
								data-part="vecto.reports.ai.actions"
							/>
						</Dropdown>
					</template>
				</div>

				<ErrorState v-if="openError" :error="openError" />
				<template v-else-if="opened">
					<div>
						<h2
							class="text-[15px] font-semibold tracking-[-0.01em]"
							data-part="vecto.reports.ai.title"
						>
							{{ opened.report.title }}
						</h2>
						<p class="text-meta text-vecto-ink-muted">
							{{ opened.report.number }} · {{ __("Made by {0}", [opened.report.owner_name]) }} ·
							{{ whoText(opened.report) }}
						</p>
					</div>
					<div class="flex flex-wrap items-center gap-2">
						<span class="text-meta text-vecto-ink-muted">
							{{ shown?.description.data }} · {{ shown?.description.period }} ·
							{{ shown ? reportHeading(shown) : "" }}
						</span>
						<span class="flex-1" />
						<TabButtons
							v-if="opened.result.spec.date_field"
							v-model="range"
							:options="rangeOptions"
							:aria-label="__('Date Range')"
							data-part="vecto.reports.ai.range"
						/>
					</div>
					<p v-if="range !== SAVED" class="text-label text-vecto-ink-muted">
						{{ __("Only for this view: the saved report keeps {0}.", [savedRange]) }}
					</p>
					<div class="rounded-4 border border-vecto-line bg-vecto-raised p-3">
						<div
							v-if="running"
							class="h-40 animate-pulse rounded-4 bg-vecto-line motion-reduce:animate-none"
						/>
						<ErrorState v-else-if="runError" :error="runError" />
						<ReportView v-else-if="shown" :result="shown" :show-as="opened.report.show_as" />
					</div>
					<p class="text-label text-vecto-ink-muted">
						{{
							__(
								"Counted now with your permissions: each person sees only the records they can read.",
							)
						}}
					</p>
				</template>
				<div v-else class="h-56 animate-pulse rounded-4 bg-vecto-line motion-reduce:animate-none" />
			</div>
		</div>

		<!-- The list -->
		<div v-else class="min-h-0 flex-1 overflow-auto p-4" :aria-busy="loading">
			<div class="mx-auto flex max-w-4xl flex-col gap-3">
				<ErrorState v-if="listError && !items.length" :error="listError" />
				<div
					v-else-if="loading && !items.length"
					class="h-40 animate-pulse rounded-4 bg-vecto-line motion-reduce:animate-none"
				/>
				<EmptyState
					v-else-if="!items.length"
					:title="__('No Saved Reports Yet')"
					:text="
						__(
							'Ask Vecto AI for a table or chart, such as late deliveries by carrier, then press Save as Report on its answer.',
						)
					"
				/>
				<table
					v-else
					class="w-full table-fixed border-collapse text-meta"
					data-part="vecto.reports.ai.list"
				>
					<thead>
						<tr>
							<th scope="col" :class="[TH, 'w-[40%]']">{{ __("Report") }}</th>
							<th scope="col" :class="TH">{{ __("Made By") }}</th>
							<th scope="col" :class="TH">{{ __("Who Can See It") }}</th>
							<th scope="col" :class="[TH, 'w-32']">{{ __("Last Changed") }}</th>
							<th scope="col" :class="[TH, 'w-12']">
								<span class="sr-only">{{ __("Actions") }}</span>
							</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="r in items" :key="r.name" class="hover:bg-vecto-hover">
							<td :class="TD">
								<RouterLink
									:to="reportsUrl(r.name)"
									class="block truncate font-medium text-vecto-ink hover:underline"
									:title="r.title"
								>
									{{ r.title }}
								</RouterLink>
								<span class="text-label text-vecto-ink-muted">{{ r.number }}</span>
							</td>
							<td :class="TD" class="truncate text-vecto-ink-secondary">{{ r.owner_name }}</td>
							<td :class="TD" class="truncate text-vecto-ink-secondary">{{ whoText(r) }}</td>
							<td :class="TD" class="text-vecto-ink-secondary">{{ formatDate(r.modified) }}</td>
							<!-- From the list too, so a report that no longer runs (too many records, a type the owner
							     can't read now) can still be renamed, unshared or deleted. -->
							<td :class="TD" class="text-right">
								<Dropdown v-if="r.can_edit || r.can_delete" :options="actions(r)">
									<Button
										variant="ghost"
										icon="lucide-more-horizontal"
										:aria-label="__('Actions for {0}', [r.title])"
										:tooltip="__('Actions')"
									/>
								</Dropdown>
							</td>
						</tr>
					</tbody>
				</table>
				<ErrorState v-if="moreError" :error="moreError" />
				<div v-if="nextCursor" class="flex justify-center">
					<Button :label="__('Load More')" :loading="loading" @click="loadList('more')" />
				</div>
			</div>
		</div>

		<WritePreviewDialog
			v-if="acting && action === 'rename'"
			v-model:open="dialogOpen"
			:method="UPDATE"
			:args="{ report: acting.name, values: { title: newTitle.trim() }, modified: acting.modified }"
			:title="__('Rename Report')"
			:confirm-label="__('Rename')"
			:disabled="!newTitle.trim()"
			:label="(f: string) => previewLabel(f)"
			:show="(f: string, v: unknown) => previewValue(f, v)"
			@done="changed"
		>
			<TextInput v-model="newTitle" :aria-label="__('Report Name')" maxlength="140" />
		</WritePreviewDialog>
		<WritePreviewDialog
			v-if="acting && action === 'share'"
			v-model:open="dialogOpen"
			:method="UPDATE"
			:args="{
				report: acting.name,
				values: { only_me: newOnlyMe, roles: newOnlyMe ? [] : [...newRoles].sort() },
				modified: acting.modified,
			}"
			:title="__('Who Can See It')"
			:confirm-label="__('Save')"
			:label="(f: string) => previewLabel(f)"
			:show="(f: string, v: unknown) => previewValue(f, v)"
			@done="changed"
		>
			<ShareChips v-model:only-me="newOnlyMe" v-model:picked="newRoles" :roles="shareable" />
		</WritePreviewDialog>
		<WritePreviewDialog
			v-if="acting && action === 'delete'"
			v-model:open="dialogOpen"
			:method="DELETE"
			:args="{ report: acting.name, modified: acting.modified }"
			:title="__('Delete Report')"
			:confirm-label="__('Delete')"
			:label="(f: string) => previewLabel(f)"
			:show="(f: string, v: unknown) => previewValue(f, v)"
			@done="deleted"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { RouterLink } from "vue-router"
import { Button, Dropdown, TabButtons, TextInput } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import ReportView from "@/components/reports/ReportView.vue"
import ShareChips from "@/components/reports/ShareChips.vue"
import { ApiError, get } from "@/api"
import { formatDate } from "@/list/format"
import {
	DELETE,
	GET,
	ROLLING,
	SEARCH,
	UPDATE,
	isRolling,
	periodLabel,
	previewLabel,
	previewValue,
	rangeText,
	reportHeading,
	reportsUrl,
	whoText,
	type ReportResult,
	type SavedReport,
	type SavedReportList,
} from "@/modules/aiReports"
import { useLive } from "@/realtime"
import { __ } from "@/translate"

const report = defineModel<string | null>("report", { default: null }) // the open report, in the URL

const TH = "border-b border-vecto-line px-2 py-1.5 text-left font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2 py-1.5 align-top"
const SAVED = "saved"

// --- the list ----------------------------------------------------------------------------------------------------
const items = ref<SavedReport[]>([])
const nextCursor = ref<string | null>(null)
const shareable = ref<string[]>([])
const loading = ref(false)
const listError = ref<ApiError | null>(null)
let listTicket = 0

function apiError(e: unknown): ApiError {
	return e instanceof ApiError ? e : new ApiError([{ code: "ERROR", message: String(e) }])
}

const PAGE = 20
const MAX_PAGE = 50 // the most the list tool returns at once
const moreError = ref<ApiError | null>(null) // Load More failed: the rows stay, and Load More tries again

// "more": the next page. "refresh": every page already loaded read again, quietly (a live update, or a change made
// here), so rows loaded with Load More stay and a renamed or deleted report moves or goes. A failed refresh keeps
// what's shown.
async function loadList(mode: "first" | "more" | "refresh" = "first") {
	const mine = ++listTicket
	if (mode !== "refresh") loading.value = true
	if (mode === "first") listError.value = null
	if (mode === "more") moreError.value = null
	try {
		if (mode === "more") {
			const got = await get<SavedReportList>(SEARCH, { cursor: nextCursor.value, limit: PAGE })
			if (mine !== listTicket) return
			items.value = [...items.value, ...got.items]
			nextCursor.value = got.next_cursor
			shareable.value = got.shareable_roles
			return
		}
		const wanted = mode === "refresh" ? Math.max(items.value.length, PAGE) : PAGE
		const rows: SavedReport[] = []
		let cursor: string | null | undefined
		let got: SavedReportList
		do {
			got = await get<SavedReportList>(SEARCH, {
				cursor,
				limit: Math.min(wanted - rows.length, MAX_PAGE),
			})
			if (mine !== listTicket) return
			rows.push(...got.items)
			cursor = got.next_cursor
		} while (cursor && rows.length < wanted)
		items.value = rows
		nextCursor.value = cursor ?? null
		shareable.value = got.shareable_roles
		listError.value = null
	} catch (e) {
		if (mine !== listTicket || mode === "refresh") return
		if (mode === "more") moreError.value = apiError(e)
		else listError.value = apiError(e)
	} finally {
		if (mine === listTicket) loading.value = false
	}
}

// --- an open report ------------------------------------------------------------------------------------------------
type Opened = { report: SavedReport; result: ReportResult }
const opened = ref<Opened | null>(null)
const opening = ref(false)
const openError = ref<ApiError | null>(null)
let openTicket = 0

const range = ref<string>(SAVED)
const viewed = ref<ReportResult | null>(null) // the report run for another range, for this view only
const running = ref(false)
const runError = ref<ApiError | null>(null)
let runTicket = 0

const shown = computed(() => (range.value === SAVED ? opened.value?.result : viewed.value) ?? null)
const savedRange = computed(() => {
	const r = opened.value?.result
	if (!r) return ""
	return isRolling(r.spec) ? periodLabel(r.spec.period) : rangeText(r.range)
})
const rangeOptions = computed(() => {
	const r = opened.value?.result
	if (!r) return []
	return [
		{ label: savedRange.value, value: SAVED },
		...ROLLING.filter((p) => p !== r.spec.period).map((p) => ({ label: periodLabel(p), value: p })),
	]
})

async function open(name: string) {
	const mine = ++openTicket
	++runTicket
	opening.value = true
	openError.value = null
	opened.value = null
	range.value = SAVED
	viewed.value = null
	try {
		const got = await get<Opened>(GET, { report: name })
		if (mine !== openTicket) return
		opened.value = got
	} catch (e) {
		if (mine !== openTicket) return
		openError.value = apiError(e)
	} finally {
		if (mine === openTicket) opening.value = false
	}
}

watch(range, async (picked) => {
	const mine = ++runTicket
	runError.value = null
	viewed.value = null
	const name = opened.value?.report.name
	if (picked === SAVED || !name) {
		running.value = false
		return
	}
	running.value = true
	try {
		// By the report's name and the range, not its whole spec: a spec with long filter lists wouldn't fit a URL.
		const got = await get<Opened>(GET, { report: name, period: picked })
		if (mine !== runTicket) return
		viewed.value = got.result
	} catch (e) {
		if (mine !== runTicket) return
		runError.value = apiError(e)
	} finally {
		if (mine === runTicket) running.value = false
	}
})

watch(
	report,
	(name) => {
		if (name) void open(name)
		else {
			++openTicket
			opened.value = null
			void loadList()
		}
	},
	{ immediate: true },
)

// Another person saved, changed or deleted a report: the list reads again. An open report stays as counted.
useLive(
	() => {
		if (!report.value) void loadList("refresh")
	},
	() => ({ doctypes: ["Vecto AI Saved Report"] }),
)

// --- rename, who can see it, delete --------------------------------------------------------------------------------
const acting = ref<SavedReport | null>(null)
const action = ref<"rename" | "share" | "delete" | null>(null)
const dialogOpen = ref(false)
const newTitle = ref("")
const newOnlyMe = ref(true)
const newRoles = ref<string[]>([])

function start(row: SavedReport, what: "rename" | "share" | "delete") {
	acting.value = row
	action.value = what
	newTitle.value = row.title
	newOnlyMe.value = row.only_me
	newRoles.value = [...row.roles]
	dialogOpen.value = true
	if (what === "share" && !shareable.value.length) void loadList("refresh") // the roles they may share with
}

function actions(row: SavedReport) {
	return [
		...(row.can_edit
			? [
					{ label: __("Rename"), icon: "lucide-pencil", onClick: () => start(row, "rename") },
					{ label: __("Who Can See It"), icon: "lucide-users", onClick: () => start(row, "share") },
				]
			: []),
		...(row.can_delete
			? [{ label: __("Delete"), icon: "lucide-trash-2", onClick: () => start(row, "delete") }]
			: []),
	]
}

function changed() {
	if (report.value) void open(report.value)
	void loadList("refresh")
}

function deleted() {
	if (report.value)
		report.value = null // back to the list, which reads again
	else void loadList("refresh")
}
</script>
