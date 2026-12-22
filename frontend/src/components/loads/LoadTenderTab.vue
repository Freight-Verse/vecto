<template>
	<!-- Tender and Dispatch (canvas board 23, brief 0017): carrier options, tenders with their answers, and dispatch.
	     Every change goes through a Vecto tool with a preview; what is allowed comes from the server (can_tender,
	     can_dispatch). Compliance is entered by hand on the carrier until the FMCSA check (brief 0022). -->
	<div class="grid grid-cols-4 gap-2.5">
		<div
			v-for="stat in stats"
			:key="stat.label"
			class="rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5"
		>
			<div class="text-label text-vecto-ink-muted">{{ stat.label }}</div>
			<div class="mt-0.5 truncate text-base font-semibold">{{ stat.value }}</div>
		</div>
	</div>

	<section
		v-if="load.can_tender"
		class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
		aria-labelledby="carrier-options"
	>
		<div class="flex items-center justify-between px-3.5 py-2.5">
			<h2 id="carrier-options" class="font-semibold">{{ __("Carrier Options") }}</h2>
			<span class="text-label text-vecto-ink-muted">
				{{ __("Carriers in Review need an override reason; blocked carriers can't be tendered.") }}
			</span>
		</div>
		<table class="w-full table-fixed border-separate border-spacing-0">
			<thead>
				<tr>
					<th v-for="col in OPTION_COLUMNS" :key="col.label" scope="col" :class="[TH, col.width]">
						<span :class="col.hidden ? 'sr-only' : ''">{{ col.label }}</span>
					</th>
				</tr>
			</thead>
			<tbody>
				<tr v-for="o in options" :key="o.carrier">
					<td :class="TD" class="font-medium">
						<RouterLink
							:to="{ name: 'carrier', params: { carrierId: o.carrier } }"
							class="hover:underline"
							>{{ o.carrier_title }}</RouterLink
						>
					</td>
					<td :class="TD" class="tabular-nums">{{ o.last_offer ? money(o.last_offer) : "—" }}</td>
					<td :class="TD" class="tabular-nums">
						{{ o.margin != null ? `${money(o.margin)} · ${formatPercent(o.margin_pct)}` : "—" }}
						<MarginBandPill :band="o.margin_band" />
					</td>
					<td :class="TD" :title="o.compliance_reasons.join(' ')">
						<ToneBadge
							:label="COMPLIANCE[o.compliance].label"
							:tone="COMPLIANCE[o.compliance].tone"
						/>
					</td>
					<td :class="TD" class="text-vecto-ink-secondary">
						{{
							o.lane_loads === 1
								? __("1 load on this lane")
								: o.lane_loads
									? __("{0} loads on this lane", [o.lane_loads])
									: __("New on this lane")
						}}
					</td>
					<td :class="TD" class="text-right">
						<Button
							:label="o.compliance === 'blocked' ? __('Blocked') : __('Tender')"
							:disabled="o.compliance === 'blocked'"
							:tooltip="o.blocked_reason || undefined"
							@click="startTender(o)"
						/>
					</td>
				</tr>
				<tr v-if="optionsLoaded && !options.length">
					<td :class="TD" colspan="6" class="text-vecto-ink-muted">
						{{ __("No carriers yet. Add them under Carriers.") }}
					</td>
				</tr>
			</tbody>
		</table>
	</section>

	<section
		class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
		aria-labelledby="load-tenders"
	>
		<div class="flex items-center justify-between px-3.5 py-2.5">
			<h2 id="load-tenders" class="font-semibold">{{ __("Tenders") }}</h2>
			<span class="text-label text-vecto-ink-muted">
				{{ __("A counter keeps the tender Pending; accepting takes the latest rate") }}
			</span>
		</div>
		<table class="w-full table-fixed border-separate border-spacing-0">
			<thead>
				<tr>
					<th v-for="col in TENDER_COLUMNS" :key="col.label" scope="col" :class="[TH, col.width]">
						<span :class="col.hidden ? 'sr-only' : ''">{{ col.label }}</span>
					</th>
				</tr>
			</thead>
			<tbody v-for="tender in load.tenders" :key="tender.name">
				<tr>
					<td :class="TD" class="font-mono text-meta">{{ tender.tender_number }}</td>
					<td :class="TD" class="font-medium">{{ tender.carrier_title || tender.carrier }}</td>
					<td :class="TD" class="tabular-nums">{{ money(tender.offered_rate) }}</td>
					<td :class="TD" class="tabular-nums">
						{{ marginText(tender.margin, tender.margin_pct, money) }}
						<MarginBandPill :band="tender.margin_band" />
					</td>
					<td :class="TD">{{ __(tender.status) }}</td>
					<td :class="TD">
						{{ tender.expiry_datetime ? formatStamp(tender.expiry_datetime) : "—" }}
					</td>
					<td :class="TD" class="text-right">
						<span v-if="tender.status === 'Pending'" class="inline-flex items-center gap-1">
							<Button
								:aria-label="__('Counter {0}', [tender.tender_number])"
								@click="startCounter(tender)"
							>
								{{ __("Counter") }}
							</Button>
							<Dropdown :options="tenderActions(tender)" placement="right">
								<Button
									variant="ghost"
									icon="lucide-more-horizontal"
									:aria-label="__('Actions for {0}', [tender.tender_number])"
								/>
							</Dropdown>
						</span>
					</td>
				</tr>
				<!-- The counter history, newest first (board 202), from the first counter on; it ends with the original offer when
				     the tender had one. -->
				<tr v-if="tender.counters?.length">
					<td class="border-b border-vecto-line" />
					<td colspan="6" class="border-b border-vecto-line px-2 pb-2">
						<div class="mb-0.5 text-label text-vecto-ink-muted">
							{{ __("History · Newest First") }}
						</div>
						<ol class="flex flex-col gap-0.5 text-meta text-vecto-ink-secondary">
							<li
								v-for="(line, i) in counterLines(tender.counters!, money, counterTime)"
								:key="i"
								class="flex items-center gap-1.5"
							>
								<span
									class="size-1.25 shrink-0 rounded-full bg-vecto-ink-muted"
									aria-hidden="true"
								/>
								{{ line }}
							</li>
						</ol>
					</td>
				</tr>
			</tbody>
			<tbody v-if="!load.tenders.length">
				<tr>
					<td :class="TD" colspan="7" class="text-vecto-ink-muted">
						{{ __("No tenders yet. Pick a carrier from Carrier Options.") }}
					</td>
				</tr>
			</tbody>
		</table>
	</section>

	<section
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="dispatch"
	>
		<div class="mb-2 flex items-center justify-between">
			<h2 id="dispatch" class="font-semibold">{{ __("Dispatch") }}</h2>
			<span class="text-label text-vecto-ink-muted">
				{{
					load.assigned_carrier
						? load.assigned_carrier_title
						: __("Opens after the carrier accepts")
				}}
			</span>
		</div>
		<div class="grid grid-cols-2 gap-x-3 gap-y-2">
			<label class="flex min-w-0 flex-col gap-0.75">
				<span class="text-meta text-vecto-ink-muted">{{ __("Assigned Driver") }}</span>
				<LinkValue
					v-if="load.can_dispatch"
					:label="__('Assigned Driver')"
					doctype="TMS Driver"
					title-field="driver_name"
					:filters="{ carrier: load.assigned_carrier }"
					:model-value="dispatch.driver ?? ''"
					:title="titles.driver"
					@update:model-value="(v, t) => ((dispatch.driver = v || null), (titles.driver = t))"
				/>
				<div v-else :class="READONLY">{{ load.assigned_driver_title || "—" }}</div>
			</label>
			<label class="flex min-w-0 flex-col gap-0.75">
				<span class="text-meta text-vecto-ink-muted">{{ __("Driver Phone") }}</span>
				<div :class="READONLY">{{ load.assigned_driver_phone || "—" }}</div>
			</label>
			<label class="flex min-w-0 flex-col gap-0.75">
				<span class="text-meta text-vecto-ink-muted">{{ __("Assigned Vehicle") }}</span>
				<LinkValue
					v-if="load.can_dispatch"
					:label="__('Assigned Vehicle')"
					doctype="TMS Vehicle"
					title-field="plate_number"
					:filters="{ carrier: load.assigned_carrier }"
					:model-value="dispatch.vehicle ?? ''"
					:title="titles.vehicle"
					@update:model-value="(v, t) => ((dispatch.vehicle = v || null), (titles.vehicle = t))"
				/>
				<div v-else :class="READONLY">{{ load.assigned_vehicle_title || "—" }}</div>
			</label>
			<label class="flex min-w-0 flex-col gap-0.75">
				<span class="text-meta text-vecto-ink-muted">{{ __("Trailer Number") }}</span>
				<TextInput
					v-if="load.can_dispatch"
					:model-value="dispatch.trailer ?? ''"
					:placeholder="__('Trailer number')"
					@update:model-value="(v: string) => (dispatch.trailer = v || null)"
				/>
				<div v-else :class="READONLY">{{ load.trailer_number || "—" }}</div>
			</label>
		</div>
		<div v-if="load.can_dispatch" class="mt-2.5 flex justify-end">
			<Button :label="__('Save Dispatch')" :disabled="!dispatchChanged" @click="dispatchOpen = true" />
		</div>
	</section>

	<!-- Tender: offer and expiry, then the preview (board 44). -->
	<WritePreviewDialog
		v-model:open="tenderOpen"
		method="vecto.api.tender.create"
		:args="{
			load: load.name,
			carrier: picked?.carrier,
			offered_rate: offer,
			expiry_hours: expiry,
			// Sent whenever given: the gate may find a review only when it checks the registry (brief 0028).
			...(overrideReason.trim() && { override_reason: overrideReason.trim() }),
		}"
		:title="__('Tender {0} to {1}', [load.load_number, picked?.carrier_title || ''])"
		:subtitle="__('The carrier gets the offer; record their answer from the Tenders table.')"
		:confirm-label="__('Confirm Tender')"
		:disabled="!offer || offer <= 0 || (needsOverride && (!canOverride || !overrideReason.trim()))"
		:label="label"
		:show="show"
		:handles="GATE_CODES"
		@done="done(__('Tendered {0} to {1}', [load.load_number, picked?.carrier_title || '']))"
	>
		<!-- The compliance gate (brief 0028, boards 140–146): a refusal, the registry check it ran, or a warning. -->
		<template #notice="{ error, result, step }">
			<ComplianceNotice
				v-if="gateError(error)"
				part="vecto.load.tender.compliance"
				:notice="refusalNotice(gateError(error)!, { canOverride, field: true })"
			/>
			<ComplianceNotice
				v-else-if="step === 'preview' && resultNotice(result)"
				part="vecto.load.tender.compliance"
				:notice="resultNotice(result)!"
			/>
		</template>
		<template #default="{ error }">
			<!-- A carrier whose compliance needs review (brief 0022): warn with the reasons; a Carrier Manager or TMS Admin
		     may tender anyway with a reason, which is stored on the tender and shown in the load's activity. -->
			<div
				v-if="needsOverride && !gateError(error)"
				role="alert"
				class="flex flex-col gap-1.5 rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
			>
				<div class="font-semibold">
					{{ __("{0} needs a compliance review", [picked?.carrier_title || ""]) }}
				</div>
				<ul class="list-disc pl-4">
					<li v-for="(why, i) in picked?.compliance_reasons ?? []" :key="i">{{ why }}</li>
				</ul>
				<span v-if="!canOverride">
					{{ __("Only a Carrier Manager or TMS Admin can tender this carrier.") }}
				</span>
			</div>
			<label
				v-if="canOverride && (needsOverride || isReview(error) || !!overrideReason.trim())"
				class="flex flex-col gap-0.75"
			>
				<span class="text-meta text-vecto-ink-muted">{{ __("Override Reason") }} *</span>
				<Textarea
					v-model="overrideReason"
					:rows="2"
					:placeholder="__('Why tender this carrier anyway?')"
				/>
			</label>
			<div class="grid grid-cols-2 gap-3">
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted"
						>{{ __("Offer ({0})", [load.currency || ""]) }} *</span
					>
					<TextInput
						type="number"
						:model-value="offer ?? ''"
						@update:model-value="(v: string) => (offer = v === '' ? null : Number(v))"
					/>
				</label>
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Expires In (Hours)") }}</span>
					<TextInput
						type="number"
						:model-value="expiry"
						@update:model-value="(v: string) => (expiry = Number(v) || 2)"
					/>
				</label>
			</div>
		</template>
	</WritePreviewDialog>

	<!-- Accept, reject or cancel a tender. -->
	<WritePreviewDialog
		v-if="answer"
		v-model:open="answerOpen"
		:method="answer.kind === 'cancel' ? 'vecto.api.tender.cancel' : 'vecto.api.tender.respond'"
		:args="answerArgs"
		:title="answerTitle"
		:confirm-label="answerTitle"
		:disabled="answer.kind === 'reject' && !reason.trim()"
		:label="label"
		:show="show"
		:handles="GATE_CODES"
		@done="done(answerTitle)"
	>
		<!-- Accept runs the same gate (brief 0028); there is no override here: the tender's reason counts. -->
		<template #notice="{ error, result, step }">
			<ComplianceNotice
				v-if="gateError(error)"
				part="vecto.load.tender.answer.compliance"
				:notice="refusalNotice(gateError(error)!)"
			/>
			<ComplianceNotice
				v-else-if="step === 'preview' && resultNotice(result)"
				part="vecto.load.tender.answer.compliance"
				:notice="resultNotice(result)!"
			/>
		</template>
		<!-- Only Reject asks for input; Accept and Cancel go straight to the preview. -->
		<template v-if="answer.kind === 'reject'" #default>
			<label class="flex flex-col gap-0.75">
				<span class="text-meta text-vecto-ink-muted">{{ __("Reason") }} *</span>
				<Textarea v-model="reason" :rows="2" :placeholder="__('Why did the carrier reject?')" />
			</label>
		</template>
	</WritePreviewDialog>

	<!-- Counter offer (brief 0033). -->
	<CounterDialog
		v-if="counterTender"
		v-model:open="counterOpen"
		:tender="counterTender"
		:currency="load.currency"
		@done="emit('changed')"
	/>

	<!-- Save dispatch. -->
	<WritePreviewDialog
		v-model:open="dispatchOpen"
		method="vecto.api.load.assign_dispatch"
		:args="dispatchArgs"
		:title="__('Save Dispatch for {0}', [load.load_number])"
		:confirm-label="__('Save Dispatch')"
		:label="label"
		:show="show"
		@done="done(__('Saved dispatch for {0}', [load.load_number]))"
	/>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue"
