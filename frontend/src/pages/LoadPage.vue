<template>
	<!-- Load Form (brief 0013, canvas boards 11 and 23): header actions, tabs, and the right rail. -->
	<div class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell">
		<Teleport defer to="#page-crumb-extra">
			<StatusBadge v-if="load" :status="load.status" />
			<span v-if="dirty" class="ml-1 flex items-center gap-1.25 text-label text-vecto-ink-muted">
				<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
				{{ __("Unsaved changes") }}
			</span>
		</Teleport>
		<Teleport defer to="#page-actions">
			<template v-if="load">
				<Button :label="__('Assign Carrier')" @click="tab = 'tender'" />
				<Button
					:label="__('Change Status')"
					:disabled="!load.allowed_transitions.length"
					@click="openDialog()"
				/>
				<Dropdown :options="moreActions" placement="right">
					<Button
						variant="ghost"
						icon="lucide-more-horizontal"
						:aria-label="__('More Actions')"
						:tooltip="__('More Actions')"
					/>
				</Dropdown>
				<Button
					v-if="overlayRail"
					variant="ghost"
					icon="lucide-panel-right"
					:aria-label="__('Load Summary')"
					:tooltip="__('Load Summary')"
					:aria-pressed="railOpen"
					@click="railOpen = !railOpen"
				/>
				<Button
					variant="solid"
					:label="__('Save')"
					:tooltip="__('Save (⌘S)')"
					:disabled="!dirty"
					:loading="save.state.busy && save.state.step === 'idle'"
					@click="startSave"
				/>
			</template>
		</Teleport>

		<ErrorState v-if="error" :error="error" class="m-4" />
		<div v-else-if="!load" class="flex flex-col gap-3 p-4" aria-busy="true">
			<div class="h-9 w-72 animate-pulse rounded-3 bg-vecto-line" />
			<div class="h-40 animate-pulse rounded-4 bg-vecto-line" />
			<div class="h-24 animate-pulse rounded-4 bg-vecto-line" />
		</div>
		<Tabs v-else v-model="tab" class="flex min-h-0 flex-1 flex-col">
			<!-- Canvas `.tab`: label centred in the full 36 px, 2 px ink underline (Frappe UI draws 1 px under a 28 px pill). -->
			<TabList
				:aria-label="__('Form Sections')"
				class="h-9 shrink-0 !gap-4.5 border-b border-vecto-line bg-vecto-raised px-4 [&>div]:!h-0.5 [&>div]:!bg-vecto-ink"
			>
				<TabTrigger
					v-for="t in TABS"
					:key="t.value"
					:value="t.value"
					class="h-9 !px-0.5 [&>span]:!h-full"
				>
					{{ t.label }}
				</TabTrigger>
			</TabList>
			<div class="flex min-h-0 flex-1 overflow-auto">
				<div class="flex min-w-0 flex-1 flex-col gap-3 px-4 py-3.5">
					<!-- Someone saved after this form was loaded (boards 34, 38): keep the user's edits. -->
					<div
						v-if="save.state.conflict"
						role="alert"
						class="flex items-center gap-2.5 rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
					>
						<span class="lucide-triangle-alert size-4 shrink-0" aria-hidden="true" />
						<span class="flex-1">
							{{
								__(
									"{0} was changed by someone else after you opened it. Nothing was saved and your edits are kept.",
									[load.load_number],
								)
							}}
						</span>
						<Button :label="__('Load Latest')" @click="loadLatest" />
					</div>
					<TabPanel value="details" class="flex flex-col gap-3">
						<LoadDetails
							v-model:draft="draft"
							v-model:titles="titles"
							:load="load"
							:field-errors="fieldErrors"
							:other-errors="otherErrors"
						/>
					</TabPanel>
					<TabPanel value="tender" class="flex flex-col gap-3">
						<LoadTenderTab :load="load" />
					</TabPanel>
				</div>
				<LoadRail
					v-if="!overlayRail || railOpen"
					:load="load"
					:activity="activity"
					:overlay="overlayRail"
					@open-tenders="tab = 'tender'"
				/>
			</div>
		</Tabs>

		<!-- Save preview (ADR-0003): what changes, then Confirm commits once with the preview's key. -->
		<Dialog
			:model-value="save.state.step === 'preview'"
			:title="__('Save {0}', [load?.load_number || ''])"
			size="2xl"
			@update:model-value="(open: boolean) => !open && save.reset()"
		>
			<template #default>
				<div class="flex flex-col gap-3 text-shell">
					<div class="flex items-center gap-1.5 text-meta font-medium text-vecto-ink-secondary">
						<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
						{{ __("Preview · nothing has changed yet") }}
					</div>
					<div class="overflow-clip rounded-4 border border-vecto-line">
						<table class="w-full table-fixed border-separate border-spacing-0">
							<thead>
								<tr>
									<th scope="col" :class="[DIFF_TH, 'w-[30%]']">{{ __("Field") }}</th>
									<th scope="col" :class="[DIFF_TH, 'w-[35%]']">{{ __("Now") }}</th>
									<th scope="col" :class="[DIFF_TH, 'w-[35%]']">{{ __("After Save") }}</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="(row, i) in diffRows" :key="i">
									<td :class="DIFF_TD" class="text-vecto-ink-secondary">{{ row.label }}</td>
									<td :class="DIFF_TD" class="text-vecto-ink-muted line-through">
										{{ row.from }}
									</td>
									<td :class="DIFF_TD" class="font-medium">{{ row.to }}</td>
								</tr>
							</tbody>
						</table>
					</div>
					<p class="text-label text-vecto-ink-muted">
						{{
							__(
								"Confirm sends the same request again with one key, so a double click saves only once.",
							)
						}}
					</p>
				</div>
			</template>
			<template #actions>
				<div class="flex justify-end gap-2">
					<Button variant="ghost" :label="__('Back')" @click="save.reset()" />
					<Button
						variant="solid"
						:label="__('Confirm Save')"
						:loading="save.state.busy"
						@click="confirmSave"
					/>
				</div>
			</template>
		</Dialog>

		<Dialog v-model="dialogOpen" :options="{ title: __('Change Status') }">
			<template #default>
				<div v-if="flow.state.step === 'choose'" class="space-y-3">
					<label class="block text-sm">
						{{ __("New Status") }}
						<select
							v-model="toStatus"
							class="mt-1 w-full rounded-3 border border-vecto-line bg-vecto-raised px-2 py-1.5"
						>
							<option v-for="t in load?.allowed_transitions" :key="t.status" :value="t.status">
								{{ t.status }} ({{ t.category }})
							</option>
						</select>
					</label>
					<label v-if="needsReason" class="block text-sm">
						{{ __("Reason") }}
						<textarea
							v-model="reason"
							rows="3"
							class="mt-1 w-full rounded-3 border border-vecto-line bg-vecto-raised px-2 py-1.5"
						/>
					</label>
				</div>
				<div
					v-else-if="flow.state.step === 'preview' && flow.state.preview"
					class="space-y-2 text-sm"
				>
					<p>
						Move <b class="font-mono">{{ load?.load_number }}</b> from
						<b>{{ flow.state.preview.from_status }}</b> ({{ flow.state.preview.from_category }})
						to <b>{{ flow.state.preview.to_status }}</b> ({{ flow.state.preview.to_category }})?
					</p>
					<ul class="rounded-3 bg-vecto-surface p-2 text-xs">
						<li v-for="(c, i) in flow.state.preview.preview?.changes" :key="i">
							{{ c.field }}: {{ c.from }} → {{ c.to }}
						</li>
					</ul>
				</div>
				<p v-else-if="flow.state.step === 'done'" class="text-sm">
					Status changed to <b>{{ flow.state.result?.to_status }}</b>.
				</p>
				<ErrorState v-if="flow.state.error" :error="flow.state.error" class="mt-3" />
			</template>
			<template #actions>
				<div class="flex justify-end gap-2">
					<Button
						v-if="flow.state.step !== 'done'"
						:label="__('Cancel')"
						@click="dialogOpen = false"
					/>
					<Button
						v-if="flow.state.step === 'choose'"
						variant="solid"
						:label="__('Preview')"
						:loading="flow.state.busy"
						:disabled="!toStatus || (needsReason && !reason.trim())"
						@click="flow.runPreview(toStatus, reason || undefined)"
					/>
					<Button
						v-if="flow.state.step === 'preview'"
						variant="solid"
						:label="__('Confirm')"
						:loading="flow.state.busy"
						@click="flow.confirm(toStatus, reason || undefined)"
					/>
					<Button
						v-if="flow.state.step === 'done'"
						variant="solid"
						:label="__('Close')"
						@click="closeDone"
					/>
				</div>
			</template>
		</Dialog>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import {
	onBeforeRouteLeave,
	onBeforeRouteUpdate,
	useRoute,
	useRouter,
	type RouteLocationNormalized,
} from "vue-router"
import { Button, Dialog, dialog, Dropdown, TabList, TabPanel, Tabs, TabTrigger, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import StatusBadge from "@/components/StatusBadge.vue"
import LoadDetails from "@/components/loads/LoadDetails.vue"
import LoadRail from "@/components/loads/LoadRail.vue"
import LoadTenderTab from "@/components/loads/LoadTenderTab.vue"
import { ApiError, get } from "@/api"
import {
	changesBetween,
	createLoadSave,
	draftFrom,
	errorsByField,
	type Draft,
	type PreviewChange,
	type Titles,
} from "@/loadEdit"
import { formatWindow } from "@/list/format"
import { createStatusChange } from "@/statusChange"
import { __ } from "@/translate"
import type { ActivityEvent, LoadSummary } from "@/types"
import { OVERLAY_PANELS_BELOW, useBelow } from "@/viewport"

const props = defineProps<{ loadRef: string }>()
// Only built tabs show (brief 0013): Tracking, Documents and Billing come with their epics.
const TABS = [
	{ value: "details", label: __("Details") },
	{ value: "tender", label: __("Tender and Dispatch") },
]
const tab = ref("details")
const load = ref<LoadSummary | null>(null)
const activity = ref<ActivityEvent[] | null>(null)
// Below 1366 px the rail overlays the form and opens from the header (brief 0013).
const overlayRail = useBelow(OVERLAY_PANELS_BELOW)
const railOpen = ref(false)
function onKey(event: KeyboardEvent) {
	// ⌘S / Ctrl+S saves; Esc closes the overlay rail, after any open menu or dialog.
	if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
		event.preventDefault()
		if (dirty.value) startSave()
		return
	}
	if (event.key === "Escape" && railOpen.value && !document.querySelector('[role="menu"], [role="dialog"]'))
		railOpen.value = false
}
// The browser asks before closing or reloading the tab with unsaved changes.
function onBeforeUnload(event: BeforeUnloadEvent) {
	if (dirty.value) event.preventDefault()
}
onMounted(() => {
	window.addEventListener("keydown", onKey)
	window.addEventListener("beforeunload", onBeforeUnload)
})
onBeforeUnmount(() => {
	window.removeEventListener("keydown", onKey)
	window.removeEventListener("beforeunload", onBeforeUnload)
})

