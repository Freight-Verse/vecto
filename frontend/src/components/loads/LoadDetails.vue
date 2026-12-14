<template>
	<!-- Details tab (canvas board 11): Load Details grid and Stops. Read-only until editing lands (brief 0013 part 3). -->
	<section
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="load-details"
	>
		<h2 id="load-details" class="mb-2.5 font-semibold">{{ __("Load Details") }}</h2>
		<dl class="grid grid-cols-4 gap-x-3.5 gap-y-2.5">
			<div v-for="field in fields" :key="field.label" class="flex min-w-0 flex-col gap-0.75">
				<dt class="text-meta text-vecto-ink-muted">
					{{ field.label }}<span v-if="field.required" class="text-vecto-danger-ink"> *</span>
				</dt>
				<dd
					class="flex h-7 min-w-0 items-center truncate rounded-3 bg-vecto-surface px-2 text-vecto-ink-secondary"
				>
					{{ field.value || "—" }}
				</dd>
			</div>
		</dl>
	</section>

	<section
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="load-stops"
	>
		<h2 id="load-stops" class="mb-2 font-semibold">{{ __("Stops") }}</h2>
		<table class="w-full table-fixed border-separate border-spacing-0">
			<thead>
				<tr>
					<th v-for="col in COLUMNS" :key="col.label" scope="col" :class="[TH, col.width]">
						{{ col.label }}
					</th>
				</tr>
			</thead>
			<tbody>
				<tr v-for="(stop, i) in load.stops" :key="stop.name">
					<td :class="TD">{{ i + 1 }}</td>
					<td :class="TD">{{ __(stop.stop_type) }}</td>
					<td :class="TD" :title="place(stop)">{{ place(stop) }}</td>
					<td :class="TD">{{ formatWindow(stop.window_start, stop.window_end) }}</td>
					<td :class="TD" :title="stop.contact_phone || undefined">
						{{ stop.contact_name || "—" }}
					</td>
					<td :class="[TD, APPOINTMENT_TONE[stop.appointment_category || 'Not Needed']]">
						{{ stop.appointment_status ? __(stop.appointment_status) : "—" }}
					</td>
				</tr>
				<tr v-if="!load.stops.length">
					<td :class="TD" colspan="6" class="text-vecto-ink-muted">{{ __("No stops yet.") }}</td>
				</tr>
			</tbody>
		</table>
	</section>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { __ } from "@/translate"
import { formatNumber, formatStamp, formatWeight, formatWindow } from "@/list/format"
import type { LoadStop, LoadSummary } from "@/types"

const props = defineProps<{ load: LoadSummary }>()

// Canvas `.t2`: 30 px rows, 8 px padding, muted 12 px headers on the surface colour.
const TH =
	"h-row border-b border-vecto-line bg-vecto-surface px-2 py-0 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "h-row truncate border-b border-vecto-line px-2 py-0 [tr:last-child>&]:border-b-0"
const COLUMNS = [
	{ label: "#", width: "w-[5%]" },
	{ label: __("Stop Type"), width: "w-[12%]" },
	{ label: __("Location"), width: "w-[31%]" },
	{ label: __("Appointment Window"), width: "w-[25%]" },
	{ label: __("Contact"), width: "w-[13%]" },
	{ label: __("Appointment"), width: "w-[14%]" },
]
// Appointment Status names are configurable (ADR-0006); the colour follows the fixed category.
const APPOINTMENT_TONE: Record<string, string> = {
	"Not Needed": "text-vecto-ink-muted",
	Needed: "text-vecto-warning-ink",
	Requested: "text-vecto-info-ink",
	Confirmed: "text-vecto-success-ink",
}

const fields = computed(() => {
	const l = props.load
	return [
		{ label: __("Customer"), value: l.shipper_title, required: true },
		{ label: __("PO Number"), value: l.po_number },
		{ label: __("Load Type"), value: l.load_type, required: true },
		{ label: __("Commodity"), value: l.commodity },
		{
			label: __("Weight"),
			value: l.weight ? formatWeight(l.weight, l.weight_uom) : null,
			required: true,
		},
		{ label: __("Pieces"), value: l.pieces ? formatNumber(l.pieces) : null },
		{ label: __("Dispatcher"), value: l.dispatcher_title || l.dispatcher },
		{ label: __("Created"), value: formatStamp(l.creation) },
		{ label: __("Equipment"), value: l.equipment_type },
		{ label: __("Miles"), value: l.miles ? formatNumber(l.miles) : null },
	]
})

function place(stop: LoadStop) {
	return [stop.location_title, stop.location_place].filter(Boolean).join(", ") || "—"
}
</script>
