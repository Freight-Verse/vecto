<template>
	<!-- New Quote (brief 0041 part 3a): the customer and the lane; the quote opens as a Draft to price from its price
	     sources. Create checks with a dry run, then creates once with one key. -->
	<NewRecordDialog
		v-model:open="open"
		:title="__('New Quote')"
		:subtitle="__('Price it, add charges and send it from the quote.')"
		:create-label="__('Create Quote')"
		method="vecto.api.quote.save"
		result-key="quote"
		:fields="FIELDS"
		:pick="pick"
		@created="(r) => emit('created', r)"
	/>
</template>

<script setup lang="ts">
import NewRecordDialog, { type NewRecordField } from "@/components/form/NewRecordDialog.vue"
import { __ } from "@/translate"

const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ created: [quote: { name: string; title: string }] }>()

const FIELDS: NewRecordField[] = [
	{
		key: "shipper",
		label: __("Customer"),
		required: true,
		wide: true,
		link: { doctype: "Shipper", titleField: "shipper_name" },
	},
	{
		key: "origin",
		label: __("Origin"),
		required: true,
		link: { doctype: "TMS Location", titleField: "location_name" },
	},
	{
		key: "destination",
		label: __("Destination"),
		required: true,
		link: { doctype: "TMS Location", titleField: "location_name" },
	},
	{
		key: "equipment_type",
		label: __("Equipment Type"),
		link: { doctype: "Equipment Type", titleField: "equipment_name" },
	},
	{ key: "pickup_date", label: __("Pickup Date"), type: "date" },
]

// The save returns the quote as vecto.api.quote.get reads it; the page opens by its number.
function pick(result: Record<string, unknown>) {
	const quote = (result.quote ?? {}) as { name?: string; quote_number?: string }
	return { name: String(quote.name ?? ""), title: String(quote.quote_number ?? quote.name ?? "") }
}
</script>
