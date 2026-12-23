<template>
	<!-- The Facility Form's rail (brief 0035, canvas board 82): the map with the dock pin, and the last 90 days. Each
	     card has a stable ID (ADR-0010). -->
	<aside
		:aria-label="__('Facility Summary')"
		class="flex w-80 shrink-0 flex-col gap-3 overflow-auto py-3.5 pr-4"
		:class="
			overlay
				? 'absolute inset-y-0 right-0 z-30 border-l border-vecto-line bg-vecto-paper pl-3.5 shadow-overlay'
				: ''
		"
	>
		<section
			data-part="vecto.facility.rail.map"
			class="rounded-4 border border-vecto-line bg-vecto-raised p-2.5"
			:aria-label="__('Map')"
		>
			<VectoMap
				class="h-44"
				:latitude="latitude"
				:longitude="longitude"
				:editable="editable"
				:label="__('Map of {0}', [facility.location_name])"
				@move="(lat: number, lng: number) => emit('move', lat, lng)"
			/>
			<div v-if="editable" class="mt-2 grid grid-cols-2 gap-2">
				<label class="flex flex-col gap-0.75">
					<span class="text-label text-vecto-ink-muted">{{ __("Latitude") }}</span>
					<TextInput
						type="number"
						step="0.000001"
						class="py-0"
						:model-value="latitude ?? ''"
						@update:model-value="(v: string) => coordinate('lat', v)"
					/>
				</label>
				<label class="flex flex-col gap-0.75">
					<span class="text-label text-vecto-ink-muted">{{ __("Longitude") }}</span>
					<TextInput
						type="number"
						step="0.000001"
						class="py-0"
						:model-value="longitude ?? ''"
						@update:model-value="(v: string) => coordinate('lng', v)"
					/>
				</label>
			</div>
			<div class="mt-1.5 text-label text-vecto-ink-muted">
				{{
					latitude !== null && longitude !== null
						? editable
							? __("{0}, {1} · click the map or drag the pin to the dock entrance", [
									latitude,
									longitude,
								])
							: `${latitude}, ${longitude}`
						: __("No pin yet")
				}}
			</div>
		</section>

		<section
			data-part="vecto.facility.rail.last_90_days"
			class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
			aria-labelledby="vecto.facility.rail.last_90_days"
		>
			<h2 id="vecto.facility.rail.last_90_days" class="mb-2 font-semibold">
				{{ __("Last 90 Days Here") }}
			</h2>
			<dl class="flex flex-col gap-1.5">
				<div v-for="s in stats" :key="s.label" class="flex justify-between gap-3">
					<dt class="text-vecto-ink-secondary">{{ s.label }}</dt>
					<dd class="font-medium tabular-nums">{{ s.value }}</dd>
				</div>
			</dl>
			<p
				v-if="facility.last_90_days.stops && !facility.last_90_days.waits"
				class="mt-2 text-label text-vecto-ink-muted"
			>
				{{ __("Wait time shows once stops record an actual arrival and departure.") }}
			</p>
		</section>
	</aside>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { TextInput } from "frappe-ui"
import VectoMap from "@/components/map/VectoMap.vue"
import { formatNumber } from "@/list/format"
import { formatPercent, formatWait } from "@/modules/facilities"
import { __ } from "@/translate"
import type { FacilityDetail } from "@/types"

const props = defineProps<{
	facility: FacilityDetail
	latitude: number | null
	longitude: number | null
	editable: boolean
	overlay: boolean
}>()
const emit = defineEmits<{ move: [latitude: number, longitude: number] }>()

function coordinate(which: "lat" | "lng", value: string) {
	const n = value === "" ? null : Number(value)
	if (n !== null && !Number.isFinite(n)) return
	const lat = which === "lat" ? n : props.latitude
	const lng = which === "lng" ? n : props.longitude
	emit("move", lat as number, lng as number)
}

const stats = computed(() => {
	const f = props.facility.last_90_days
	return [
		{ label: __("Stops"), value: formatNumber(f.stops) },
		{ label: __("Average Time at Dock"), value: formatWait(f.average_wait_minutes) },
		{
			label: __("Over Free Time"),
			value:
				f.over_free_time_pct === null
					? "—"
					: __("{0} of stops", [formatPercent(f.over_free_time_pct)]),
		},
		{ label: __("On-Time Arrivals"), value: formatPercent(f.on_time_pct) },
	]
})
</script>
