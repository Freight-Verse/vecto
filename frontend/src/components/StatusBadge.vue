<template>
	<span
		class="inline-flex items-center gap-1.5 rounded-full border border-vecto-line px-2 py-0.5 text-xs font-medium"
	>
		<span class="h-2 w-2 rounded-full" :style="{ background: dot }" aria-hidden="true" />
		{{ status }}
	</span>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { useSession } from "@/stores/session"

// Load Status colours are user data (ADR-0006); map them to brand tokens where one fits.
const props = defineProps<{ status: string }>()
const session = useSession()
const TOKENS: Record<string, string> = {
	green: "var(--v-success)",
	red: "var(--v-danger)",
	yellow: "var(--v-warning)",
	blue: "var(--v-info)",
	cyan: "var(--v-info)",
	gray: "var(--v-ink-muted)",
}
const dot = computed(() => {
	const color = session.statusColor(props.status)
	return TOKENS[color] || color
})
</script>
