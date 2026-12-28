<template>
	<!-- Edit Dates (brief 0041 part 1b, boards 239, 240): a load prices from the sheet in effect on its first pickup
	     date. Lists the party's other sheets; the preview says when the new dates overlap a Draft, which then can't be
	     activated until they no longer do. Two active sheets can't overlap: the server refuses it, naming the sheet. -->
	<WritePreviewDialog
		v-model:open="open"
		method="vecto.api.rate_sheet.set_dates"
		:args="{
			name: sheet.name,
			effective_date: start,
			expiry_date: end || null,
			modified: sheet.modified,
		}"
		:title="__('Edit Dates · {0}', [sheet.rate_sheet_number])"
		:subtitle="__('A load prices from the sheet in effect on its first pickup date.')"
		:confirm-label="__('Save Dates')"
		:disabled="
			!start || (start === sheet.effective_date && (end || null) === (sheet.expiry_date || null))
		"
		:label="label"
		:show="show"
		@done="onDone"
	>
		<div class="grid grid-cols-2 gap-3">
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Effective From") }} *</span>
				<DatePicker v-model="start" />
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Expires") }}</span>
				<DatePicker v-model="end" />
				<span class="text-label text-vecto-ink-muted">
					{{ __("Leave empty to run until another sheet replaces it.") }}
				</span>
			</label>
		</div>
		<div v-if="sheet.others.length" class="flex flex-col gap-1">
			<span :class="LBL">{{ __("Other sheets for {0} · {1}", [partyName, __(sheet.rate_type)]) }}</span>
			<ul class="overflow-clip rounded-4 border border-vecto-line">
				<li
					v-for="o in sheet.others"
					:key="o.name"
					class="flex items-center gap-3 border-b border-vecto-line px-2.5 py-1.75 last:border-b-0"
				>
					<span class="font-mono text-meta">{{ o.rate_sheet_number }}</span>
					<span class="min-w-0 flex-1 truncate">
						{{ o.rate_sheet_name }}
						<span class="text-meta text-vecto-ink-muted">
							· {{ datesText(o.effective_date, o.expiry_date) }}
						</span>
					</span>
					<ToneBadge :label="__(o.status)" :tone="sheetTone(o.status)" />
				</li>
			</ul>
		</div>
		<template #preview="{ result }">
			<PreviewNotes :notes="(result?.notes as string[] | undefined) ?? []" />
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { DatePicker } from "frappe-ui"
import ToneBadge from "@/components/ToneBadge.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import PreviewNotes from "@/components/rating/PreviewNotes.vue"
import { formatDate } from "@/list/format"
import { datesText, sheetTone, type RateSheetDetail } from "@/modules/rateSheets"
import type { WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

const props = defineProps<{ sheet: RateSheetDetail }>()
const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ saved: [result: WriteResult] }>()

const LBL = "text-meta text-vecto-ink-muted"
const start = ref("")
const end = ref("")
// Each time it opens: the sheet's dates as saved.
watch(
	open,
	(isOpen) => {
		if (!isOpen) return
		start.value = props.sheet.effective_date ?? ""
		end.value = props.sheet.expiry_date ?? ""
	},
	{ immediate: true },
)

const partyName = computed(() => props.sheet.party_title || __("General Tariff"))
const LABELS: Record<string, string> = { effective_date: __("Effective From"), expiry_date: __("Expires") }
const label = (field: string) => LABELS[field] ?? field
const show = (_field: string, value: unknown) => (value ? formatDate(String(value)) : __("No end"))

function onDone(result: WriteResult) {
	open.value = false
	emit("saved", result)
}
</script>