const error = ref<ApiError | null>(null)
const dialogOpen = ref(false)
const toStatus = ref("")
const reason = ref("")
const flow = ref(createStatusChange(props.loadRef))

const needsReason = computed(
	() => !!load.value?.allowed_transitions.find((t) => t.status === toStatus.value)?.requires_reason,
)

const route = useRoute()
const router = useRouter()

async function fetchLoad(keepEdits = false) {
	error.value = null
	activity.value = null
	try {
		load.value = await get<LoadSummary>("vecto.api.load.get", { load: props.loadRef })
		resetDraft(load.value, keepEdits)
		get<ActivityEvent[]>("vecto.api.load.activity", { load: load.value.name })
			.then((events) => (activity.value = events))
			.catch(() => (activity.value = []))
		// Record Preview's Change Status lands here with ?action=change-status: open the dialog once.
		if (route.query.action === "change-status" && load.value.allowed_transitions.length) {
			router.replace({ query: {} })
			openDialog()
		}
	} catch (e) {
		error.value = e as ApiError
	}
}

// Cancel Load is a status change to a Cancelled-category status (ADR-0009), offered when one is allowed.
const cancelTo = computed(() => load.value?.allowed_transitions.find((t) => t.category === "Cancelled"))
const moreActions = computed(() => [
	{ label: __("Open in Desk"), icon: "lucide-external-link", onClick: openDesk },
	...(cancelTo.value
		? [
				{
					label: __("Cancel Load…"),
					icon: "lucide-ban",
					onClick: () => openDialog(cancelTo.value?.status),
				},
			]
		: []),
])

