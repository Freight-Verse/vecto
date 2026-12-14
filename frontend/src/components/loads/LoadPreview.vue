<template>
	<!-- Record Preview (canvas board 03): the clicked load at a glance, beside the list. -->
	<aside
		:aria-label="__('Preview of {0}', [row.load_number])"
		class="flex w-96 shrink-0 flex-col border-l border-vecto-line bg-vecto-raised text-shell"
		:class="overlay ? 'absolute inset-y-0 right-0 z-30 shadow-overlay' : 'relative'"
		@keydown.esc.stop="emit('close')"
	>
		<div class="flex h-10 shrink-0 items-center gap-1 border-b border-vecto-line pl-3.5 pr-2">
			<!-- The load itself is the title: its number and status, not a generic "Record Preview". -->
			<h2 class="flex min-w-0 flex-1 items-center gap-2">
				<span class="truncate font-semibold">{{ row.load_number }}</span>
				<StatusBadge :status="row.status" />
			</h2>
			<!-- Actions as icon buttons with tooltips, so the header stays one quiet row. -->
			<Button
				variant="ghost"
				icon="lucide-arrow-right-left"
				:aria-label="__('Change Status')"
				:tooltip="
					summary?.allowed_transitions.length ? __('Change Status') : __('No status change allowed')
				"
				:disabled="!summary?.allowed_transitions.length"
				:route="formRoute(true)"
			/>
			<!-- route makes these real links: ⌘-click or right-click opens the load in a new tab. -->
			<Button
				variant="ghost"
				icon="lucide-maximize-2"
				:aria-label="__('Open Load')"
				:tooltip="__('Open Load (Enter)')"
				:route="formRoute()"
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

			<div class="flex flex-col gap-2 rounded-4 border border-vecto-line px-3 py-2.5">
				<div class="flex gap-2.5">
					<span class="mt-1.5 size-1.5 shrink-0 rounded-full bg-vecto-ink" aria-hidden="true" />
					<div>
						<div class="text-label text-vecto-ink-muted">
							{{ __("Pickup · {0}", [formatDay(row.pickup_date)]) }}
						</div>
						<div class="font-medium">{{ row.origin_title || "—" }}</div>
					</div>
				</div>
				<div class="flex gap-2.5">
					<span
						class="mt-1.5 size-1.5 shrink-0 rounded-full bg-vecto-ink-muted"
						aria-hidden="true"
					/>
					<div>
						<div class="text-label text-vecto-ink-muted">
							{{ __("Delivery · {0}", [formatDay(row.delivery_date)]) }}
						</div>
						<div class="font-medium">{{ row.destination_title || "—" }}</div>
					</div>
				</div>
			</div>

			<dl class="grid grid-cols-2 gap-x-3 gap-y-2.5">
				<div v-for="f in fields" :key="f.label" class="min-w-0">
					<dt class="text-label text-vecto-ink-muted">{{ f.label }}</dt>
					<dd class="truncate font-medium">{{ f.value }}</dd>
				</div>
			</dl>

			<div>
				<div class="mb-1 font-semibold">{{ __("Activity") }}</div>
				<div v-if="loading" class="space-y-2" aria-busy="true">
					<div v-for="i in 3" :key="i" class="h-2.5 animate-pulse rounded-1 bg-vecto-line" />
				</div>
				<p v-else-if="!activity.length" class="text-vecto-ink-muted">
					{{ __("No status changes yet.") }}
				</p>
				<div v-for="a in activity" v-else :key="a.key" class="grid grid-cols-[70px_1fr] gap-2 py-1">
					<span class="text-label text-vecto-ink-muted">{{ a.time }}</span>
					<span>{{ a.text }}</span>
				</div>
			</div>
		</div>
	</aside>
</template>

<script setup lang="ts">
import { __ } from "@/translate"
import { computed, ref, watch } from "vue"
import { Button } from "frappe-ui"
import StatusBadge from "@/components/StatusBadge.vue"
import { get } from "@/api"
import { formatDay, formatMoney, formatPercent, formatWeight } from "@/list/format"
import { timeAgo } from "@/notifications"
import type { LoadRow, LoadSummary } from "@/types"

const props = defineProps<{ row: LoadRow; currency: string | null; overlay: boolean }>()
const emit = defineEmits<{ close: [] }>()

function formRoute(changeStatus = false) {
	return {
		name: "load",
		params: { loadRef: props.row.load_number || props.row.name },
		...(changeStatus && { query: { action: "change-status" } }),
	}
}

const summary = ref<LoadSummary | null>(null)
const loading = ref(false)

const subtitle = computed(() =>
	[
		props.row.shipper_title,
		props.row.equipment_type,
		props.row.weight ? formatWeight(props.row.weight, props.row.weight_uom) : null,
	]
		.filter(Boolean)
		.join(" · "),
)
const fields = computed(() => {
	const r = props.row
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
const activity = computed(() =>
	(summary.value?.recent_status_log ?? []).map((l, i) => ({
		key: `${l.timestamp}-${i}`,
		time: timeAgo(l.timestamp),
		text: l.source
			? __("Status set to {0} ({1})", [l.status, __(l.source)])
			: __("Status set to {0}", [l.status]),
	})),
)

// Refetch when another load is shown, or when this one's status changed (e.g. moved on the Kanban).
watch(
	() => [props.row.name, props.row.status] as const,
	async ([name]) => {
		loading.value = true
		summary.value = null
		try {
			const result = await get<LoadSummary>("vecto.api.load.get", { load: name })
			if (props.row.name === name) summary.value = result
		} catch {
			summary.value = null
		} finally {
			loading.value = false
		}
	},
	{ immediate: true },
)
</script>
