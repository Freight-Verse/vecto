<template>
	<!-- New Customer (brief 0021): contacts, addresses and credit go on the full form. -->
	<NewRecordDialog
		v-model:open="open"
		:title="__('New Customer')"
		:subtitle="__('Add contacts, shipping addresses and credit on the customer\'s form.')"
		:create-label="__('Create Customer')"
		method="vecto.api.customer.create"
		result-key="customer"
		:fields="fields"
		@created="(r) => emit('created', { customer: r.name, shipper_name: r.title })"
	/>
</template>

<script setup lang="ts">
import { computed } from "vue"
import NewRecordDialog, { type NewRecordField } from "@/components/form/NewRecordDialog.vue"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"

const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ created: [customer: { customer: string; shipper_name: string }] }>()
const session = useSession()

// Payment terms belong to finance (brief 0021): others set them later on the form, if at all.
const fields = computed<NewRecordField[]>(() => [
	{ key: "shipper_name", label: __("Customer Name"), required: true, wide: true },
	{ key: "customer_code", label: __("Code") },
	{ key: "phone", label: __("Phone"), type: "tel", placeholder: "+1-214-555-0100" },
	{ key: "email", label: __("Email"), type: "email" },
	...(session.boot?.can_edit_credit
		? [
				{
					key: "payment_terms",
					label: __("Payment Terms"),
					link: { doctype: "Payment Terms Template", titleField: "template_name" },
				},
			]
		: []),
])
</script>