function openDialog(status?: string) {
	flow.value = createStatusChange(load.value?.name || props.loadRef)
	toStatus.value = status || load.value?.allowed_transitions[0]?.status || ""
	reason.value = ""
	dialogOpen.value = true
}

function closeDone() {
	dialogOpen.value = false
	fetchLoad(true) // a status change keeps unsaved edits (they're lost only if the load is now locked)
}

function openDesk() {
	if (load.value) window.location.href = `/app/load-order/${load.value.name}`
}

// --- editing (brief 0013 part 3) ---------------------------------------------------------------------------
const original = ref<Draft | null>(null)
const draft = ref<Draft | null>(null)
const titles = ref<Titles>({})
const save = ref(createLoadSave(props.loadRef))
const changes = computed(() =>
	original.value && draft.value ? changesBetween(original.value, draft.value) : {},
)
const dirty = computed(() => Object.keys(changes.value).length > 0)
const fieldErrors = computed(() => errorsByField(save.value.state.errors))
const otherErrors = computed(() => save.value.state.errors.filter((e) => !e.field).map((e) => e.message))

/** Start editing from a fresh load, keeping edits the user hasn't saved yet. */
function resetDraft(fresh: LoadSummary, keepEdits: boolean) {
	const pending =
		keepEdits && original.value && draft.value ? changesBetween(original.value, draft.value) : {}
	const kept = draft.value
	original.value = fresh.editable ? draftFrom(fresh) : null
	draft.value = fresh.editable ? draftFrom(fresh) : null
	if (draft.value && kept) {
		for (const [field, value] of Object.entries(pending)) {
			if (field === "stops") draft.value.stops = kept.stops
			else (draft.value.fields as Record<string, unknown>)[field] = value
		}
	}
	titles.value = {
		...Object.fromEntries(
			fresh.stops.map((s) => [`stop:${s.name}:location`, s.location_title || s.location]),
		),
		shipper: fresh.shipper_title || fresh.shipper,
		...(fresh.dispatcher ? { dispatcher: fresh.dispatcher_title || fresh.dispatcher } : {}),
		...(keepEdits ? titles.value : {}),
	}
}

