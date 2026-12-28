<template>
	<!-- A rate sheet (brief 0041 part 1b, boards 68, 233–243): its header and actions, the rate lines with how many
	     loads each priced in the last 90 days, How Lanes Match while it has no lines, the history, and Test a Lane.
	     A row opens Edit Line (Enter too). Every change previews first. Blocks have stable IDs (ADR-0010). -->
	<div class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell">
		<Teleport defer to="#page-crumb-extra">
			<ToneBadge v-if="sheet" :label="__(sheet.status)" :tone="sheetTone(sheet.status)" />
		</Teleport>
		<Teleport defer to="#page-actions">
			<Button :label="__('Fuel Surcharge Table')" @click="router.push({ name: 'settings-fuel' })" />
		</Teleport>

		<ErrorState v-if="error && !sheet" :error="error" class="m-4" @retry="load" />
		<div v-else-if="!sheet" class="flex min-h-0 flex-1" aria-busy="true">
			<div class="flex flex-1 flex-col gap-3 p-4">
				<div class="h-12 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-72 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-28 animate-pulse rounded-4 bg-vecto-line" />
			</div>
			<div class="w-[20rem] border-l border-vecto-line p-3.5">
				<div class="h-80 animate-pulse rounded-4 bg-vecto-line" />
			</div>
		</div>
		<template v-else>
			<div
				class="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-vecto-line bg-vecto-raised px-4 py-2.5"
				data-part="vecto.rating.rate_sheet.header"
			>
				<div v-for="f in headerFields" :key="f.label" class="min-w-0">
					<div class="text-label text-vecto-ink-muted">{{ f.label }}</div>
					<div class="truncate font-medium">{{ f.value }}</div>
				</div>
				<span class="flex-1" />
				<div v-if="sheet.can_edit" class="flex items-center gap-2">
					<Button
						v-if="!sheet.is_active"
						:variant="sheet.can_activate ? 'solid' : 'subtle'"
						:label="__('Activate Sheet')"
						:disabled="!sheet.can_activate"
						:tooltip="sheet.can_activate ? undefined : __('Add a line first')"
						@click="dialog = 'activate'"
					/>
					<Button :label="__('Edit Dates')" @click="dialog = 'dates'" />
					<Button :label="__('Import Lines')" @click="dialog = 'import'" />
					<Button
						v-if="sheet.lines.length"
						:label="__('Copy to New Sheet')"
						@click="dialog = 'copy'"
					/>
				</div>
			</div>

			<div class="flex min-h-0 flex-1">
				<div class="flex min-w-0 flex-1 flex-col gap-3 overflow-auto p-4">
					<section
						class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
						data-part="vecto.rating.rate_sheet.lines"
					>
						<div class="flex items-center gap-2 px-3.5 py-2.5">
							<h2 class="flex-1 font-semibold">
								{{ __("Rate Lines · {0}", [sheet.lines.length]) }}
							</h2>
							<span class="text-label text-vecto-ink-muted">
								{{ __("Lookup order: zip, then state, then zone") }}
							</span>
							<Button v-if="sheet.can_edit" :label="__('Add Line')" @click="editLine(null)" />
						</div>
						<table v-if="sheet.lines.length" class="w-full border-collapse">
							<thead>
								<tr>
									<th
										v-for="h in HEADS"
										:key="h.label"
										scope="col"
										:class="[TH, h.right && 'text-right']"
									>
										{{ h.label }}
									</th>
								</tr>
							</thead>
							<tbody>
								<tr
									v-for="l in sheet.lines"
									:key="l.name"
									:tabindex="sheet.can_edit ? 0 : undefined"
									:class="[
										sheet.can_edit &&
											'cursor-pointer hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal',
										selectedLine === l.name && 'bg-vecto-info-tint',
									]"
									:aria-label="sheet.can_edit ? __('Edit line {0}', [l.idx]) : undefined"
									@click="sheet.can_edit && editLine(l)"
									@keydown.enter.prevent="sheet.can_edit && editLine(l)"
								>
									<td :class="TD">
										<span class="text-label text-vecto-ink-muted">{{
											__(l.origin_type)
										}}</span>
										{{ l.origin_value }}
									</td>
									<td :class="TD">
										<span class="text-label text-vecto-ink-muted">{{
											__(l.destination_type)
										}}</span>
										{{ l.destination_value }}
									</td>
									<td :class="TD">{{ l.equipment_type }}</td>
									<td :class="TD">{{ l.mode }}</td>
									<td :class="[TD, 'text-right tabular-nums']">
										{{ rateText(l, sheet.currency) }}
									</td>
									<td :class="TD">{{ __(l.rate_unit) }}</td>
									<td :class="[TD, 'text-right tabular-nums']">
										{{ minChargeText(l, sheet.currency) }}
									</td>
									<td :class="[TD, 'text-right tabular-nums']">
										{{ l.used === 1 ? __("1 load") : __("{0} loads", [l.used]) }}
									</td>
								</tr>
							</tbody>
						</table>
						<!-- Board 241: a new sheet with no lines. -->
						<div v-else class="border-t border-vecto-line px-6 py-8 text-center">
							<div class="font-semibold">{{ __("No Lines Yet") }}</div>
							<p class="mx-auto mt-1 max-w-[460px] text-vecto-ink-secondary">
								{{
									sheet.can_edit
										? __(
												"Add lines one at a time, or import them from a spreadsheet. The sheet can be activated once it has at least one line.",
											)
										: __("This sheet has no lines yet.")
								}}
							</p>
							<div v-if="sheet.can_edit" class="mt-3 flex justify-center gap-2">
								<Button :label="__('Import Lines')" @click="dialog = 'import'" />
								<Button :label="__('Add Line')" @click="editLine(null)" />
							</div>
						</div>
					</section>

					<section
						v-if="!sheet.lines.length"
						class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-2.5"
						data-part="vecto.rating.rate_sheet.how_lanes_match"
					>
						<h2 class="mb-1.5 font-semibold">{{ __("How Lanes Match") }}</h2>
						<ol class="flex flex-col gap-1">
							<li v-for="(rule, i) in RULES" :key="i" class="flex gap-3">
								<span class="w-3 shrink-0 text-meta text-vecto-ink-muted">{{ i + 1 }}</span>
								<span>{{ rule }}</span>
							</li>
						</ol>
					</section>

					<section
						class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-2.5"
						data-part="vecto.rating.rate_sheet.history"
					>
						<h2 class="mb-1.5 font-semibold">{{ __("History") }}</h2>
						<p v-if="!sheet.history.length" class="text-vecto-ink-muted">
							{{ __("Nothing yet.") }}
						</p>
						<ul v-else class="flex flex-col gap-1">
							<li
								v-for="(h, i) in sheet.history"
								:key="i"
								class="grid grid-cols-[96px_1fr] gap-3"
							>
								<span class="text-meta text-vecto-ink-muted">{{
									formatShortTime(h.when)
								}}</span>
								<span>
									{{ h.text }}
									<span v-if="h.by" class="text-vecto-ink-muted">· {{ h.by }}</span>
								</span>
							</li>
						</ul>
					</section>
				</div>
				<TestLanePanel :sheet="sheet" />
			</div>

			<RateLineDialog
				:open="dialog === 'line'"
				:sheet="sheet"
				:line="lineOpen"
				:can-remove="!sheet.is_active || sheet.lines.length > 1"
				@update:open="(v: boolean) => !v && close()"
				@saved="onSaved"
				@remove="(l: RateLine) => ((removing = l), (dialog = 'remove'))"
			/>
			<EditDatesDialog
				:open="dialog === 'dates'"
				:sheet="sheet"
				@update:open="(v: boolean) => !v && close()"
				@saved="onSaved"
			/>
			<ImportLinesDialog
				:open="dialog === 'import'"
				:sheet="sheet"
				@update:open="(v: boolean) => !v && close()"
				@imported="onSaved"
			/>
			<WritePreviewDialog
				v-if="dialog === 'remove' && removing"
				:open="true"
				method="vecto.api.rate_sheet.remove_line"
				:args="{ name: sheet.name, line: removing.name, modified: sheet.modified }"
				:title="__('Remove Line {0}', [removing.idx])"
				:subtitle="__('Quotes already sent and loads already priced keep their rates.')"
				:confirm-label="__('Remove Line')"
				:label="() => __('Line')"
				:show="(_f: string, v: unknown) => (v ? String(v) : __('Removed'))"
				@update:open="(v: boolean) => !v && close()"
				@done="onSaved"
			>
				<template #preview="{ result }">
					<PreviewNotes :notes="(result?.notes as string[] | undefined) ?? []" />
				</template>
			</WritePreviewDialog>
			<WritePreviewDialog
				v-if="dialog === 'activate'"
				:open="true"
				method="vecto.api.rate_sheet.activate"
				:args="{ name: sheet.name, modified: sheet.modified }"
				:title="__('Activate {0}', [sheet.rate_sheet_number])"
				:subtitle="__('From its effective date, quotes and new loads price from this sheet.')"
				:confirm-label="__('Activate Sheet')"
				:label="() => __('Status')"
				:show="(_f: string, v: unknown) => (v ? __(String(v)) : '—')"
				@update:open="(v: boolean) => !v && close()"
				@done="onSaved"
			>
				<template #preview="{ result }">
					<PreviewNotes :notes="(result?.notes as string[] | undefined) ?? []" />
				</template>
			</WritePreviewDialog>
			<WritePreviewDialog
				v-if="dialog === 'copy'"
				:open="true"
				method="vecto.api.rate_sheet.copy"
				:args="{ name: sheet.name }"
				:title="__('Copy {0} to a New Sheet', [sheet.rate_sheet_number])"
				:subtitle="__('A new Draft with the same party, currency and lines.')"
				:confirm-label="__('Create Copy')"
				:label="copyLabel"
				:show="copyShow"
				@update:open="(v: boolean) => !v && close()"
				@done="onCopied"
			>
				<template #preview="{ result }">
					<PreviewNotes :notes="(result?.notes as string[] | undefined) ?? []" />
				</template>
			</WritePreviewDialog>
		</template>
	</div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useRouter } from "vue-router"
