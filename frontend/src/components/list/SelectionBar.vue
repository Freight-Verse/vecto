<template>
	<!-- Selection bar (canvas board 09): replaces the toolbar's left side while rows are selected. Bulk actions
	     that change data (Assign Carrier, Update Status) arrive with their preview flows. -->
	<div class="flex items-center gap-1.5" role="group" :aria-label="__('Selection')">
		<span class="px-1 font-semibold">{{ count }} Selected</span>
		<span class="h-4.5 w-px bg-vecto-line" aria-hidden="true" />
		<Button :label="__('Export Selected')" @click="emit('export')" />
		<Button variant="ghost" :label="__('Clear')" @click="emit('clear')" />
	</div>
</template>

<script setup lang="ts">
import { Button } from "frappe-ui"

defineProps<{ count: number }>()
const emit = defineEmits<{ export: []; clear: [] }>()
</script>
