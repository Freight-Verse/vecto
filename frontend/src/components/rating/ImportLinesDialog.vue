<template>
	<!-- Import Lines (brief 0041 part 1b, boards 237, 238): the file is read first and every row's result listed (New
	     line, Updates line N with old → new rate, Same as line N, or the error), errors first, with counts. Add and
	     Update keeps lines missing from the file; Replace All Lines removes them and names them, and is refused while a
	     row has an error. A row updates the line with the same lane, equipment and mode, never one by position. -->
	<Dialog v-model:open="open" size="5xl" bare>
		<div class="flex max-h-[calc(100vh-48px)] flex-col text-shell" data-part="vecto.rating.import_lines">
			<div class="flex items-start gap-2.5 border-b border-vecto-line px-4 pb-3 pt-3.5">
				<div class="min-w-0 flex-1">
					<Dialog.Title class="text-[15px] font-semibold tracking-[-0.01em]">
						{{ __("Import Lines into {0}", [sheet.rate_sheet_number]) }}
					</Dialog.Title>
					<div class="mt-0.5 text-meta text-vecto-ink-muted">
						{{ __("Check every row before anything changes. Rows with an error are skipped.") }}
					</div>
				</div>
				<Button
					variant="ghost"
					icon="lucide-x"
					:aria-label="__('Close')"
					:tooltip="__('Close (Esc)')"
					@click="open = false"
				/>
			</div>

			<div class="flex min-h-0 flex-1 flex-col gap-3 overflow-auto px-4 py-3.5">
				<FileUploader
					doctype="Rate Sheet"
					:docname="sheet.name"
					:private="true"
					file-types=".csv,.xlsx"
					@success="onUploaded"
				>
					<template #default="{ openFileSelector, uploading, progress }">
						<div
							class="flex items-center gap-2.5 rounded-4 border border-dashed border-vecto-line px-3 py-2.5"
						>
							<span
								class="lucide-file-spreadsheet size-3.5 shrink-0 text-vecto-ink-muted"
								aria-hidden="true"
							/>
							<span class="min-w-0 flex-1 truncate">
								<template v-if="uploading">{{ __("Uploading {0}%", [progress]) }}</template>
								<template v-else-if="file">
									{{ file.name }}
									<span v-if="rows.length" class="text-vecto-ink-muted">
										· {{ __("{0} rows", [rows.length]) }}
									</span>
								</template>
								<span v-else class="text-vecto-ink-muted">
									{{ __("A CSV or XLSX file with one rate line per row.") }}
								</span>
							</span>
							<Button
								:label="file ? __('Choose Another File') : __('Choose File')"
								:loading="uploading"
								@click="openFileSelector"
							/>
							<Button :label="__('Download Template')" @click="downloadTemplate" />
						</div>
					</template>
				</FileUploader>

				<template v-if="file">
					<div class="flex flex-wrap items-center gap-2">
						<div class="flex flex-col gap-1">
							<span class="text-meta text-vecto-ink-muted">{{ __("Import As") }}</span>
							<TabButtons v-model="mode" :options="MODES" :aria-label="__('Import As')" />
						</div>
						<span class="flex-1" />
						<div v-if="counts" class="flex items-center gap-1.5 self-end">
							<ToneBadge :label="__('{0} New', [counts.new])" tone="success" />
							<ToneBadge :label="__('{0} Update', [counts.update])" tone="info" />
							<ToneBadge :label="__('{0} No Change', [counts.same])" tone="neutral" />
							<ToneBadge
								:label="counts.error === 1 ? __('1 Error') : __('{0} Errors', [counts.error])"
								:tone="counts.error ? 'danger' : 'neutral'"
							/>
						</div>
					</div>
					<div v-if="columns.length" class="text-label text-vecto-ink-muted">
						{{ __("Columns matched by their header: {0}.", [columns.join(", ")]) }}
					</div>
					<div
						v-if="flow.state.busy && !rows.length"
						class="h-40 animate-pulse rounded-4 bg-vecto-line"
					/>
					<div v-else-if="rows.length" class="overflow-clip rounded-4 border border-vecto-line">
						<table class="w-full border-collapse" data-part="vecto.rating.import_lines.rows">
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
									v-for="r in rows"
									:key="r.row"
									:class="r.kind === 'error' && 'bg-vecto-danger-tint'"
								>
									<td :class="[TD, 'tabular-nums text-vecto-ink-muted']">{{ r.row }}</td>
									<td :class="TD">{{ endText(r.origin_type, r.origin_value) }}</td>
									<td :class="TD">
										{{ endText(r.destination_type, r.destination_value) }}
									</td>
									<td :class="TD">{{ r.equipment_type || "—" }}</td>
									<td :class="TD">{{ r.mode || "—" }}</td>
									<td :class="[TD, 'text-right tabular-nums']">
										{{
											r.base_rate === null
												? "—"
												: formatAmount(r.base_rate, sheet.currency)
										}}
									</td>
									<td :class="TD">{{ r.rate_unit ? __(r.rate_unit) : "—" }}</td>
									<td :class="[TD, 'text-right tabular-nums']">
										{{ r.min_charge ? formatAmount(r.min_charge, sheet.currency) : "—" }}
									</td>
									<td :class="TD">
										<span class="flex items-start gap-1.5">
											<span
												class="mt-1.5 size-1.5 shrink-0 rounded-full"
												:class="DOT[importTone(r.kind)]"
												aria-hidden="true"
											/>
											<span :class="r.kind === 'error' && 'text-vecto-danger-ink'">
												{{ importResultText(r, sheet.currency) }}
											</span>
										</span>
									</td>
								</tr>
							</tbody>
						</table>
					</div>
					<div v-if="counts?.error" class="flex items-center gap-2">
						<span class="flex-1 text-meta text-vecto-ink-muted">
							{{ __("Rows with an error are listed first and skipped.") }}
						</span>
						<Button :label="__('Download Rows With Errors')" @click="downloadErrors" />
					</div>
					<!-- Replace All Lines names what it removes before anything changes. -->
					<div
						v-if="mode === 'replace' && removed.length"
						class="rounded-4 border border-vecto-warning-tint bg-vecto-warning-tint px-3 py-2 text-meta text-vecto-warning-ink"
						data-part="vecto.rating.import_lines.removed"
					>
						<div class="font-medium">
							{{
								__("Replace All Lines removes {0} lines that aren't in the file:", [
									removed.length,
								])
							}}
						</div>
						<div v-for="r in removed" :key="r.idx">
							{{ __("Line {0}", [r.idx]) }} · {{ r.lane }} ·
							{{ formatAmount(r.base_rate, sheet.currency) }}
							{{ __(r.rate_unit) }}
						</div>
					</div>
					<PreviewNotes :notes="notes" />
				</template>
				<ErrorState v-if="flow.state.error" :error="flow.state.error" />
			</div>

			<div class="flex items-center gap-2 border-t border-vecto-line bg-vecto-surface px-4 py-2.5">
				<span class="flex-1" />
				<Button :label="__('Cancel')" @click="open = false" />
				<Button
					variant="solid"
					:label="counts ? importLabel(counts) : __('Import Lines')"
					:disabled="!current"
					:loading="flow.state.busy && flow.state.step === 'preview'"
					@click="confirm"
				/>
			</div>
		</div>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Button, Dialog, FileUploader, TabButtons } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import PreviewNotes from "@/components/rating/PreviewNotes.vue"
