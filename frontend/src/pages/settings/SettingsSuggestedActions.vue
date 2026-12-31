<template>
	<!-- Settings · Suggested Actions (brief 0051, board 126): the chat's ready questions and changes per page, for
	     TMS Admins. Pick a page; drag rows to reorder; the side form edits one with a live preview. Every change is
	     previewed first. Vecto's own actions are turned off, never deleted; Reset to Vecto Defaults restores them. -->
	<SettingsFrame
		page="settings-suggested-actions"
		part="vecto.settings.suggested_actions"
		:title="__('Suggested Actions')"
	>
		<template #actions>
			<Button
				v-if="data?.can_edit"
				:label="__('Reset to Vecto Defaults')"
				data-part="vecto.settings.suggested_actions.reset"
				@click="openReset"
			/>
			<Button
				v-if="data?.can_edit"
				:variant="pending ? 'subtle' : 'solid'"
				:label="__('Add Action')"
				data-part="vecto.settings.suggested_actions.add"
				@click="openNew"
			/>
		</template>

		<div v-if="loading && !data" class="flex flex-col gap-1" aria-busy="true" :aria-label="__('Loading')">
			<div v-for="i in 6" :key="i" class="h-7 animate-pulse rounded-3 bg-vecto-line" />
		</div>
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<template v-else-if="data">
			<div
				class="flex flex-wrap items-center gap-1.5"
				role="group"
				:aria-label="__('Shows On')"
				data-part="vecto.settings.suggested_actions.pages"
			>
				<span class="pr-1 text-meta text-vecto-ink-muted">{{ __("Shows On") }}</span>
				<Button
					v-for="p in data.pages"
					:key="p.id"
					size="sm"
					:variant="page === p.id ? 'solid' : 'outline'"
					:aria-pressed="page === p.id"
					:label="countLabel(p)"
					@click="pickPage(p.id)"
				/>
			</div>
			<div
				v-if="reordered"
				class="flex items-center gap-2 rounded-4 border border-vecto-line bg-vecto-surface px-3 py-2"
				role="status"
				data-part="vecto.settings.suggested_actions.order-bar"
			>
				<span class="flex-1">{{ __("Order changed, not saved yet.") }}</span>
				<Button :label="__('Discard')" @click="order = null" />
				<Button
					variant="solid"
					:label="__('Preview Order')"
					data-part="vecto.settings.suggested_actions.preview-order"
					@click="openOrder"
				/>
			</div>
			<EmptyState
				v-if="!rows.length"
				:title="__('No Actions on {0}', [pageLabel])"
				:description="__('Add one, or pick another page.')"
			/>
			<div v-else :class="TABLE_WRAP">
				<table class="w-full border-collapse" data-part="vecto.settings.suggested_actions.table">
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
							v-for="(a, i) in rows"
							:key="a.name"
							tabindex="0"
							class="h-9 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
							:class="[
								editing?.name === a.name
									? 'bg-vecto-hover'
									: 'bg-vecto-raised hover:bg-vecto-hover',
								dragging === a.name && 'opacity-60',
							]"
							:aria-current="editing?.name === a.name || undefined"
							data-part="vecto.settings.suggested_actions.row"
							@click="openEdit(a)"
							@keydown.enter.self.prevent="openEdit(a)"
							@dragover="onDragOver($event, i)"
							@drop.prevent="dragging = null"
						>
							<td v-if="data.can_edit" :class="[TD, 'w-8 px-1']">
								<button
									type="button"
									draggable="true"
									class="flex size-6 cursor-grab items-center justify-center rounded-2 text-vecto-ink-muted hover:bg-vecto-hover hover:text-vecto-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
									:aria-label="__('Move {0}', [a.label])"
									:title="__('Drag, or press Arrow Up or Arrow Down, to move')"
									@click.stop
									@keydown.up.prevent.stop="nudge(a, i, -1, $event)"
									@keydown.down.prevent.stop="nudge(a, i, 1, $event)"
									@dragstart="onDragStart($event, a)"
									@dragend="dragging = null"
								>
									<VIcon name="grip" :size="14" :stroke-width="2" />
								</button>
							</td>
							<td
								:class="[
									TD,
									'max-w-48 truncate font-medium',
									!a.active && 'text-vecto-ink-muted',
								]"
							>
								{{ a.label }}
							</td>
							<td :class="[TD, 'max-w-72 truncate text-vecto-ink-secondary']" :title="a.prompt">
								{{ a.prompt }}
							</td>
							<td :class="TD">{{ a.only_when || "—" }}</td>
							<td :class="TD">
								<ToneBadge
									:label="kindLabel(a.kind)"
									:tone="a.kind === 'Change' ? 'warning' : 'neutral'"
								/>
							</td>
							<td :class="[TD, 'max-w-40 truncate']">{{ rolesLabel(a.roles) }}</td>
							<td :class="TD">
								<ToneBadge
									:label="a.active ? __('Active') : __('Off')"
									:tone="a.active ? 'success' : 'neutral'"
								/>
							</td>
						</tr>
					</tbody>
				</table>
			</div>
			<p class="text-meta text-vecto-ink-muted">
				{{
					__(
						"{record}, {view} and {customer} are filled in from the page. Change actions still go through the write tools, so they always show a preview and need Confirm. Only When uses the fixed status categories, never status names. Vecto's own actions are turned off, never deleted.",
					)
				}}
			</p>
		</template>

		<template #side>
			<aside
				v-if="editing"
				:aria-label="editing.name ? editing.label : __('New Action')"
				class="flex w-[21rem] shrink-0 flex-col border-l border-vecto-line bg-vecto-raised"
				data-part="vecto.settings.suggested_actions.form"
				@keydown.esc="closeForm"
			>
				<div class="flex items-center gap-2 border-b border-vecto-line px-3.5 py-3">
					<span class="flex-1 truncate font-semibold">
						{{ editing.name ? __("Edit Action") : __("New Action") }}
					</span>
					<ToneBadge v-if="editing.vecto_default" :label="__('Vecto')" tone="neutral" />
				</div>
				<div class="flex min-h-0 flex-1 flex-col gap-3 overflow-auto px-3.5 py-3">
					<section
						class="flex flex-col gap-2 rounded-4 bg-vecto-surface p-2.5"
						:aria-label="__('Preview')"
						data-part="vecto.settings.suggested_actions.preview"
					>
						<span class="text-meta text-vecto-ink-muted">{{ __("Preview") }}</span>
						<span
							class="self-start rounded-full border border-vecto-line bg-vecto-raised px-2.5 py-0.5 text-meta"
						>
							{{ draft.label.trim() || __("Button Label") }}
						</span>
						<span
							class="flex items-start gap-2 rounded-3 border border-vecto-line bg-vecto-raised p-2"
						>
							<VIcon name="ai" :size="12" :stroke-width="2" class="mt-0.5 text-vecto-signal" />
							<span class="flex min-w-0 flex-col">
								<span class="truncate font-medium">{{ draft.label.trim() || "—" }}</span>
								<span class="text-label text-vecto-ink-muted">{{ sample || "—" }}</span>
							</span>
						</span>
					</section>
					<FormControl
						v-model="draft.label"
						:label="__('Button Label') + ' *'"
						:disabled="!data?.can_edit"
					/>
					<div class="flex flex-col gap-1">
						<FormControl
							v-model="draft.prompt"
							type="textarea"
							:rows="3"
							:label="__('What It Asks Vecto AI') + ' *'"
							:disabled="!data?.can_edit"
						/>
						<p v-if="unknown.length" class="text-meta text-vecto-danger-ink" role="alert">
							{{
								__("{0} can't be filled in. Use {record}, {view} or {customer}.", [
									unknown.join(", "),
								])
							}}
						</p>
					</div>
					<div class="grid grid-cols-2 gap-3">
						<FormControl
							v-model="draft.page"
							type="select"
							:label="__('Shows On')"
							:options="pageOptions"
							:disabled="!data?.can_edit"
						/>
						<FormControl
							v-model="draft.only_when"
							type="select"
							:label="__('Only When')"
							:options="onlyWhenOptions"
							:disabled="!data?.can_edit || draft.page !== 'load'"
						/>
					</div>
					<div class="grid grid-cols-2 gap-3">
						<FormControl
							v-model="draft.kind"
							type="select"
							:label="__('Kind')"
							:options="(data?.kinds ?? []).map((k) => ({ label: kindLabel(k), value: k }))"
							:disabled="!data?.can_edit"
						/>
						<label class="mt-5 flex h-7 items-center gap-2">
							<Switch v-model="draft.active" :disabled="!data?.can_edit" />
							<span>{{ __("Active") }}</span>
						</label>
					</div>
					<fieldset class="flex flex-col gap-1.5" :disabled="!data?.can_edit">
						<legend class="pb-1 text-meta text-vecto-ink-secondary">
							{{ __("When Clicked") }}
						</legend>
						<label v-for="o in SEND_OPTIONS" :key="o.value" class="flex items-start gap-2">
							<input
								v-model="draft.send"
								type="radio"
								name="send"
								:value="o.value"
								class="mt-0.5 accent-vecto-primary"
							/>
							<span>
								{{ o.label }}
								<span class="block text-meta text-vecto-ink-muted">{{ o.hint }}</span>
							</span>
						</label>
					</fieldset>
					<fieldset class="flex flex-col gap-1.5" :disabled="!data?.can_edit">
						<legend class="pb-1 text-meta text-vecto-ink-secondary">{{ __("Roles") }}</legend>
						<div
							class="flex flex-wrap gap-1.5"
							data-part="vecto.settings.suggested_actions.roles"
						>
							<Button
								size="sm"
								:variant="draft.roles.length ? 'outline' : 'solid'"
								:aria-pressed="!draft.roles.length"
								:label="__('All Roles')"
								@click="draft.roles = []"
							/>
							<Button
								v-for="r in data?.roles ?? []"
								:key="r"
								size="sm"
								:variant="draft.roles.includes(r) ? 'solid' : 'outline'"
								:aria-pressed="draft.roles.includes(r)"
								:label="__(r)"
								@click="toggleRole(r)"
							/>
						</div>
					</fieldset>
					<p class="text-meta text-vecto-ink-muted">
						{{
							__(
								"Ask and Change are labels for the menu. Vecto AI never saves a change on its own: any change it proposes shows a preview, and the person confirms it.",
							)
						}}
					</p>
				</div>
				<div class="flex flex-wrap justify-end gap-2 border-t border-vecto-line px-3.5 py-2.5">
					<Button
						v-if="editing.name && !editing.vecto_default && data?.can_edit"
						theme="red"
						variant="ghost"
						:label="__('Delete')"
						data-part="vecto.settings.suggested_actions.delete"
						@click="openDelete"
					/>
					<Button
						v-if="unsavedDraft()"
						variant="ghost"
						:label="__('Discard Changes')"
						data-part="vecto.settings.suggested_actions.discard"
						@click="discardDraft"
					/>
					<span class="flex-1" />
					<Button
						:label="__('Try in Chat')"
						:disabled="!draft.prompt.trim()"
						data-part="vecto.settings.suggested_actions.try"
						@click="tryInChat"
					/>
					<Button
						v-if="data?.can_edit"
						:variant="reordered ? 'subtle' : 'solid'"
						:label="__('Save Action')"
						:title="reordered ? __('Save or discard the new order first.') : undefined"
						:disabled="
							reordered ||
							!Object.keys(values).length ||
							!draft.label.trim() ||
							!draft.prompt.trim() ||
							!!unknown.length
						"
						data-part="vecto.settings.suggested_actions.save"
						@click="saving = true"
					/>
				</div>
			</aside>
		</template>

		<WritePreviewDialog
			v-if="editing"
			v-model:open="saving"
			method="vecto.api.ai_actions.save"
			:args="{ action: editing.name || undefined, values, modified: editing.modified || undefined }"
			:pin="pinPosition"
			:title="editing.name ? __('Save {0}', [editing.label]) : __('Add {0}', [draft.label.trim()])"
			:subtitle="__('Suggested Actions')"
			:confirm-label="editing.name ? __('Save Action') : __('Add Action')"
			:label="(f: string) => LABELS[f] ?? f"
			:show="show"
			@done="onSaved"
		>
			<template #preview="{ result }">
				<p v-for="t in notesOf(result)" :key="t" class="text-vecto-ink-secondary">{{ t }}</p>
			</template>
		</WritePreviewDialog>
		<WritePreviewDialog
			v-if="editing?.name"
			v-model:open="deleting"
			method="vecto.api.ai_actions.delete"
			:args="{ action: editing.name, modified: editing.modified }"
			:pin="pinModified"
			:title="__('Delete {0}', [editing.label])"
			:subtitle="__('Suggested Actions')"
			:confirm-label="__('Delete Action')"
			:label="() => __('Action')"
			:show="show"
			@done="onDeleted"
		/>
		<WritePreviewDialog
			v-if="reordered && order"
			v-model:open="ordering"
			method="vecto.api.ai_actions.reorder"
			:args="{ page, order: order.map((r) => r.name), ...(orderBase ? { version: orderBase } : {}) }"
			:pin="pinVersion"
			:title="__('Save the New Order')"
			:subtitle="pageLabel"
			:confirm-label="__('Save Order')"
			:label="(_f: string, c: PreviewChange) => __('{0} Order', [titleOf(c.name)])"
			:show="show"
			@done="onOrdered"
		/>
		<WritePreviewDialog
			v-if="data"
			v-model:open="resetting"
			method="vecto.api.ai_actions.reset_defaults"
			:args="{}"
			:pin="pinVersion"
			:title="__('Reset to Vecto Defaults')"
			:subtitle="__('Suggested Actions')"
			:confirm-label="__('Reset Actions')"
			:label="(f: string, c: PreviewChange) => resetLabel(f, c)"
			:show="show"
			@done="onReset"
		>
			<template #preview="{ result }">
				<p v-for="t in notesOf(result)" :key="t" class="text-vecto-ink-secondary">{{ t }}</p>
			</template>
		</WritePreviewDialog>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { Button, FormControl, Switch, toast } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import VIcon from "@/components/VIcon.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import type { ActionKind } from "@/aiActions"
