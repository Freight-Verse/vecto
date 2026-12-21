<template>
	<!-- Today (canvas board 22, brief 0025): stops that start today and loads at risk. -->
	<BlockCard :title="__('Today')" :error="error" @retry="refresh">
		<dl class="grid grid-cols-3 gap-2 px-3.5 pb-3" :aria-busy="!data">
			<div v-for="figure in figures" :key="figure.label">
				<dt class="text-label text-vecto-ink-muted">{{ figure.label }}</dt>
				<dd
					v-if="!data"
					class="my-1 h-4 w-8 animate-pulse rounded-1 bg-vecto-line motion-reduce:animate-none"
				/>
				<dd v-else class="text-lg font-semibold tabular-nums">{{ figure.value }}</dd>
			</div>
		</dl>
	</BlockCard>
</template>

<script setup lang="ts">
import { computed } from "vue"
import BlockCard from "@/components/space/BlockCard.vue"
import { useBlockData } from "@/registry/data"
import { __ } from "@/translate"
import type { LoadOverview } from "@/types"

const { data, error, refresh } = useBlockData<LoadOverview>("vecto.api.load.overview", () => ({}), {
	doctypes: ["Load Order"],
})
const figures = computed(() => [
	{ label: __("Pickups"), value: data.value?.today.pickups },
	{ label: __("Deliveries"), value: data.value?.today.deliveries },
	{ label: __("At Risk"), value: data.value?.today.at_risk },
])
</script>
