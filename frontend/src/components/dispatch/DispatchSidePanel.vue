<template>
	<!-- The Dispatch Board's side panel (brief 0036, board 43): Carriers (truck posts matched to open loads, entered
	     by hand) and Own Fleet (company drivers, their vehicle and the day's trip; Plan Trip). -->
	<aside
		:aria-label="__('Carriers and Own Fleet')"
		class="flex w-[19rem] shrink-0 flex-col border-l border-vecto-line bg-vecto-raised"
		data-part="vecto.dispatch.side"
	>
		<div class="border-b border-vecto-line p-2">
			<TabButtons v-model="tab" :options="tabs" fluid :aria-label="__('Side Panel')" />
		</div>

		<!-- Carriers: truck posts -->
		<div v-if="tab === 'carriers'" class="flex min-h-0 flex-1 flex-col" data-part="vecto.dispatch.posts">
			<div class="flex items-start gap-2 px-3 py-2.5">
				<p class="flex-1 text-meta text-vecto-ink-muted">
					{{ __("Trucks carriers posted today, matched to your open loads.") }}
				</p>
				<Button v-if="posts?.can_post" :label="__('Add Post')" @click="postOpen = true" />
			</div>
			<ErrorState v-if="postsError" :error="postsError" />
			<div v-else-if="!posts" class="flex flex-col gap-2 px-2">
				<div v-for="n in 3" :key="n" class="h-20 animate-pulse rounded-4 bg-vecto-surface" />
			</div>
			<p v-else-if="!posts.items.length" class="px-3 py-8 text-center text-meta text-vecto-ink-muted">
				{{
					posts.can_post
						? __(
								"No trucks posted for this day. Add a post when a carrier calls or emails a free truck.",
							)
						: __("No trucks posted for this day.")
				}}
			</p>
			<ul v-else class="flex min-h-0 flex-1 flex-col gap-2 overflow-auto px-2 pb-2">
				<li
					v-for="post in posts.items"
					:key="post.capacity"
					class="flex flex-col gap-0.5 rounded-4 border border-vecto-line px-2.5 py-2"
				>
					<div class="flex items-center gap-2">
						<RouterLink
							:to="{ name: 'carrier', params: { carrierId: post.carrier } }"
							class="min-w-0 flex-1 truncate font-semibold hover:underline"
							>{{ post.carrier_title }}</RouterLink
						>
						<ToneBadge
							v-if="post.compliance"
							:label="COMPLIANCE[post.compliance].label"
							:tone="COMPLIANCE[post.compliance].tone"
						/>
					</div>
					<div class="text-vecto-ink-secondary">{{ postPlace(post) }}</div>
					<div class="text-meta text-vecto-ink-muted">
						{{ postFacts(post, pickupText(post.free_from)) }}
					</div>
					<div
						v-if="post.notes"
						class="truncate text-meta text-vecto-ink-muted"
						:title="post.notes"
					>
						{{ post.notes }}
					</div>
					<ul v-if="post.fits.length || post.near.length" class="mt-1 flex flex-col gap-1">
						<li
							v-for="m in [
								...post.fits.map((f) => ({ ...f, fit: true })),
								...post.near.map((n) => ({ ...n, fit: false })),
							]"
							:key="m.load"
							class="flex items-center gap-2"
						>
							<span class="min-w-0 flex-1 truncate text-meta">
								{{
									m.fit
										? __("Fits {0} · {1}", [m.load_number, money(m.offer, m.currency)])
										: __("Near {0} · {1}", [m.load_number, money(m.offer, m.currency)])
								}}
							</span>
							<Button
								v-if="canTender"
								:label="__('Offer {0}', [m.load_number])"
								@click="
									emit(
										'offer',
										{ load: m.load, load_number: m.load_number, currency: m.currency },
										{
											carrier: post.carrier,
											carrier_title: post.carrier_title,
											compliance: post.compliance ?? 'compliant',
											compliance_reasons: post.compliance_reasons,
										},
										m.offer,
									)
								"
							/>
						</li>
					</ul>
					<div class="mt-1 flex justify-end">
						<Button
							v-if="posts.can_post"
							variant="ghost"
							:label="__('Close Post')"
							@click="openClose(post)"
						/>
					</div>
				</li>
			</ul>
		</div>

		<!-- Own Fleet -->
		<div v-else class="flex min-h-0 flex-1 flex-col" data-part="vecto.dispatch.fleet">
			<p class="px-3 py-2.5 text-meta text-vecto-ink-muted">
				{{ __("Company drivers, their vehicle and the day's trip.") }}
			</p>
			<ErrorState v-if="fleetError" :error="fleetError" />
			<div v-else-if="!fleet" class="flex flex-col gap-2 px-2">
				<div v-for="n in 3" :key="n" class="h-14 animate-pulse rounded-4 bg-vecto-surface" />
			</div>
			<p v-else-if="!fleet.drivers.length" class="px-3 py-8 text-center text-meta text-vecto-ink-muted">
				{{ __("No company drivers. Active drivers with no carrier show here.") }}
			</p>
			<ul v-else class="flex min-h-0 flex-1 flex-col gap-2 overflow-auto px-2 pb-2">
				<li
					v-for="d in fleet.drivers"
					:key="d.driver"
					class="flex flex-col gap-0.5 rounded-4 border border-vecto-line px-2.5 py-2"
				>
					<div class="flex items-center gap-2">
						<span class="min-w-0 flex-1 truncate font-semibold">{{ d.driver_name }}</span>
						<ToneBadge
							:label="
								d.state === 'on_trip'
									? __('On Trip')
									: d.trip
										? __('Planned')
										: __('Available')
							"
							:tone="d.state === 'on_trip' ? 'info' : d.trip ? 'neutral' : 'success'"
						/>
					</div>
					<div v-if="d.phone" class="text-meta text-vecto-ink-muted">{{ d.phone }}</div>
					<div v-if="d.trip" class="truncate text-meta text-vecto-ink-secondary">
						{{
							[
								d.trip.trip_number,
								d.trip.loads.filter(Boolean).join(", "),
								d.trip.vehicle_title,
							]
								.filter(Boolean)
								.join(" · ")
						}}
					</div>
					<div v-else-if="fleet.can_plan" class="mt-1 flex justify-end">
						<Button
							:label="__('Plan Trip')"
							:disabled="!loads.length"
							:tooltip="loads.length ? undefined : __('No load on this day needs a carrier')"
							@click="openPlan(d.driver, d.driver_name)"
						/>
					</div>
				</li>
			</ul>
		</div>

		<NewRecordDialog
			v-model:open="postOpen"
			:title="__('Add Truck Post')"
			:subtitle="__('A carrier called or emailed a free truck: the board matches it to open loads.')"
			:create-label="__('Add Post')"
			method="vecto.api.capacity.create"
			result-key="capacity"
			:fields="postFields"
			@created="onPosted"
		/>

		<WritePreviewDialog
			v-if="closing"
			v-model:open="closeOpen"
			method="vecto.api.capacity.close"
			:args="{ capacity_id: closing.capacity, modified: closing.modified }"
			:title="__('Close {0}\'s Post', [closing.carrier_title])"
			:subtitle="__('The truck is no longer free; the board stops showing it.')"
			:confirm-label="__('Confirm Close')"
			:label="(f: string) => (f === 'closed' ? __('Closed') : f)"
			:show="(_f: string, v: unknown) => (v ? __('Yes') : __('No'))"
			@done="onClosed"
		/>

		<WritePreviewDialog
			v-if="planning"
			v-model:open="planOpen"
			method="vecto.api.dispatch.plan_trip"
			:args="{
				load: planLoad,
				driver: planning.driver,
				vehicle: planVehicle,
				...(planNotes.trim() && { notes: planNotes.trim() }),
			}"
			:title="__('Plan Trip for {0}', [planning.name])"
			:subtitle="
				__('Creates a Planned trip for the load\'s pickup day. The load itself doesn\'t change.')
			"
			:confirm-label="__('Confirm Trip')"
			:disabled="!planLoad || !planVehicle"
			:label="planLabel"
			:show="planShow"
			@done="onPlanned"
		>
			<div class="flex flex-col gap-3">
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Load") }} *</span>
					<Select v-model="planLoad" :options="loadOptions" />
				</label>
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Vehicle") }} *</span>
					<Select v-model="planVehicle" :options="vehicleOptions" />
					<span v-if="!freeVehicles.length" class="text-meta text-vecto-warning-ink">
						{{ __("No company truck is free on this day.") }}
					</span>
				</label>
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Notes") }}</span>
					<Textarea v-model="planNotes" :rows="2" />
				</label>
			</div>
		</WritePreviewDialog>
	</aside>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { RouterLink } from "vue-router"
