<template>
	<!-- Tender and Dispatch (canvas board 23), read-only: who carries the load and its tenders. Carrier Options,
	     the waterfall and Confirm Tender come with the tender brief (PHASE_SPEC Known Gaps G2). -->
	<div class="grid grid-cols-3 gap-2.5">
		<div
			v-for="stat in assignment"
			:key="stat.label"
			class="rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5"
		>
			<div class="text-label text-vecto-ink-muted">{{ stat.label }}</div>
			<div class="mt-0.5 truncate text-base font-semibold">{{ stat.value || "—" }}</div>
		</div>
	</div>

	<section
		class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
		aria-labelledby="load-tenders"
	>
		<div class="flex items-center justify-between px-3.5 py-2.5">
			<h2 id="load-tenders" class="font-semibold">{{ __("Tenders") }}</h2>
			<span class="text-label text-vecto-ink-muted">{{ __("Newest first") }}</span>
		</div>
		<table class="w-full table-fixed border-separate border-spacing-0">
			<thead>
				<tr>
					<th v-for="col in COLUMNS" :key="col.label" scope="col" :class="[TH, col.width]">
						{{ col.label }}
					</th>
				</tr>
			</thead>
			<tbody>
				<tr v-for="tender in load.tenders" :key="tender.name">
					<td :class="TD" class="font-mono">{{ tender.tender_number }}</td>
					<td :class="TD" class="font-medium">{{ tender.carrier_title || tender.carrier }}</td>
					<td :class="TD">{{ formatMoney(tender.offered_rate, load.currency) }}</td>
					<td :class="TD">{{ __(tender.status) }}</td>
					<td :class="TD">
						{{ tender.expiry_datetime ? tender.expiry_datetime.slice(0, 16) : "—" }}
					</td>
				</tr>
				<tr v-if="!load.tenders.length">
					<td :class="TD" colspan="5" class="text-vecto-ink-muted">
						{{ __("No tenders yet. Assign a carrier to send one.") }}
					</td>
				</tr>
			</tbody>
		</table>
	</section>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { __ } from "@/translate"
import { formatMoney } from "@/list/format"
import type { LoadSummary } from "@/types"

const props = defineProps<{ load: LoadSummary }>()

const TH =
	"h-row border-b border-t border-vecto-line bg-vecto-surface px-2 py-0 text-left text-meta font-medium text-vecto-ink-muted first:pl-3.5"
const TD = "h-row truncate border-b border-vecto-line px-2 py-0 first:pl-3.5 [tr:last-child>&]:border-b-0"
const COLUMNS = [
	{ label: __("Tender"), width: "w-[16%]" },
	{ label: __("Carrier"), width: "w-[32%]" },
	{ label: __("Offer"), width: "w-[16%]" },
	{ label: __("Status"), width: "w-[14%]" },
	{ label: __("Expires"), width: "w-[22%]" },
]

const assignment = computed(() => [
	{ label: __("Assigned Carrier"), value: props.load.assigned_carrier_title },
	{ label: __("Driver"), value: props.load.assigned_driver_title },
	{ label: __("Vehicle"), value: props.load.assigned_vehicle_title },
])
</script>
