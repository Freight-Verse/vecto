<template>
	<!-- Needs Attention (canvas board 22, brief 0025): what the server's rules flag, most urgent first, each with a link
	     to where it is fixed. Items go away when the cause is fixed, so there is no Dismiss. -->
	<BlockCard
		:title="__('Needs Attention')"
		:note="data ? __('{0} open', [data.total]) : null"
		:error="error"
		@retry="refresh"
	>
		<div v-if="!data" class="flex flex-col gap-3 border-t border-vecto-line px-3.5 py-3" aria-busy="true">
			<div
				v-for="i in 4"
				:key="i"
				class="h-7 animate-pulse rounded-1 bg-vecto-line motion-reduce:animate-none"
			/>
		</div>
		<p
			v-else-if="!data.items.length"
			class="border-t border-vecto-line px-3.5 py-5 text-center text-vecto-ink-muted"
		>
			{{ __("Nothing needs you right now.") }}
		</p>
		<template v-else>
			<ul>
				<li
					v-for="item in data.items"
					:key="`${item.code}-${item.load || item.carrier}`"
					class="grid grid-cols-[14px_minmax(0,1fr)_auto] items-center gap-2.5 border-t border-vecto-line px-3.5 py-2"
				>
					<span class="size-1.5 rounded-full" :class="TONE_DOT[item.severity]" aria-hidden="true" />
					<div class="min-w-0">
						<div class="truncate" :title="item.message">
							<span class="sr-only">{{
								item.severity === "danger" ? __("Urgent:") : __("Warning:")
							}}</span>
							{{ item.message }}
						</div>
						<div
							class="truncate text-label text-vecto-ink-muted"
							:title="item.detail ?? undefined"
						>
							{{ item.detail }}
						</div>
					</div>
					<Button
						variant="outline"
						class="!text-shell font-medium"
						:label="ACTIONS[item.action].label"
						:aria-label="`${ACTIONS[item.action].label}: ${item.load_number || item.carrier_title}`"
						:route="ACTIONS[item.action].route(item)"
					/>
				</li>
			</ul>
			<p
				v-if="data.total > data.items.length"
				class="border-t border-vecto-line px-3.5 py-2 text-label text-vecto-ink-muted"
			>
				{{ __("Showing {0} of {1}", [data.items.length, data.total]) }}
			</p>
		</template>
	</BlockCard>
</template>

<script setup lang="ts">
import { Button } from "frappe-ui"
import type { RouteLocationRaw } from "vue-router"
import BlockCard from "@/components/space/BlockCard.vue"
import { TONE_DOT } from "@/list/tones"
import { useBlockData } from "@/registry/data"
import { __ } from "@/translate"
import type { AttentionItem, LoadAttention } from "@/types"

// Attention reads loads, their tenders and invoices; a change to any of them can add or clear an item.
const { data, error, refresh } = useBlockData<LoadAttention>(
	"vecto.api.load.attention",
	() => ({ limit: 10 }),
	{ doctypes: ["Load Order", "Tender", "Sales Invoice"] },
)

const loadTab = (tab: string) => (item: AttentionItem) => ({
	name: "load",
	params: { loadRef: item.load_number || item.load, tab },
})
const ACTIONS: Record<
	AttentionItem["action"],
	{ label: string; route: (item: AttentionItem) => RouteLocationRaw }
> = {
	tender: { label: __("Open Tender"), route: loadTab("tender") },
	billing: { label: __("Open Billing"), route: loadTab("billing") },
	carrier: {
		label: __("Review Carrier"),
		route: (item) => ({ name: "carrier", params: { carrierId: item.carrier, tab: "compliance" } }),
	},
}
</script>
