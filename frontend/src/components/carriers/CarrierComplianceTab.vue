<template>
	<!-- Compliance (briefs 0022 and 0027, canvas board 27): the state and its reasons, the FMCSA check, insurance and
	     documents, the fields carrier managers edit, and the check history. -->
	<section
		data-part="vecto.carrier.form.compliance.summary"
		class="rounded-4 border px-3.5 py-3"
		:class="BOX[carrier.compliance_detail.state]"
		aria-labelledby="compliance-summary"
	>
		<div class="flex items-center gap-2">
			<h2 id="compliance-summary" class="font-semibold">{{ __("Compliance") }}</h2>
			<ToneBadge :label="state.label" :tone="state.tone" />
		</div>
		<ul v-if="carrier.compliance_detail.reasons.length" class="mt-2 list-disc pl-5">
			<li v-for="r in carrier.compliance_detail.reasons" :key="r.code + r.message">
				{{ r.message }}
				<!-- Which policy rule set it, and its action (board 191). -->
				<span v-if="r.rule && r.action" class="block text-meta text-vecto-ink-muted">
					{{ ruleLine(r) }}
				</span>
			</li>
		</ul>
		<p v-if="forDispatch" class="mt-1.5 text-meta">
			<b class="font-semibold">{{ __("For dispatch:") }}</b> {{ forDispatch }}
		</p>
		<p v-else class="mt-1 text-vecto-ink-secondary">{{ __("Nothing needs attention.") }}</p>
	</section>

	<CarrierFmcsaPanel :carrier="carrier" @checked="emit('checked')" />

	<div class="grid grid-cols-3 gap-2.5" data-part="vecto.carrier.form.compliance.checks">
		<div v-for="c in checks" :key="c.label" class="rounded-4 border px-3 py-2.5" :class="CARD[c.tone]">
			<div class="text-label text-vecto-ink-muted">{{ c.label }}</div>
			<div class="mt-0.5 flex items-center gap-1.5 font-medium">
				<span class="size-1.5 shrink-0 rounded-full" :class="TONE_DOT[c.tone]" aria-hidden="true" />
				{{ c.value }}
			</div>
			<div class="mt-0.5 text-label text-vecto-ink-muted">{{ c.note }}</div>
		</div>
	</div>

	<RecordFieldsSection
		id="vecto.carrier.form.compliance.fields"
		v-model:draft="draft"
		:title="__('Authority and Insurance')"
		grid="grid-cols-3"
		:fields="FIELDS"
		:record="carrier as unknown as Record<string, unknown>"
		:editable="editable"
		:field-errors="fieldErrors"
		:currency="currency"
	/>
	<p v-if="!editable" class="text-label text-vecto-ink-muted">
		{{ __("Only a Carrier Manager or TMS Admin can change compliance.") }}
	</p>
	<p v-else-if="fromRegistry" class="text-label text-vecto-ink-muted">
		{{ __("Authority and safety: {0}. The next check replaces changes made by hand.", [fromRegistry]) }}
	</p>

	<CarrierCheckHistory :history="carrier.compliance_detail.history" />
</template>

<script setup lang="ts">
import { computed } from "vue"
import ToneBadge from "@/components/ToneBadge.vue"
import RecordFieldsSection, { type RecordField } from "@/components/form/RecordFieldsSection.vue"
import { formatDay, formatMoney } from "@/list/format"
import { TONE_DOT, type Tone } from "@/list/tones"
import { COMPLIANCE } from "@/modules/carriers"
import type { RecordDraft } from "@/recordDraft"
import { __ } from "@/translate"
import type { CarrierDetail, ComplianceReason, ComplianceState } from "@/types"
import CarrierCheckHistory from "./CarrierCheckHistory.vue"
import CarrierFmcsaPanel from "./CarrierFmcsaPanel.vue"
import { sourceNote } from "./fmcsaCheck"

