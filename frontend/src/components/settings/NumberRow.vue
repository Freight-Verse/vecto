<template>
	<!-- A number setting: label, input with its unit, optional help (Settings, brief 0037). -->
	<label class="flex min-w-0 flex-col gap-1">
		<span class="text-meta text-vecto-ink-secondary">{{ label }}</span>
		<span class="flex items-center gap-2">
			<TextInput
				:model-value="model === null || model === undefined ? '' : String(model)"
				type="number"
				class="w-24"
				:disabled="disabled"
				@update:model-value="(v: string) => (model = v === '' ? null : Number(v))"
			/>
			<span v-if="unit" class="text-meta text-vecto-ink-muted">{{ unit }}</span>
		</span>
		<span v-if="help" class="text-meta text-vecto-ink-muted">{{ help }}</span>
	</label>
</template>

<script setup lang="ts">
import { TextInput } from "frappe-ui"

defineProps<{ label: string; unit?: string; help?: string; disabled?: boolean }>()
const model = defineModel<string | number | null>()
</script>
