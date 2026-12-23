<template>
	<span
		v-if="band"
		class="ml-1.5 inline-flex h-5 items-center whitespace-nowrap rounded-2 px-1.75 text-meta font-medium"
		:class="BANDS[band].classes"
	>
		{{ BANDS[band].label }}
	</span>
</template>

<script setup lang="ts">
// A margin band (brief 0033): the word always shows beside the colour; bands inform and never block.
import { BANDS, type MarginBand } from "@/marginBand"

defineProps<{ band: MarginBand | null | undefined }>()
</script>
