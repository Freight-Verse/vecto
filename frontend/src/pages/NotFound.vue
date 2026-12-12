<template>
	<EmptyState title="Page not found" text="This address doesn't match a Vecto page.">
		<RouterLink to="/" class="mt-2 text-sm text-vecto-signal-text underline">Go home</RouterLink>
	</EmptyState>
</template>

<script setup lang="ts">
import EmptyState from "@/components/EmptyState.vue"
</script>
