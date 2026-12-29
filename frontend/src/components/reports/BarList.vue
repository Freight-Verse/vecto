<template>
	<!-- A ranked list with one bar per row, as boards 96, 98 and 99 draw margin by customer, causes and aging: the
	     label, a bar scaled to the largest value, and the value as text. A list, so screen readers read each row. -->
	<ul class="space-y-1.5" data-part="vecto.reports.bar_list">
		<li
			v-for="(row, i) in rows"
			:key="i"
			class="grid grid-cols-[minmax(6rem,10rem)_1fr_auto] items-center gap-3"
		>
			<span class="truncate text-shell text-vecto-ink" :title="row.label">{{ row.label }}</span>
			<span class="h-3.5" aria-hidden="true">
				<span
					class="block h-full rounded-1 bg-vecto-info"
					:style="{ width: `${barWidth(row.value, values)}%` }"
				/>
			</span>
			<span class="text-right text-shell tabular-nums text-vecto-ink">{{ row.text }}</span>
		</li>
	</ul>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { barWidth } from "@/modules/reports"

const props = defineProps<{ rows: { label: string; value: number; text: string }[] }>()
const values = computed(() => props.rows.map((r) => r.value))
</script>
