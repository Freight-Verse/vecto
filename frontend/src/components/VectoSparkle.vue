<template>
	<!-- The Vecto AI mark: a body and a small star (canvas board 120). The only use of signal for AI. -->
	<svg :width="size" :height="size" viewBox="0 0 24 24" aria-hidden="true" class="shrink-0">
		<path :class="fill" d="M11 3l1.9 5.1L18 10l-5.1 1.9L11 17l-1.9-5.1L4 10l5.1-1.9z" />
		<path :class="fill" d="M18.5 14l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z" />
	</svg>
</template>

<script setup lang="ts">
import { computed } from "vue"

const props = withDefaults(defineProps<{ size?: number; muted?: boolean }>(), { size: 16, muted: false })
const fill = computed(() => (props.muted ? "fill-vecto-ink-muted" : "fill-vecto-signal"))
</script>
