<template>
	<!-- Details tab (canvas board 46): Customer, Billing Address and Links, each a part with a stable ID (ADR-0010). -->
	<section
		v-for="section in SECTIONS"
		:key="section.id"
		:data-part="section.id"
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		:aria-labelledby="section.id"
	>
		<h2 :id="section.id" class="mb-2.5 font-semibold">{{ section.label }}</h2>
		<div class="grid gap-x-3.5 gap-y-2.5" :class="section.grid">
			<div v-for="f in section.fields" :key="f.key" class="flex min-w-0 flex-col gap-0.75">
				<label :for="`c-${f.key}`" class="text-meta text-vecto-ink-muted">
					{{ f.label }}<span v-if="f.required" class="text-vecto-danger-ink"> *</span>
				</label>
				<TextInput
					v-if="draft"
					:id="`c-${f.key}`"
					:model-value="draft.fields[f.key] ?? ''"
					:type="f.type ?? 'text'"
					:class="fieldErrors[f.key] ? 'rounded-3 ring-1 ring-vecto-danger' : ''"
					:aria-invalid="!!fieldErrors[f.key] || undefined"
					@update:model-value="(v: string) => (draft!.fields[f.key] = v)"
				/>
				<div v-else :id="`c-${f.key}`" class="flex h-7 items-center truncate">
					{{ customer[f.key] || "—" }}
				</div>
				<span v-if="fieldErrors[f.key]" class="text-meta text-vecto-danger-ink">
					{{ fieldErrors[f.key] }}
				</span>
			</div>
		</div>
	</section>
	<section
		data-part="vecto.customer.form.details.links"
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="vecto.customer.form.details.links"
	>
		<h2 id="vecto.customer.form.details.links" class="mb-2.5 font-semibold">{{ __("Links") }}</h2>
		<div class="grid grid-cols-2 gap-x-3.5 gap-y-2.5">
			<div v-for="l in links" :key="l.label" class="flex min-w-0 flex-col gap-0.75">
				<span class="text-meta text-vecto-ink-muted">{{ l.label }}</span>
				<div
					class="flex h-7 items-center gap-2 rounded-3 border border-vecto-line bg-vecto-surface px-2"
				>
					<span class="flex-1 truncate">{{ l.value || __("Not linked") }}</span>
					<span class="text-label text-vecto-ink-muted">{{ l.note }}</span>
				</div>
			</div>
		</div>
	</section>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { TextInput } from "frappe-ui"
import type { CustomerDraft, CustomerField } from "@/customerEdit"
import { __ } from "@/translate"
import type { CustomerDetail } from "@/types"

const props = defineProps<{
	customer: CustomerDetail
	fieldErrors: Record<string, string>
}>()
const draft = defineModel<CustomerDraft | null>("draft", { required: true })

type Field = { key: CustomerField; label: string; required?: boolean; type?: "text" | "tel" | "email" }
const SECTIONS: { id: string; label: string; grid: string; fields: Field[] }[] = [
	{
		id: "vecto.customer.form.details.customer",
		label: __("Customer"),
		grid: "grid-cols-2",
		fields: [
			{ key: "shipper_name", label: __("Customer Name"), required: true },
			{ key: "customer_code", label: __("Customer Code") },
			{ key: "phone", label: __("Phone"), type: "tel" },
			{ key: "email", label: __("Email"), type: "email" },
		],
	},
	{
		id: "vecto.customer.form.details.billing",
		label: __("Billing Address"),
		grid: "grid-cols-[2fr_1fr_1fr_1fr]",
		fields: [
			{ key: "billing_address_line_1", label: __("Address") },
			{ key: "billing_city", label: __("City") },
			{ key: "billing_state", label: __("State") },
			{ key: "billing_zip", label: __("ZIP") },
		],
	},
]

const customer = computed(() => props.customer as unknown as Record<string, string | null>)
const links = computed(() => [
	{
		label: __("ERPNext Customer"),
		value: props.customer.erpnext_customer_title || props.customer.erpnext_customer,
		note: __("Invoices and payments live here"),
	},
	{
		label: __("Customer Portal User"),
		value: props.customer.portal_user_title || props.customer.portal_user,
		note: __("Can track loads and download PODs"),
	},
])
</script>
