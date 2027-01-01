<template>
	<!-- 28 px icon-only button with a tooltip and an optional role-lock badge (canvas `.ib`). -->
	<Tooltip :text="tip" :side="side">
		<button
			v-bind="$attrs"
			type="button"
			:aria-label="label"
			:aria-pressed="pressed"
			:disabled="locked || disabled"
			class="relative inline-flex size-7 shrink-0 items-center justify-center rounded-3 border border-transparent text-vecto-ink hover:bg-vecto-hover disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:bg-transparent max-lg:size-10"
			:class="pressed ? 'bg-vecto-hover !text-vecto-ink' : ''"
			@click="emit('click', $event)"
		>
			<slot />
			<span
				v-if="locked"
				class="absolute -bottom-0.5 -right-0.5 flex size-3.5 items-center justify-center rounded-full bg-vecto-raised text-vecto-ink-secondary ring-1 ring-vecto-line"
			>
				<VIcon name="lock" :size="9" :stroke-width="3" />
			</span>
		</button>
	</Tooltip>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { Tooltip } from "frappe-ui"
import VIcon from "@/components/VIcon.vue"

defineOptions({ inheritAttrs: false })

const props = withDefaults(
	defineProps<{
		label: string
		tooltip?: string
		side?: "top" | "right" | "bottom" | "left"
		pressed?: boolean
		locked?: boolean
		lockedTip?: string
		disabled?: boolean
	}>(),
	{ side: "bottom", pressed: undefined, tooltip: undefined, lockedTip: undefined },
)
const emit = defineEmits<{ click: [event: MouseEvent] }>()
const tip = computed(() =>
	props.locked && props.lockedTip ? props.lockedTip : (props.tooltip ?? props.label),
)
</script>
