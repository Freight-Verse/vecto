<template>
	<!-- Facility Form (brief 0035, canvas board 82): Location, Hours, Appointment Rules, Dock Notes and Contacts, Save
	     with a preview, and the rail with the map and the last 90 days. Sections and rail cards have stable IDs
	     (ADR-0010). -->
	<div class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell">
		<Teleport defer to="#page-crumb-extra">
			<span v-if="dirty" class="ml-1 flex items-center gap-1.25 text-label text-vecto-ink-muted">
				<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
				{{ __("Unsaved changes") }}
			</span>
		</Teleport>
		<Teleport defer to="#page-actions">
			<template v-if="facility">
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
					:aria-label="__('Facility Summary')"
					:tooltip="__('Facility Summary')"
					:aria-pressed="railOpen"
					@click="railOpen = !railOpen"
				/>
				<Button
					v-if="facility.editable"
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
		<div v-else-if="!facility" class="flex flex-col gap-3 p-4" aria-busy="true">
			<div class="h-40 animate-pulse rounded-4 bg-vecto-line" />
			<div class="h-48 animate-pulse rounded-4 bg-vecto-line" />
			<div class="h-24 animate-pulse rounded-4 bg-vecto-line" />
		</div>
		<div v-else class="flex min-h-0 flex-1 overflow-auto">
			<div class="flex min-w-0 flex-1 flex-col gap-3 px-4 py-3.5">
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
								[facility.location_name],
							)
						}}
					</span>
					<Button :label="__('Load Latest')" @click="loadLatest" />
				</div>
				<div
					v-if="errorList.length"
					role="alert"
					class="flex items-start gap-2.5 rounded-4 bg-vecto-danger-tint px-3 py-2.5 text-vecto-danger-ink"
				>
					<span class="lucide-circle-alert mt-px size-4 shrink-0" aria-hidden="true" />
					<div class="flex-1">
						<div class="font-semibold">{{ __("Fix these before saving") }}</div>
						<div v-for="(message, i) in errorList" :key="i">{{ message }}</div>
					</div>
				</div>

				<RecordFieldsSection
					id="vecto.facility.form.location"
					v-model:draft="draft"
					:title="__('Location')"
					grid="grid-cols-4"
					:fields="LOCATION_FIELDS"
					:record="record"
					:editable="facility.editable"
					:field-errors="fieldErrors"
				/>
				<FacilityHoursCard
					v-model:draft="draftHours"
					:hours="facility.hours"
					:time-zone="String(draft?.fields.time_zone ?? facility.time_zone ?? '')"
					:holiday-list="facility.holiday_list"
					:holidays="facility.holidays"
				/>
				<RecordFieldsSection
					id="vecto.facility.form.appointments"
					v-model:draft="draft"
					:title="__('Appointment Rules')"
					grid="grid-cols-3"
					:fields="RULE_FIELDS"
					:record="record"
					:editable="facility.editable"
					:field-errors="fieldErrors"
				/>
				<RecordFieldsSection
					id="vecto.facility.form.dock_notes"
					v-model:draft="draft"
					:title="__('Dock Notes for Drivers')"
					grid="grid-cols-1"
					:fields="NOTE_FIELDS"
					:record="record"
					:editable="facility.editable"
					:field-errors="fieldErrors"
				/>
				<EditableRows
					part="vecto.facility.form.contacts"
					:title="__('Contacts')"
					:add-label="__('Add Contact')"
					:empty="__('No contacts yet.')"
					:columns="CONTACT_COLUMNS"
					:rows="draft?.tables.contacts ?? null"
					:saved="facility.contacts"
					:row-errors="rowErrors('contacts')"
					@add="draft?.tables.contacts.push(newContact())"
					@remove="(i) => draft?.tables.contacts.splice(i, 1)"
				/>
			</div>
			<FacilityRail
				v-if="!overlayRail || railOpen"
				:facility="facility"
				:latitude="numberOrNull(draft ? draft.fields.latitude : facility.latitude)"
				:longitude="numberOrNull(draft ? draft.fields.longitude : facility.longitude)"
				:editable="!!draft"
				:overlay="overlayRail"
				@move="movePin"
			/>
		</div>

		<SavePreviewDialog
			:open="save.state.step === 'preview'"
			:title="__('Save {0}', [facility?.location_name || ''])"
			:rows="diffRows"
			:busy="save.state.busy"
			@back="save.reset()"
			@confirm="confirmSave"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter, type RouteLocationNormalized } from "vue-router"
