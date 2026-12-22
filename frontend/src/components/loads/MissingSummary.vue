<template>
	<!-- Beside the status pill (boards 199, 199a, 199b): "Nothing Missing", or a count tinted by the worst severity that
	     opens the list (board 200). Missing items only inform; they never block a status change (brief 0032). -->
	<span
		v-if="!missing.count"
		class="ml-1.5 inline-flex items-center gap-1.25 text-label text-vecto-ink-muted"
		:title="tip"
	>
		<span class="lucide-circle-check size-3.5 text-vecto-success-ink" aria-hidden="true" />
		{{ __("Nothing Missing") }}
	</span>
	<Popover v-else v-model:open="open" side="bottom" align="start" :offset="8" class="ml-1.5">
		<template #trigger>
			<button
				type="button"
				class="inline-flex h-5 items-center gap-1.25 rounded-2 px-1.75 text-meta font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
				:class="
					level === 'danger'
						? 'bg-vecto-danger-tint text-vecto-danger-ink'
						: 'bg-vecto-warning-tint text-vecto-warning-ink'
				"
				aria-haspopup="dialog"
				:aria-expanded="open"
				:title="tip"
			>
				<span
					class="size-3.5"
					:class="level === 'danger' ? 'lucide-circle-alert' : 'lucide-triangle-alert'"
					aria-hidden="true"
				/>
				{{ __("{0} Missing", [missing.count]) }}
			</button>
		</template>
		<div
			ref="list"
			role="dialog"
			:aria-label="title"
			class="w-missing text-shell"
			@keydown.esc="open = false"
		>
			<div class="border-b border-vecto-line px-3.5 pb-2.5 pt-3">
				<div class="font-semibold">{{ title }}</div>
				<div class="mt-0.5 text-label text-vecto-ink-muted">
					{{ __("Missing items inform you. They never block a status change.") }}
				</div>
			</div>
			<MissingList :missing="missing" @fix="onFix" />
			<div class="px-3.5 py-2 text-label text-vecto-ink-muted">
				{{ __("Worked out from the load’s status category. Updates with the load.") }}
			</div>
		</div>
	</Popover>
</template>

<script setup lang="ts">
import { computed, ref } from "vue"
import { Popover } from "frappe-ui"
import MissingList from "@/components/loads/MissingList.vue"
import { missingTitle, worst, type Missing, type MissingItem } from "@/loadMissing"
import { __ } from "@/translate"

const props = defineProps<{ missing: Missing }>()
const emit = defineEmits<{ fix: [item: MissingItem] }>()
const open = ref(false)
const level = computed(() => worst(props.missing))
const title = computed(() => missingTitle(props.missing))
const tip = computed(() =>
	props.missing.next_category
		? __("What this load lacks for {0}", [__(props.missing.next_category)])
		: __("What this load lacks"),
)

// Closing gives the focus back to the trigger once the list has left the page; the fix moves it on after that.
const list = ref<HTMLElement | null>(null)
async function onFix(item: MissingItem) {
	open.value = false
	for (let frame = 0; frame < 30 && list.value?.isConnected; frame++)
		await new Promise((resolve) => requestAnimationFrame(resolve))
	emit("fix", item)
}
</script>
