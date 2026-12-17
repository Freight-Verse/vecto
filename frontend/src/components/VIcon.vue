<template>
	<svg
		:width="size"
		:height="size"
		viewBox="0 0 24 24"
		fill="none"
		stroke="currentColor"
		:stroke-width="strokeWidth"
		stroke-linecap="round"
		stroke-linejoin="round"
		aria-hidden="true"
		class="shrink-0"
	>
		<path :d="ICONS[name]" />
	</svg>
</template>

<script setup lang="ts">
import { ICONS, type IconName } from "@/icons"

withDefaults(defineProps<{ name: IconName; size?: number; strokeWidth?: number }>(), {
	size: 16,
	strokeWidth: 1.7,
})
</script>
