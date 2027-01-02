<template>
	<!-- A report's result as a bar list or a table (brief 0052): the chat's card and Reports · From Vecto AI both show
	     it. Bars only when the rows compare like with like (one currency, one unit); otherwise the table. -->
	<div data-part="vecto.reports.ai.view">
		<p v-if="!result.rows.length" class="py-2 text-meta text-vecto-ink-muted">
			{{ __("No records match this report.") }}
		</p>
		<BarList v-else-if="asBars" :rows="barRows(result)" />
		<table v-else class="w-full table-fixed border-collapse text-meta">
			<caption class="sr-only">
				{{
					reportHeading(result)
				}}
			</caption>
			<thead>
				<tr>
					<th
						scope="col"
						class="w-[60%] border-b border-vecto-line py-1 text-left font-medium text-vecto-ink-muted"
					>
						{{ result.columns[0]?.label }}
					</th>
					<th
						scope="col"
						class="border-b border-vecto-line py-1 text-right font-medium text-vecto-ink-muted"
					>
						{{ result.columns[1]?.label }}
					</th>
				</tr>
			</thead>
			<tbody>
				<tr v-for="(r, i) in result.rows" :key="i">
					<td
						class="truncate border-b border-vecto-line py-1 text-vecto-ink"
						:title="rowLabel(r, result)"
					>
						{{ rowLabel(r, result) }}
					</td>
					<td class="border-b border-vecto-line py-1 text-right tabular-nums text-vecto-ink">
						{{ valueText(r, result.spec.measure) }}
					</td>
				</tr>
			</tbody>
		</table>
		<p
			v-if="result.left_out"
			class="mt-1.5 text-label text-vecto-ink-muted"
			data-part="vecto.reports.ai.left_out"
		>
			{{ __("{0} smaller groups not shown.", [result.left_out]) }}
		</p>
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue"
import BarList from "@/components/reports/BarList.vue"
import {
	barRows,
	comparable,
	reportHeading,
	rowLabel,
	valueText,
	type ReportResult,
} from "@/modules/aiReports"
import { __ } from "@/translate"

const props = defineProps<{ result: ReportResult; showAs: "table" | "bar" }>()
const asBars = computed(() => props.showAs === "bar" && comparable(props.result))
</script>
