<template>
	<!-- Load Form (brief 0013, canvas boards 11 and 23): header actions, tabs, and the right rail. -->
	<div class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell">
		<Teleport defer to="#page-crumb-extra">
			<StatusBadge v-if="load" :status="load.status" />
			<MissingSummary v-if="load?.missing" :missing="load.missing" @fix="goFix" />
			<span v-if="dirty" class="ml-1 flex items-center gap-1.25 text-label text-vecto-ink-muted">
				<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
				{{ __("Unsaved changes") }}
			</span>
		</Teleport>
		<Teleport defer to="#page-actions">
			<template v-if="load">
				<Button v-if="load.can_tender" :label="__('Assign Carrier')" @click="tab = 'tender'" />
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
					<RecordChangedNotice
						v-if="changed"
						:by="changed.by"
						:time="changed.time"
						:summary="changed.summary"
						:edits="editCount"
						@see="seeChanges"
						@reload="askReload"
					/>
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
					<!-- The customer's credit (brief 0021): warn only. -->
					<div
						v-if="creditWarning"
						role="status"
						class="flex items-center gap-2.5 rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
					>
						<span class="flex-1">{{ creditWarning }}</span>
						<Button
							:label="__('Review Credit')"
							:route="{ name: 'customer', params: { customerId: load.shipper, tab: 'credit' } }"
						/>
					</div>
					<TabPanel value="details" class="flex flex-col gap-3 [&[hidden]]:hidden">
						<LoadDetails
							v-model:draft="draft"
							v-model:titles="titles"
							:load="load"
							:field-errors="fieldErrors"
							:other-errors="otherErrors"
							@record-time="openStopTime"
						/>
					</TabPanel>
					<!-- Kept mounted: a driver, vehicle or trailer picked but not dispatched survives a switch to another tab. -->
					<TabPanel
						value="tender"
						force-mount
						:class="['flex flex-col gap-3', tab !== 'tender' && 'hidden']"
					>
						<LoadTenderTab
							:load="load"
							@changed="fetchLoad(true)"
							@dirty="dispatchDirty = $event"
						/>
					</TabPanel>
					<TabPanel value="tracking" class="flex flex-col gap-3 [&[hidden]]:hidden">
						<LoadTrackingTab :load="load" />
					</TabPanel>
					<TabPanel value="billing" class="flex flex-col gap-3 [&[hidden]]:hidden">
						<LoadBillingTab :load="load" @changed="fetchLoad(true)" @mark-pod="podOpen = true" />
					</TabPanel>
				</div>
				<LoadRail
					v-if="!overlayRail || railOpen"
					:load="load"
					:activity="activity"
					:is-new="liveActivity.isNew"
					:fresh="liveActivity.fresh.value"
					:overlay="overlayRail"
					@seen="liveActivity.markSeen"
					@open-tenders="tab = 'tender'"
					@commented="refreshActivity"
				/>
			</div>
		</Tabs>

		<SavePreviewDialog
			:open="save.state.step === 'preview'"
			:title="__('Save {0}', [load?.load_number || ''])"
			:rows="diffRows"
			:warnings="(save.state.preview?.warnings ?? []).map((w) => w.message)"
			:busy="save.state.busy"
			@back="save.reset()"
			@confirm="confirmSave"
		/>

		<!-- What's missing (brief 0032): a stop's actual time, entered in the facility's local time. -->
		<WritePreviewDialog
			v-if="load && timedStop"
			v-model:open="stopTime.open"
			method="vecto.api.load.record_stop_time"
			:args="stopTimeArgs"
			:title="
				__('Record Actual Time for Stop {0} ({1})', [timedStop.sequence, __(timedStop.stop_type)])
			"
			:subtitle="
				__('{0} · local time ({1})', [
					timedStop.location_title || timedStop.location,
					timedStop.time_zone_abbr || timedStop.time_zone || '',
				])
			"
			:confirm-label="__('Record Actual Time')"
			:disabled="!stopTimeArgs.actual && !stopTimeArgs.departure"
			:label="stopTimeLabel"
			:show="stopTimeShow"
			@done="onStopTimeDone"
		>
			<!-- Arrival and departure give the facility's wait time (brief 0035); either can come first. -->
			<div class="grid grid-cols-2 gap-3">
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Actual Arrival") }}</span>
					<DateTimePicker
						:model-value="stopTime.actual"
						:placeholder="__('When it arrived')"
						@update:model-value="(v: string) => (stopTime.actual = v || '')"
					/>
				</label>
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Actual Departure") }}</span>
					<DateTimePicker
						:model-value="stopTime.departure"
						:placeholder="__('When it left')"
						@update:model-value="(v: string) => (stopTime.departure = v || '')"
					/>
				</label>
			</div>
		</WritePreviewDialog>

		<!-- What's missing (brief 0032): the POD fix, preview then Confirm. -->
		<WritePreviewDialog
			v-if="load"
			v-model:open="podOpen"
			method="vecto.api.load.mark_pod_received"
			:args="podArgs"
			:title="__('Mark POD Received for {0}', [load.load_number])"
			:subtitle="
				__(
					'Records that the proof of delivery is in. Documents will set this when a POD is attached.',
				)
			"
			:confirm-label="__('Mark POD Received')"
			:label="podLabel"
			:show="podShow"
			@done="onPodDone"
		/>

		<ChangeStatusDialog
			v-if="load"
			v-model:open="dialogOpen"
			:load="load"
			:initial-status="initialStatus"
			:preview="statusPreview"
			@done="onStatusDone"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue"