import { formatAmount } from "@/list/format"
import type { Tone } from "@/list/tones"
import {
	errorRowsCsv,
	importLabel,
	importResultText,
	importTone,
	templateCsv,
	type ImportResult,
	type RateSheetDetail,
} from "@/modules/rateSheets"
import { createWriteFlow, type WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

const props = defineProps<{ sheet: RateSheetDetail }>()
const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ imported: [result: WriteResult] }>()

const TH =
	"border-b border-vecto-line bg-vecto-surface px-2 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2 py-1.5 align-top [tr:last-child>&]:border-b-0"
const DOT: Record<Tone, string> = {
	success: "bg-vecto-success",
	info: "bg-vecto-info",
	neutral: "bg-vecto-ink-muted",
	warning: "bg-vecto-warning",
	danger: "bg-vecto-danger",
}
const HEADS = [
	{ label: __("Row") },
	{ label: __("Origin") },
	{ label: __("Destination") },
	{ label: __("Equipment") },
	{ label: __("Mode") },
	{ label: __("Base Rate"), right: true },
	{ label: __("Unit") },
	{ label: __("Min Charge"), right: true },
	{ label: __("Result") },
]
const MODES = [
	{ value: "add", label: __("Add and Update Lines") },
	{ value: "replace", label: __("Replace All Lines") },
]

