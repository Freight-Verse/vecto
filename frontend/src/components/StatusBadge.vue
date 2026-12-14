<template>
	<!-- Canvas `.badge`: 20 px, 5 px radius, tinted by tone, with a dot. -->
	<span
		class="inline-flex h-5 items-center gap-1.25 whitespace-nowrap rounded-2 px-1.75 text-meta font-medium"
		:class="TONES[tone].badge"
	>
		<span class="size-1.5 shrink-0 rounded-full" :class="TONES[tone].dot" aria-hidden="true" />
		{{ __(status) }}
	</span>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { useSession } from "@/stores/session"
import { statusTone, type Tone } from "@/list/tones"

// Load Status colours are user data (ADR-0006); each maps to one of the canvas tones.
const props = defineProps<{ status: string }>()
const session = useSession()
const tone = computed<Tone>(() => statusTone(session.statusColor(props.status)))

const TONES: Record<Tone, { badge: string; dot: string }> = {
	neutral: { badge: "text-vecto-ink-secondary shadow-inset-line", dot: "bg-vecto-ink-muted" },
	info: { badge: "bg-vecto-info-tint text-vecto-info-ink", dot: "bg-vecto-info" },
	warning: { badge: "bg-vecto-warning-tint text-vecto-warning-ink", dot: "bg-vecto-warning" },
	danger: { badge: "bg-vecto-danger-tint text-vecto-danger-ink", dot: "bg-vecto-danger" },
	success: { badge: "bg-vecto-success-tint text-vecto-success-ink", dot: "bg-vecto-success" },
}
</script>
