<template>
	<!-- Selection bar (canvas board 09): replaces the toolbar's left side while rows are selected. Bulk actions
	     that change data (Assign Carrier, Update Status) arrive with their preview flows. While rows are selected the
	     list holds its updates (brief 0031); `held` says how many records changed (or `pending`, count unknown, while
	     polling), and Refresh reads them now, keeping the selection (board 194). -->
	<div class="flex items-center gap-1.5" role="group" :aria-label="__('Selection')">
		<span class="px-1 font-semibold">{{ count }} Selected</span>
		<Tooltip v-if="held || pending" :text="tip">
			<span
				role="status"
				class="inline-flex h-6 items-center gap-1.5 rounded-full bg-vecto-info-tint pl-2 pr-1 text-meta font-medium text-vecto-info-ink"
			>
				<span class="size-1.5 shrink-0 rounded-full bg-vecto-info" aria-hidden="true" />
				{{ heldText }}
				<button
					type="button"
					class="h-5 rounded-1 px-1.5 text-meta font-medium text-vecto-info-ink hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
					@click="emit('refresh')"
				>
					{{ __("Refresh") }}
				</button>
			</span>
		</Tooltip>
		<span class="h-4.5 w-px bg-vecto-line" aria-hidden="true" />
		<!-- A page's own actions on the selected rows (Create Invoices on the Billing Queue, brief 0040). -->
		<slot />
		<Button :label="__('Export Selected')" @click="emit('export')" />
		<Button variant="ghost" :label="__('Clear')" @click="emit('clear')" />
	</div>
</template>

<script setup lang="ts">
import { Button, Tooltip } from "frappe-ui"
import { computed } from "vue"
import { __ } from "@/translate"

const props = defineProps<{
	count: number
	/** Records changed while the list held its updates. */
	held?: number
	/** A refresh is held but how many records changed isn't known (live updates are down; polling). */
	pending?: boolean
	/** What the list shows, singular and plural, e.g. ["load", "loads"]. */
	noun?: [string, string]
}>()
const emit = defineEmits<{ export: []; clear: []; refresh: [] }>()

const heldText = computed(() => {
	if (!props.held) return __("Refresh due")
	const [one, many] = props.noun ?? [__("record"), __("records")]
	return __("{0} {1} updated", [props.held, props.held === 1 ? one : many])
})
const tip = computed(() =>
	props.held
		? __("Held while rows are selected. Nothing on screen moved.")
		: __("Held while rows are selected. Live updates are down, so what changed isn't known."),
)
</script>