import {
	onBeforeRouteLeave,
	onBeforeRouteUpdate,
	useRoute,
	useRouter,
	type RouteLocationNormalized,
} from "vue-router"
import {
	Button,
	DateTimePicker,
	dialog,
	Dropdown,
	TabList,
	TabPanel,
	Tabs,
	TabTrigger,
	toast,
} from "frappe-ui"
import SavePreviewDialog from "@/components/form/SavePreviewDialog.vue"
import RecordChangedNotice from "@/components/record/RecordChangedNotice.vue"
import ErrorState from "@/components/ErrorState.vue"
import StatusBadge from "@/components/StatusBadge.vue"
import ChangeStatusDialog from "@/components/loads/ChangeStatusDialog.vue"
import LoadDetails from "@/components/loads/LoadDetails.vue"
import LoadRail from "@/components/loads/LoadRail.vue"
import LoadBillingTab from "@/components/loads/LoadBillingTab.vue"
import LoadTenderTab from "@/components/loads/LoadTenderTab.vue"
import LoadTrackingTab from "@/components/loads/LoadTrackingTab.vue"
import MissingSummary from "@/components/loads/MissingSummary.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { dispatchMove, fixSection, type MissingAction, type MissingItem } from "@/loadMissing"
import { ApiError, get } from "@/api"
import {
	changesBetween,
	changedStopTimes,
	createLoadSave,
	draftFrom,
	errorsByField,
	loadNumberRef,
	withEdits,
	type Draft,
	type PreviewChange,
	type Titles,
} from "@/loadEdit"
import { formatWindow } from "@/list/format"
import { creditWarningText } from "@/modules/customers"
import { __ } from "@/translate"
import { useUnsaved } from "@/unsaved"
import type { ActivityEvent, LoadSummary, TransitionResult } from "@/types"
import { OVERLAY_PANELS_BELOW, useBelow } from "@/viewport"
import { useLive, type Change } from "@/realtime"
import { useLiveActivity } from "@/record/liveActivity"
import { useSession } from "@/stores/session"

