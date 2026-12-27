<template>
	<!-- Tender a load to a carrier: offer and expiry, then the preview (board 44), with the compliance gate (brief 0028).
	     Used by the load's Tender and Dispatch tab and the Dispatch Board (brief 0036). -->
	<WritePreviewDialog
		v-model:open="open"
		method="vecto.api.tender.create"
		:args="{
			load: load.name,
			carrier: option?.carrier,
			offered_rate: offer,
			expiry_hours: expiry,
			// Sent whenever given: the gate may find a review only when it checks the registry (brief 0028).
			...(overrideReason.trim() && { override_reason: overrideReason.trim() }),
		}"
		:title="__('Tender {0} to {1}', [load.load_number || '', option?.carrier_title || ''])"
		:subtitle="__('The carrier gets the offer; record their answer from the Tenders table.')"
		:confirm-label="__('Confirm Tender')"
		:disabled="!offer || offer <= 0 || (needsOverride && (!canOverride || !overrideReason.trim()))"
		:label="label"
		:show="show"
		:handles="GATE_CODES"
		@done="emit('done')"
	>
		<!-- The compliance gate (brief 0028, boards 140–146): a refusal, the registry check it ran, or a warning. -->
		<template #notice="{ error, result, step }">
			<ComplianceNotice
				v-if="gateError(error)"
				part="vecto.load.tender.compliance"
				:notice="refusalNotice(gateError(error)!, { canOverride, field: true })"
			/>
			<ComplianceNotice
				v-else-if="step === 'preview' && resultNotice(result)"
				part="vecto.load.tender.compliance"
				:notice="resultNotice(result)!"
			/>
		</template>
		<template #default="{ error }">
			<!-- A carrier whose compliance needs review (brief 0022): warn with the reasons; a Carrier Manager or TMS Admin
		     may tender anyway with a reason, which is stored on the tender and shown in the load's activity. -->
			<div
				v-if="needsOverride && !gateError(error)"
				role="alert"
				class="flex flex-col gap-1.5 rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
			>
				<div class="font-semibold">
					{{ __("{0} needs a compliance review", [option?.carrier_title || ""]) }}
				</div>
				<ul class="list-disc pl-4">
					<li v-for="(why, i) in option?.compliance_reasons ?? []" :key="i">{{ why }}</li>
				</ul>
				<span v-if="!canOverride">
					{{ __("Only a Carrier Manager or TMS Admin can tender this carrier.") }}
				</span>
			</div>
			<label
				v-if="canOverride && (needsOverride || isReview(error) || !!overrideReason.trim())"
				class="flex flex-col gap-0.75"
			>
				<span class="text-meta text-vecto-ink-muted">{{ __("Override Reason") }} *</span>
				<Textarea
					v-model="overrideReason"
					:rows="2"
					:placeholder="__('Why tender this carrier anyway?')"
				/>
			</label>
			<div class="grid grid-cols-2 gap-3">
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted"
						>{{ __("Offer ({0})", [load.currency || ""]) }} *</span
					>
					<TextInput
						type="number"
						:model-value="offer ?? ''"
						@update:model-value="(v: string) => (offer = v === '' ? null : Number(v))"
					/>
				</label>
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Expires In (Hours)") }}</span>
					<TextInput
						type="number"
						:model-value="expiry"
						@update:model-value="(v: string) => (expiry = Number(v) || 2)"
					/>
				</label>
			</div>
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { TextInput, Textarea } from "frappe-ui"
import ComplianceNotice from "@/components/loads/ComplianceNotice.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import {
	canOverrideCompliance,
	GATE_CODES,
	gateError,
	needsOverride as isReview,
	refusalNotice,
	resultNotice,
} from "@/complianceGate"
import { formatAmount } from "@/list/format"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import type { ComplianceState } from "@/types"

const props = defineProps<{
	load: { name: string; load_number: string | null; currency: string | null }
	option: {
		carrier: string
		carrier_title: string
		compliance: ComplianceState
		compliance_reasons: string[]
	} | null
	startOffer: number | null // the starting offer: the carrier's last rate on the lane, or the board's target
}>()
const emit = defineEmits<{ done: [] }>()
const open = defineModel<boolean>("open", { default: false })

const offer = ref<number | null>(null)
const expiry = ref(2)
// Overriding a compliance review is for carrier managers (brief 0022); the server checks again.
const session = useSession()
const canOverride = computed(() => canOverrideCompliance(session.boot?.roles))
const overrideReason = ref("")
const needsOverride = computed(() => props.option?.compliance === "review")
watch(open, (isOpen) => {
	if (!isOpen) return
	offer.value = props.startOffer
	expiry.value = 2
	overrideReason.value = ""
})

const LABELS: Record<string, string> = {
	carrier: __("Carrier"),
	offered_rate: __("Offer"),
	margin_at_offer: __("Margin at Offer"),
	status_category: __("Status Category"),
	status: __("Tender Status"),
	assigned_carrier: __("Assigned Carrier"),
	total_buy: __("Total Buy"),
	margin: __("Margin"),
	compliance_override_reason: __("Compliance Override Reason"),
}
const MONEY = new Set(["offered_rate", "margin_at_offer", "total_buy", "margin"])
function label(field: string) {
	return LABELS[field] ?? field
}
function show(field: string, value: unknown) {
	if (value === null || value === undefined || value === "") return "—"
	if (MONEY.has(field)) return formatAmount(Number(value), props.load.currency) // exact: a write preview
	if ((field === "carrier" || field === "assigned_carrier") && value === props.option?.carrier)
		return props.option.carrier_title
	return __(String(value))
}
</script>
