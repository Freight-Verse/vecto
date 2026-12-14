<template>
	<!-- Load Form (brief 0013, canvas boards 11 and 23): header actions, tabs, and the right rail. -->
	<div class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell">
		<Teleport defer to="#page-crumb-extra">
			<StatusBadge v-if="load" :status="load.status" />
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
				<Button variant="solid" :label="__('Save')" :tooltip="__('Save (⌘S)')" disabled />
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
					<TabPanel value="details" class="flex flex-col gap-3">
						<LoadDetails :load="load" />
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
import { useRoute, useRouter } from "vue-router"
import { Button, Dialog, Dropdown, TabList, TabPanel, Tabs, TabTrigger } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import StatusBadge from "@/components/StatusBadge.vue"
import LoadDetails from "@/components/loads/LoadDetails.vue"
import LoadRail from "@/components/loads/LoadRail.vue"
import LoadTenderTab from "@/components/loads/LoadTenderTab.vue"
import { ApiError, get } from "@/api"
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
	// Esc closes the overlay rail, after any open menu or dialog.
	if (event.key === "Escape" && railOpen.value && !document.querySelector('[role="menu"], [role="dialog"]'))
		railOpen.value = false
}
onMounted(() => window.addEventListener("keydown", onKey))
onBeforeUnmount(() => window.removeEventListener("keydown", onKey))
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

async function fetchLoad() {
	error.value = null
	activity.value = null
	try {
		load.value = await get<LoadSummary>("vecto.api.load.get", { load: props.loadRef })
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
	fetchLoad()
}

function openDesk() {
	if (load.value) window.location.href = `/app/load-order/${load.value.name}`
}

watch(() => props.loadRef, fetchLoad, { immediate: true })
</script>