import { Button, Dropdown, Textarea, TextInput, toast } from "frappe-ui"
import LinkValue from "@/components/list/LinkValue.vue"
import ComplianceNotice from "@/components/loads/ComplianceNotice.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import {
	canOverrideCompliance,
	GATE_CODES,
	gateError,
	needsOverride as isReview,
	refusalNotice,
	resultNotice,
} from "@/complianceGate"
import { RouterLink } from "vue-router"
import ToneBadge from "@/components/ToneBadge.vue"
import CounterDialog from "@/components/loads/CounterDialog.vue"
import MarginBandPill from "@/components/loads/MarginBandPill.vue"
import { counterLines, marginText, type MarginBand } from "@/marginBand"
import { get } from "@/api"
import { COMPLIANCE } from "@/modules/carriers"
import { useSession } from "@/stores/session"
import { formatDay, formatMoney, formatPercent, formatShortTime, formatStamp } from "@/list/format"
import { __ } from "@/translate"
import type { ComplianceState, LoadSummary, LoadTender } from "@/types"

export type CarrierOption = {
	carrier: string
	carrier_title: string
	status: string
	compliance: ComplianceState
	compliance_reasons: string[]
	blocked_reason: string | null
	has_equipment: boolean
	lane_loads: number
	last_offer: number | null
	margin: number | null
	margin_pct: number | null
	margin_band: MarginBand | null
}

