<template>
	<div
		role="alert"
		class="rounded-lg border border-vecto-line bg-vecto-danger-tint p-4 text-vecto-danger-ink"
	>
		<p v-for="(e, i) in error.errors" :key="i" class="text-sm">
			<span class="font-medium">{{ e.message }}</span>
			<span v-if="e.hint" class="block opacity-80">{{ e.hint }}</span>
			<span class="block font-mono text-xs opacity-70">{{ e.code }}</span>
		</p>
	</div>
</template>

<script setup lang="ts">
import type { ApiError } from "@/api"
defineProps<{ error: ApiError }>()
</script>
