<template>
	<!-- Record Preview for a freight bill (brief 0040 part 2b, board 211b): totals, dates, who entered it and the
	     checks, at a glance. Each block has a stable ID (ADR-0010). -->
	<aside
		:aria-label="__('Preview of {0}', [row.bill_number])"
		class="flex w-96 shrink-0 flex-col border-l border-vecto-line bg-vecto-raised text-shell"
		:class="overlay ? 'absolute inset-y-0 right-0 z-30 shadow-overlay' : 'relative'"
		data-part="vecto.billing.freight_bill.preview"
		@keydown.esc.stop="emit('close')"
	>
		<div class="flex h-10 shrink-0 items-center gap-1 border-b border-vecto-line pl-3.5 pr-2">
			<h2 class="min-w-0 flex-1 truncate text-meta text-vecto-ink-muted">{{ __("Record Preview") }}</h2>
			<Button
				variant="ghost"
				icon="lucide-maximize-2"
				:aria-label="__('Open Freight Bill')"
				:tooltip="__('Open Freight Bill (Enter)')"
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
			<div>
				<div class="flex items-center gap-2">
					<span class="font-mono text-[15px] font-semibold">{{ row.bill_number }}</span>
					<ToneBadge :label="row.status" :tone="statusTone(row.status_color)" />
				</div>
				<div class="mt-0.5 text-vecto-ink-secondary">{{ subtitle }}</div>
			</div>

			<dl
				class="grid grid-cols-2 gap-x-3 gap-y-2.5"
				data-part="vecto.billing.freight_bill.preview.fields"
			>
				<div v-for="f in fields" :key="f.label" class="min-w-0">
					<dt class="text-label text-vecto-ink-muted">{{ f.label }}</dt>
					<dd class="truncate font-medium">{{ f.value }}</dd>
				</div>
			</dl>

			<div class="flex gap-2" data-part="vecto.billing.freight_bill.preview.actions">
				<Button :label="__('Open Freight Bill')" @click="emit('open', row)" />
				<Button v-if="row.load_number" :label="__('Open Load')" @click="emit('open-load', row)" />
			</div>

			<section data-part="vecto.billing.freight_bill.preview.checks">
				<div class="mb-1 flex items-center justify-between">
					<h3 class="font-semibold">{{ __("Checks") }}</h3>
					<span class="text-label text-vecto-ink-muted">{{ auditLabel(row.audit) }}</span>
				</div>
				<ErrorState v-if="error" :error="error" />
				<div v-else-if="!detail" class="flex flex-col gap-2" aria-busy="true">
					<div v-for="i in 3" :key="i" class="h-6 animate-pulse rounded-3 bg-vecto-line" />
				</div>
				<ul v-else>
					<li
						v-for="c in detail.checks"
						:key="c.key"
						class="flex items-center gap-2 border-b border-vecto-line py-1.5 last:border-b-0"
						:title="c.text"
					>
						<span class="flex-1">{{ c.label }}</span>
						<ToneBadge :label="checkWord(c)" :tone="c.ok ? 'success' : 'warning'" />
					</li>
				</ul>
			</section>
		</div>
	</aside>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Button } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import { ApiError, get } from "@/api"
import { formatAmount, formatDay, formatStamp } from "@/list/format"
import { statusTone } from "@/list/tones"
import {
	auditLabel,
	signedAmount,
	type BillCheck,
	type BillDetail,
	type BillRow,
} from "@/modules/freightBills"
import { __ } from "@/translate"

const props = defineProps<{ row: BillRow; overlay: boolean }>()
const emit = defineEmits<{ close: []; open: [row: BillRow]; "open-load": [row: BillRow] }>()

const detail = ref<BillDetail | null>(null)
const error = ref<ApiError | null>(null)
let ticket = 0 // a slower answer for a bill no longer shown is dropped
watch(
	() => props.row,
	async (row, before) => {
		const mine = ++ticket
		if (row.name !== before?.name) detail.value = null
		error.value = null
		try {
			const got = await get<BillDetail>("vecto.api.freight_bill.get", { name: row.name })
			if (mine === ticket) detail.value = got
		} catch (e) {
			if (mine === ticket)
				error.value =
					e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
		}
	},
	{ immediate: true },
)

const subtitle = computed(() =>
	[props.row.carrier_title, props.row.load_number, props.row.carrier_invoice].filter(Boolean).join(" · "),
)
const fields = computed(() => {
	const r = props.row
	const d = detail.value
	return [
		{ label: __("Billed"), value: formatAmount(r.billed, r.currency) },
		{ label: __("Agreed"), value: formatAmount(r.agreed, r.currency) },
		{ label: __("Difference"), value: signedAmount(r.difference, r.currency) },
		{ label: __("Bill Date"), value: r.bill_date ? formatDay(r.bill_date) : "—" },
		{ label: __("Due"), value: r.due_date ? formatDay(r.due_date) : "—" },
		{
			label: __("Entered By"),
			value: d
				? [d.entered_by, d.entered_on && formatStamp(d.entered_on)].filter(Boolean).join(" · ")
				: "…",
		},
	]
})

function checkWord(c: BillCheck): string {
	if (c.key === "pod_received") return c.ok ? __("Yes") : __("No")
	if (c.key === "duplicate_invoice") return c.ok ? __("No Duplicate") : __("Duplicate")
	if (c.key === "within_tolerance") return c.ok ? __("Within") : __("Outside")
	return c.ok ? __("Yes") : __("No")
}
</script>
