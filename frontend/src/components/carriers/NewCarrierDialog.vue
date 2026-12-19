<template>
	<!-- New Carrier (briefs 0022, 0027): Look Up fills it from FMCSA; equipment, compliance and documents go on the full
	     form. -->
	<NewRecordDialog
		v-model:open="open"
		:title="__('New Carrier')"
		:subtitle="__('Add equipment, insurance, authority and documents on the carrier\'s form.')"
		:create-label="__('Create Carrier')"
		method="vecto.api.carrier.create"
		result-key="carrier"
		:fields="FIELDS"
		@created="(r) => emit('created', r)"
	>
		<template v-if="lookup" #top="{ fill }">
			<CarrierLookup :fill="fill" @opened="open = false" />
		</template>
	</NewRecordDialog>
</template>

<script setup lang="ts">
import NewRecordDialog, { type NewRecordField } from "@/components/form/NewRecordDialog.vue"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import CarrierLookup from "./CarrierLookup.vue"

const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ created: [carrier: { name: string; title: string }] }>()

const FIELDS: NewRecordField[] = [
	{ key: "carrier_name", label: __("Carrier Name"), required: true, wide: true },
	{ key: "mc_number", label: __("MC Number") },
	{ key: "dot_number", label: __("USDOT") },
	{ key: "phone", label: __("Phone"), type: "tel", placeholder: "+1-214-555-0100" },
	{ key: "email", label: __("Email"), type: "email" },
	{ key: "address_line_1", label: __("Address"), wide: true },
	{ key: "city", label: __("City") },
	{ key: "state", label: __("State") },
	{ key: "zip_code", label: __("ZIP") },
]
// FMCSA Look Up: only when the registry is set up and this user may add carriers (boot `carrier_lookup`).
const lookup = !!useSession().boot?.carrier_lookup
</script>