const file = ref<{ name: string; url: string } | null>(null)
const mode = ref<"add" | "replace">("add")
const flow = ref(createWriteFlow("vecto.api.rate_sheet.import_lines"))
// The mode and file of the preview last asked for, refused or not.
const asked = ref<{ mode: string; url: string } | null>(null)

// Each time it opens: no file and a fresh flow, so a retry key never carries over to another import.
watch(
	open,
	(isOpen) => {
		if (!isOpen) return
		file.value = null
		mode.value = "add"
		asked.value = null
		flow.value = createWriteFlow("vecto.api.rate_sheet.import_lines")
	},
	{ immediate: true },
)

// The rows come from the preview; a refused preview (Replace All Lines with error rows) still lists them.
const answer = computed<ImportResult | null>(
	() => (flow.value.state.preview ?? flow.value.state.error?.result ?? null) as ImportResult | null,
)
const rows = computed(() => answer.value?.rows ?? [])
const counts = computed(() => answer.value?.counts ?? null)
const removed = computed(() => answer.value?.removed ?? [])
// The server maps each field to the header it matched in the file.
const columns = computed(() => Object.values(answer.value?.columns ?? {}))
const notes = computed(() => answer.value?.notes ?? [])

// Confirm sends only a preview of the mode and file on screen: a mode changed while a preview was loading would
// otherwise commit the other mode (Replace All Lines removes lines this screen no longer names).
const current = computed(
	() =>
		flow.value.state.step === "preview" &&
		!!file.value &&
		flow.value.state.args.mode === mode.value &&
		flow.value.state.args.file_url === file.value.url,
)
function preview() {
	if (!file.value) return
	const f = flow.value
	if (f.state.busy) return // re-run when it lands (below)
	asked.value = { mode: mode.value, url: file.value.url }
	if (f.state.step === "preview") f.back()
	// The last answer goes, so a refused preview never shows another file's or mode's rows.
	f.state.preview = null
	f.state.error = null
	void f.runPreview({
		name: props.sheet.name,
		file_url: file.value.url,
		mode: mode.value,
		modified: props.sheet.modified,
	})
}
function onUploaded(uploaded: { file_url: string; file_name?: string }) {
	file.value = {
		url: uploaded.file_url,
		name: uploaded.file_name || uploaded.file_url.split("/").pop() || "",
	}
	preview()
}
watch(mode, preview)
watch(
	() => flow.value.state.busy,
	(busy) => {
		if (busy || !file.value || !asked.value) return
		if (asked.value.mode !== mode.value || asked.value.url !== file.value.url) preview()
	},
)

async function confirm() {
	if (!current.value) return
	await flow.value.confirm()
	const result = flow.value.state.result
	if (flow.value.state.step === "done" && result) {
		open.value = false
		emit("imported", result)
	}
}

function endText(type: string | null, value: string | null) {
	return [type ? __(type) : "", value ?? ""].filter(Boolean).join(" ") || "—"
}
function download(name: string, text: string) {
	const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }))
	const a = document.createElement("a")
	a.href = url
	a.download = name
	a.click()
	URL.revokeObjectURL(url)
}
function downloadTemplate() {
	download("rate-lines-template.csv", templateCsv())
}
function downloadErrors() {
	download(`${props.sheet.rate_sheet_number}-rows-with-errors.csv`, errorRowsCsv(rows.value))
}
</script>
