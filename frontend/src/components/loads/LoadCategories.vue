<template>
	<!-- Loads by Status Category (canvas board 22, brief 0025): a count per lifecycle category, each a link to the Loads
	     list filtered to it. -->
	<BlockCard
		:title="__('Loads by Status Category')"
		:note="__('Click a category to open the list filtered to it')"
		:error="error"
		@retry="refresh"
	>
		<div class="grid grid-cols-5 gap-1.5 px-3.5 pb-3 xl:grid-cols-10" :aria-busy="!data">
			<RouterLink
				v-for="category in STATUS_CATEGORIES"
				:key="category"
				:to="{ path: '/loads', query: { category } }"
				class="flex min-w-0 flex-col gap-1 rounded-4 border border-vecto-line bg-vecto-raised px-2.5 py-2 hover:border-vecto-line-strong"
			>
				<span class="flex items-center gap-1.25 text-label text-vecto-ink-muted">
					<span
						class="size-1.5 shrink-0 rounded-full"
						:class="TONE_DOT[CATEGORY_TONE[category]]"
						aria-hidden="true"
					/>
					<span class="truncate">{{ __(category) }}</span>
				</span>
				<span
					v-if="!data"
					class="my-1 h-4 w-8 animate-pulse rounded-1 bg-vecto-line motion-reduce:animate-none"
				/>
				<span v-else class="text-xl font-semibold tabular-nums tracking-tight">{{
					counts[category] ?? 0
				}}</span>
			</RouterLink>
		</div>
	</BlockCard>
</template>

<script setup lang="ts">
import { computed } from "vue"
import BlockCard from "@/components/space/BlockCard.vue"
import { TONE_DOT, type Tone } from "@/list/tones"
import { useBlockData } from "@/registry/data"
import { __ } from "@/translate"
import { STATUS_CATEGORIES, type LoadOverview } from "@/types"

// Tones of the fixed categories (board 22); status colours are the users' own (ADR-0006).
const CATEGORY_TONE: Record<(typeof STATUS_CATEGORIES)[number], Tone> = {
	Draft: "neutral",
	Planning: "neutral",
	Tendering: "info",
	Covered: "info",
	Dispatched: "info",
	"In Transit": "info",
	Delivered: "success",
	Billing: "success",
	Closed: "neutral",
	Cancelled: "danger",
}

// The same request as the Today block: the page makes it once.
const { data, error, refresh } = useBlockData<LoadOverview>("vecto.api.load.overview", () => ({}), {
	doctypes: ["Load Order"],
})
const counts = computed<Record<string, number>>(() =>
	Object.fromEntries((data.value?.by_category ?? []).map((c) => [c.category, c.count])),
)
</script>
