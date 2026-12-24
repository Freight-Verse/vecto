<template>
	<!-- Approve or Reject a pending charge (brief 0038 part 2, boards 221, 221a). Approve previews the totals and
	     where each side goes; Reject needs the reason, which is kept on the charge. -->
	<WritePreviewDialog
		v-model:open="open"
		:method="action === 'approve' ? 'vecto.api.charge.approve' : 'vecto.api.charge.reject'"
		:args="args"
		:title="
			action === 'approve'
				? __('Approve {0} · {1}', [charge.accessorial, amount])
				: __('Reject {0} · {1}', [charge.accessorial, amount])
		"
		:subtitle="subtitle"
		:confirm-label="action === 'approve' ? __('Approve Charge') : __('Reject Charge')"
		:disabled="action === 'reject' && !reason.trim()"
		:label="label"
		:show="show"
		@done="emit('done')"
	>
		<template v-if="action === 'reject'" #default>
			<label class="flex flex-col gap-1">
				<span class="text-meta text-vecto-ink-muted">{{ __("Reason") }} *</span>
				<Textarea
					v-model="reason"
					:rows="3"
					:placeholder="__('For example: driver chose to wait; the appointment didn\'t change')"
				/>
				<span class="text-label text-vecto-ink-muted">
					{{ __("Shown on the charge and to whoever added it.") }}
				</span>
			</label>
		</template>
		<template #preview="{ result }">
			<div class="rounded-4 border border-vecto-line px-2.5 py-1.75 text-meta">
				<span class="text-vecto-ink-secondary">{{ __("Pending") }}</span>
				<span class="mx-1.5 text-vecto-ink-muted line-through">{{
					pendingText(pending, load.currency)
				}}</span>
				<span class="font-medium">{{ pendingText(pendingAfter, load.currency) }}</span>
			</div>
			<template v-if="action === 'approve'">
				<div
					v-for="(note, i) in notesOf(result)"
					:key="i"
					class="rounded-4 bg-vecto-surface px-3 py-2 text-vecto-ink-secondary"
				>
					{{ note }}
				</div>
			</template>
			<div v-else class="flex gap-3 rounded-4 bg-vecto-surface px-3 py-2">
				<span class="w-24 shrink-0 font-medium">{{ __("Not Billed") }}</span>
				<span class="text-vecto-ink-secondary">
					{{ __("The charge stays on the load as Rejected, with the reason. It isn't invoiced.") }}
				</span>
			</div>
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Textarea } from "frappe-ui"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { formatAmount } from "@/list/format"
import { pendingText, reasonLabel, type LoadCharge } from "@/modules/charges"
import { notesOf } from "@/settings"
import { __ } from "@/translate"
import type { LoadSummary } from "@/types"

const props = defineProps<{ load: LoadSummary; charge: LoadCharge; action: "approve" | "reject" }>()
const emit = defineEmits<{ done: [] }>()
const open = defineModel<boolean>("open", { default: false })

const reason = ref("")
watch(open, (isOpen) => isOpen && (reason.value = ""))

const amount = computed(() =>
	formatAmount(Math.max(props.charge.sell, props.charge.buy), props.load.currency),
)
const subtitle = computed(() =>
	[
		props.charge.description,
		props.charge.why_pending
			? __("pending: {0}", [reasonLabel(props.charge.why_pending).toLowerCase()])
			: null,
	]
		.filter(Boolean)
		.join(" · "),
)
const pending = computed(() => props.load.charges?.pending ?? { count: 0, sell: 0, buy: 0 })
const pendingAfter = computed(() => ({
	count: pending.value.count - 1,
	sell: Math.round((pending.value.sell - props.charge.sell) * 100) / 100,
	buy: Math.round((pending.value.buy - props.charge.buy) * 100) / 100,
}))

const args = computed(() =>
	props.action === "approve"
		? { load: props.load.name, charge: props.charge.name }
		: { load: props.load.name, charge: props.charge.name, reason: reason.value.trim() },
)

const LABELS: Record<string, string> = {
	approval: __("Approval"),
	total_sell: __("Approved Sell"),
	total_buy: __("Approved Buy"),
	margin: __("Margin"),
}
function label(field: string) {
	return LABELS[field] ?? field
}
function show(field: string, value: unknown) {
	if (value === null || value === undefined || value === "") return "—"
	if (field === "approval") return __(String(value))
	return formatAmount(Number(value), props.load.currency)
}
</script>
