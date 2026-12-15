<template>
	<!-- Record Preview for a customer (brief 0021, canvas board 45): credit at a glance, beside the list. Each block has
	     a stable ID (ADR-0010). -->
	<aside
		:aria-label="__('Preview of {0}', [row.shipper_name])"
		class="flex w-96 shrink-0 flex-col border-l border-vecto-line bg-vecto-raised text-shell"
		:class="overlay ? 'absolute inset-y-0 right-0 z-30 shadow-overlay' : 'relative'"
		data-part="vecto.customer.preview"
		@keydown.esc.stop="emit('close')"
	>
		<div class="flex h-10 shrink-0 items-center gap-1 border-b border-vecto-line pl-3.5 pr-2">
			<h2 class="flex min-w-0 flex-1 items-center gap-2">
				<span class="truncate font-semibold">{{ row.shipper_name }}</span>
				<ToneBadge :label="credit.label" :tone="credit.tone" />
			</h2>
			<Button
				variant="ghost"
				icon="lucide-maximize-2"
				:aria-label="__('Open Customer')"
				:tooltip="__('Open Customer (Enter)')"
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
				v-if="row.credit_limit"
				class="flex flex-col gap-1.5"
				data-part="vecto.customer.preview.credit"
			>
				<div class="flex justify-between">
					<span class="font-semibold">{{ __("Credit Used") }}</span>
					<span class="text-label text-vecto-ink-muted">{{
						__("Open loads + unpaid invoices")
					}}</span>
				</div>
				<div
					role="meter"
					:aria-label="__('Credit Used')"
					aria-valuemin="0"
					aria-valuemax="100"
					:aria-valuenow="Math.round(row.credit_percent ?? 0)"
					class="h-2.5 overflow-clip rounded-full border border-vecto-line bg-vecto-surface"
				>
					<div class="h-full" :class="meterTone" :style="{ width: `${meterWidth}%` }" />
				</div>
			</div>

			<dl class="grid grid-cols-2 gap-x-3 gap-y-2.5" data-part="vecto.customer.preview.fields">
				<div v-for="f in fields" :key="f.label" class="min-w-0">
					<dt class="text-label text-vecto-ink-muted">{{ f.label }}</dt>
					<dd class="truncate font-medium">{{ f.value }}</dd>
				</div>
			</dl>

			<div class="flex gap-2" data-part="vecto.customer.preview.actions">
				<Button v-if="canCreateLoad" :label="__('New Load')" @click="emit('new-load', row)" />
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
import { formatDay, formatMoney, formatNumber } from "@/list/format"
import { CREDIT } from "@/modules/customers"
import type { CustomerRow } from "@/types"

const props = defineProps<{ row: CustomerRow; overlay: boolean; canCreateLoad: boolean }>()
const emit = defineEmits<{
	close: []
	open: [row: CustomerRow]
	"new-load": [row: CustomerRow]
	"view-loads": [row: CustomerRow]
}>()

const credit = computed(() => CREDIT[props.row.credit_status] ?? CREDIT.none)
const subtitle = computed(() =>
	[
		props.row.customer_code,
		[props.row.billing_city, props.row.billing_state].filter(Boolean).join(", "),
		props.row.payment_terms,
	]
		.filter(Boolean)
		.join(" · "),
)
const meterWidth = computed(() => Math.min(100, props.row.credit_percent ?? 0))
const meterTone = computed(() =>
	props.row.credit_status === "over"
		? "bg-vecto-danger"
		: props.row.credit_status === "near"
			? "bg-vecto-warning"
			: "bg-vecto-success",
)
const fields = computed(() => {
	const r = props.row
	const money = (v: number | null) => formatMoney(v, r.currency)
	return [
		{
			label: __("Credit Used"),
			value:
				r.credit_percent === null
					? money(r.credit_used)
					: `${money(r.credit_used)} · ${Math.round(r.credit_percent)}%`,
		},
		{ label: __("Credit Limit"), value: r.credit_limit ? money(r.credit_limit) : __("No Limit") },
		{ label: __("Open Loads"), value: formatNumber(r.open_loads) },
		{ label: __("Revenue (90 Days)"), value: money(r.revenue_90d) },
		{ label: __("Payment Terms"), value: r.payment_terms || "—" },
		{ label: __("Last Pickup"), value: r.last_pickup ? formatDay(r.last_pickup) : "—" },
	]
})
</script>