const props = defineProps<{
	carrier: CarrierDetail
	editable: boolean
	fieldErrors: Record<string, string>
	currency: string | null
}>()
const draft = defineModel<RecordDraft | null>("draft", { required: true })
const emit = defineEmits<{ checked: [] }>()
const fromRegistry = computed(() => sourceNote(props.carrier))
// What the state means for a tender (board 191), as Settings › Compliance Policy explains each action.
const DISPATCH: Partial<Record<ComplianceState, string>> = {
	warning: __("Can be tendered and accept offers. The tender preview shows the warning."),
	review: __("Only a Carrier Manager or TMS Admin can tender it, with a reason."),
	blocked: __("Can't be tendered or accept offers. No override."),
}
const forDispatch = computed(() => DISPATCH[props.carrier.compliance_detail.state] ?? "")

const FIELDS: RecordField[] = [
	{
		key: "authority_status",
		label: __("Authority Status"),
		kind: "select",
		options: ["Not Checked", "Active", "Inactive", "Revoked"],
	},
	{
		key: "safety_rating",
		label: __("Safety Rating"),
		kind: "select",
		options: ["Not Rated", "Satisfactory", "Conditional", "Unsatisfactory"],
	},
	{ key: "status", label: __("Status"), kind: "select", options: ["Active", "Inactive", "Do Not Use"] },
	{ key: "auto_liability_amount", label: __("Auto Liability Amount"), kind: "money" },
	{ key: "auto_liability_expiry", label: __("Auto Liability Expiry"), kind: "date" },
	{ key: "cargo_insurance_amount", label: __("Cargo Insurance Amount"), kind: "money" },
	{ key: "cargo_insurance_expiry", label: __("Cargo Insurance Expiry"), kind: "date" },
]

const BOX: Record<ComplianceState, string> = {
	compliant: "border-vecto-line bg-vecto-raised",
	warning: "border-vecto-line bg-vecto-raised",
	review: "border-vecto-warning bg-vecto-warning-tint",
	blocked: "border-vecto-danger bg-vecto-danger-tint",
}
const CARD: Record<Tone, string> = {
	success: "border-vecto-line bg-vecto-raised",
	neutral: "border-vecto-line bg-vecto-raised",
	info: "border-vecto-line bg-vecto-raised",
	warning: "border-vecto-warning bg-vecto-warning-tint",
	danger: "border-vecto-danger bg-vecto-danger-tint",
}
const state = computed(() => COMPLIANCE[props.carrier.compliance_detail.state])

const toneOf = (s: string): Tone =>
	s === "ok" ? "success" : s === "expiring" ? "warning" : s === "not_on_file" ? "neutral" : "danger"
const checks = computed(() => {
	const c = props.carrier
	const ins = c.compliance_detail.insurance
	const money = (v: number | null) => (v ? formatMoney(v, props.currency) : "—")
	const insurance = (label: string, i: (typeof ins)["auto"]) => ({
		label,
		tone: toneOf(i.state),
		value:
			i.state === "missing"
				? __("Not entered")
				: i.state === "expired"
					? __("Expired")
					: i.state === "expiring"
						? __("Expires in {0} days", [i.days_left ?? 0])
						: __("Active"),
		note: i.expiry ? `${money(i.amount)} · ${formatDay(i.expiry)}` : money(i.amount),
	})
	return [
		insurance(__("Auto Liability"), ins.auto),
		insurance(__("Cargo Insurance"), ins.cargo),
		...c.compliance_detail.documents
			.filter((d) => d.required || d.on_file)
			.map((d) => ({
				label: d.type,
				tone: toneOf(d.state),
				value:
					d.state === "missing"
						? __("Missing")
						: d.state === "expired"
							? __("Expired")
							: d.state === "expiring"
								? __("Expiring")
								: __("On File"),
				note: d.expiry ? formatDay(d.expiry) : d.required ? __("Required") : "",
			})),
	]
})

// "Region US · Compliance Policy: Auto Liability Below Minimum, Warn. Set by Anupam V. on 18 Dec 2026." (board 191)
function ruleLine(r: ComplianceReason): string {
	let line = __("Compliance Policy: {0}, {1}.", [r.rule ?? "", __(r.action ?? "")])
	if (r.region) line = `${__("Region {0}", [r.region])} · ${line}`
	if (r.set_by_title && r.set_on)
		line += ` ${__("Set by {0} on {1}.", [r.set_by_title, formatDay(r.set_on)])}`
	return line
}
</script>
