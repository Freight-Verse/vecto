<template>
	<!-- Tokens per day (boards 133 and 134): one bar per day, scaled to the busiest day, first and last day under it.
	     The numbers are also a list for screen readers; the bars are decoration. -->
	<div data-part="vecto.settings.day_bars">
		<div class="flex h-28 items-end gap-1" aria-hidden="true">
			<div
				v-for="(d, i) in days"
				:key="d.date"
				class="min-w-0 flex-1 rounded-t-1 bg-vecto-info"
				:style="{ height: `${heights[i]}%` }"
				:title="`${formatDay(d.date)}: ${tokens(d.tokens)}`"
			/>
		</div>
		<div v-if="days.length" class="mt-1.5 flex justify-between text-label text-vecto-ink-muted">
			<span>{{ formatDay(days[0].date) }}</span>
			<span v-if="days.length > 1">{{ formatDay(days[days.length - 1].date) }}</span>
		</div>
		<ul class="sr-only">
			<li v-for="d in days" :key="d.date">{{ formatDay(d.date) }}: {{ tokens(d.tokens) }}</li>
		</ul>
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { formatDay } from "@/list/format"
import { dayHeights, tokens } from "@/modules/aiUsage"

const props = defineProps<{ days: { date: string; tokens: number }[] }>()
const heights = computed(() => dayHeights(props.days))
</script>
