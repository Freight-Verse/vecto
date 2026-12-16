<template>
	<!-- Compliance (brief 0022, canvas board 27 without the FMCSA check): the state and its reasons, insurance and
	     documents, then the fields carrier managers edit. Entered by hand until the FMCSA integration. -->
	<section
		data-part="vecto.carrier.form.compliance.summary"
		class="rounded-4 border px-3.5 py-3"
		:class="BOX[carrier.compliance_detail.state]"
		aria-labelledby="compliance-summary"
	>
		<div class="flex items-center gap-2">
			<h2 id="compliance-summary" class="font-semibold">{{ __("Compliance") }}</h2>
			<ToneBadge :label="state.label" :tone="state.tone" />
			<span class="flex-1" />
			<span class="text-label text-vecto-ink-muted">{{
				__("Entered by hand until the FMCSA check")
			}}</span>
		</div>
		<ul v-if="carrier.compliance_detail.reasons.length" class="mt-2 list-disc pl-5">
			<li v-for="r in carrier.compliance_detail.reasons" :key="r.code + r.message">{{ r.message }}</li>
		</ul>
		<p v-else class="mt-1 text-vecto-ink-secondary">{{ __("Nothing needs attention.") }}</p>
	</section>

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
import type { CarrierDetail, ComplianceState } from "@/types"

const props = defineProps<{
	carrier: CarrierDetail
	editable: boolean
	fieldErrors: Record<string, string>
	currency: string | null
}>()
const draft = defineModel<RecordDraft | null>("draft", { required: true })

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
	expiring: "border-vecto-line bg-vecto-raised",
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
		{
			label: __("Operating Authority"),
			tone: (c.authority_status === "Active" ? "success" : "danger") as Tone,
			value: __(c.authority_status),
			note: __("Entered by hand"),
		},
		{
			label: __("Safety Rating"),
			tone: (c.safety_rating === "Unsatisfactory"
				? "danger"
				: c.safety_rating === "Conditional"
					? "warning"
					: "success") as Tone,
			value: __(c.safety_rating),
			note: "",
		},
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
</script>
