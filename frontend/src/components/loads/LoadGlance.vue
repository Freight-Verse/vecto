<template>
	<!-- A load at a glance (canvas board 03): lane with dates, then carrier, rates and margin. Shared by the Record
	     Preview and the Load Summary block. -->
	<div class="text-vecto-ink-secondary">{{ subtitle }}</div>

	<div class="flex flex-col gap-2 rounded-4 border border-vecto-line px-3 py-2.5">
		<div class="flex gap-2.5">
			<span class="mt-1.5 size-1.5 shrink-0 rounded-full bg-vecto-ink" aria-hidden="true" />
			<div>
				<div class="text-label text-vecto-ink-muted">
					{{ __("Pickup · {0}", [formatDay(load.pickup_date)]) }}
				</div>
				<div class="font-medium">{{ load.origin_title || "—" }}</div>
			</div>
		</div>
		<div class="flex gap-2.5">
			<span class="mt-1.5 size-1.5 shrink-0 rounded-full bg-vecto-ink-muted" aria-hidden="true" />
			<div>
				<div class="text-label text-vecto-ink-muted">
					{{ __("Delivery · {0}", [formatDay(load.delivery_date)]) }}
				</div>
				<div class="font-medium">{{ load.destination_title || "—" }}</div>
			</div>
		</div>
	</div>

	<dl class="grid grid-cols-2 gap-x-3 gap-y-2.5">
		<div v-for="f in fields" :key="f.label" class="min-w-0">
			<dt class="text-label text-vecto-ink-muted">{{ f.label }}</dt>
			<dd class="truncate font-medium">{{ f.value }}</dd>
		</div>
	</dl>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { formatDay, formatMoney, formatPercent, formatWeight } from "@/list/format"
import { __ } from "@/translate"
import type { LoadRow, LoadSummary } from "@/types"

const props = defineProps<{ load: LoadRow | LoadSummary; currency: string | null }>()

const subtitle = computed(() =>
	[
		props.load.shipper_title,
		props.load.equipment_type,
		props.load.weight ? formatWeight(props.load.weight, props.load.weight_uom) : null,
	]
		.filter(Boolean)
		.join(" · "),
)
const fields = computed(() => {
	const r = props.load
	const money = (v: number | null) => formatMoney(v, r.currency || props.currency)
	return [
		{ label: __("Carrier"), value: r.assigned_carrier_title || __("Not Covered") },
		{ label: __("Dispatcher"), value: r.dispatcher_title || "—" },
		{ label: __("Customer Rate"), value: money(r.total_sell) },
		{ label: __("Carrier Cost"), value: r.total_buy ? money(r.total_buy) : "—" },
		{
			label: __("Margin"),
			value: r.total_buy ? `${money(r.margin)} · ${formatPercent(r.margin_pct)}` : "—",
		},
		{ label: __("PO Number"), value: r.po_number || "—" },
	]
})
</script>
