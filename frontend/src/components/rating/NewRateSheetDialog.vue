<template>
	<!-- New Rate Sheet (brief 0041 part 1b, boards 231, 232): a Draft for one customer or carrier and a date range. The
	     rate type follows the party type; a Customer sheet with no customer is the general tariff. It prices nothing
	     until it is activated on its page. -->
	<WritePreviewDialog
		v-model:open="open"
		method="vecto.api.rate_sheet.save"
		:args="{ values }"
		:title="__('New Rate Sheet')"
		:subtitle="__('A sheet holds one party\'s rates by lane, for a date range.')"
		:confirm-label="__('Create Rate Sheet')"
		:disabled="!ready"
		:label="label"
		:show="show"
		@done="onDone"
	>
		<label class="flex flex-col gap-1">
			<span :class="LBL">{{ __("Name") }} *</span>
			<TextInput v-model="name" :placeholder="__('Acme Retail 2027')" />
		</label>
		<div class="grid grid-cols-2 gap-3">
			<div class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Party Type") }}</span>
				<TabButtons v-model="partyType" :options="PARTY_TYPES" :aria-label="__('Party Type')" />
			</div>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Rate Type") }}</span>
				<TextInput :model-value="rateType" disabled />
				<span :class="HELP">{{ __("Set by the party type.") }}</span>
			</label>
		</div>
		<label class="flex flex-col gap-1">
			<span :class="LBL">{{ partyType === "Carrier" ? __("Carrier") + " *" : __("Customer") }}</span>
			<LinkValue
				:key="partyType"
				:label="partyType === 'Carrier' ? __('Carrier') : __('Customer')"
				:doctype="partyType === 'Carrier' ? 'Carrier' : 'Shipper'"
				:title-field="partyType === 'Carrier' ? 'carrier_name' : 'shipper_name'"
				:model-value="party"
				:title="partyTitle"
				@update:model-value="(v: string, t: string) => ((party = v), (partyTitle = t))"
			/>
			<span v-if="partyType === 'Customer'" :class="HELP">
				{{
					__(
						"Leave empty for the general tariff: customers with no sheet of their own price from it.",
					)
				}}
			</span>
		</label>
		<div class="grid grid-cols-2 gap-3">
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Effective From") }} *</span>
				<DatePicker v-model="start" />
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Expires") }}</span>
				<DatePicker v-model="end" />
				<span :class="HELP">{{ __("Leave empty to run until another sheet replaces it.") }}</span>
			</label>
		</div>
		<template #preview="{ result }">
			<PreviewNotes :notes="(result?.notes as string[] | undefined) ?? []" />
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { DatePicker, TabButtons, TextInput } from "frappe-ui"
import LinkValue from "@/components/list/LinkValue.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import PreviewNotes from "@/components/rating/PreviewNotes.vue"
import { formatDate } from "@/list/format"
import type { WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ created: [created: { name: string; rate_sheet_number: string }] }>()

const LBL = "text-meta text-vecto-ink-muted"
const HELP = "text-label text-vecto-ink-muted"
const PARTY_TYPES = [
	{ value: "Customer", label: __("Customer") },
	{ value: "Carrier", label: __("Carrier") },
]

const name = ref("")
const partyType = ref<"Customer" | "Carrier">("Customer")
const party = ref("")
const partyTitle = ref("")
const start = ref("")
const end = ref("")

// Each time it opens: a clean form, so another sheet's values never carry over.
watch(open, (isOpen) => {
	if (!isOpen) return
	name.value = party.value = partyTitle.value = start.value = end.value = ""
	partyType.value = "Customer"
})
watch(partyType, () => {
	party.value = partyTitle.value = ""
})

const rateType = computed(() => (partyType.value === "Carrier" ? __("Carrier Buy") : __("Customer Sell")))
const ready = computed(
	() => !!name.value.trim() && !!start.value && (partyType.value === "Customer" || !!party.value),
)
const values = computed(() => ({
	rate_sheet_name: name.value.trim(),
	party_type: partyType.value,
	shipper: partyType.value === "Customer" ? party.value || null : null,
	carrier: partyType.value === "Carrier" ? party.value || null : null,
	effective_date: start.value || null,
	expiry_date: end.value || null,
}))

const LABELS: Record<string, string> = {
	rate_sheet_number: __("Rate Sheet"),
	rate_sheet_name: __("Name"),
	party_type: __("Party Type"),
	shipper: __("Customer"),
	carrier: __("Carrier"),
	rate_type: __("Rate Type"),
	currency: __("Currency"),
	effective_date: __("Effective From"),
	expiry_date: __("Expires"),
	status: __("Status"),
}
const label = (field: string) => LABELS[field] ?? field
function show(field: string, value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	if (field === "shipper" || field === "carrier") return partyTitle.value || String(value)
	if (field === "effective_date" || field === "expiry_date") return formatDate(String(value))
	if (field === "party_type" || field === "rate_type" || field === "status") return __(String(value))
	return String(value)
}

function onDone(result: WriteResult) {
	open.value = false
	emit("created", {
		name: String(result.rate_sheet ?? ""),
		rate_sheet_number: String(result.rate_sheet_number ?? ""),
	})
}
</script>