function startSave() {
	if (!load.value || !dirty.value) return
	if (save.value.state.step === "idle") save.value.runPreview(changes.value, load.value.modified)
}

async function confirmSave() {
	if (!load.value) return
	await save.value.confirm(load.value.modified)
	if (save.value.state.step === "done") {
		const number = load.value.load_number
		await fetchLoad(false)
		save.value.reset()
		toast.success(__("Saved {0}", [number]))
	}
}

async function loadLatest() {
	await fetchLoad(true)
	save.value.reset()
}

// Labels and display values for the preview: titles, not IDs.
const LABELS: Record<string, string> = {
	shipper: __("Customer"),
	po_number: __("PO Number"),
	load_type: __("Load Type"),
	commodity: __("Commodity"),
	weight: __("Weight"),
	pieces: __("Pieces"),
	dispatcher: __("Dispatcher"),
	equipment_type: __("Equipment"),
	miles: __("Miles"),
	stop_type: __("Stop Type"),
	location: __("Location"),
	window_start: __("Window From"),
	window_end: __("Window To"),
	contact_name: __("Contact"),
	contact_phone: __("Contact Phone"),
	appointment_status: __("Appointment"),
	instructions: __("Instructions"),
}
const DIFF_TH =
	"h-row border-b border-vecto-line bg-vecto-surface px-2.5 py-0 text-left text-meta font-medium text-vecto-ink-muted"