import { useLive } from "@/realtime"
import { TABLE_WRAP, TD, TH, notesOf, shown } from "@/settings"
import { useChat } from "@/stores/chat"
import { useLayout } from "@/stores/layout"
import type { PreviewChange, WriteResult } from "@/writeFlow"
import { __ } from "@/translate"
import {
	actionAfterRefresh,
	actionChanges,
	actionDraft,
	moveAction,
	reconcileOrder,
	samplePrompt,
	unknownPlaceholders,
	type ActionDraft,
	type ActionRow,
	type ActionsOverview,
} from "./suggestedActions"

const HEADS = [__("Button Label"), __("What It Asks"), __("Only When"), __("Kind"), __("Roles"), __("Active")]
const LABELS: Record<string, string> = {
	added: __("Action"),
	label: __("Button Label"),
	prompt: __("What It Asks Vecto AI"),
	page: __("Shows On"),
	only_when: __("Only When"),
	kind: __("Kind"),
	send: __("When Clicked"),
	roles: __("Roles"),
	sort_order: __("Order"),
	active: __("Active"),
}
const SEND_OPTIONS = [
	{ value: "Send", label: __("Send Right Away"), hint: __("Best when the page gives all the details") },
	{
		value: "Fill In",
		label: __("Put It in the Message Box"),
		hint: __("The person finishes the question, for example the lane"),
	},
]

