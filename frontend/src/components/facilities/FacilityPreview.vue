<template>
	<!-- Record Preview for a facility (brief 0035, canvas board 81): where it is, how it books and how long trucks wait,
	     beside the list. Each block has a stable ID (ADR-0010). -->
	<aside
		:aria-label="__('Preview of {0}', [row.location_name])"
		class="flex w-96 shrink-0 flex-col border-l border-vecto-line bg-vecto-raised text-shell"
		:class="overlay ? 'absolute inset-y-0 right-0 z-30 shadow-overlay' : 'relative'"
		data-part="vecto.facility.preview"
		@keydown.esc.stop="emit('close')"
	>
		<div class="flex h-10 shrink-0 items-center gap-1 border-b border-vecto-line pl-3.5 pr-2">
			<h2 class="min-w-0 flex-1 truncate font-semibold">{{ row.location_name }}</h2>
			<Button
				variant="ghost"
				icon="lucide-maximize-2"
				:aria-label="__('Open Facility')"
				:tooltip="__('Open Facility (Enter)')"
				@click="emit('open', row)"
			/>
			<Button
				variant="ghost"
				icon="lucide-x"
				:aria-label="__('Close Preview')"
				:tooltip="__('Close (Esc)')"
				@click="emit('close')"
			/>
		</div>
		<div class="flex min-h-0 flex-1 flex-col gap-3.5 overflow-auto p-3.5">
			<div class="text-vecto-ink-secondary">{{ subtitle }}</div>
			<VectoMap
				v-if="row.latitude !== null && row.longitude !== null"
				class="h-36"
				:latitude="row.latitude"
				:longitude="row.longitude"
				:label="__('Map of {0}', [row.location_name])"
				data-part="vecto.facility.preview.map"
			/>
			<dl class="grid grid-cols-2 gap-x-3 gap-y-2.5" data-part="vecto.facility.preview.fields">
				<div v-for="f in fields" :key="f.label" class="min-w-0">
					<dt class="text-label text-vecto-ink-muted">{{ f.label }}</dt>
					<dd class="truncate font-medium">{{ f.value }}</dd>
				</div>
			</dl>
		</div>
	</aside>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { Button } from "frappe-ui"
import VectoMap from "@/components/map/VectoMap.vue"
import { formatNumber } from "@/list/format"
import { formatPercent, formatWait, zoneName } from "@/modules/facilities"
import { __ } from "@/translate"
import type { FacilityRow } from "@/types"

const props = defineProps<{ row: FacilityRow; overlay: boolean }>()
const emit = defineEmits<{ close: []; open: [row: FacilityRow] }>()

const subtitle = computed(() =>
	[
		props.row.location_type ? __(props.row.location_type) : null,
		[props.row.city, props.row.state].filter(Boolean).join(", "),
		props.row.customer_title,
	]
		.filter(Boolean)
		.join(" · "),
)
const fields = computed(() => {
	const r = props.row
	return [
		{ label: __("Deliveries"), value: r.delivery_appointments ? __(r.delivery_appointments) : "—" },
		{ label: __("Pickups"), value: r.pickup_appointments ? __(r.pickup_appointments) : "—" },
		{ label: __("Time Zone"), value: zoneName(r.time_zone) },
		{ label: __("Average Wait"), value: formatWait(r.average_wait_minutes) },
		{ label: __("Over Free Time"), value: formatPercent(r.over_free_time_pct) },
		{ label: __("Free Time"), value: formatWait(r.free_time_minutes) },
		{ label: __("Stops (90 Days)"), value: formatNumber(r.stops_90d) },
	]
})
</script>
