<template>
	<!-- Column Settings (canvas board 08): 330 px popover under the gear in the table's top-right corner. -->
	<div
		role="dialog"
		aria-label="Column Settings"
		class="absolute right-1.5 top-select z-40 w-popover overflow-clip rounded-4 border border-vecto-line bg-vecto-overlay text-left text-shell font-normal text-vecto-ink shadow-overlay"
		@keydown.esc.stop="emit('close')"
	>
		<div class="flex items-center gap-2 pb-2 pl-3.5 pr-2 pt-2.5">
			<span class="font-semibold">Columns</span>
			<span class="text-label text-vecto-ink-muted"
				>{{ visibleCount }} of {{ columns.length }} shown</span
			>
			<span class="flex-1" />
			<IconButton label="Close Column Settings" tooltip="Close" @click="emit('close')">
				<VIcon name="close" :size="14" :stroke-width="2" />
			</IconButton>
		</div>
		<div class="px-3 pb-2">
			<label class="relative flex items-center">
				<span class="sr-only">Find a Column</span>
				<VIcon
					name="search"
					:size="13"
					:stroke-width="2"
					class="absolute left-2.25 text-vecto-ink-muted"
				/>
				<input
					ref="find"
					v-model="query"
					class="h-row w-full rounded-3 border border-vecto-line bg-vecto-raised py-0 pl-7 pr-2 text-shell placeholder:text-vecto-ink-muted"
					placeholder="Find a column"
				/>
			</label>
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
						title="Drag to Reorder (Alt+↑/↓)"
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
						:label="state.pinned.includes(col.key) ? `Unpin ${col.label}` : `Pin ${col.label}`"
						:pressed="state.pinned.includes(col.key)"
						:locked="locked"
						side="left"
						@click="emit('update', togglePinned(state, col.key))"
					>
						<VIcon name="pin" :stroke-width="1.8" />
					</IconButton>
					<button
						type="button"
						role="switch"
						:aria-checked="!state.hidden.includes(col.key)"
						:aria-label="`Show ${col.label}`"
						:disabled="locked"
						class="relative h-4.5 w-row shrink-0 rounded-full transition-colors disabled:cursor-not-allowed disabled:opacity-50"
						:class="state.hidden.includes(col.key) ? 'bg-vecto-line-strong' : 'bg-vecto-primary'"
						@click="emit('update', toggleHidden(state, col.key))"
						@keydown.alt.up.prevent="moveBy(col.key, -1)"
						@keydown.alt.down.prevent="moveBy(col.key, 1)"
					>
						<span
							class="absolute top-0.5 size-3.5 rounded-full bg-vecto-raised shadow transition-[left]"
							:class="state.hidden.includes(col.key) ? 'left-0.5' : 'left-3.5'"
						/>
					</button>
				</div>
			</template>
		</div>
		<div class="border-t border-vecto-line px-3 pb-2.5 pt-2">
			<div class="mb-1.5 text-label font-medium text-vecto-ink-muted">Row Density</div>
			<div
				role="radiogroup"
				aria-label="Row Density"
				class="grid grid-cols-3 gap-0.5 rounded-segment bg-vecto-hover p-0.5"
			>
				<button
					v-for="d in DENSITIES"
					:key="d.value"
					type="button"
					role="radio"
					:aria-checked="state.density === d.value"
					:disabled="locked"
					class="h-crumb rounded-2 text-meta font-medium"
					:class="
						state.density === d.value
							? 'bg-vecto-raised text-vecto-ink shadow-inset-line'
							: 'text-vecto-ink-secondary'
					"
					@click="emit('update', { ...state, density: d.value })"
				>
					{{ d.label }}
				</button>
			</div>
		</div>
		<div class="flex items-center border-t border-vecto-line bg-vecto-surface py-2 pl-1.5 pr-2.5">
			<button
				type="button"
				class="flex h-7 items-center gap-1.5 rounded-3 px-2.5 font-medium text-vecto-ink-secondary hover:bg-vecto-hover"
				:disabled="locked"
				@click="emit('reset')"
			>
				<VIcon name="reset" :size="13" :stroke-width="2" />
				Reset to Default
			</button>
			<span class="flex-1" />
			<span class="text-label text-vecto-ink-muted">Saved for You</span>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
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
	{ value: "compact", label: "Compact" },
	{ value: "standard", label: "Standard" },
	{ value: "comfortable", label: "Comfortable" },
]
const query = ref("")
const dragging = ref<string | null>(null)
const find = ref<HTMLInputElement | null>(null)

const ordered = computed(() => {
	const byKey = new Map(props.columns.map((c) => [c.key, c]))
	const q = query.value.trim().toLowerCase()
	return props.state.order
		.map((k) => byKey.get(k))
		.filter((c): c is { key: string; label: string } => !!c && (!q || c.label.toLowerCase().includes(q)))
})
const groups = computed(() => [
	{ label: "Pinned", items: ordered.value.filter((c) => props.state.pinned.includes(c.key)) },
	{ label: "Scrolling Columns", items: ordered.value.filter((c) => !props.state.pinned.includes(c.key)) },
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

onMounted(() => find.value?.focus())
</script>