const chat = useChat()
const layout = useLayout()
const data = ref<ActionsOverview | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const page = ref("loads")
const editing = ref<ActionRow | null>(null)
const draft = ref<ActionDraft>(actionDraft(null))
const saving = ref(false)
const deleting = ref(false)
const resetting = ref(false)
const order = ref<ActionRow[] | null>(null) // this page's rows in a new, unsaved order
// The page's version when the order started: if another admin changes the page meanwhile, its preview is refused
// (RECORD_CHANGED) instead of putting back the order this admin first saw.
const orderBase = ref<string | null>(null)
watch(
	() => !!order.value,
	(started) => {
		orderBase.value = started ? (data.value?.versions?.[page.value] ?? null) : null
	},
)
const ordering = ref(false)
// A Save or Delete preview is for the action it opened on. When the form closes or another action opens (a live
// refresh after someone else deleted it, too), it closes, so the next action's form never opens one by itself.
watch(
	() => editing.value?.name ?? null,
	() => {
		saving.value = false
		deleting.value = false
	},
)
const dragging = ref<string | null>(null)
let ticket = 0

const pageRows = computed(() => (data.value?.actions ?? []).filter((a) => a.page === page.value))
const rows = computed(() => order.value ?? pageRows.value)
const reordered = computed(
	() => !!order.value && order.value.some((r, i) => r.name !== pageRows.value[i]?.name),
)
const values = computed(() => actionChanges(editing.value, draft.value))
const pending = computed(() => reordered.value || unsavedDraft())
const unknown = computed(() =>
	unknownPlaceholders(draft.value.prompt, data.value?.placeholders ?? []).map((p) => `{${p}}`),
)
const labelOf = (id: string) => data.value?.pages.find((p) => p.id === id)?.label ?? id
const pageLabel = computed(() => labelOf(page.value))
const sample = computed(() =>
	samplePrompt(draft.value.prompt.trim(), draft.value.page, labelOf(draft.value.page)),
)
const pageOptions = computed(() => (data.value?.pages ?? []).map((p) => ({ label: p.label, value: p.id })))
const onlyWhenOptions = computed(() => [
	{ label: "—", value: "" },
	...(data.value?.categories ?? []).map((c) => ({ label: c, value: c })),
])