import { Button, dialog, Dropdown, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import EditableRows, { type RowColumn } from "@/components/form/EditableRows.vue"
import RecordFieldsSection, { type RecordField } from "@/components/form/RecordFieldsSection.vue"
import SavePreviewDialog, { type DiffRow } from "@/components/form/SavePreviewDialog.vue"
import FacilityHoursCard from "@/components/facilities/FacilityHoursCard.vue"
import FacilityRail from "@/components/facilities/FacilityRail.vue"
import { ApiError, get } from "@/api"
import {
	createFacilitySave,
	facilityChanges,
	facilityDraft,
	newContact,
	type FacilityDraft,
} from "@/facilityEdit"
import { errorsByField, type PreviewChange } from "@/loadEdit"
import { hoursChanges } from "@/modules/facilities"
import { useRecordTitle } from "@/recordTitle"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import type { FacilityDetail, FacilityHours } from "@/types"
import { OVERLAY_PANELS_BELOW, useBelow } from "@/viewport"

const props = defineProps<{ facilityId: string }>()
const session = useSession()
const router = useRouter()

const LOCATION_FIELDS: RecordField[] = [
	{ key: "location_name", label: __("Location Name"), required: true },
	{
		key: "location_type",
		label: __("Location Type"),
		kind: "select",
		options: session.boot?.location_types ?? [],
	},
	{ key: "address_line_1", label: __("Address") },
	{ key: "city", label: __("City") },
	{ key: "state", label: __("State") },
	{ key: "zip_code", label: __("ZIP") },
	{ key: "time_zone", label: __("Time Zone"), help: __("IANA name, like America/Chicago") },
	{
		key: "shipper",
		label: __("Customer"),
		kind: "link",
		link: { doctype: "Shipper", titleField: "shipper_name" },
		titleKey: "customer",
	},
]
const RULE_FIELDS: RecordField[] = [
	{
		key: "delivery_appointments",
		label: __("Deliveries"),
		kind: "select",
		options: session.boot?.appointment_rules?.delivery ?? [],
	},
	{
		key: "pickup_appointments",
		label: __("Pickups"),
		kind: "select",
		options: session.boot?.appointment_rules?.pickup ?? [],
	},
	{
		key: "holiday_list",
		label: __("Holiday List"),
		kind: "link",
		link: { doctype: "Holiday List", titleField: "holiday_list_name" },
	},
	{ key: "booking_method", label: __("How to Book"), kind: "textarea", wide: true },
	{ key: "booking_notice_hours", label: __("Book At Least (Hours Ahead)"), kind: "number" },
	{
		key: "free_time_minutes",
		label: __("Free Time (Minutes)"),
		kind: "number",
		help: __("Then detention applies"),
	},
	{ key: "late_after_minutes", label: __("Rescheduled When Late By (Minutes)"), kind: "number" },
]
const NOTE_FIELDS: RecordField[] = [
	{
		key: "dock_notes",
		label: __("Notes"),
		kind: "textarea",
		help: __("For drivers: check-in, docks, parking, safety gear, lumpers."),
	},
]
const CONTACT_COLUMNS: RowColumn[] = [
	{ key: "contact_name", label: __("Name"), width: "26%", required: true, strong: true },
	{ key: "role", label: __("Role"), width: "22%" },
	{ key: "phone", label: __("Phone"), width: "22%", type: "tel" },
	{ key: "email", label: __("Email"), width: "30%", type: "email" },
]

const facility = ref<FacilityDetail | null>(null)
useRecordTitle(
	computed(() => facility.value?.location_name),
	() => router.currentRoute.value.path,
)
const error = ref<ApiError | null>(null)
const overlayRail = useBelow(OVERLAY_PANELS_BELOW)
const railOpen = ref(false)
// What the read-only fields show, with link titles under `<key>_title`.
const record = computed<Record<string, unknown>>(() =>
	facility.value ? { ...facility.value, shipper: facility.value.customer } : {},
)

let reads = 0
async function fetchFacility(keepEdits = false) {
	const mine = ++reads
	const id = props.facilityId
	error.value = null
	try {
		const fresh = await get<FacilityDetail>("vecto.api.facility.get", { facility_id: id })
		if (mine !== reads || id !== props.facilityId) return // another facility, or a newer read
		resetDraft(fresh, keepEdits)
		facility.value = fresh
	} catch (e) {
		if (mine === reads && id === props.facilityId) error.value = e as ApiError
	}
}

const moreActions = computed(() => [
	{
		label: __("Open in Desk"),
		icon: "lucide-external-link",
		onClick: () => facility.value && (window.location.href = `/app/tms-location/${facility.value.name}`),
	},
])

// --- editing -----------------------------------------------------------------------------------------------
const original = ref<FacilityDraft | null>(null)
const draft = ref<FacilityDraft | null>(null)
const draftHours = computed<FacilityHours[] | null>({
	get: () => draft.value?.hours ?? null,
	set: (rows) => draft.value && rows && (draft.value.hours = rows),
})
const save = ref(createFacilitySave(props.facilityId))
const changes = computed(() =>
	original.value && draft.value ? facilityChanges(original.value, draft.value) : {},
)
const dirty = computed(() => Object.keys(changes.value).length > 0)
const fieldErrors = computed(() => errorsByField(save.value.state.errors))
const errorList = computed(() => save.value.state.errors.map((e) => e.message))

function rowErrors(table: string): Record<number, string> {
	const out: Record<number, string> = {}
	for (const [path, message] of Object.entries(fieldErrors.value)) {
		const [t, row] = path.split(".")
		if (t === table && row) out[Number(row)] = message
	}
	return out
}

function resetDraft(fresh: FacilityDetail, keepEdits: boolean) {
	const pending =
		keepEdits && original.value && draft.value ? facilityChanges(original.value, draft.value) : {}
	const kept = draft.value
	original.value = fresh.editable ? facilityDraft(fresh) : null
	draft.value = fresh.editable ? facilityDraft(fresh) : null
	if (draft.value && kept) {
		for (const [field, value] of Object.entries(pending)) {
			if (field === "contacts") draft.value.tables.contacts = kept.tables.contacts
			else if (field === "hours") draft.value.hours = kept.hours
			else draft.value.fields[field] = value
		}
	}
}

const numberOrNull = (v: unknown) => (v === null || v === undefined || v === "" ? null : Number(v))
function movePin(latitude: number, longitude: number) {
	if (!draft.value) return
	draft.value.fields.latitude = latitude
	draft.value.fields.longitude = longitude
}

function startSave() {
	if (!facility.value || !dirty.value) return
	if (save.value.state.step === "idle") save.value.runPreview(changes.value, facility.value.modified)
}

async function confirmSave() {
	if (!facility.value) return
	await save.value.confirm(facility.value.modified)
	if (save.value.state.step === "done") {
		const name = draft.value?.fields.location_name || facility.value.location_name
		await fetchFacility(false)
		save.value.reset()
		toast.success(__("Saved {0}", [String(name)]))
	}
}

async function loadLatest() {
	await fetchFacility(true)
	save.value.reset()
}

const LABELS: Record<string, string> = Object.fromEntries(
	[...LOCATION_FIELDS, ...RULE_FIELDS, { key: "dock_notes", label: __("Dock Notes for Drivers") }]
		.map((f) => [f.key, f.label])
		.concat([
			["latitude", __("Latitude")],
			["longitude", __("Longitude")],
			["contact_name", __("Name")],
			["role", __("Role")],
			["phone", __("Phone")],
			["email", __("Email")],
		]),
)
// Hours show per day and kind from the draft; the server's rows for them would read as row IDs.
const diffRows = computed<DiffRow[]>(() => {
	const list: PreviewChange[] = save.value.state.preview?.preview?.changes ?? []
	const show = (v: unknown) => (v === null || v === undefined || v === "" ? "—" : String(v))
	const rows: DiffRow[] = []
	for (const c of list) {
		if (c.doctype === "TMS Location Hours Detail") continue
		const contact = c.doctype === "TMS Location Contact Detail"
		if (c.field === "added") rows.push({ label: __("Contact Added"), from: "—", to: show(c.to) })
		else if (c.field === "removed")
			rows.push({ label: __("Contact Removed"), from: show(c.from), to: "—" })
		else {
			const label = LABELS[c.field] ?? c.field
			rows.push({
				label: contact ? `${__("Contact")} · ${label}` : label,
				from: show(c.from),
				to: show(c.to),
			})
		}
	}
	if (original.value && draft.value) rows.push(...hoursChanges(original.value.hours, draft.value.hours))
	return rows
})

// --- leaving with unsaved changes, keyboard ------------------------------------------------------------------
function guard(to: RouteLocationNormalized) {
	if (!dirty.value) return true
	dialog.danger({
		title: __("Discard unsaved changes?"),
		message: __("Your changes to this facility haven’t been saved. If you leave now they are lost."),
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
onBeforeRouteUpdate((to, from) => (to.params.facilityId === from.params.facilityId ? true : guard(to)))

function onKey(event: KeyboardEvent) {
	if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
		event.preventDefault()
		if (dirty.value) startSave()
		return
	}
	if (event.key === "Escape" && railOpen.value && !document.querySelector('[role="menu"], [role="dialog"]'))
		railOpen.value = false
}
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

watch(
	() => props.facilityId,
	(id) => {
		save.value = createFacilitySave(id)
		facility.value = null
		fetchFacility(false)
	},
	{ immediate: true },
)
</script>
