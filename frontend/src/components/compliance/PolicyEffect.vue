<template>
	<!-- Effect on carriers (board 188): the state moves a policy change causes, grouped, with a few names each; then
	     what happens to open loads of carriers that become Blocked, and the server's other notes. -->
	<div class="flex flex-col gap-2" data-part="vecto.settings.compliance.policy.effect">
		<h3 class="font-semibold">{{ __("Effect on Carriers") }}</h3>
		<div v-if="moves.length" class="flex flex-col gap-1.5 rounded-4 border border-vecto-line px-3 py-2.5">
			<div
				v-for="m in moves"
				:key="m.from + m.to"
				class="grid grid-cols-[auto_minmax(0,1fr)] items-start gap-x-4"
			>
				<span class="flex items-center gap-1.5 whitespace-nowrap">
					<ToneBadge :label="COMPLIANCE[m.from].label" :tone="COMPLIANCE[m.from].tone" />
					<span class="lucide-arrow-right size-3.5 text-vecto-ink-secondary" aria-hidden="true" />
					<span class="sr-only">{{ __("to") }}</span>
					<ToneBadge :label="COMPLIANCE[m.to].label" :tone="COMPLIANCE[m.to].tone" />
					<b class="ml-1 font-semibold">{{ m.count }}</b>
				</span>
				<span class="text-vecto-ink-secondary">{{ moveNames(m) }}</span>
			</div>
		</div>
		<p v-for="t in notes" :key="t" class="text-meta text-vecto-ink-secondary">{{ t }}</p>
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue"
import ToneBadge from "@/components/ToneBadge.vue"
import { effectOf, moveNames } from "@/compliancePolicy"
import { COMPLIANCE } from "@/modules/carriers"
import type { WriteResult } from "@/writeFlow"

const props = defineProps<{ result: WriteResult | null; skip?: number }>()

const moves = computed(() => effectOf(props.result))
// The server's notes start with the moves in words (or "No carrier changes state."), which the badges show; the
// rest (Block has no override, open loads and who is told) are shown as they come. `skip`: notes before the moves,
// shown first.
const notes = computed(() => {
	const all = ((props.result?.preview as { notifications?: string[] } | null)?.notifications ??
		[]) as string[]
	const skip = props.skip ?? 0
	const start = skip + Math.max(moves.value.length, 1)
	return [...all.slice(0, skip), ...(moves.value.length ? [] : all.slice(skip, start)), ...all.slice(start)]
})
</script>