const props = defineProps<{ loadRef: string; tab?: string }>()
// Only built tabs show (brief 0013): Documents comes with its epic; Billing came with brief 0020, Tracking with 0042.
const TABS = [
	{ value: "details", label: __("Details") },
	{ value: "tender", label: __("Tender and Dispatch") },
	{ value: "tracking", label: __("Tracking") },
	{ value: "billing", label: __("Billing") },
]
// The open tab follows the URL (/loads/L-00042/billing) and switching tabs updates it; Details has no suffix.
const tabFromUrl = (value?: string) => (TABS.some((t) => t.value === value) ? value! : "details")
const tab = ref(tabFromUrl(props.tab))
const load = ref<LoadSummary | null>(null)
// A driver, vehicle or trailer picked on the Tender & Dispatch tab and not dispatched: leaving asks first.
const dispatchDirty = ref(false)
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
	if (dirty.value || dispatchDirty.value) event.preventDefault()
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
const initialStatus = ref<string | null>(null)
const statusPreview = ref(false)

const route = useRoute()
const router = useRouter()

// The load number fetchLoad put in the address in place of an ID; that route change needs no new fetch.
let renamedTo: string | null = null
// A response that arrives after the user left the page or a newer fetch started (another load) is ignored: it must
// not show the old load or move the address back to it. Replacing an ID with the load number starts no fetch, so the
// same load's activity still lands.
let left = false
let latest = 0
onBeforeUnmount(() => (left = true))

// quiet: someone else changed the load (brief 0031). The page stays as it is while it reads, and a failure leaves it.
async function fetchLoad(keepEdits = false, quiet = false) {
	const requested = props.loadRef
	const fetchId = ++latest
	const current = () => !left && fetchId === latest
	if (!quiet) {
		error.value = null
		activity.value = null
	}
	try {
		// The activity is read first: whatever it lists is in the load read after it, so the notice can't miss a change
		// saved between the two reads (it may at worst name one the load already has).
		const events = await get<ActivityEvent[]>("vecto.api.load.activity", { load: requested }).catch(
			() => null,
		)
		if (!current()) return
		const fetched = await get<LoadSummary>("vecto.api.load.get", { load: requested })
		if (!current()) return
		// The user started working while a background read was going: their work wins. Edits make the page outdated
		// (only the activity updates); a dialog or a save preview holds the change until it closes.
		if (quiet && (dirty.value || working())) {
			if (dirty.value && events)
				activity.value = events // only the activity: the notice names the change
			else if (!dirty.value) live.notify()
			return
		}
		if (load.value?.name !== fetched.name) liveActivity.reset()
		load.value = fetched
		resetDraft(load.value, keepEdits)
		activity.value = events ?? []
		if (events) liveActivity.applied(events) // what the load on screen includes
		// Record Preview's Change Status lands here with ?action=change-status: open the dialog once.
		const changeStatus =
			route.query.action === "change-status" && load.value.allowed_transitions.length > 0
		// Opened by ID (a notification, a Desk link): show the load number in the address and the breadcrumb.
		const number = loadNumberRef(requested, load.value)
		if (changeStatus || number) {
			// One replace for both, so neither undoes the other; the new address needs no second fetch.
			renamedTo = number
			const query = changeStatus ? {} : route.query
			router.replace({
				name: "load",
				params: { loadRef: number ?? requested, tab: props.tab },
				query,
			})
		}
		if (changeStatus) openDialog()
		// The Load Preview's Missing list lands here with ?fix=<action> (brief 0032): go to it once.
		const fix = route.query.fix as MissingAction | undefined
		if (fix && !changeStatus) {
			router.replace({ query: { ...route.query, fix: undefined, stop: undefined } })
			const stop = route.query.stop
			const item = load.value.missing?.items.find(
				(i) => i.fix.action === fix && (!stop || i.fix.stop === stop),
			)
			if (item) goFix(item)
		}
	} catch (e) {
		if (current() && !quiet) error.value = e as ApiError
	}
}

