<template>
	<!-- region: chat (canvas board 04). Resizable from its left edge; overlays the content below 1366 px. -->
	<aside
		id="chat"
		:aria-label="__('Vecto AI Assistant')"
		:style="fullScreen ? undefined : { width: `${width}px` }"
		:class="
			fullScreen
				? 'fixed inset-0 z-40'
				: overlay
					? 'absolute inset-y-0 right-0 z-30 max-w-full shadow-overlay'
					: 'relative shrink-0'
		"
		class="flex flex-col border-l border-vecto-line bg-vecto-raised"
	>
		<div
			v-if="!fullScreen && !locked.width"
			role="separator"
			aria-orientation="vertical"
			:aria-label="__('Resize Panel')"
			:title="__('Drag to Resize')"
			tabindex="0"
			:aria-valuenow="width"
			:aria-valuemin="PANEL_WIDTH.min"
			:aria-valuemax="PANEL_WIDTH.max"
			class="absolute -left-1 inset-y-0 z-10 w-1.5 cursor-col-resize focus-visible:bg-vecto-signal"
			@pointerdown="startResize"
			@keydown.left.prevent="emit('resize', width + 16)"
			@keydown.right.prevent="emit('resize', width - 16)"
		/>
		<div class="flex h-10 shrink-0 items-center gap-1.5 border-b border-vecto-line pl-3.5 pr-2">
			<VectoSparkle :size="14" />
			<span class="flex-1 font-semibold">{{ __("Vecto AI Assistant") }}</span>
			<IconButton
				:label="fullScreen ? __('Exit Full Screen') : __('Full Screen')"
				:pressed="fullScreen"
				:locked="locked.fullScreen"
				:locked-tip="__('Full Screen · Set by {0} Role', [lockedBy])"
				@click="emit('toggle-full-screen')"
			>
				<VIcon name="expand" :size="14" :stroke-width="2" />
			</IconButton>
			<IconButton
				v-if="!locked.open"
				:label="__('Close Assistant')"
				:tooltip="__('Close (Esc)')"
				@click="emit('close')"
			>
				<VIcon name="close" :size="14" :stroke-width="2" />
			</IconButton>
		</div>
		<EmptyState
			class="flex-1"
			:title="__('Assistant Coming Soon')"
			:text="
				__(
					'Chat arrives with the M1 chat epic. Agents can already use Vecto through MCP (docs/CONNECT_AI_CLIENT.md).',
				)
			"
		/>
	</aside>
</template>

<script setup lang="ts">
import EmptyState from "@/components/EmptyState.vue"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import VectoSparkle from "@/components/VectoSparkle.vue"
import { PANEL_WIDTH } from "@/layoutSync"

const props = defineProps<{
	width: number
	fullScreen: boolean
	overlay: boolean
	locked: { open: boolean; fullScreen: boolean; width: boolean }
	lockedBy: string
}>()
const emit = defineEmits<{ resize: [width: number]; close: []; "toggle-full-screen": [] }>()

function startResize(event: PointerEvent) {
	const startX = event.clientX
	const startWidth = props.width
	const target = event.currentTarget as HTMLElement
	target.setPointerCapture(event.pointerId)
	const move = (e: PointerEvent) => emit("resize", startWidth - (e.clientX - startX))
	const end = () => {
		target.removeEventListener("pointermove", move)
		target.removeEventListener("pointerup", end)
		target.removeEventListener("pointercancel", end)
	}
	target.addEventListener("pointermove", move)
	target.addEventListener("pointerup", end)
	target.addEventListener("pointercancel", end)
}
</script>
