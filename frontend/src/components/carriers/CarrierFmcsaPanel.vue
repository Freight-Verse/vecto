<template>
	<!-- FMCSA Check (brief 0027, canvas board 27): the last check, the four registry facts, and Check FMCSA with a
	     preview first. States: no key yet, never checked, the last check failed (Retry), checked. -->
	<section
		data-part="vecto.carrier.form.compliance.fmcsa"
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="fmcsa-check"
	>
		<div class="mb-3 flex items-start justify-between gap-3">
			<div class="min-w-0">
				<h2 id="fmcsa-check" class="font-semibold">{{ __("FMCSA Check") }}</h2>
				<div class="text-label text-vecto-ink-muted">
					{{ checkedLine }}
					<span v-if="numbers" class="font-mono"> · {{ numbers }}</span>
				</div>
			</div>
			<div class="flex shrink-0 items-center gap-1.5">
				<ToneBadge v-if="badge" :label="badge.label" :tone="badge.tone" />
				<Button
					v-if="carrier.compliance_detail.registry_url"
					variant="ghost"
					:href="carrier.compliance_detail.registry_url"
					:label="__('SAFER Snapshot')"
					icon-right="lucide-external-link"
					:tooltip="__('Opens FMCSA\'s public page for this carrier')"
				/>
				<Button
					v-if="canCheck"
					data-part="vecto.carrier.form.compliance.fmcsa.check"
					:label="
						state === 'never'
							? __('Check FMCSA')
							: state === 'error'
								? __('Retry')
								: __('Re-Run Check')
					"
					@click="checking = true"
				/>
			</div>
		</div>

		<div
			v-if="!configured"
			class="mb-2.5 rounded-4 border border-dashed border-vecto-line px-3 py-2.5 text-vecto-ink-secondary"
		>
			{{ __("FMCSA checks aren't set up. A TMS Admin adds the FMCSA key in Compliance Region.") }}
		</div>
		<div
			v-else-if="state === 'error'"
			role="alert"
			class="mb-2.5 rounded-4 bg-vecto-danger-tint px-3 py-2.5 text-vecto-danger-ink"
		>
			{{ lastError || __("FMCSA didn't answer.") }}
			<span class="block opacity-80">{{
				__("The carrier wasn't changed. Try again in a few minutes.")
			}}</span>
		</div>
		<p v-if="configured && state === 'never' && !canCheck" class="mb-2.5 text-vecto-ink-secondary">
			{{ __("Never checked. A Dispatcher, Carrier Manager or TMS Admin can run a check.") }}
		</p>

		<div class="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
			<div
				v-for="t in tiles"
				:key="t.id"
				:data-part="`vecto.carrier.form.compliance.fmcsa.${t.id}`"
				class="rounded-4 border px-3 py-2.5"
				:class="CARD[t.tone]"
			>
				<div class="text-label text-vecto-ink-muted">{{ t.label }}</div>
				<div class="mt-0.5 flex items-center gap-1.5 font-medium">
					<span
						class="size-1.5 shrink-0 rounded-full"
						:class="TONE_DOT[t.tone]"
						aria-hidden="true"
					/>
					{{ t.value }}
				</div>
				<div class="mt-0.5 text-label text-vecto-ink-muted">{{ t.note }}</div>
			</div>
		</div>

		<WritePreviewDialog
			v-model:open="checking"
			:method="CHECK_METHOD"
			:args="{ carrier_id: carrier.name, force: true }"
			:title="__('Check FMCSA')"
			:subtitle="__('{0} · USDOT {1}', [carrier.carrier_name, carrier.dot_number || '—'])"
			:confirm-label="__('Save Check')"
			:label="checkFieldLabel"
			:show="checkValue"
			@done="onDone"
		>
			<template #preview="{ result }">
				<div
					v-if="result"
					data-part="vecto.carrier.form.compliance.fmcsa.preview"
					class="flex flex-col gap-1.5"
				>
					<div class="text-vecto-ink-secondary">{{ result.message }}</div>
					<div v-if="!(result.preview?.changes ?? []).length" class="text-vecto-ink-muted">
						{{ __("Nothing on the carrier changes. Save Check records the check.") }}
					</div>
					<div class="flex items-center gap-2">
						<span class="text-meta text-vecto-ink-muted">{{
							__("Compliance After Saving")
						}}</span>
						<ToneBadge
							:label="COMPLIANCE[(result as CheckResult).compliance.state].label"
							:tone="COMPLIANCE[(result as CheckResult).compliance.state].tone"
						/>
					</div>
				</div>
			</template>
		</WritePreviewDialog>
	</section>
</template>

<script setup lang="ts">
import { computed, ref } from "vue"
import { Button, toast } from "frappe-ui"
import ToneBadge from "@/components/ToneBadge.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { formatStamp } from "@/list/format"
import { TONE_DOT, type Tone } from "@/list/tones"
import { COMPLIANCE } from "@/modules/carriers"
import { __ } from "@/translate"
import type { CarrierDetail, ComplianceState } from "@/types"
import type { WriteResult } from "@/writeFlow"
import { CHECK_METHOD, RESULT, checkFieldLabel, checkValue, panelState, registryTiles } from "./fmcsaCheck"

type CheckResult = WriteResult & { message: string; compliance: { state: ComplianceState } }

const props = defineProps<{ carrier: CarrierDetail }>()
const emit = defineEmits<{ checked: [] }>()
const checking = ref(false)

const CARD: Record<Tone, string> = {
	success: "border-vecto-line bg-vecto-raised",
	neutral: "border-vecto-line bg-vecto-raised",
	info: "border-vecto-line bg-vecto-raised",
	warning: "border-vecto-warning bg-vecto-warning-tint",
	danger: "border-vecto-danger bg-vecto-danger-tint",
}

const state = computed(() => panelState(props.carrier))
const configured = computed(() => props.carrier.compliance_detail.registry_configured)
// Checks need the region's key: without it the button would only fail.
const canCheck = computed(() => props.carrier.compliance_detail.can_run_check && configured.value)
const tiles = computed(() => registryTiles(props.carrier))
const last = computed(() => props.carrier.compliance_detail.last_check)
const lastError = computed(
	() => props.carrier.compliance_detail.history.find((h) => h.snapshot)?.error_message ?? null,
)
const badge = computed(() => (last.value ? RESULT[last.value.result] : null))
const numbers = computed(() =>
	[
		props.carrier.dot_number && `USDOT ${props.carrier.dot_number}`,
		props.carrier.mc_number && `MC ${props.carrier.mc_number.replace(/^mc[\s#:-]*/i, "")}`,
	]
		.filter(Boolean)
		.join(" · "),
)
const checkedLine = computed(() => {
	if (!last.value) return __("Never checked")
	return __("Checked {0} by {1}", [formatStamp(last.value.checked_at), last.value.checked_by_title ?? "—"])
})

function onDone(result: WriteResult) {
	toast.success(String((result as CheckResult).message ?? __("FMCSA check recorded")))
	emit("checked")
}
</script>
