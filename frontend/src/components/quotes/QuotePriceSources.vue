<template>
	<!-- Price Sources (board 63): the prices Vecto can offer for the lane. Picking one fills the linehaul sell and buy;
	     you can still edit them, and a typed rate makes the quote Entered. Carrier Quote and Market Rate aren't
	     available yet and say why. -->
	<section
		data-part="vecto.rating.quote.sources"
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="vecto.rating.quote.sources"
	>
		<div class="mb-2.5 flex items-baseline justify-between gap-3">
			<h2 id="vecto.rating.quote.sources" class="font-semibold">{{ __("Price Sources") }}</h2>
			<span v-if="editable" class="text-label text-vecto-ink-muted">
				{{ __("Pick one to fill the rates. You can still edit them.") }}
			</span>
		</div>
		<div v-if="error" role="alert" class="flex items-center gap-2 text-vecto-danger-ink">
			<span class="flex-1">{{ __("Couldn't load the price sources: {0}", [error]) }}</span>
			<Button :label="__('Retry')" @click="emit('retry')" />
		</div>
		<div v-else-if="!sources" class="flex flex-col gap-2" aria-busy="true">
			<div v-for="i in 4" :key="i" class="h-14 animate-pulse rounded-4 bg-vecto-line" />
		</div>
		<div
			v-else
			role="radiogroup"
			:aria-label="__('Price Sources')"
			class="flex flex-col gap-2"
			:aria-busy="loading || undefined"
		>
			<button
				v-for="s in sources.sources"
				:key="s.source"
				type="button"
				role="radio"
				:aria-checked="picked === s.source"
				:disabled="!editable || !canPick(s)"
				class="flex items-start gap-2.5 rounded-4 border px-3 py-2.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal disabled:cursor-default"
				:class="
					picked === s.source
						? 'border-vecto-ink'
						: 'border-vecto-line enabled:hover:bg-vecto-hover'
				"
				@click="emit('pick', s)"
			>
				<span
					class="mt-0.5 flex size-3.5 shrink-0 items-center justify-center rounded-full border"
					:class="picked === s.source ? 'border-vecto-ink' : 'border-vecto-line-strong'"
					aria-hidden="true"
				>
					<span v-if="picked === s.source" class="size-1.5 rounded-full bg-vecto-ink" />
				</span>
				<span class="min-w-0 flex-1">
					<span class="block font-medium">{{ title(s) }}</span>
					<span class="block text-label text-vecto-ink-muted">{{ detail(s) }}</span>
				</span>
				<span class="shrink-0 font-medium tabular-nums">{{ sourceAmounts(s, currency) }}</span>
			</button>
		</div>
	</section>
</template>

<script setup lang="ts">
import { Button } from "frappe-ui"
import { sourceAmounts, type PriceSource, type PriceSources } from "@/modules/quotes"
import { __ } from "@/translate"

defineProps<{
	sources: PriceSources | null
	loading: boolean
	error: string | null
	currency: string | null
	picked: string | null
	editable: boolean
}>()
const emit = defineEmits<{ pick: [source: PriceSource]; retry: [] }>()

const LABEL: Record<string, string> = {
	Contract: __("Contract"),
	"Recent Loads": __("Your recent loads on this lane"),
	"Carrier Quote": __("Carrier quote"),
	"Market Rate": __("Market rate"),
}
const canPick = (s: PriceSource) => s.available && (s.source === "Contract" || s.source === "Recent Loads")
// The server's title names the sheet ("Contract · Rate Sheet RS-0007 …"); without one, the source's own name.
function title(s: PriceSource) {
	return s.title || LABEL[s.source] || s.source
}
function detail(s: PriceSource) {
	const parts = [s.available ? s.detail : s.reason, s.available ? s.buy_reason : null].filter(Boolean)
	return parts.join(" · ") || "—"
}
</script>