const props = defineProps<{ load: LoadSummary }>()
const emit = defineEmits<{ changed: [] }>()

const TH =
	"h-row border-b border-t border-vecto-line bg-vecto-surface px-2 py-0 text-left text-meta font-medium text-vecto-ink-muted first:pl-3.5"
const TD =
	"h-row truncate border-b border-vecto-line px-2 py-0 first:pl-3.5 last:pr-3.5 [tr:last-child>&]:border-b-0"
const READONLY =
	"flex h-7 min-w-0 items-center truncate rounded-3 bg-vecto-surface px-2 text-vecto-ink-secondary"
const OPTION_COLUMNS = [
	{ label: __("Carrier"), width: "w-[24%]" },
	{ label: __("Last Offer"), width: "w-[12%]" },
	{ label: __("Margin"), width: "w-[18%]" },
	{ label: __("Compliance"), width: "w-[15%]" },
	{ label: __("Lane History"), width: "w-[18%]" },
	{ label: __("Action"), width: "w-[13%]", hidden: true },
]
const TENDER_COLUMNS = [
	{ label: __("Tender"), width: "w-[11%]" },
	{ label: __("Carrier"), width: "w-[19%]" },
	{ label: __("Rate"), width: "w-[10%]" },
	{ label: __("Margin"), width: "w-[21%]" },
	{ label: __("Status"), width: "w-[10%]" },
	{ label: __("Expires"), width: "w-[15%]" },
	{ label: __("Actions"), width: "w-[14%]", hidden: true },
]

