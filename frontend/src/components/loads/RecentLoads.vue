<template>
	<!-- A record's recent loads (Customer and Carrier forms): load, status, lane, pickup and an amount; Open in Loads. -->
	<section
		:data-part="part"
		class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
		:aria-labelledby="part"
	>
		<div class="flex items-center justify-between px-3.5 py-2.5">
			<h2 :id="part" class="font-semibold">{{ __("Recent Loads") }}</h2>
			<Button variant="ghost" :label="__('Open in Loads')" @click="emit('open-in-loads')" />
		</div>
		<table class="w-full table-fixed border-separate border-spacing-0">
			<thead>
				<tr>
					<th scope="col" :class="TH" class="w-[16%]">{{ __("Load Number") }}</th>
					<th scope="col" :class="TH" class="w-[18%]">{{ __("Status") }}</th>
					<th scope="col" :class="TH" class="w-[36%]">{{ __("Lane") }}</th>
					<th scope="col" :class="TH" class="w-[16%]">{{ __("Pickup") }}</th>
					<th scope="col" :class="TH" class="w-[14%] text-right">{{ amountLabel }}</th>
				</tr>
			</thead>
			<tbody>
				<tr v-for="l in loads" :key="l.name">
					<td :class="TD" class="font-mono font-medium">
						<RouterLink
							:to="{ name: 'load', params: { loadRef: l.load_number } }"
							class="hover:underline"
							>{{ l.load_number }}</RouterLink
						>
					</td>
					<td :class="TD"><StatusBadge :status="l.status" /></td>
					<td :class="TD">{{ l.origin_title }} → {{ l.destination_title }}</td>
					<td :class="TD">{{ formatDay(l.pickup_date) }}</td>
					<td :class="TD" class="text-right tabular-nums">
						{{ formatMoney(amount(l), l.currency) }}
					</td>
				</tr>
				<tr v-if="!loads.length">
					<td :class="TD" colspan="5" class="text-vecto-ink-muted">{{ empty }}</td>
				</tr>
			</tbody>
		</table>
	</section>
</template>

<script setup lang="ts">
import { RouterLink } from "vue-router"
import { Button } from "frappe-ui"
import StatusBadge from "@/components/StatusBadge.vue"
import { formatDay, formatMoney } from "@/list/format"
import { __ } from "@/translate"
import type { LoadRow } from "@/types"

defineProps<{
	part: string
	loads: LoadRow[]
	amountLabel: string
	amount: (load: LoadRow) => number | null
	empty: string
}>()
const emit = defineEmits<{ "open-in-loads": [] }>()

const TH =
	"h-row border-y border-vecto-line bg-vecto-surface px-2.5 py-0 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "h-row truncate border-b border-vecto-line px-2.5 py-0 [tr:last-child>&]:border-b-0"
</script>
