<template>
	<!-- Add Line and Edit Line (brief 0041 part 1b, boards 233–236): one lane, one equipment type and mode, one rate.
	     Values are checked as typed; the server refuses a duplicate lane and says when the line takes over from a
	     broader one. Edit Line holds Remove Line, which has its own preview. -->
	<WritePreviewDialog
		v-model:open="open"
		method="vecto.api.rate_sheet.save_line"
		:args="{
			name: sheet.name,
			line: line?.name || undefined,
			values: lineValues(draft),
			modified: sheet.modified,
		}"
		:title="line ? __('Edit Line {0}', [line.idx]) : __('Add Line to {0}', [sheet.rate_sheet_number])"
		:subtitle="__('One lane, one equipment type and mode, one rate.')"
		:confirm-label="line ? __('Save Line') : __('Add Line')"
		:disabled="!!Object.keys(errors).length"
		:label="label"
		:show="show"
		@done="onDone"
	>
		<div v-for="end in ENDS" :key="end.type" class="grid grid-cols-[140px_1fr] gap-3">
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ end.typeLabel }}</span>
				<Select v-model="draft[end.type]" :options="endTypes" />
			</label>
			<label class="flex min-w-0 flex-col gap-1">
				<span :class="LBL">{{ end.label }} *</span>
				<TextInput
					v-model="draft[end.value]"
					:aria-invalid="touched[end.value] && !!errors[end.value]"
					@blur="touched[end.value] = true"
				/>
				<span
					:class="touched[end.value] && errors[end.value] ? ERR : HELP"
					:role="touched[end.value] && errors[end.value] ? 'alert' : undefined"
				>
					{{
						touched[end.value] && errors[end.value] ? errors[end.value] : endHelp(draft[end.type])
					}}
				</span>
			</label>
		</div>
		<div class="grid grid-cols-2 gap-3">
			<label class="flex min-w-0 flex-col gap-1">
				<span :class="LBL">{{ __("Equipment") }} *</span>
				<LinkValue
					:label="__('Equipment')"
					doctype="Equipment Type"
					title-field="equipment_name"
					:model-value="draft.equipment_type"
					:title="draft.equipment_type"
					@update:model-value="(v: string) => (draft.equipment_type = v || '')"
				/>
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Mode") }} *</span>
				<Select v-model="draft.mode" :options="modes" />
			</label>
		</div>
		<div class="flex flex-col gap-1">
			<span :class="LBL">{{ __("Rate Unit") }}</span>
			<TabButtons v-model="draft.rate_unit" :options="units" :aria-label="__('Rate Unit')" />
		</div>
		<div class="grid grid-cols-2 gap-3">
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ rateLabel(draft.rate_unit, sheet.currency) }} *</span>
				<TextInput
					v-model="draft.base_rate"
					inputmode="decimal"
					class="text-right"
					:aria-invalid="touched.base_rate && !!errors.base_rate"
					@blur="touched.base_rate = true"
				/>
				<span v-if="touched.base_rate && errors.base_rate" :class="ERR" role="alert">
					{{ errors.base_rate }}
				</span>
			</label>
			<label v-if="hasMinCharge(draft.rate_unit)" class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Min Charge") }}</span>
				<TextInput v-model="draft.min_charge" inputmode="decimal" class="text-right" />
				<span :class="errors.min_charge ? ERR : HELP">
					{{ errors.min_charge || __("The least a load on this lane is charged, before fuel.") }}
				</span>
			</label>
		</div>
		<div v-if="line && canRemove" class="border-t border-vecto-line pt-3">
			<Button variant="ghost" theme="red" :label="__('Remove Line')" @click="emit('remove', line)" />
		</div>
		<template #preview="{ result }">
			<PreviewNotes :notes="(result?.notes as string[] | undefined) ?? []" />
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Button, Select, TabButtons, TextInput } from "frappe-ui"
import LinkValue from "@/components/list/LinkValue.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import PreviewNotes from "@/components/rating/PreviewNotes.vue"
import { formatAmount } from "@/list/format"
import {
	endHelp,
	hasMinCharge,
	lineDraft,
	lineErrors,
	lineValues,
	rateLabel,
	type LineDraft,
	type RateLine,
	type RateSheetDetail,
} from "@/modules/rateSheets"
import type { WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

const props = defineProps<{ sheet: RateSheetDetail; line: RateLine | null; canRemove?: boolean }>()
const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ saved: [result: WriteResult]; remove: [line: RateLine] }>()

const LBL = "text-meta text-vecto-ink-muted"
const HELP = "text-label text-vecto-ink-muted"
const ERR = "text-label text-vecto-danger-ink"
const ENDS = [
	{ type: "origin_type", value: "origin_value", typeLabel: __("Origin Type"), label: __("Origin") },
	{
		type: "destination_type",
		value: "destination_value",
		typeLabel: __("Destination Type"),
		label: __("Destination"),
	},
] as const

// Choices from the DocType and the Load Order's modes (vecto.api.rate_sheet.get), so the form offers what the
// server accepts.
const endTypes = computed(() => props.sheet.options.end_type.map((t) => ({ label: __(t), value: t })))
const units = computed(() => props.sheet.options.rate_unit.map((t) => ({ label: __(t), value: t })))
const modes = computed(() => props.sheet.options.mode.map((t) => ({ label: __(t), value: t })))

const draft = ref<LineDraft>(lineDraft())
const touched = ref<Partial<Record<keyof LineDraft, boolean>>>({})
const errors = computed(() => lineErrors(draft.value))

// Each time it opens: the line as saved, or a blank one; nothing carries over from the last line.
watch(
	open,
	(isOpen) => {
		if (!isOpen) return
		draft.value = lineDraft(props.line, props.sheet.options.mode[0] ?? "FTL")
		touched.value = props.line ? { origin_value: true, destination_value: true, base_rate: true } : {}
	},
	{ immediate: true },
)

const LABELS: Record<string, string> = {
	line: __("Line"),
	origin_type: __("Origin Type"),
	origin_value: __("Origin"),
	destination_type: __("Destination Type"),
	destination_value: __("Destination"),
	equipment_type: __("Equipment"),
	mode: __("Mode"),
	base_rate: __("Base Rate"),
	rate_unit: __("Unit"),
	min_charge: __("Min Charge"),
}
const label = (field: string) => LABELS[field] ?? field
function show(field: string, value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	if (field === "base_rate" || field === "min_charge")
		return formatAmount(Number(value), props.sheet.currency)
	return String(value)
}

function onDone(result: WriteResult) {
	open.value = false
	emit("saved", result)
}
</script>
