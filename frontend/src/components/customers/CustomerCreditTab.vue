<template>
	<!-- Credit and Terms (canvas board 47): stat cards, the credit meter and the terms. Warn only (brief 0021); the
	     terms are editable by finance, read-only for everyone else. -->
	<div class="grid grid-cols-4 gap-2.5" data-part="vecto.customer.form.credit.stats">
		<div
			v-for="s in stats"
			:key="s.label"
			class="rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5"
		>
			<div class="text-label text-vecto-ink-muted">{{ s.label }}</div>
			<div class="mt-0.5 text-[16px] font-semibold tabular-nums">{{ s.value }}</div>
		</div>
	</div>
	<section
		data-part="vecto.customer.form.credit.meter"
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="credit-used"
	>
		<div class="mb-2 flex justify-between">
			<h2 id="credit-used" class="font-semibold">{{ __("Credit Used") }}</h2>
			<span class="text-label text-vecto-ink-muted">{{
				__("Open loads + unpaid invoices, from ERPNext")
			}}</span>
		</div>
		<template v-if="credit.limit">
			<div
				role="meter"
				:aria-label="__('Credit Used')"
				aria-valuemin="0"
				aria-valuemax="100"
				:aria-valuenow="Math.round(credit.percent ?? 0)"
				class="h-2.5 overflow-clip rounded-full border border-vecto-line bg-vecto-surface"
			>
				<div
					class="h-full"
					:class="meterTone"
					:style="{ width: `${Math.min(100, credit.percent ?? 0)}%` }"
				/>
			</div>
			<div class="mt-1.5 flex justify-between text-label text-vecto-ink-muted">
				<span>{{
					__("{0} used · {1}%", [money(credit.used), Math.round(credit.percent ?? 0)])
				}}</span>
				<span>{{ __("Limit {0}", [money(credit.limit)]) }}</span>
			</div>
		</template>
		<p v-else class="text-vecto-ink-muted">
			{{
				__("No credit limit is set, so loads are never flagged. {0} is open or unpaid.", [
					money(credit.used),
				])
			}}
		</p>
		<p v-if="otherCurrency" class="mt-1.5 text-label text-vecto-ink-muted">{{ otherCurrency }}</p>
	</section>
	<section
		data-part="vecto.customer.form.credit.terms"
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="credit-terms"
	>
		<h2 id="credit-terms" class="mb-2.5 font-semibold">{{ __("Terms") }}</h2>
		<div class="grid grid-cols-3 gap-x-3.5 gap-y-2.5">
			<div class="flex min-w-0 flex-col gap-0.75">
				<label for="c-credit_limit" class="text-meta text-vecto-ink-muted">
					{{ __("Credit Limit ({0})", [credit.currency || ""]) }}
				</label>
				<TextInput
					v-if="editable && draft"
					id="c-credit_limit"
					type="number"
					:model-value="draft.fields.credit_limit ?? ''"
					:class="fieldErrors.credit_limit ? 'rounded-3 ring-1 ring-vecto-danger' : ''"
					@update:model-value="
						(v: string) => (draft!.fields.credit_limit = v === '' ? 0 : Number(v))
					"
				/>
				<div v-else id="c-credit_limit" class="flex h-7 items-center">
					{{ credit.limit ? money(credit.limit) : __("No Limit") }}
				</div>
				<span v-if="fieldErrors.credit_limit" class="text-meta text-vecto-danger-ink">
					{{ fieldErrors.credit_limit }}
				</span>
			</div>
			<div class="flex min-w-0 flex-col gap-0.75">
				<span class="text-meta text-vecto-ink-muted">{{ __("Payment Terms") }}</span>
				<LinkValue
					v-if="editable && draft"
					:label="__('Payment Terms')"
					doctype="Payment Terms Template"
					title-field="template_name"
					:model-value="String(draft.fields.payment_terms ?? '')"
					@update:model-value="(v) => (draft!.fields.payment_terms = v || null)"
				/>
				<div v-else class="flex h-7 items-center">{{ paymentTerms || "—" }}</div>
			</div>
			<div class="flex min-w-0 flex-col gap-0.75">
				<span class="text-meta text-vecto-ink-muted">{{ __("Over-Limit Rule") }}</span>
				<div class="flex h-7 items-center text-vecto-ink-secondary">{{ __("Warn only") }}</div>
			</div>
		</div>
		<p v-if="!editable" class="mt-2 text-label text-vecto-ink-muted">
			{{ __("Only finance can change the credit limit and payment terms.") }}
		</p>
	</section>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { TextInput } from "frappe-ui"
import LinkValue from "@/components/list/LinkValue.vue"
import type { CustomerDraft } from "@/customerEdit"
import { formatMoney } from "@/list/format"
import { __ } from "@/translate"
import type { CustomerCredit } from "@/types"

const props = defineProps<{
	credit: CustomerCredit
	paymentTerms: string | null
	editable: boolean // finance, and the customer is editable
	fieldErrors: Record<string, string>
}>()
const draft = defineModel<CustomerDraft | null>("draft", { required: true })

const money = (v: number | null) => formatMoney(v, props.credit.currency)
const stats = computed(() => [
	{ label: __("Credit Limit"), value: props.credit.limit ? money(props.credit.limit) : __("No Limit") },
	{ label: __("Open Loads"), value: money(props.credit.open_loads) },
	{ label: __("Unpaid Invoices"), value: money(props.credit.unpaid_invoices) },
	{ label: __("Available"), value: props.credit.available === null ? "—" : money(props.credit.available) },
])
const meterTone = computed(() =>
	props.credit.status === "over"
		? "bg-vecto-danger"
		: props.credit.status === "near"
			? "bg-vecto-warning"
			: "bg-vecto-success",
)
const otherCurrency = computed(() => {
	const loads = props.credit.other_currency_loads
	const invoices = props.credit.other_currency_invoices
	if (!loads && !invoices) return ""
	return __("In other currencies, not included: loads {0}, invoices {1}.", [loads, invoices])
})
</script>