import { Button, Select, TabButtons, Textarea, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import NewRecordDialog, { type NewRecordField } from "@/components/form/NewRecordDialog.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { ApiError, get } from "@/api"
import { formatMoney } from "@/list/format"
import { COMPLIANCE } from "@/modules/carriers"
import {
	pickupText,
	postFacts,
	postPlace,
	type CapacityPost,
	type Fleet,
	type NeedsCarrier,
} from "@/modules/dispatch"
import { __ } from "@/translate"
import type { ComplianceState } from "@/types"

const props = defineProps<{ day: string; mine: boolean; canTender: boolean; loads: NeedsCarrier[] }>()
const emit = defineEmits<{
	offer: [
		row: { load: string; load_number: string; currency: string | null },
		option: {
			carrier: string
			carrier_title: string
			compliance: ComplianceState
			compliance_reasons: string[]
		},
		offer: number,
	]
	changed: []
}>()

const tab = ref<"carriers" | "fleet">("carriers")
const tabs = [
	{ value: "carriers", label: __("Carriers") },
	{ value: "fleet", label: __("Own Fleet") },
]
const money = (v: number, currency: string | null) => formatMoney(v, currency)
const asError = (e: unknown) =>
	e instanceof ApiError ? e : new ApiError([{ code: "ERROR", message: String(e) }])

const posts = ref<{ items: CapacityPost[]; can_post: boolean } | null>(null)
const postsError = ref<ApiError | null>(null)
const fleet = ref<Fleet | null>(null)
const fleetError = ref<ApiError | null>(null)

// Only the latest request may update the panel: a day or scope switch mid-request leaves the older answer unused.
let request = 0
async function refresh() {
	if (!props.day) return
	const ticket = ++request
	const [p, f] = await Promise.allSettled([
		get<{ items: CapacityPost[]; can_post: boolean }>("vecto.api.capacity.search", {
			day: props.day,
			mine: props.mine ? 1 : 0,
		}),
		get<Fleet>("vecto.api.dispatch.fleet", { day: props.day }),
	])
	if (ticket !== request) return
	if (p.status === "fulfilled") [posts.value, postsError.value] = [p.value, null]
	else postsError.value = asError(p.reason)
	if (f.status === "fulfilled") [fleet.value, fleetError.value] = [f.value, null]
	else fleetError.value = asError(f.reason)
}
watch(
	() => [props.day, props.mine],
	() => {
		posts.value = null
		fleet.value = null
		refresh()
	},
	{ immediate: true },
)

// --- posts ---------------------------------------------------------------------------------------------------
const postOpen = ref(false)
const postFields: NewRecordField[] = [
	{
		key: "carrier",
		label: __("Carrier"),
		required: true,
		wide: true,
		link: { doctype: "Carrier", titleField: "carrier_name" },
	},
	{ key: "empty_city", label: __("Empty City"), placeholder: "Dallas" },
	{ key: "empty_state", label: __("Empty State"), required: true, placeholder: "TX" },
	{ key: "free_from", label: __("Free From"), required: true, type: "datetime-local" },
	{
		key: "equipment_type",
		label: __("Equipment Type"),
		link: { doctype: "Equipment Type", titleField: "equipment_name" },
	},
	{ key: "trucks", label: __("Trucks"), type: "number", placeholder: "1" },
	{ key: "notes", label: __("Notes"), wide: true },
]
function onPosted() {
	toast.success(__("Truck post added"))
	refresh()
	emit("changed")
}

const closing = ref<CapacityPost | null>(null)
const closeOpen = ref(false)
function openClose(post: CapacityPost) {
	closing.value = post
	closeOpen.value = true
}
function onClosed() {
	toast.success(__("Closed {0}'s post", [closing.value?.carrier_title ?? ""]))
	refresh()
}

// --- own fleet -----------------------------------------------------------------------------------------------
const planning = ref<{ driver: string; name: string } | null>(null)
const planOpen = ref(false)
const planLoad = ref<string>("")
const planVehicle = ref<string>("")
const planNotes = ref("")
const loadOptions = computed(() =>
	props.loads.map((l) => ({
		value: l.load,
		label: `${l.load_number} · ${l.origin_place || "—"} → ${l.destination_place || "—"}`,
	})),
)
// Only trucks free that day: one still on the road or on another trip isn't offered (the service refuses it too).
const freeVehicles = computed(() => (fleet.value?.vehicles ?? []).filter((v) => !v.busy_on))
const vehicleOptions = computed(() =>
	freeVehicles.value.map((v) => ({
		value: v.vehicle,
		label: [v.plate_number, v.vehicle_type].filter(Boolean).join(" · "),
	})),
)
function openPlan(driver: string, name: string) {
	planning.value = { driver, name }
	planLoad.value = props.loads[0]?.load ?? ""
	planVehicle.value = freeVehicles.value[0]?.vehicle ?? "" // a trip needs a vehicle
	planNotes.value = ""
	planOpen.value = true
}
function onPlanned() {
	toast.success(__("Planned a trip for {0}", [planning.value?.name ?? ""]))
	refresh()
	emit("changed")
}
const PLAN_LABELS: Record<string, string> = {
	status: __("Status"),
	trip_date: __("Trip Date"),
	driver: __("Driver"),
	vehicle: __("Vehicle"),
	notes: __("Notes"),
	added: __("Load"), // a Trip Sheet Detail row the trip gets, shown by its load
}
const planLabel = (field: string) => PLAN_LABELS[field] ?? field
function planShow(field: string, value: unknown) {
	if (value === null || value === undefined || value === "") return "—"
	if (field === "driver") return planning.value?.name ?? String(value)
	if (field === "vehicle")
		return fleet.value?.vehicles.find((v) => v.vehicle === value)?.plate_number ?? String(value)
	if (field === "added") return props.loads.find((l) => l.load === value)?.load_number ?? String(value)
	return __(String(value))
}

defineExpose({ refresh, busy: () => postOpen.value || closeOpen.value || planOpen.value })
</script>