const kindLabel = (k: ActionKind) => (k === "Change" ? __("Change") : __("Ask"))
const rolesLabel = (roles: string[]) => (roles.length ? roles.map((r) => __(r)).join(", ") : __("All Roles"))
const countLabel = (p: { id: string; label: string }) => {
	const n = (data.value?.actions ?? []).filter((a) => a.page === p.id).length
	return n ? `${p.label} · ${n}` : p.label
}
const titleOf = (name?: string | null) =>
	data.value?.actions.find((a) => a.name === name)?.label ?? name ?? ""
const resetLabel = (f: string, c: PreviewChange) =>
	f === "added" ? __("Added") : `${titleOf(c.name)} · ${LABELS[f] ?? f}`

// Confirm resets only what the preview showed: an action another admin changed since is refused (RECORD_CHANGED).
const pinVersion = (r: WriteResult) => ({ version: (r as WriteResult & { version?: string }).version })
// Delete removes the action the preview showed: one changed since is refused (RECORD_CHANGED).
const pinModified = (r: WriteResult) => ({ modified: (r as WriteResult & { modified?: string }).modified })

function show(field: string, value: unknown): string {
	if (field === "page" && typeof value === "string") return labelOf(value)
	if (field === "roles" && Array.isArray(value)) return rolesLabel(value.map(String))
	if (field === "send" && value)
		return value === "Fill In" ? __("Put It in the Message Box") : __("Send Right Away")
	return shown(value)
}

