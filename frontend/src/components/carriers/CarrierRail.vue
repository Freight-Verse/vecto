<template>
	<!-- Right rail (canvas board 27): Summary, Linked Records and Activity, each a part with a stable ID (ADR-0010). -->
	<aside
		:aria-label="__('Carrier Summary')"
		class="flex w-form-rail shrink-0 flex-col gap-3 text-shell"
		:class="
			overlay
				? 'absolute inset-y-0 right-0 z-30 overflow-auto border-l border-vecto-line bg-vecto-paper p-3.5 shadow-overlay'
				: 'py-3.5 pr-4'
		"
	>
		<section
			data-part="vecto.carrier.rail.summary"
			class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
			aria-labelledby="rail-summary"
		>
			<h2 id="rail-summary" class="mb-2 font-semibold">{{ __("Last 90 Days") }}</h2>
			<dl class="grid grid-cols-[1fr_auto] gap-y-1">
				<dt class="text-vecto-ink-muted">{{ __("Loads") }}</dt>
				<dd class="text-right font-medium tabular-nums">{{ carrier.summary.loads_90d }}</dd>
				<dt class="text-vecto-ink-muted">{{ __("On-Time %") }}</dt>
				<dd class="text-right font-medium tabular-nums">
					{{
						carrier.summary.on_time_pct === null
							? "—"
							: formatPercent(carrier.summary.on_time_pct)
					}}
				</dd>
			</dl>
			<div v-if="carrier.summary.top_lanes.length" class="mt-2">
				<div class="text-label text-vecto-ink-muted">{{ __("Top Lanes") }}</div>
				<div
					v-for="l in carrier.summary.top_lanes"
					:key="l.lane"
					class="flex justify-between gap-2 py-0.5"
				>
					<span class="truncate">{{ l.lane }}</span>
					<span class="shrink-0 text-label text-vecto-ink-muted">
						{{ l.loads === 1 ? __("1 load") : __("{0} loads", [l.loads]) }}
					</span>
				</div>
			</div>
		</section>
		<section
			data-part="vecto.carrier.rail.links"
			class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
			aria-labelledby="rail-links"
		>
			<h2 id="rail-links" class="mb-2 font-semibold">{{ __("Linked Records") }}</h2>
			<div class="flex justify-between gap-2 py-1">
				<span class="text-vecto-ink-muted">{{ __("ERPNext Supplier") }}</span>
				<span class="truncate">{{ carrier.erpnext_supplier || __("Not linked") }}</span>
			</div>
			<div class="flex justify-between gap-2 py-1">
				<span class="text-vecto-ink-muted">{{ __("Portal User") }}</span>
				<span class="truncate">{{ carrier.portal_user || __("Not linked") }}</span>
			</div>
		</section>
		<section
			data-part="vecto.carrier.rail.activity"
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
import { formatPercent } from "@/list/format"
import { timeAgo } from "@/notifications"
import { __ } from "@/translate"
import type { CarrierDetail } from "@/types"

const props = defineProps<{ carrier: CarrierDetail; overlay: boolean }>()
const activity = computed(() =>
	props.carrier.activity.map((e, i) => ({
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
