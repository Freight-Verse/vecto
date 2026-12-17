<template>
	<!-- Column Settings (canvas board 08): 330 px popover under the gear in the table's top-right corner. -->
	<div
		ref="root"
		role="dialog"
		:aria-label="__('Column Settings')"
		class="absolute right-1.5 top-select z-40 w-popover overflow-clip rounded-4 border border-vecto-line bg-vecto-overlay text-left text-shell font-normal text-vecto-ink shadow-overlay"
		@keydown.esc.stop="emit('close')"
	>
		<div class="flex items-center gap-2 pb-2 pl-3.5 pr-2 pt-2.5">
			<span class="font-semibold">{{ __("Columns") }}</span>
			<span class="text-label text-vecto-ink-muted"
				>{{ visibleCount }} of {{ columns.length }} shown</span
			>
			<span class="flex-1" />
			<IconButton :label="__('Close Column Settings')" :tooltip="__('Close')" @click="emit('close')">
				<VIcon name="close" :size="14" :stroke-width="2" />
			</IconButton>
		</div>
		<div class="px-3 pb-2">
			<TextInput
				v-model="query"
				:aria-label="__('Find a Column')"
				:placeholder="__('Find a column')"
				class="w-full"
			>
				<template #prefix>
					<VIcon name="search" :size="13" :stroke-width="2" class="text-vecto-ink-muted" />
				</template>
			</TextInput>
		</div>
		<div class="max-h-popover overflow-auto border-t border-vecto-line px-1.5 pb-1.5">
			<template v-for="group in groups" :key="group.label">
				<div class="px-2 pb-1 pt-2 text-label font-medium text-vecto-ink-muted">
					{{ group.label }}
				</div>
				<div
					v-for="col in group.items"
					:key="col.key"
					draggable="true"
					class="flex h-8 items-center gap-2 rounded-3 pl-1 pr-1.5 hover:bg-vecto-hover"
					:class="dragging === col.key ? 'opacity-50' : ''"
					@dragstart="dragging = col.key"
					@dragover.prevent
					@drop="dropOn(col.key)"
					@dragend="dragging = null"
					@keydown.alt.up.prevent="moveBy(col.key, -1)"
					@keydown.alt.down.prevent="moveBy(col.key, 1)"
				>
					<span
						class="cursor-grab text-vecto-ink-muted opacity-60"
						:title="__('Drag to Reorder (Alt+↑/↓)')"
						aria-hidden="true"
					>
						<svg width="12" height="14" viewBox="0 0 12 14" fill="currentColor">
							<circle cx="3.5" cy="3" r="1.2" />
							<circle cx="8.5" cy="3" r="1.2" />
							<circle cx="3.5" cy="7" r="1.2" />
							<circle cx="8.5" cy="7" r="1.2" />
							<circle cx="3.5" cy="11" r="1.2" />
							<circle cx="8.5" cy="11" r="1.2" />
						</svg>
					</span>
					<span
						class="flex-1 truncate"
						:class="state.hidden.includes(col.key) ? 'text-vecto-ink-muted' : ''"
					>
						{{ col.label }}
					</span>
					<IconButton
						:label="
							state.pinned.includes(col.key)
								? __('Unpin {0}', [col.label])
								: __('Pin {0}', [col.label])
						"
						:pressed="state.pinned.includes(col.key)"
						:locked="locked"
						side="left"
						@click="emit('update', togglePinned(state, col.key))"
					>
						<VIcon name="pin" :stroke-width="1.8" />
					</IconButton>
					<Switch
						:model-value="!state.hidden.includes(col.key)"
						:aria-label="__('Show {0}', [col.label])"
						:disabled="locked"
						@update:model-value="emit('update', toggleHidden(state, col.key))"
					/>
				</div>
			</template>
		</div>
		<div class="border-t border-vecto-line px-3 pb-2.5 pt-2">
			<div class="mb-1.5 text-label font-medium text-vecto-ink-muted">{{ __("Row Density") }}</div>
			<TabButtons
				:aria-label="__('Row Density')"
				class="w-full"
				:options="DENSITIES.map((d) => ({ ...d, disabled: locked }))"
				:model-value="state.density"
				@update:model-value="(d) => emit('update', { ...state, density: d as Density })"
			/>
		</div>
		<div class="flex items-center border-t border-vecto-line bg-vecto-surface py-2 pl-1.5 pr-2.5">
			<Button variant="ghost" :label="__('Reset to Default')" :disabled="locked" @click="emit('reset')">
				<template #prefix><VIcon name="reset" :size="13" :stroke-width="2" /></template>
			</Button>
			<span class="flex-1" />
			<span class="text-label text-vecto-ink-muted">{{ __("Saved for You") }}</span>
		</div>
	</div>
</template>

<script setup lang="ts">
import { __ } from "@/translate"
import { computed, onMounted, ref } from "vue"
import { Button, Switch, TabButtons, TextInput } from "frappe-ui"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import { moveColumn, toggleHidden, togglePinned, type ColumnState, type Density } from "@/list/columns"

const props = defineProps<{
	columns: { key: string; label: string }[]
	state: ColumnState
	locked?: boolean
}>()
const emit = defineEmits<{ update: [state: ColumnState]; reset: []; close: [] }>()

const DENSITIES: { value: Density; label: string }[] = [
	{ value: "compact", label: __("Compact") },
	{ value: "standard", label: __("Standard") },
	{ value: "comfortable", label: __("Comfortable") },
]
const query = ref("")
const dragging = ref<string | null>(null)
const root = ref<HTMLElement | null>(null)

const ordered = computed(() => {
	const byKey = new Map(props.columns.map((c) => [c.key, c]))
	const q = query.value.trim().toLowerCase()
	return props.state.order
		.map((k) => byKey.get(k))
		.filter((c): c is { key: string; label: string } => !!c && (!q || c.label.toLowerCase().includes(q)))
})
const groups = computed(() => [
	{ label: __("Pinned"), items: ordered.value.filter((c) => props.state.pinned.includes(c.key)) },
	{
		label: __("Scrolling Columns"),
		items: ordered.value.filter((c) => !props.state.pinned.includes(c.key)),
	},
])
const visibleCount = computed(() => props.columns.length - props.state.hidden.length)

function dropOn(target: string) {
	if (dragging.value && !props.locked) emit("update", moveColumn(props.state, dragging.value, target))
	dragging.value = null
}

function moveBy(key: string, step: number) {
	const order = props.state.order
	const target = order[order.indexOf(key) + step]
	if (target && !props.locked) emit("update", moveColumn(props.state, key, target))
}

onMounted(() => root.value?.querySelector<HTMLInputElement>("input")?.focus())
</script>
