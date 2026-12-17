<template>
	<!-- Right rail (canvas board 46): Last 90 Days, Top Lanes and Activity, each a part with a stable ID (ADR-0010). -->
	<aside
		:aria-label="__('Customer Summary')"
		class="flex w-form-rail shrink-0 flex-col gap-3 text-shell"
		:class="
			overlay
				? 'absolute inset-y-0 right-0 z-30 overflow-auto border-l border-vecto-line bg-vecto-paper p-3.5 shadow-overlay'
				: 'py-3.5 pr-4'
		"
	>
		<section
			data-part="vecto.customer.rail.last_90_days"
			class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
			aria-labelledby="rail-90"
		>
			<h2 id="rail-90" class="mb-2 font-semibold">{{ __("Last 90 Days") }}</h2>
			<dl class="grid grid-cols-[1fr_auto] gap-y-1">
				<template v-for="row in summary" :key="row.label">
					<dt class="text-vecto-ink-muted">{{ row.label }}</dt>
					<dd class="text-right font-medium tabular-nums">{{ row.value }}</dd>
				</template>
			</dl>
		</section>
		<section
			data-part="vecto.customer.rail.top_lanes"
			class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
			aria-labelledby="rail-lanes"
		>
			<h2 id="rail-lanes" class="mb-2 font-semibold">{{ __("Top Lanes") }}</h2>
			<p v-if="!customer.top_lanes.length" class="text-vecto-ink-muted">
				{{ __("No loads in 90 days.") }}
			</p>
			<div v-for="(lane, i) in customer.top_lanes" :key="i" class="flex justify-between gap-2 py-1">
				<span class="truncate">{{ lane.origin_title }} → {{ lane.destination_title }}</span>
				<span class="shrink-0 text-label text-vecto-ink-muted">
					{{ lane.loads === 1 ? __("1 load") : __("{0} loads", [lane.loads]) }}
				</span>
			</div>
		</section>
		<section
			data-part="vecto.customer.rail.activity"
			class="flex-1 rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
			aria-labelledby="rail-activity"
		>
			<h2 id="rail-activity" class="mb-1.5 font-semibold">{{ __("Activity") }}</h2>
			<p v-if="!activity.length" class="text-vecto-ink-muted">{{ __("No changes yet.") }}</p>
			<div v-for="a in activity" :key="a.key" class="grid grid-cols-[70px_1fr] gap-2 py-1">
				<span class="text-label text-vecto-ink-muted">{{ a.time }}</span>
				<span>{{ a.text }}</span>
			</div>
		</section>
	</aside>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { formatMoney, formatPercent } from "@/list/format"
import { timeAgo } from "@/notifications"
import { __ } from "@/translate"
import type { CustomerDetail } from "@/types"

const props = defineProps<{ customer: CustomerDetail; overlay: boolean }>()

const summary = computed(() => {
	const s = props.customer.last_90_days
	return [
		{ label: __("Loads"), value: String(s.loads) },
		{ label: __("Revenue"), value: formatMoney(s.revenue, s.currency) },
		{
			label: __("Average Margin"),
			value: s.average_margin_pct === null ? "—" : formatPercent(s.average_margin_pct),
		},
		// Empty until deliveries record actual times.
		{ label: __("On-Time Delivery"), value: s.on_time_pct === null ? "—" : formatPercent(s.on_time_pct) },
	]
})
const activity = computed(() =>
	props.customer.activity.map((e, i) => ({
		key: `${e.at}-${i}`,
		time: timeAgo(e.at),
		text:
			e.kind === "comment"
				? `${e.by_title}: ${e.text}`
				: e.kind === "change"
					? __("{0} changed {1}", [e.by_title || "", e.changes.map((c) => c.label).join(", ")])
					: "",
	})),
)
</script>
