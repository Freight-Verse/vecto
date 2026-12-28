<template>
	<!-- This Lane, Last 90 Days (board 63): the quotes you can see on this lane, how many were won, and their averages. -->
	<section
		data-part="vecto.rating.quote.lane_history"
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="vecto.rating.quote.lane_history"
	>
		<h2 id="vecto.rating.quote.lane_history" class="mb-2 font-semibold">
			{{ __("This Lane, Last {0} Days", [history.days]) }}
		</h2>
		<p v-if="!history.quotes" class="text-vecto-ink-muted">
			{{ __("No other quotes on this lane yet.") }}
		</p>
		<dl v-else class="flex flex-col gap-1.5 tabular-nums">
			<div v-for="row in rows" :key="row.label" class="flex justify-between gap-3">
				<dt class="text-vecto-ink-muted">{{ row.label }}</dt>
				<dd>{{ row.value }}</dd>
			</div>
		</dl>
	</section>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { formatMoney } from "@/list/format"
import type { LaneHistory } from "@/modules/quotes"
import { __ } from "@/translate"

const props = defineProps<{ history: LaneHistory }>()

const pct = (v: number | null) => (v === null || v === undefined ? "—" : `${Number(v).toFixed(1)}%`)
const rows = computed(() => {
	const h = props.history
	const won = h.won_pct === null ? "" : ` · ${__("{0}% won", [Math.round(h.won_pct)])}`
	// Averages only when every quote is in one currency; the server leaves them out otherwise.
	return [
		{ label: __("Quotes"), value: `${h.quotes}${won}` },
		{ label: __("Average sell (all-in)"), value: h.currency ? formatMoney(h.avg_sell, h.currency) : "—" },
		{ label: __("Average buy (all-in)"), value: h.currency ? formatMoney(h.avg_buy, h.currency) : "—" },
		{ label: __("Average margin"), value: pct(h.avg_margin_pct) },
	]
})
</script>
