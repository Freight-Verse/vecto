<template>
	<div class="flex flex-col items-center justify-center gap-1 p-8 text-center">
		<p class="font-medium">{{ title }}</p>
		<p v-if="text" class="max-w-sm text-sm text-vecto-ink-muted">{{ text }}</p>
		<slot />
	</div>
</template>

<script setup lang="ts">
defineProps<{ title: string; text?: string }>()
</script>