import { Button, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import EditDatesDialog from "@/components/rating/EditDatesDialog.vue"
import ImportLinesDialog from "@/components/rating/ImportLinesDialog.vue"
import PreviewNotes from "@/components/rating/PreviewNotes.vue"
import RateLineDialog from "@/components/rating/RateLineDialog.vue"
import TestLanePanel from "@/components/rating/TestLanePanel.vue"
import { ApiError, get } from "@/api"
import { formatDate, formatShortTime } from "@/list/format"
import {
	datesText,
	minChargeText,
	partyText,
	rateText,
	sheetTone,
	type RateLine,
	type RateSheetDetail,
} from "@/modules/rateSheets"
import { useLive } from "@/realtime"
import { useRecordTitle } from "@/recordTitle"
import type { WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

const props = defineProps<{ sheetRef: string }>()
const router = useRouter()

const TH =
	"border-y border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2.5 py-1.75 [tr:last-child>&]:border-b-0"
const HEADS = [
	{ label: __("Origin") },
	{ label: __("Destination") },
	{ label: __("Equipment") },
	{ label: __("Mode") },
	{ label: __("Base Rate"), right: true },
	{ label: __("Unit") },
	{ label: __("Min Charge"), right: true },
	{ label: __("Used (90 Days)"), right: true },
]
const RULES = [
	__("A quote or load looks for a line with the same equipment and mode."),
	__(
		"Zip lines are checked first, then state lines, then zone lines. The most specific matching line wins.",
	),
	__("A Per Mile or Per CWT rate is never less than the line's Min Charge."),
	__("No match at any level: there is no rate, and the dispatcher prices the load by hand."),
]

type DialogName = "line" | "remove" | "dates" | "import" | "activate" | "copy"
const sheet = ref<RateSheetDetail | null>(null)
const error = ref<ApiError | null>(null)
const dialog = ref<DialogName | null>(null)
const lineOpen = ref<RateLine | null>(null)
const removing = ref<RateLine | null>(null)
// A live read that came while a dialog was open: applied when it closes, so a dialog keeps the version (and
// `modified`) it was opened on, and a save refuses what changed since instead of applying to the newer sheet.
const pending = ref<RateSheetDetail | null>(null)
const selectedLine = computed(() =>
	dialog.value === "line" || dialog.value === "remove" ? lineOpen.value?.name : null,
)

useRecordTitle(
	computed(() => sheet.value?.rate_sheet_number),
	() => router.currentRoute.value.path,
)

let ticket = 0 // a slower answer for another sheet, or an older one, is dropped
async function load() {
	const mine = ++ticket
	const ref_ = props.sheetRef
	try {
		const got = await get<RateSheetDetail>("vecto.api.rate_sheet.get", { name: ref_ })
		if (mine !== ticket || ref_ !== props.sheetRef) return
		error.value = null
		if (dialog.value && sheet.value) pending.value = got
		else sheet.value = got
	} catch (e) {
		if (mine !== ticket) return
		error.value = e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	}
}
watch(
	() => props.sheetRef,
	() => {
		sheet.value = pending.value = null
		dialog.value = null
		lineOpen.value = removing.value = null
		void load()
	},
	{ immediate: true },
)
useLive(load, () => (sheet.value ? { doc: { doctype: "Rate Sheet", name: sheet.value.name } } : null))

function close() {
	dialog.value = null
	if (pending.value) {
		sheet.value = pending.value
		pending.value = null
	}
}
function editLine(line: RateLine | null) {
	lineOpen.value = line
	dialog.value = "line"
}
async function onSaved() {
	toast.success(__("{0} saved", [sheet.value?.rate_sheet_number ?? ""]))
	dialog.value = null
	pending.value = null
	await load()
}
function onCopied(result: WriteResult) {
	dialog.value = null
	const number = String(result.rate_sheet_number ?? "")
	toast.success(__("{0} created as a Draft", [number]))
	if (number) router.push({ name: "rate-sheet", params: { sheetRef: number } })
}

const headerFields = computed(() => {
	const s = sheet.value
	if (!s) return []
	return [
		{ label: __("Rate Sheet"), value: `${s.rate_sheet_number} · ${s.rate_sheet_name}` },
		{ label: __("Party"), value: partyText(s) },
		{ label: __("Rate Type"), value: __(s.rate_type) },
		{ label: __("Effective"), value: datesText(s.effective_date, s.expiry_date) },
		{ label: __("Status"), value: __(s.status) },
	]
})

const COPY_LABELS: Record<string, string> = {
	rate_sheet_number: __("Rate Sheet"),
	rate_sheet_name: __("Name"),
	party_type: __("Party Type"),
	shipper: __("Customer"),
	carrier: __("Carrier"),
	rate_type: __("Rate Type"),
	currency: __("Currency"),
	effective_date: __("Effective From"),
	expiry_date: __("Expires"),
	lines: __("Lines"),
	status: __("Status"),
}
const copyLabel = (field: string) => COPY_LABELS[field] ?? field
function copyShow(field: string, value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	if (field === "effective_date" || field === "expiry_date") return formatDate(String(value))
	if (field === "shipper" || field === "carrier") return sheet.value?.party_title || String(value)
	if (field === "status" || field === "party_type" || field === "rate_type") return __(String(value))
	return String(value)
}
</script>
