<template>
	<!-- Record Preview for a carrier (brief 0022, canvas board 15): compliance and why, at a glance. Each block has a
	     stable ID (ADR-0010). -->
	<aside
		:aria-label="__('Preview of {0}', [row.carrier_name])"
		class="flex w-96 shrink-0 flex-col border-l border-vecto-line bg-vecto-raised text-shell"
		:class="overlay ? 'absolute inset-y-0 right-0 z-30 shadow-overlay' : 'relative'"
		data-part="vecto.carrier.preview"
		@keydown.esc.stop="emit('close')"
	>
		<div class="flex h-10 shrink-0 items-center gap-1 border-b border-vecto-line pl-3.5 pr-2">
			<h2 class="flex min-w-0 flex-1 items-center gap-2">
				<span class="truncate font-semibold">{{ row.carrier_name }}</span>
				<ToneBadge :label="state.label" :tone="state.tone" />
			</h2>
			<Button
				variant="ghost"
				icon="lucide-maximize-2"
				:aria-label="__('Open Carrier')"
				:tooltip="__('Open Carrier (Enter)')"
				@click="emit('open', row)"
			/>
			<Button
				variant="ghost"
				icon="lucide-x"
				:aria-label="__('Close Preview')"
				:tooltip="__('Close (Esc)')"
				@click="emit('close')"
			/>
		</div>
		<div class="flex min-h-0 flex-1 flex-col gap-3.5 overflow-auto p-3.5">
			<div class="text-vecto-ink-secondary">{{ subtitle }}</div>

			<div
				v-if="row.compliance_reasons.length"
				data-part="vecto.carrier.preview.reasons"
				class="rounded-4 px-3 py-2.5"
				:class="
					row.compliance === 'blocked'
						? 'bg-vecto-danger-tint text-vecto-danger-ink'
						: 'bg-vecto-warning-tint text-vecto-warning-ink'
				"
			>
				<div class="mb-1 font-semibold">
					{{ row.compliance === "expiring" ? __("Expiring soon") : __("Needs attention") }}
				</div>
				<ul class="list-disc pl-4">
					<li v-for="(reason, i) in row.compliance_reasons" :key="i">{{ reason }}</li>
				</ul>
			</div>

			<dl class="grid grid-cols-2 gap-x-3 gap-y-2.5" data-part="vecto.carrier.preview.fields">
				<div v-for="f in fields" :key="f.label" class="min-w-0">
					<dt class="text-label text-vecto-ink-muted">{{ f.label }}</dt>
					<dd class="truncate font-medium">{{ f.value }}</dd>
				</div>
			</dl>

			<div class="flex gap-2" data-part="vecto.carrier.preview.actions">
				<Button :label="__('View Loads')" @click="emit('view-loads', row)" />
			</div>
		</div>
	</aside>
</template>

<script setup lang="ts">
import { __ } from "@/translate"
import { computed } from "vue"
import { Button } from "frappe-ui"
import ToneBadge from "@/components/ToneBadge.vue"
import { formatDay, formatNumber, formatPercent } from "@/list/format"
import { COMPLIANCE } from "@/modules/carriers"
import type { CarrierRow } from "@/types"

const props = defineProps<{ row: CarrierRow; overlay: boolean }>()
const emit = defineEmits<{ close: []; open: [row: CarrierRow]; "view-loads": [row: CarrierRow] }>()

const state = computed(() => COMPLIANCE[props.row.compliance] ?? COMPLIANCE.review)
const subtitle = computed(() =>
	[props.row.mc_number, props.row.dot_number && `USDOT ${props.row.dot_number}`, props.row.home_base]
		.filter(Boolean)
		.join(" · "),
)
const fields = computed(() => {
	const r = props.row
	return [
		{ label: __("Insurance Expiry"), value: r.insurance_expiry ? formatDay(r.insurance_expiry) : "—" },
		{ label: __("Equipment"), value: r.equipment.join(", ") || "—" },
		{ label: __("Loads (90 Days)"), value: formatNumber(r.loads_90d) },
		{ label: __("On-Time %"), value: r.on_time_pct === null ? "—" : formatPercent(r.on_time_pct) },
		{ label: __("Dispatch Contact"), value: r.contact_name || "—" },
		{ label: __("Phone"), value: r.phone || "—" },
	]
})
</script>