// --- changes by someone else (brief 0031 decisions 4 and 8) ------------------------------------------------------
// The page watches its load. With no unsaved edits it reads the load and its activity again; with unsaved edits only
// the activity, and the notice says who changed what (board 192; saving still refuses the stale load). While the
// status dialog or a save preview is open it waits. A change whose `modified` is what the page shows is its own save,
// already read. New activity by others is marked until seen (board 193).
const session = useSession()
const liveActivity = useLiveActivity(activity, () => session.boot?.user ?? "")
const working = () => dialogOpen.value || podOpen.value || stopTime.open || save.value.state.step !== "idle"
const live = useLive(
	() => {
		if (dirty.value) refreshActivity()
		else fetchLoad(false, true)
	},
	() =>
		load.value && {
			doc: { doctype: "Load Order", name: load.value.name },
			busy: working,
			filter: (change: Change) =>
				!(change.event === "doc_update" && change.modified === load.value?.modified),
		},
)

// Cancel Load is a status change to a Cancelled-category status (ADR-0009), offered when one is allowed.
const creditWarning = computed(() => {
	const text = creditWarningText(load.value?.customer_credit ?? null)
	return text ? `${load.value?.shipper_title}: ${text}` : ""
})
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

function refreshActivity() {
	if (!load.value) return
	const name = load.value.name
	get<ActivityEvent[]>("vecto.api.load.activity", { load: load.value.name })
		.then((events) => load.value?.name === name && (activity.value = events))
		.catch(() => {})
}

function openDialog(status?: string, preview = false) {
	initialStatus.value = status ?? null
	statusPreview.value = preview
	dialogOpen.value = true
}

function onStatusDone(result: TransitionResult) {
	toast.success(__("{0} moved to {1}", [load.value?.load_number || "", __(result.to_status)]))
	fetchLoad(true) // a status change keeps unsaved edits (they're lost only if the load is now locked)
}

// --- what's missing (brief 0032, board 200) ------------------------------------------------------------------
// Each fix opens its tab and puts the focus on the first control of the section that fixes it. A carrier fix opens
// the carrier (leaving with unsaved edits asks first); proof of delivery opens Mark POD Received, preview first.
async function goFix(item: MissingItem) {
	const l = load.value
	if (!l) return
	if (item.fix.action === "carrier" && item.fix.carrier) {
		router.push({ name: "carrier", params: { carrierId: item.fix.carrier } })
		return
	}
	if (item.fix.action === "pod") {
		podOpen.value = true
		return
	}
	if (item.fix.action === "stop_time" && item.fix.stop) {
		openStopTime(item.fix.stop)
		return
	}
	// Not dispatched (#241): Change Status at Dispatched, at its preview; saving the Dispatch section can't clear it.
	const dispatched = item.fix.action === "dispatch" ? dispatchMove(l.allowed_transitions) : null
	if (dispatched) {
		openDialog(dispatched, true)
		return
	}
	tab.value = item.fix.tab
	const id = fixSection(item.fix)
	if (!id) return
	// The tab's panel shows a few frames after the switch; until then its controls can't take the focus.
	let section: HTMLElement | null = null
	for (let frame = 0; frame < 30 && !section; frame++) {
		await new Promise((resolve) => requestAnimationFrame(resolve))
		const found = document.querySelector<HTMLElement>(`[aria-labelledby="${id}"]`)
		if (found && !found.closest("[hidden]")) section = found
	}
	if (!section) return
	section.scrollIntoView({ block: "nearest" })
	section.querySelector<HTMLElement>("input:not([disabled]), button:not([disabled])")?.focus()
}

// Record Actual Time: the stop's local date and time, preview, then Confirm.
// `stored`: the stop's times when the dialog opened; only changed times are sent, so an unchanged arrival (say, in
// the repeated daylight-saving hour) is never read again.
const stopTime = reactive({
	open: false,
	stop: "",
	actual: "",
	departure: "",
	stored: { actual: "", departure: "" },
})
const timedStop = computed(() => load.value?.stops.find((s) => s.name === stopTime.stop))
const stopTimeArgs = computed(() => ({
	load: load.value?.name,
	modified: load.value?.modified,
	stop: stopTime.stop,
	...changedStopTimes(stopTime, stopTime.stored),
}))
const stopTimeLabel = (field: string) =>
	field === "actual_departure" ? __("Actual Departure") : __("Actual Arrival")
