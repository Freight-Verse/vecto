<template>
	<!-- New Facility (brief 0035): hours, appointment rules, dock notes and contacts go on the full form. -->
	<NewRecordDialog
		v-model:open="open"
		:title="__('New Facility')"
		:subtitle="__('Add hours, appointment rules, dock notes and contacts on the facility\'s form.')"
		:create-label="__('Create Facility')"
		method="vecto.api.facility.create"
		result-key="facility"
		:fields="fields"
		@created="(r) => emit('created', { facility: r.name, location_name: r.title })"
	/>
</template>

<script setup lang="ts">
import NewRecordDialog, { type NewRecordField } from "@/components/form/NewRecordDialog.vue"
import { __ } from "@/translate"

const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ created: [facility: { facility: string; location_name: string }] }>()

const fields: NewRecordField[] = [
	{ key: "location_name", label: __("Location Name"), required: true, wide: true },
	{ key: "address_line_1", label: __("Address"), wide: true },
	{ key: "city", label: __("City") },
	{ key: "state", label: __("State") },
	{ key: "zip_code", label: __("ZIP") },
	{ key: "time_zone", label: __("Time Zone"), placeholder: "America/Chicago" },
	{
		key: "shipper",
		label: __("Customer"),
		wide: true,
		link: { doctype: "Shipper", titleField: "shipper_name" },
	},
]
</script>