async function load() {
	const mine = ++ticket
	loading.value = true
	try {
		const out = await get<ActionsOverview>("vecto.api.ai_actions.overview")
		if (mine !== ticket) return // a newer load is on its way
		// Only an order still waiting to be saved follows the refresh; one moved back to as saved is no order.
		const waiting = reordered.value ? order.value : null
		data.value = out
		error.value = null
		order.value = reconcileOrder(
			waiting,
			out.actions.filter((a) => a.page === page.value),
		)
		// The order's preview was for rows that changed: it closes, and a later move doesn't reopen it.
		if (!order.value) ordering.value = false
		const open = actionAfterRefresh(editing.value, draft.value, out.actions)
		editing.value = open.editing
		draft.value = open.draft
	} catch (e) {
		if (mine === ticket) error.value = e as ApiError
	} finally {
		if (mine === ticket) loading.value = false
	}
}

// Unsaved work is never dropped by a click: a new order or an edited action must be saved or discarded first.
const keepOrder = () => {
	toast.error(__("Save or discard the new order first."))
	return false
}
const keepDraft = () => {
	toast.error(__("Save or discard your changes to this action first."))
	return false
}
// An existing action is unsaved once a value differs; a new one once any value differs from a fresh form's (a
// role picked, another page, When Clicked), not only once something is typed.
const unsavedDraft = () =>
	!!editing.value &&
	(editing.value.name
		? !!Object.keys(values.value).length
		: JSON.stringify({
				...draft.value,
				label: draft.value.label.trim(),
				prompt: draft.value.prompt.trim(),
			}) !== JSON.stringify(actionDraft(null, editing.value.page)))

function pickPage(id: string, force = false) {
	if (id === page.value) return true
	if (reordered.value && !force) return keepOrder()
	page.value = id
	order.value = null // an order belongs to one page
	return true
}

// Saving an order changes each moved action's `modified`, and Reset reloads the page: an edit open meanwhile would
// then be refused or lost, so each waits until the edit is saved or discarded.
function openOrder() {
	if (unsavedDraft()) return keepDraft()
	ordering.value = true
	return true
}

function openReset() {
	if (unsavedDraft()) return keepDraft()
	if (reordered.value) return keepOrder()
	resetting.value = true
	return true
}

function closeForm() {
	if (unsavedDraft()) return keepDraft()
	editing.value = null
	return true
}