const stopTimeShow = (_field: string, value: unknown) =>
	value ? formatWindow(String(value), null, timedStop.value?.time_zone_abbr) : "—"
/** Open Record Actual Time on a stop, starting from what it already has (a departure after the arrival). */
function openStopTime(stop: string) {
	const row = load.value?.stops.find((s) => s.name === stop)
	stopTime.stop = stop
	stopTime.actual = row?.actual_datetime || ""
	stopTime.departure = row?.actual_departure || ""
	stopTime.stored = { actual: stopTime.actual, departure: stopTime.departure }
	stopTime.open = true
}
function onStopTimeDone() {
	toast.success(__("{0}: actual time recorded", [load.value?.load_number || ""]))
	fetchLoad(true)
}

const podOpen = ref(false)
const podArgs = computed(() => ({ load: load.value?.name, modified: load.value?.modified, received: true }))
const podLabel = () => __("POD Received")
const podShow = (_field: string, value: unknown) => (value ? __("Yes") : __("No"))
function onPodDone() {
	toast.success(__("{0}: POD received", [load.value?.load_number || ""]))
	fetchLoad(true)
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
// Brief 0039 (board 213a): "Vecto was updated" says a reload would discard these.
useUnsaved(() =>
	load.value
		? { label: __("Load {0}", [load.value.load_number]), count: Object.keys(changes.value).length }
		: null,
)
const fieldErrors = computed(() => errorsByField(save.value.state.errors))
const otherErrors = computed(() => save.value.state.errors.filter((e) => !e.field).map((e) => e.message))

/** Start editing from a fresh load, keeping edits the user hasn't saved yet. */
// Set while the page rereads its load after a save: what was submitted, the baseline for edits typed since.
let savedFrom: Draft | null = null
function resetDraft(fresh: LoadSummary, keepEdits: boolean) {
	const before = keepEdits ? (savedFrom ?? original.value) : null
	savedFrom = null
	const kept = keepEdits ? draft.value : null
	original.value = fresh.editable ? draftFrom(fresh) : null
	draft.value = fresh.editable ? withEdits(before, kept, draftFrom(fresh)) : null
	titles.value = {
		...Object.fromEntries(
			fresh.stops.map((s) => [`stop:${s.name}:location`, s.location_title || s.location]),
		),
		shipper: fresh.shipper_title || fresh.shipper,
		...(fresh.dispatcher ? { dispatcher: fresh.dispatcher_title || fresh.dispatcher } : {}),
		...(keepEdits ? keptTitles(titles.value) : {}),
	}
}

// Titles remembered for links this user picked: kept only where the draft still holds their pick (the value differs
// from the fresh load's). A link someone else changed shows the server's title, not the old one.
function keptTitles(old: Titles): Titles {
	const valueOf = (d: Draft | null, key: string) => {
		const stop = key.match(/^stop:(.+):location$/)?.[1]
		if (stop) return d?.stops.find((s) => s.key === stop || s.name === stop)?.location ?? null
		return (d?.fields as Record<string, unknown> | undefined)?.[key] ?? null
	}
	return Object.fromEntries(
		Object.entries(old).filter(([key]) => valueOf(draft.value, key) !== valueOf(original.value, key)),
	)
}

// The draft the save preview was made from: after the save, edits typed since are the changes from it.
let submitted: Draft | null = null
function startSave() {
	if (!load.value || !dirty.value) return
	if (save.value.state.step !== "idle" || save.value.state.busy) return // one snapshot per preview request
	submitted = draft.value ? (JSON.parse(JSON.stringify(draft.value)) as Draft) : null
	save.value.runPreview(changes.value, load.value.modified)
}

async function confirmSave() {
	if (!load.value) return
	await save.value.confirm(load.value.modified)
	if (save.value.state.step === "done") {
		const number = load.value.load_number
		// Keeping edits: what was saved now matches the fresh load, so only edits typed while the preview was open stay
		// unsaved instead of being dropped.
		savedFrom = submitted // kept until a fresh load is applied (resetDraft clears it), even if this read fails
		await fetchLoad(true)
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

// The notice shows while the user has unsaved edits and the load on screen misses someone else's change. Once the
// edits are gone (saved or undone) the page reads the load, as it would have without them.
const changed = computed(() => (dirty.value ? liveActivity.notice(load.value?.status) : null))
const editCount = computed(() => Object.keys(changes.value).length)
watch(dirty, (now) => {
	if (!now && liveActivity.missing.value.length) live.notify()
})

function seeChanges() {
	const c = changed.value
	if (c) toast.info(c.time ? __("{0}, {1}: {2}", [c.by, c.time, c.summary]) : `${c.by}: ${c.summary}`)
}

// Reload asks first (board 192a): it discards the user's edits.
function askReload() {
	const c = changed.value
	if (!c || !load.value) return
	const fields = Object.keys(changes.value).map((f) => LABELS[f] ?? f)
	const number = load.value.load_number
	dialog.danger({
		title: __("Reload and discard your edits?"),
		message:
			fields.length === 1
				? __(
						"{0} changed this load at {1} ({2}). Reloading shows their version; your unsaved edit ({3}) is lost.",
						[c.by, c.time, c.summary, fields[0]],
					)
				: __(
						"{0} changed this load at {1} ({2}). Reloading shows their version; your {3} unsaved edits ({4}) are lost.",
						[c.by, c.time, c.summary, fields.length, fields.join(", ")],
					),
		confirmLabel: __("Discard and Reload"),
		cancelLabel: __("Keep Editing"),
		onConfirm: async () => {
			await fetchLoad(false)
			toast.success(__("Reloaded · {0} shows {1}’s changes", [number, c.by]))
		},
	})
}

// --- leaving with unsaved changes (board 42) ----------------------------------------------------------------
function guard(to: RouteLocationNormalized) {
	if (!dirty.value && !dispatchDirty.value) return true
	dialog.danger({
		title: __("Discard unsaved changes?"),
		message: __("Your changes to this load haven’t been saved. If you leave now they are lost."),
		confirmLabel: __("Discard Changes"),
		cancelLabel: __("Keep Editing"),
		onConfirm: () => {
			if (original.value) draft.value = JSON.parse(JSON.stringify(original.value))
			dispatchDirty.value = false // the tab's picks go with the page
			router.push(to.fullPath)
		},
	})
	return false
}
onBeforeRouteLeave((to) => guard(to))
onBeforeRouteUpdate((to, from) => (to.params.loadRef === from.params.loadRef ? true : guard(to)))

watch(
	() => props.tab,
	(value) => (tab.value = tabFromUrl(value)),
)
watch(
	tab,
	(value) => {
		const wanted = value === "details" ? undefined : value
		if ((props.tab || undefined) !== wanted)
			router.replace({
				name: "load",
				params: { loadRef: props.loadRef, tab: wanted },
				query: route.query,
			})
	},
	{ immediate: true }, // an unknown /loads/L-1/whatever settles on Details
)

// Last, so everything it touches is declared.
watch(
	() => props.loadRef,
	(ref_) => {
		save.value = createLoadSave(ref_)
		if (ref_ === renamedTo) renamedTo = null
		else {
			// Another load: nothing of the one on screen stays usable while it reads, or after it fails to.
			if (load.value && ref_ !== load.value.name && ref_ !== load.value.load_number) {
				load.value = null
				dispatchDirty.value = false
				original.value = null
				draft.value = null
				activity.value = null
				dialogOpen.value = false
				podOpen.value = false
				stopTime.open = false
			}
			fetchLoad(false)
		}
	},
	{ immediate: true },
)
</script>