const money = (v: number | null | undefined) => formatMoney(v ?? 0, props.load.currency)
const stats = computed(() => [
	{ label: __("Total Sell"), value: money(props.load.total_sell) },
	{ label: __("Total Buy"), value: props.load.total_buy ? money(props.load.total_buy) : "—" },
	{ label: __("Assigned Carrier"), value: props.load.assigned_carrier_title || __("None yet") },
	{ label: __("Pickup"), value: formatDay(props.load.pickup_date) },
])

// --- carrier options ---------------------------------------------------------------------------------------
const options = ref<CarrierOption[]>([])
const optionsLoaded = ref(false)
async function loadOptions() {
	optionsLoaded.value = false
	if (!props.load.can_tender) return
	options.value = await get<CarrierOption[]>("vecto.api.tender.carrier_options", {
		load: props.load.name,
	}).catch(() => [])
	optionsLoaded.value = true
}
watch(() => props.load.modified, loadOptions, { immediate: true })

const tenderOpen = ref(false)
const picked = ref<CarrierOption | null>(null)
const offer = ref<number | null>(null)
const expiry = ref(2)
// Overriding a compliance review is for carrier managers (brief 0022); the server checks again.
const session = useSession()
const canOverride = computed(() => canOverrideCompliance(session.boot?.roles))
const overrideReason = ref("")
const needsOverride = computed(() => picked.value?.compliance === "review")
function startTender(o: CarrierOption) {
	picked.value = o
	overrideReason.value = ""
	offer.value = o.last_offer
	expiry.value = 2
	tenderOpen.value = true
}

