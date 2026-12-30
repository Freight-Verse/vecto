<template>
	<!-- Model text: escaped, then simple markdown (chat.ts renderText); never markup the model chose. -->
	<!-- eslint-disable-next-line vue/no-v-html -->
	<div class="chat-text break-words" data-part="vecto.chat.text" v-html="html" />
</template>

<script setup lang="ts">
import { computed } from "vue"
import { renderText } from "@/chat"

const props = defineProps<{ text: string }>()
const html = computed(() => renderText(props.text))
</script>

<style scoped>
.chat-text :deep(p) {
	margin: 0 0 0.5rem;
}
.chat-text :deep(p:last-child),
.chat-text :deep(ul:last-child),
.chat-text :deep(ol:last-child) {
	margin-bottom: 0;
}
.chat-text :deep(ul),
.chat-text :deep(ol) {
	margin: 0 0 0.5rem;
	padding-left: 1.25rem;
}
.chat-text :deep(ul) {
	list-style: disc;
}
.chat-text :deep(ol) {
	list-style: decimal;
}
.chat-text :deep(code) {
	font-family: var(--font-mono, ui-monospace, monospace);
	font-size: 0.92em;
	padding: 0 0.25rem;
	border-radius: 4px;
	background: var(--v-surface);
	box-shadow: inset 0 0 0 1px var(--v-line);
}
</style>
