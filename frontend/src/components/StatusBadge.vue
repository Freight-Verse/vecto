<template>
	<ToneBadge :label="__(status)" :tone="tone" />
</template>

<script setup lang="ts">
import { computed } from "vue"
import ToneBadge from "@/components/ToneBadge.vue"
import { useSession } from "@/stores/session"
import { statusTone, type Tone } from "@/list/tones"
import { __ } from "@/translate"

// Load Status colours are user data (ADR-0006); each maps to one of the canvas tones.
const props = defineProps<{ status: string }>()
const session = useSession()
const tone = computed<Tone>(() => statusTone(session.statusColor(props.status)))
</script>
