<template>
	<!-- The compliance gate's answer above a preview (brief 0028, canvas boards 140–148): a tinted box with what the
	     registry said and what to do next. Tone and text come from complianceGate.ts. -->
	<div
		:data-part="part"
		:role="notice.tone === 'neutral' ? 'status' : 'alert'"
		class="flex flex-col gap-1 rounded-4 px-3 py-2.5"
		:class="TONE[notice.tone]"
	>
		<div class="font-semibold">{{ notice.title }}</div>
		<p v-for="(line, i) in notice.lines" :key="i">{{ line }}</p>
		<p v-if="notice.next">
			<span class="font-semibold">{{ __("Next:") }}</span> {{ notice.next }}
		</p>
	</div>
</template>

<script setup lang="ts">
import type { GateNotice } from "@/complianceGate"
import { __ } from "@/translate"

defineProps<{ notice: GateNotice; part: string }>()

const TONE: Record<GateNotice["tone"], string> = {
	neutral: "border border-vecto-line bg-vecto-surface text-vecto-ink",
	warning: "bg-vecto-warning-tint text-vecto-warning-ink",
	danger: "border border-vecto-danger bg-vecto-danger-tint text-vecto-danger-ink",
}
</script>
