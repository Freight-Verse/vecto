<template>
	<!-- Settings · Load Statuses (brief 0037, board 29) and Freight Bill Statuses (brief 0040, the same layout): the
	     statuses by fixed category; a side form adds or edits one, with the server's preview before Save. A status in
	     use keeps its category. -->
	<SettingsFrame :page="cfg.page" :part="cfg.part" :title="cfg.title">
		<template #actions>
			<!-- One primary button at a time (inconsistencies 29): New Status unless an edit or a new order waits. -->
			<Button
				v-if="data?.can_edit"
				:variant="pending ? 'subtle' : 'solid'"
				:label="__('New Status')"
				@click="openNew"
			/>
		</template>

		<div v-if="loading && !data" class="flex flex-col gap-1" aria-busy="true">
			<div v-for="i in 8" :key="i" class="h-7 animate-pulse rounded-3 bg-vecto-line" />
		</div>
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<template v-else-if="data">
			<div
				v-if="reordered"
				class="flex items-center gap-2 rounded-4 border border-vecto-line bg-vecto-surface px-3 py-2"
				role="status"
				data-part="vecto.settings.statuses.order-bar"
			>
				<span class="flex-1">{{
					__("Order changed, not saved yet. Statuses move only within their category.")
				}}</span>
				<Button :label="__('Discard')" @click="order = null" />
				<Button variant="solid" :label="__('Preview Order')" @click="ordering = true" />
			</div>
			<div :class="TABLE_WRAP">
				<table class="w-full border-collapse" data-part="vecto.settings.statuses.table">
					<thead>
						<tr>
							<th v-if="data.can_edit" scope="col" :class="[TH, 'w-8']">
								<span class="sr-only">{{ __("Move") }}</span>
							</th>
							<th v-for="h in HEADS" :key="h" scope="col" :class="TH">{{ h }}</th>
						</tr>
					</thead>
					<tbody>
						<tr
							v-for="(s, i) in rows"
							:key="s.name"
							tabindex="0"
							class="h-9 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
							:class="[
								editing?.name === s.name
									? 'bg-vecto-hover'
									: 'bg-vecto-raised hover:bg-vecto-hover',
								dragging === s.name && 'opacity-60',
							]"
							:aria-current="editing?.name === s.name || undefined"
							@click="openEdit(s)"
							@keydown.enter.self.prevent="openEdit(s)"
							@dragover="onDragOver($event, i)"
							@drop.prevent="dragging = null"
						>
							<!-- Board 29: drag the handle, or focus it and press Arrow Up or Arrow Down. -->
							<td v-if="data.can_edit" :class="[TD, 'w-8 px-1']">
								<button
									type="button"
									draggable="true"
									class="flex size-6 cursor-grab items-center justify-center rounded-2 text-vecto-ink-muted hover:bg-vecto-hover hover:text-vecto-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
									:aria-label="__('Move {0}', [s.status_name])"
									:title="
										__('Drag, or press Arrow Up or Arrow Down, to move within {0}', [
											s.category,
										])
									"
									@click.stop
									@keydown.up.prevent.stop="nudge(s, i, -1, $event)"
									@keydown.down.prevent.stop="nudge(s, i, 1, $event)"
									@dragstart="onDragStart($event, s)"
									@dragend="dragging = null"
								>
									<VIcon name="grip" :size="14" :stroke-width="2" />
								</button>
							</td>
							<td :class="[TD, 'text-vecto-ink-secondary']">
								{{ i === 0 || rows[i - 1].category !== s.category ? s.category : "" }}
							</td>
							<td :class="[TD, 'font-medium', !s.is_active && 'text-vecto-ink-muted']">
								{{ s.status_name }}
							</td>
							<td :class="TD">
								<span class="inline-flex items-center gap-1.5">
									<span class="size-2 rounded-1" :class="TONE_DOT[statusTone(s.color)]" />
									{{ s.color || "—" }}
								</span>
							</td>
							<td :class="[TD, 'text-right tabular-nums']">
								{{ sequences[s.name] ?? s.sequence }}
							</td>
							<td :class="TD">{{ s.is_default_for_category ? __("Default") : "" }}</td>
							<template v-if="cfg.labels">
								<td :class="TD">{{ s.customer_label || "—" }}</td>
								<td :class="TD">{{ s.carrier_label || "—" }}</td>
							</template>
							<td :class="TD">
								<ToneBadge
									:label="s.is_active ? __('Active') : __('Off')"
									:tone="s.is_active ? 'success' : 'neutral'"
								/>
							</td>
						</tr>
					</tbody>
				</table>
			</div>
			<p class="text-meta text-vecto-ink-muted">
				{{
					__(
						"{0} are yours. Drag a row by its handle to change the order within its category; the Sequence follows the order. Categories are fixed: {1}. Rules and integrations use the category, never the name. Statuses are turned off, never deleted.",
						[
							cfg.labels ? __("Names, colors and labels") : __("Names and colors"),
							data.categories.join(", "),
						],
					)
				}}
			</p>
		</template>

		<template #side>
			<aside
				v-if="editing"
				:aria-label="editing.name ? editing.name : __('New Status')"
				class="flex w-[19rem] shrink-0 flex-col border-l border-vecto-line bg-vecto-raised"
				data-part="vecto.settings.statuses.form"
				@keydown.esc="editing = null"
			>
				<div class="flex items-center gap-2 border-b border-vecto-line px-3.5 py-3">
					<span class="flex-1 truncate font-semibold">{{ editing.name || __("New Status") }}</span>
					<span v-if="editing.name" class="text-meta text-vecto-ink-muted">{{
						editing.category
					}}</span>
				</div>
				<div class="flex min-h-0 flex-1 flex-col gap-3 overflow-auto px-3.5 py-3">
					<FormControl
						v-model="draft.status_name"
						:label="__('Status Name') + ' *'"
						:disabled="!data?.can_edit"
					/>
					<div class="flex flex-col gap-1">
						<FormControl
							v-model="draft.category"
							type="select"
							:label="__('Category') + ' *'"
							:options="categoryOptions"
							:disabled="!data?.can_edit || (!!editing.name && editing.in_use)"
						/>
						<p v-if="editing.name && editing.in_use" class="text-meta text-vecto-ink-muted">
							{{ cfg.inUse(usedBy(editing) ?? 0) }}
						</p>
					</div>
					<div class="flex items-end gap-2">
						<FormControl
							v-model="draft.color"
							type="select"
							class="flex-1"
							:label="__('Color')"
							:options="COLORS.map((c) => ({ label: __(c), value: c }))"
							:disabled="!data?.can_edit"
						/>
						<span
							class="mb-2.5 size-3 rounded-1"
							:class="TONE_DOT[statusTone(draft.color)]"
							aria-hidden="true"
						/>
					</div>
					<p
						v-if="editing.name && usedBy(editing) !== null"
						class="-mt-2 text-meta text-vecto-ink-muted"
					>
						{{ cfg.count(usedBy(editing) ?? 0) }}
					</p>
					<div class="grid grid-cols-2 items-start gap-3">
						<div class="flex flex-col gap-1">
							<FormControl
								:model-value="draft.sequence || __('Last')"
								:label="__('Sequence')"
								disabled
							/>
							<p class="text-meta text-vecto-ink-muted">
								{{ __("Drag rows in the list to change it") }}
							</p>
						</div>
						<label class="mt-5 flex h-7 items-center gap-2">
							<Switch v-model="draft.is_default_for_category" :disabled="!data?.can_edit" />
							<span>{{ __("Default for Category") }}</span>
						</label>
					</div>
					<template v-if="cfg.labels">
						<FormControl
							v-model="draft.customer_label"
							:label="__('Customer Label')"
							:disabled="!data?.can_edit"
						/>
						<FormControl
							v-model="draft.carrier_label"
							:label="__('Carrier Label')"
							:disabled="!data?.can_edit"
						/>
					</template>
					<label class="flex items-center gap-2">
						<Switch v-model="draft.is_active" :disabled="!data?.can_edit" />
						<span>{{ __("Active") }}</span>
					</label>
					<label
						v-if="cfg.cancellation && draft.category === CANCELLED"
						class="flex items-start gap-2"
					>
						<Switch v-model="draft.billable_cancellation" :disabled="!data?.can_edit" />
						<span>
							{{ __("Billable Cancellation") }}
							<span class="block text-meta text-vecto-ink-muted">{{
								__("Allows a move to Billing (TONU)")
							}}</span>
						</span>
					</label>
				</div>
				<div class="flex justify-end gap-2 border-t border-vecto-line px-3.5 py-2.5">
					<Button :label="data?.can_edit ? __('Cancel') : __('Close')" @click="editing = null" />
					<Button
						v-if="data?.can_edit"
						:variant="reordered ? 'subtle' : 'solid'"
						:label="editing.name ? __('Save Status') : __('Add Status')"
						:disabled="
							!Object.keys(values).length || !draft.status_name.trim() || !draft.category
						"
						@click="saving = true"
					/>
				</div>
			</aside>
		</template>

		<WritePreviewDialog
			v-if="reordered && order"
			v-model:open="ordering"
			:method="cfg.reorder"
			:args="{ order: order.map((r) => r.name) }"
			:title="__('Save the New Order')"
			:subtitle="cfg.title"
			:confirm-label="__('Save Order')"
			:label="(f: string, c: PreviewChange) => __('{0} Sequence', [c.name ?? ''])"
			:show="(_f: string, v: unknown) => shown(v)"
			@done="onOrdered"
		>
			<template #preview="{ result }">
				<p v-for="t in notesOf(result)" :key="t" class="text-vecto-ink-secondary">
					{{ t }}
				</p>
			</template>
		</WritePreviewDialog>

		<WritePreviewDialog
			v-if="editing"
			v-model:open="saving"
			:method="cfg.save"
			:args="{ status: editing.name || undefined, values, modified: editing.modified || undefined }"
			:title="editing.name ? __('Save {0}', [editing.name]) : __('Add {0}', [draft.status_name.trim()])"
			:subtitle="cfg.title"
			:confirm-label="editing.name ? __('Save Status') : __('Add Status')"
			:label="(f: string) => LABELS[f] ?? f"
			:show="(_f: string, v: unknown) => shown(v)"
			@done="onSaved"
		>
			<template #preview="{ result }">
				<p v-for="t in notesOf(result)" :key="t" class="text-vecto-ink-secondary">
					{{ t }}
				</p>
			</template>
		</WritePreviewDialog>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import { Button, FormControl, Switch, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import VIcon from "@/components/VIcon.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import { TONE_DOT, statusTone } from "@/list/tones"
import { useLive } from "@/realtime"
import { useSession } from "@/stores/session"
import { TABLE_WRAP, TD, TH, notesOf, shown } from "@/settings"
import type { PreviewChange, WriteResult } from "@/writeFlow"
import { __ } from "@/translate"
import {
	STATUS_KINDS,
	afterRefresh,
	moveRow,
	newRow,
	orderChanged,
	sequencesFor,
	statusChanges,
	statusDraft,
	usedBy,
	type StatusDraft,
	type StatusKind,
	type StatusRow,
	type Statuses,
} from "./statuses"

const props = withDefaults(defineProps<{ kind?: StatusKind }>(), { kind: "load" })
const cfg = computed(() => STATUS_KINDS[props.kind])
const CANCELLED = "Cancelled" // the fixed category (ADR-0006), not a status name
const COLORS = ["Blue", "Cyan", "Green", "Yellow", "Orange", "Red", "Pink", "Purple", "Gray"]
const HEADS = computed(() => [
	__("Category"),
	__("Status Name"),
	__("Color"),
	__("Sequence"),
	__("Default"),
	...(cfg.value.labels ? [__("Customer Label"), __("Carrier Label")] : []),
	__("Active"),
])
const LABELS: Record<string, string> = {
	added: __("Status"),
	status_name: __("Status Name"),
	category: __("Category"),
	color: __("Color"),
	sequence: __("Sequence"),
	is_default_for_category: __("Default for Category"),
	is_active: __("Active"),
	billable_cancellation: __("Billable Cancellation"),
	customer_label: __("Customer Label"),
	carrier_label: __("Carrier Label"),
}

const session = useSession()
const data = ref<Statuses | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const editing = ref<StatusRow | null>(null)
const draft = ref<StatusDraft>(statusDraft(null))
const saving = ref(false)
const order = ref<StatusRow[] | null>(null) // the rows in a new, unsaved order
const ordering = ref(false)
const dragging = ref<string | null>(null)

const rows = computed(() => order.value ?? data.value?.statuses ?? [])
const reordered = computed(() => orderChanged(data.value?.statuses ?? [], order.value))
const sequences = computed(() =>
	reordered.value ? sequencesFor(data.value?.statuses ?? [], rows.value) : ({} as Record<string, number>),
)
const pending = computed(() => reordered.value || (!!editing.value && !!Object.keys(values.value).length))

const categoryOptions = computed(() => (data.value?.categories ?? []).map((c) => ({ label: c, value: c })))
const values = computed(() => statusChanges(editing.value, draft.value))

async function load() {
	loading.value = true
	try {
		data.value = await get<Statuses>(cfg.value.search)
		error.value = null
		const open = afterRefresh(editing.value, draft.value, data.value.statuses)
		editing.value = open.editing
		draft.value = open.draft
	} catch (e) {
		error.value = e as ApiError
	} finally {
		loading.value = false
	}
}

function move(name: string, to: number) {
	const next = moveRow(rows.value, name, to)
	if (next !== rows.value) order.value = next
}

function nudge(s: StatusRow, i: number, delta: number, e: KeyboardEvent) {
	move(s.name, i + delta)
	const handle = e.currentTarget as HTMLElement
	// keep the focus on the moved row's handle
	requestAnimationFrame(() => handle.focus())
}

function onDragStart(e: DragEvent, s: StatusRow) {
	dragging.value = s.name
	e.dataTransfer?.setData("text/plain", s.status_name)
	if (e.dataTransfer) e.dataTransfer.effectAllowed = "move"
	const row = (e.currentTarget as HTMLElement).closest("tr")
	if (row && e.dataTransfer) e.dataTransfer.setDragImage(row, 16, 16)
}

function onDragOver(e: DragEvent, i: number) {
	if (!dragging.value) return
	const from = rows.value.find((r) => r.name === dragging.value)
	if (!from || rows.value[i].category !== from.category) return // only within the category
	e.preventDefault()
	move(dragging.value, i)
}

async function onOrdered() {
	toast.success(__("Saved the new order"))
	order.value = null
	await Promise.all([load(), refreshShared()])
}

function openEdit(s: StatusRow) {
	editing.value = s
	draft.value = statusDraft(s)
}

function openNew() {
	editing.value = newRow()
	draft.value = statusDraft(null)
}

async function onSaved(result: WriteResult) {
	toast.success(__("Saved {0}", [String(result.status ?? draft.value.status_name)]))
	editing.value = null
	await Promise.all([load(), refreshShared()])
}

// Load statuses are shared app-wide (Kanban, badges): refresh them without a browser reload. Freight bills read
// their statuses with each list request.
const refreshShared = () => (props.kind === "load" ? session.refreshStatuses() : Promise.resolve())

onMounted(load)
useLive(load, () => ({ doctypes: [cfg.value.doctype] }))
</script>