/** Back to the action as saved now: a refresh during the edit kept the row as opened, so take the latest one (and
 * its `modified`, or a save would be refused). A new action, or one deleted meanwhile, closes the form. */
function discardDraft() {
	const fresh = editing.value?.name ? data.value?.actions.find((a) => a.name === editing.value?.name) : null
	if (!fresh) {
		editing.value = null
		return
	}
	editing.value = fresh
	draft.value = actionDraft(fresh)
}

function toggleRole(role: string) {
	const roles = draft.value.roles
	draft.value.roles = roles.includes(role) ? roles.filter((r) => r !== role) : [...roles, role].sort()
}

// An order and an edit are saved one at a time (each refuses while the other waits), so neither starts while the
// other is unsaved. Rows moved back to where they're saved leave no order behind.
function move(name: string, to: number) {
	if (unsavedDraft()) return keepDraft()
	const next = moveAction(rows.value, name, to)
	if (next === rows.value) return
	order.value = next.every((r, i) => r.name === pageRows.value[i]?.name) ? null : next
	// An open form with nothing changed closes, so no edit can start under a pending order.
	if (order.value) editing.value = null
}

function nudge(a: ActionRow, i: number, delta: number, e: KeyboardEvent) {
	move(a.name, i + delta)
	const handle = e.currentTarget as HTMLElement
	requestAnimationFrame(() => handle.focus())
}

function onDragStart(e: DragEvent, a: ActionRow) {
	dragging.value = a.name
	e.dataTransfer?.setData("text/plain", a.label)
	if (e.dataTransfer) e.dataTransfer.effectAllowed = "move"
	const row = (e.currentTarget as HTMLElement).closest("tr")
	if (row && e.dataTransfer) e.dataTransfer.setDragImage(row, 16, 16)
}

function onDragOver(e: DragEvent, i: number) {
	if (!dragging.value) return
	e.preventDefault()
	move(dragging.value, i)
}

function openEdit(a: ActionRow) {
	if (editing.value?.name === a.name) return
	if (unsavedDraft()) return keepDraft()
	if (reordered.value) return keepOrder()
	editing.value = a
	draft.value = actionDraft(a)
}

// A new action's confirm keeps the place its preview showed, even if another admin added one meanwhile.
const pinPosition = (r: WriteResult) =>
	editing.value?.name || r.sort_order == null
		? {}
		: { values: { ...values.value, sort_order: r.sort_order } }

function openNew() {
	if (unsavedDraft()) return keepDraft()
	if (reordered.value) return keepOrder()
	editing.value = {
		name: "",
		label: "",
		prompt: "",
		page: page.value,
		only_when: null,
		kind: "Ask",
		send: "Send",
		roles: [],
		sort_order: 0,
		active: 1,
		vecto_default: false,
		modified: "",
	}
	draft.value = actionDraft(null, page.value)
}

/** The question in a new chat's box, nothing sent; {view} reads as the page, {record} and {customer} stay for the
 * person to replace (there's no record open here). */
// Deleting changes the page's set of actions, which drops a pending order: it waits until the order is saved.
function openDelete() {
	if (reordered.value) return keepOrder()
	deleting.value = true
	return true
}

function tryInChat() {
	// A role layout that locks the panel closed sends Try in Chat to the Vecto AI page, which leaves this one.
	const leaves = layout.locked("chat.open") && !layout.chat.open
	if (leaves && (unsavedDraft() || reordered.value)) {
		toast.error(
			__("Your chat panel is locked, so Try in Chat opens the Vecto AI page. Save or discard first."),
		)
		return
	}
	chat.tryInChat(draft.value.prompt.trim().replace(/\{\s*view\s*\}/g, labelOf(draft.value.page)))
}

async function onSaved(result: WriteResult) {
	toast.success(__("Saved {0}", [draft.value.label.trim()]))
	if (draft.value.page !== page.value) pickPage(draft.value.page, true)
	editing.value = null
	void result
	await load()
}

async function onDeleted() {
	toast.success(__("Deleted {0}", [editing.value?.label ?? ""]))
	editing.value = null
	await load()
}

async function onOrdered() {
	toast.success(__("Saved the new order"))
	order.value = null
	await load()
}

async function onReset() {
	toast.success(__("Vecto's actions are back as shipped"))
	editing.value = null
	order.value = null
	await load()
}

onMounted(load)
useLive(load, () => ({ doctypes: ["Vecto AI Suggested Action"] }))
defineExpose({ load })
</script>
