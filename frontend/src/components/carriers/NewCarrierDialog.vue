<template>
	<!-- New Carrier (brief 0022): equipment, compliance and documents go on the full form. -->
	<NewRecordDialog
		v-model:open="open"
		:title="__('New Carrier')"
		:subtitle="__('Add equipment, insurance, authority and documents on the carrier\'s form.')"
		:create-label="__('Create Carrier')"
		method="vecto.api.carrier.create"
		result-key="carrier"
		:fields="FIELDS"
		@created="(r) => emit('created', r)"
	/>
</template>

<script setup lang="ts">
import NewRecordDialog, { type NewRecordField } from "@/components/form/NewRecordDialog.vue"
import { __ } from "@/translate"

const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ created: [carrier: { name: string; title: string }] }>()

const FIELDS: NewRecordField[] = [
	{ key: "carrier_name", label: __("Carrier Name"), required: true, wide: true },
	{ key: "mc_number", label: __("MC Number") },
	{ key: "dot_number", label: __("USDOT") },
	{ key: "phone", label: __("Phone"), type: "tel", placeholder: "+1-214-555-0100" },
	{ key: "email", label: __("Email"), type: "email" },
]
</script>
