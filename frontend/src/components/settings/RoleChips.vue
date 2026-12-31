<template>
	<!-- Roles as chips that turn on and off (board 125: Who Can Use, Default For). Each chip is a toggle button. -->
	<div class="flex flex-col gap-1" role="group" :aria-label="label">
		<span class="text-meta text-vecto-ink-muted">{{ label }}</span>
		<div class="flex flex-wrap gap-1.5">
			<button
				v-for="r in roles"
				:key="r"
				type="button"
				:aria-pressed="modelValue.includes(r)"
				class="h-7 rounded-full border px-2.5 text-meta focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal max-lg:min-h-10"
				:class="
					modelValue.includes(r)
						? 'border-vecto-line-strong bg-vecto-hover font-medium text-vecto-ink'
						: 'border-vecto-line text-vecto-ink-secondary hover:bg-vecto-hover'
				"
				@click="emit('update:modelValue', toggled(modelValue, r))"
			>
				{{ r === "Desk User" ? __("All Roles") : __(r) }}
			</button>
		</div>
		<span v-if="hint" class="text-label text-vecto-ink-muted">{{ hint }}</span>
	</div>
</template>

<script setup lang="ts">
import { toggled } from "@/modules/aiModels"
import { __ } from "@/translate"

defineProps<{ label: string; roles: string[]; modelValue: string[]; hint?: string }>()
const emit = defineEmits<{ "update:modelValue": [value: string[]] }>()
</script>