const DIFF_TD = "h-row truncate border-b border-vecto-line px-2.5 py-0 [tr:last-child>&]:border-b-0"

const diffRows = computed(() => {
	const l = load.value
	const changesList: PreviewChange[] = save.value.state.preview?.preview?.changes ?? []
	if (!l) return []
	const stopNumber = (name: string | null) => {
		const i = draft.value?.stops.findIndex((s) => s.name === name) ?? -1
		return i >= 0 ? i + 1 : (l.stops.findIndex((s) => s.name === name) ?? 0) + 1
	}
	// A location's name: from the saved stops, or from the picker for a stop added or changed here.
	const locationTitle = (id: unknown) => {
		if (!id) return "—"
		const saved = l.stops.find((s) => s.location === id)?.location_title
		const picked = draft.value?.stops.find((s) => s.location === id)
		return saved || (picked && titles.value[`stop:${picked.key}:location`]) || String(id)
	}
	const show = (field: string, value: unknown) => {
		if (value === null || value === undefined || value === "") return "—"
		if (field === "location") return locationTitle(value)
		if (field === "window_start" || field === "window_end") return formatWindow(String(value), null)
		if (field === "shipper" || field === "dispatcher")
			return value === (l as unknown as Record<string, unknown>)[field]
				? String((l as unknown as Record<string, unknown>)[`${field}_title`] ?? value)
				: (titles.value[field] ?? String(value))
		return String(value)
	}
	return changesList.map((c) => {
		if (c.field === "added") return { label: __("Stop Added"), from: "—", to: locationTitle(c.to) }
		if (c.field === "removed")
			return {
				label: __("Stop {0} Removed", [stopNumber(c.name)]),
				from: locationTitle(c.from),
				to: "—",
			}
		if (c.field === "stop_order")
			return { label: __("Stop Order"), from: __("Previous order"), to: __("New order") }
		const label = LABELS[c.field] ?? c.field
		return {
			label: c.doctype === "Load Stop Detail" ? __("Stop {0} {1}", [stopNumber(c.name), label]) : label,
			from: show(c.field, c.from),
			to: show(c.field, c.to),
		}
	})
})

// --- leaving with unsaved changes (board 42) ----------------------------------------------------------------
function guard(to: RouteLocationNormalized) {
	if (!dirty.value) return true
	dialog.danger({
		title: __("Discard unsaved changes?"),
		message: __("Your changes to this load haven’t been saved. If you leave now they are lost."),
		confirmLabel: __("Discard Changes"),
		cancelLabel: __("Keep Editing"),
		onConfirm: () => {
			if (original.value) draft.value = JSON.parse(JSON.stringify(original.value))
			router.push(to.fullPath)
		},
	})
	return false
}
onBeforeRouteLeave((to) => guard(to))
onBeforeRouteUpdate((to, from) => (to.params.loadRef === from.params.loadRef ? true : guard(to)))

// Last, so everything it touches is declared.
watch(
	() => props.loadRef,
	(ref_) => {
		save.value = createLoadSave(ref_)
		fetchLoad(false)
	},
	{ immediate: true },
)
</script>
