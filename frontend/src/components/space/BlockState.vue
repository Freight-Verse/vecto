<template>
	<!-- One state for a block that can't show (brief 0039, boards 213–218): an icon tile, a title naming the block, one
	     line, the actions with the main one last, and Technical Details folded. The page size centres it in the block;
	     the card size (Home, 218) leaves the details to Copy Details and Report Problem. -->
	<div
		:role="alert ? 'alert' : 'status'"
		:aria-live="alert ? 'assertive' : 'polite'"
		:data-state="state"
		class="flex text-shell"
		:class="
			size === 'page' ? 'h-full min-h-48 items-center justify-center p-6' : 'h-full items-center p-3.5'
		"
	>
		<div class="flex w-full flex-col gap-3" :class="size === 'page' ? 'max-w-[472px]' : ''">
			<div class="flex items-start gap-2.5">
				<span
					class="flex size-8 shrink-0 items-center justify-center rounded-3"
					:class="TILE[tone]"
					aria-hidden="true"
				>
					<VIcon :name="icon" :size="15" :stroke-width="2" />
				</span>
				<div class="min-w-0 flex-1">
					<div class="text-[15px] font-semibold tracking-[-0.01em]">{{ title }}</div>
					<p class="text-vecto-ink-secondary">{{ text }}</p>
				</div>
			</div>
			<div v-if="actions.length" class="flex flex-wrap items-center justify-end gap-1.5">
				<template v-for="a in actions" :key="a.id">
					<IconButton
						v-if="a.icon"
						:label="a.label"
						:data-action="a.id"
						class="!size-7 shadow-inset-line"
						@click="a.run"
					>
						<VIcon :name="a.icon" :size="14" :stroke-width="2" />
					</IconButton>
					<Button
						v-else
						:variant="a.primary ? 'solid' : 'outline'"
						:data-action="a.id"
						@click="a.run"
					>
						{{ a.label }}
					</Button>
				</template>
			</div>
			<p
				v-if="note"
				class="flex items-start gap-1.5 text-meta text-vecto-warning-ink"
				data-part="block-state.note"
			>
				<span class="mt-1.5 size-1.5 shrink-0 rounded-full bg-vecto-warning" aria-hidden="true" />
				{{ note }}
			</p>
			<div v-if="size === 'page' && details.length">
				<button
					type="button"
					class="flex items-center gap-1 rounded-2 text-vecto-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
					:aria-expanded="open"
					:aria-controls="detailsId"
					@click="open = !open"
				>
					<VIcon :name="open ? 'chevronDown' : 'chevronRight'" :size="14" :stroke-width="2" />
					{{ __("Technical Details") }}
				</button>
				<dl
					v-show="open"
					:id="detailsId"
					class="mt-2 grid grid-cols-[9rem_minmax(0,1fr)] gap-x-3 gap-y-1 rounded-4 border border-vecto-line bg-vecto-surface px-3 py-2.5 font-mono text-label"
					data-part="block-state.details"
				>
					<template v-for="[label, value] in details" :key="label">
						<dt class="text-vecto-ink-muted">{{ label }}</dt>
						<dd class="whitespace-pre-wrap break-words">{{ value }}</dd>
					</template>
				</dl>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
import { ref, useId } from "vue"
import { Button } from "frappe-ui"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import type { IconName } from "@/icons"
import { __ } from "@/translate"

export type BlockStateTone = "info" | "danger" | "neutral"
export type BlockAction = { id: string; label: string; run: () => void; primary?: boolean; icon?: IconName }

withDefaults(
	defineProps<{
		state: string
		tone: BlockStateTone
		icon: IconName
		title: string
		text: string
		size?: "page" | "card"
		alert?: boolean
		actions?: BlockAction[]
		note?: string | null
		details?: [string, string][]
	}>(),
	{ size: "page", alert: false, actions: () => [], note: null, details: () => [] },
)

const TILE: Record<BlockStateTone, string> = {
	info: "bg-vecto-info-tint text-vecto-info-ink",
	danger: "bg-vecto-danger-tint text-vecto-danger-ink",
	neutral: "bg-vecto-raised text-vecto-ink-secondary shadow-inset-line",
}
const open = ref(false)
const detailsId = useId()
</script>