// --- answers ---------------------------------------------------------------------------------------------
type Answer = { kind: "accept" | "reject" | "cancel"; tender: LoadTender }
const answer = ref<Answer | null>(null)
const answerOpen = ref(false)
const reason = ref("")
const answerTitle = computed(() =>
	!answer.value
		? ""
		: answer.value.kind === "accept"
			? __("Record Accept")
			: answer.value.kind === "reject"
				? __("Record Reject")
				: __("Cancel Tender"),
)
const answerArgs = computed(() =>
	!answer.value
		? {}
		: answer.value.kind === "cancel"
			? { tender: answer.value.tender.name }
			: {
					tender: answer.value.tender.name,
					answer: answer.value.kind,
					reason: reason.value || undefined,
				},
)
function tenderActions(tender: LoadTender) {
	const open = (kind: Answer["kind"]) => () => {
		answer.value = { kind, tender }
		reason.value = ""
		answerOpen.value = true
	}
	return [
		{ label: __("Record Accept"), icon: "lucide-check", onClick: open("accept") },
		{ label: __("Record Reject"), icon: "lucide-x", onClick: open("reject") },
		{ label: __("Cancel Tender"), icon: "lucide-ban", onClick: open("cancel") },
	]
}

// --- counter offers (brief 0033) ----------------------------------------------------------------------------
const counterTender = ref<LoadTender | null>(null)
const counterOpen = ref(false)
// "10:42" today (board 202), else the full stamp.
const counterTime = (v: string) => (formatShortTime(v).includes(":") ? formatShortTime(v) : formatStamp(v))
function startCounter(tender: LoadTender) {
	counterTender.value = tender
	counterOpen.value = true
}

