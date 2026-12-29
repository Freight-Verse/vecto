<template>
	<!-- New Claim (brief 0044 part 2): the load and what happened; the claim takes the load's carrier, customer and
	     currency and opens Collecting Evidence, to add lines and photos. Create checks with a dry run, then creates once
	     with one key. -->
	<NewRecordDialog
		v-model:open="open"
		:title="__('New Claim')"
		:subtitle="
			__('On a load that is in transit or delivered. Add lines, photos and who pays on the claim.')
		"
		:create-label="__('Open Claim')"
		method="vecto.api.claim.save"
		result-key="claim"
		:fields="FIELDS"
		:pick="pick"
		@created="(r) => emit('created', r)"
	/>
</template>

<script setup lang="ts">
import NewRecordDialog, { type NewRecordField } from "@/components/form/NewRecordDialog.vue"
import { CLAIM_TYPES } from "@/modules/claims"
import { __ } from "@/translate"

const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ created: [claim: { name: string; title: string }] }>()

const FIELDS: NewRecordField[] = [
	{
		key: "load",
		label: __("Load"),
		required: true,
		wide: true,
		link: { doctype: "Load Order", titleField: "load_number" },
	},
	{ key: "claim_type", label: __("Claim Type"), required: true, options: CLAIM_TYPES, initial: "Damage" },
	{
		key: "what_happened",
		label: __("What Happened"),
		wide: true,
		placeholder: __("For example: 4 of 24 pallets arrived crushed"),
	},
	{ key: "reported_by", label: __("Reported By"), wide: true, placeholder: __("The consignee on the POD") },
]

// The save returns the claim as vecto.api.claim.get reads it; the page opens by its number.
function pick(result: Record<string, unknown>) {
	const claim = (result.claim ?? {}) as { name?: string; claim_number?: string }
	return { name: String(claim.name ?? ""), title: String(claim.claim_number ?? claim.name ?? "") }
}
</script>
