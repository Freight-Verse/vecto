<template>
	<!-- New Shipment Order (brief 0045): the customer and the order's details; stops are added on the order page,
	     which opens next. Create checks with a dry run, then creates once with one key. -->
	<NewRecordDialog
		v-model:open="open"
		:title="__('New Shipment Order')"
		:subtitle="__('A customer order with one pickup and several deliveries. Add the stops on the order.')"
		:create-label="__('Create Order')"
		method="vecto.api.shipment_order.save"
		result-key="order"
		:fields="FIELDS"
		:pick="pick"
		@created="(r) => emit('created', r)"
	/>
</template>

<script setup lang="ts">
import NewRecordDialog, { type NewRecordField } from "@/components/form/NewRecordDialog.vue"
import { __ } from "@/translate"

const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ created: [order: { name: string; title: string }] }>()

const FIELDS: NewRecordField[] = [
	{
		key: "shipper",
		label: __("Customer"),
		required: true,
		wide: true,
		link: { doctype: "Shipper", titleField: "shipper_name" },
	},
	{ key: "customer_po", label: __("Customer PO") },
	{
		key: "equipment_type",
		label: __("Equipment"),
		link: { doctype: "Equipment Type", titleField: "equipment_name" },
	},
	{
		key: "commodity",
		label: __("Commodity"),
		link: { doctype: "Commodity", titleField: "commodity_name" },
	},
	{ key: "temperature", label: __("Temperature"), placeholder: __("For example Reefer −10 °F") },
]

// The save returns the order as vecto.api.shipment_order.get reads it; the page opens by its number.
function pick(result: Record<string, unknown>) {
	const order = (result.order ?? {}) as { name?: string; shipment_number?: string }
	return { name: String(order.name ?? ""), title: String(order.shipment_number ?? order.name ?? "") }
}
</script>