// --- dispatch --------------------------------------------------------------------------------------------
const dispatch = reactive<{ driver: string | null; vehicle: string | null; trailer: string | null }>({
	driver: null,
	vehicle: null,
	trailer: null,
})
const titles = reactive<{ driver?: string; vehicle?: string }>({})
watch(
	() => props.load.modified,
	() => {
		dispatch.driver = props.load.assigned_driver
		dispatch.vehicle = props.load.assigned_vehicle
		dispatch.trailer = props.load.trailer_number
		titles.driver = props.load.assigned_driver_title ?? undefined
		titles.vehicle = props.load.assigned_vehicle_title ?? undefined
	},
	{ immediate: true },
)
const dispatchChanged = computed(
	() =>
		(dispatch.driver ?? null) !== (props.load.assigned_driver ?? null) ||
		(dispatch.vehicle ?? null) !== (props.load.assigned_vehicle ?? null) ||
		(dispatch.trailer ?? null) !== (props.load.trailer_number ?? null),
)
const dispatchOpen = ref(false)
const dispatchArgs = computed(() => ({
	load: props.load.name,
	modified: props.load.modified,
	// "" clears a field; an unchanged value makes no change on the server.
	driver: dispatch.driver ?? "",
	vehicle: dispatch.vehicle ?? "",
	trailer_number: dispatch.trailer ?? "",
}))

// --- preview labels and values -------------------------------------------------------------------------------
const LABELS: Record<string, string> = {
	carrier: __("Carrier"),
	offered_rate: __("Offer"),
	margin_at_offer: __("Margin at Offer"),
	status_category: __("Status Category"),
	status: __("Tender Status"),
	assigned_carrier: __("Assigned Carrier"),
	total_buy: __("Total Buy"),
	margin: __("Margin"),
	assigned_driver: __("Assigned Driver"),
	assigned_vehicle: __("Assigned Vehicle"),
	trailer_number: __("Trailer Number"),
	compliance_override_reason: __("Compliance Override Reason"),
}
const MONEY = new Set(["offered_rate", "margin_at_offer", "total_buy", "margin"])
function label(field: string) {
	return LABELS[field] ?? field
}
function show(field: string, value: unknown) {
	if (value === null || value === undefined || value === "") return "—"
	if (MONEY.has(field)) return money(Number(value))
	if (field === "assigned_driver")
		return value === dispatch.driver
			? (titles.driver ?? String(value))
			: (props.load.assigned_driver_title ?? String(value))
	if (field === "assigned_vehicle")
		return value === dispatch.vehicle
			? (titles.vehicle ?? String(value))
			: (props.load.assigned_vehicle_title ?? String(value))
	return __(String(value))
}

function done(message: string) {
	toast.success(message)
	emit("changed")
}
</script>
