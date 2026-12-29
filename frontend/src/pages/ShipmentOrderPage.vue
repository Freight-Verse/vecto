<template>
	<!-- A shipment order (brief 0045, boards 77 and 78): the header strip, Stops on This Order (edited before splitting,
	     saved with a preview), its Loads, and the rail with Order Totals, Progress and Activity. Split Into Loads opens
	     the plan inline (board 77): one truck per delivery or trucks filled to the payload, priced from the rate
	     sheet; Confirm creates exactly the plan shown. Sections have stable IDs. -->
	<div class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell">
		<Teleport defer to="#page-crumb-extra">
			<ToneBadge v-if="order" :label="order.status" :tone="orderTone(order)" />
			<span v-if="dirty" class="ml-1 flex items-center gap-1.25 text-label text-vecto-ink-muted">
				<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
				{{ __("Unsaved changes") }}
			</span>
		</Teleport>
		<Teleport defer to="#page-actions">
			<template v-if="order">
				<Dropdown :options="moreActions" placement="right">
					<Button
						variant="ghost"
						icon="lucide-more-horizontal"
						:aria-label="__('More Actions')"
						:tooltip="__('More Actions')"
					/>
				</Dropdown>
				<Button
					v-if="editable.size"
					variant="solid"
					:label="__('Save')"
					:tooltip="__('Save (⌘S)')"
					:disabled="!dirty"
					:loading="save.state.busy && save.state.step === 'idle'"
					@click="startSave"
				/>
			</template>
		</Teleport>

		<ErrorState v-if="error && !order" :error="error" class="m-4" @retry="fetchOrder" />
		<div v-else-if="!order" class="flex min-h-0 flex-1" aria-busy="true">
			<div class="flex flex-1 flex-col gap-3 p-4">
				<div class="h-14 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-40 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-24 animate-pulse rounded-4 bg-vecto-line" />
			</div>
			<div class="w-[18rem] border-l border-vecto-line p-3.5">
				<div class="h-80 animate-pulse rounded-4 bg-vecto-line" />
			</div>
		</div>
		<template v-else>
			<!-- The header strip (boards 77, 78). -->
			<div
				class="flex shrink-0 items-center gap-6 border-b border-vecto-line bg-vecto-raised px-4 py-2.5"
				data-part="vecto.shipments.order.header"
			>
				<div v-for="h in headerItems" :key="h.label" class="min-w-0">
					<div class="text-label text-vecto-ink-muted">{{ h.label }}</div>
					<div class="truncate font-medium">{{ h.value }}</div>
				</div>
				<span class="flex-1" />
				<Button
					v-if="order.actions.includes('split') && !splitOpen"
					variant="solid"
					:label="__('Split Into Loads')"
					:disabled="dirty"
					:tooltip="dirty ? __('Save your changes first') : undefined"
					@click="openSplit"
				/>
			</div>
			<div class="flex min-h-0 flex-1 overflow-auto">
				<!-- Sections keep their height and the page scrolls, rather than shrinking to fit. -->
				<div class="flex min-w-0 flex-1 flex-col gap-3 px-4 py-3.5 [&>*]:shrink-0">
					<div
						v-if="pending || save.state.conflict"
						role="alert"
						class="flex items-center gap-2.5 rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
					>
						<span class="lucide-triangle-alert size-4 shrink-0" aria-hidden="true" />
						<span class="flex-1">
							{{
								__(
									"{0} was changed by someone else. Your unsaved edits are kept until you load the latest.",
									[order.shipment_number],
								)
							}}
						</span>
						<Button :label="__('Load Latest')" :disabled="save.state.busy" @click="loadLatest" />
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

					<!-- Split Into Loads (board 77): the plan, nothing created until Confirm. -->
					<section
						v-if="splitOpen"
						class="rounded-4 border border-vecto-line bg-vecto-raised"
						data-part="vecto.shipments.order.split"
						:aria-label="__('Split Into Loads')"
					>
						<div class="flex items-center gap-2 border-b border-vecto-line px-3.5 py-2.5">
							<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
							<span class="flex-1 text-meta text-vecto-ink-secondary">{{
								__("Preview · no loads created yet")
							}}</span>
							<div class="shrink-0">
								<TabButtons
									:options="modeButtons"
									:model-value="mode"
									@update:model-value="(m) => setMode(m as SplitMode)"
								/>
							</div>
						</div>
						<div
							v-if="split.state.error"
							role="alert"
							class="m-3.5 rounded-4 bg-vecto-danger-tint px-3 py-2.5 text-vecto-danger-ink"
						>
							<div v-for="(e, i) in split.state.error.errors" :key="i">
								{{ e.message }}
								<span v-if="e.hint" class="text-vecto-ink-secondary">{{ e.hint }}</span>
							</div>
						</div>
						<div
							v-if="split.state.busy && !plan"
							class="grid grid-cols-3 gap-3 p-3.5"
							aria-busy="true"
						>
							<div v-for="i in 3" :key="i" class="h-32 animate-pulse rounded-4 bg-vecto-line" />
						</div>
						<template v-if="plan">
							<div
								class="grid grid-cols-3 gap-3 p-3.5"
								data-part="vecto.shipments.order.split.trucks"
							>
								<div
									v-for="t in plan.trucks"
									:key="t.truck"
									class="flex flex-col gap-1 rounded-4 border px-3 py-2.5"
									:class="t.over ? 'border-vecto-danger' : 'border-vecto-line'"
								>
									<div class="flex items-baseline gap-2">
										<span class="flex-1 font-semibold">{{
											__("Truck {0}", [t.truck])
										}}</span>
										<span class="text-label text-vecto-ink-muted">{{
											plan.equipment_type
										}}</span>
									</div>
									<div class="font-medium">{{ laneText(t.stops) }}</div>
									<div class="text-label text-vecto-ink-muted">
										{{ truckDates(t.stops) }}
									</div>
									<div
										v-for="s in t.stops.slice(1)"
										:key="s.sequence"
										class="text-meta text-vecto-ink-secondary"
									>
										{{ stopLine(s, order.weight_uom) }}
									</div>
									<div
										class="mt-1 flex items-baseline justify-between font-semibold tabular-nums"
									>
										<span>{{ weightText(t.weight) }} {{ order.weight_uom }}</span>
										<span>{{ truckPrice(t, plan.currency) }}</span>
									</div>
									<div
										v-if="t.percent !== null"
										class="h-1.5 overflow-hidden rounded-full bg-vecto-line"
										role="meter"
										:aria-valuenow="t.percent"
										aria-valuemin="0"
										aria-valuemax="100"
										:aria-label="payloadNote(t, plan)"
									>
										<div
											class="h-full rounded-full"
											:class="t.over ? 'bg-vecto-danger' : 'bg-vecto-ink'"
											:style="{ width: `${Math.min(100, t.percent)}%` }"
										/>
									</div>
									<div class="text-label text-vecto-ink-muted">
										{{ payloadNote(t, plan) }}
									</div>
									<div v-if="t.price_reason" class="text-label text-vecto-warning-ink">
										{{ t.price_reason }}
									</div>
								</div>
							</div>
							<div
								v-if="planWarnings.length"
								role="status"
								class="mx-3.5 mb-3 rounded-4 bg-vecto-warning-tint px-3 py-2 text-meta text-vecto-warning-ink"
							>
								<div v-for="(w, i) in planWarnings" :key="i">{{ w }}</div>
							</div>
						</template>
						<div class="flex items-center gap-2 border-t border-vecto-line px-3.5 py-2.5">
							<span class="flex-1 text-label text-vecto-ink-muted">{{ planNote }}</span>
							<Button :label="__('Cancel')" :disabled="split.state.busy" @click="closeSplit" />
							<Button
								variant="solid"
								:label="
									plan
										? __('Confirm and Create {0} Loads', [plan.trucks.length])
										: __('Confirm and Create Loads')
								"
								:disabled="!plan || split.state.step !== 'preview'"
								:loading="split.state.busy && !!plan"
								@click="confirmSplit"
							/>
						</div>
					</section>

					<RecordFieldsSection
						id="vecto.shipments.order.details"
						v-model:draft="draft"
						:title="__('Order Details')"
						grid="grid-cols-3"
						:fields="detailFields"
						:record="record"
						:editable="editable.size > 0"
						:editable-keys="editable"
						:field-errors="fieldErrors"
					/>

					<EditableRows
						v-if="editable.has('stops')"
						part="vecto.shipments.order.stops"
						:title="__('Stops on This Order · {0}', [draft?.tables.stops.length ?? 0])"
						:add-label="__('Add Stop')"
						:empty="__('No stops yet. Add the pickup first, then each delivery.')"
						:columns="STOP_COLUMNS"
						:rows="draft?.tables.stops ?? null"
						:saved="[]"
						:row-errors="{}"
						:error="fieldErrors.stops"
						@add="draft && draft.tables.stops.push(newStop(draft.tables.stops))"
						@remove="(i: number) => draft?.tables.stops.splice(i, 1)"
					/>
					<section
						v-else
						class="overflow-hidden rounded-4 border border-vecto-line bg-vecto-raised"
						data-part="vecto.shipments.order.stops"
						aria-labelledby="vecto.shipments.order.stops.title"
					>
						<h2 id="vecto.shipments.order.stops.title" class="px-3.5 py-2.5 font-semibold">
							{{ __("Stops on This Order · {0}", [order.stops.length]) }}
						</h2>
						<table class="w-full table-fixed border-collapse">
							<thead>
								<tr>
									<th :class="TH" class="w-10">#</th>
									<th :class="TH" class="w-24">{{ __("Type") }}</th>
									<th :class="TH">{{ __("Facility") }}</th>
									<th :class="TH" class="w-48">{{ __("Requested Window") }}</th>
									<th :class="TH" class="w-28 text-right">
										{{ __("Weight ({0})", [order.weight_uom || ""]) }}
									</th>
									<th :class="TH" class="w-20 text-right">{{ __("Pallets") }}</th>
									<th :class="TH" class="w-28">{{ __("Reference") }}</th>
									<th :class="TH" class="w-24">{{ __("Load") }}</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="s in order.stops" :key="s.name ?? s.sequence">
									<td :class="TD">{{ s.sequence }}</td>
									<td :class="TD">{{ __(s.stop_type) }}</td>
									<td :class="TD">
										<div class="truncate font-medium">{{ s.location_title || "—" }}</div>
										<div class="truncate text-label text-vecto-ink-muted">
											{{ s.location_place }}
										</div>
									</td>
									<td :class="TD">
										{{ windowText(s.window_start, s.window_end, s.time_zone_abbr) }}
									</td>
									<td :class="TD" class="text-right tabular-nums">
										{{ weightText(s.weight) }}
									</td>
									<td :class="TD" class="text-right tabular-nums">{{ s.pieces }}</td>
									<td :class="TD" class="font-mono text-meta">{{ s.reference || "—" }}</td>
									<td :class="TD">
										<RouterLink
											v-if="s.load_number"
											:to="{ name: 'load', params: { loadRef: s.load_number } }"
											class="hover:underline"
											>{{ s.load_number }}</RouterLink
										>
										<span v-else class="text-vecto-ink-muted">—</span>
									</td>
								</tr>
								<tr v-if="!order.stops.length">
									<td :class="TD" colspan="8" class="text-vecto-ink-muted">
										{{ __("No stops.") }}
									</td>
								</tr>
							</tbody>
						</table>
					</section>

					<section
						class="overflow-hidden rounded-4 border border-vecto-line bg-vecto-raised"
						data-part="vecto.shipments.order.loads"
						aria-labelledby="vecto.shipments.order.loads.title"
					>
						<div class="flex items-center px-3.5 py-2.5">
							<h2 id="vecto.shipments.order.loads.title" class="flex-1 font-semibold">
								{{ __("Loads · {0}", [order.loads.length]) }}
							</h2>
							<span class="text-label text-vecto-ink-muted">{{
								__("Order came from {0}", [__(order.source || "Manual")])
							}}</span>
						</div>
						<table v-if="order.loads.length" class="w-full table-fixed border-collapse">
							<thead>
								<tr>
									<th :class="TH" class="w-28">{{ __("Load") }}</th>
									<th :class="TH" class="w-32">{{ __("Status") }}</th>
									<th :class="TH">{{ __("Delivers To") }}</th>
									<th :class="TH">{{ __("Carrier") }}</th>
									<th :class="TH" class="w-28">{{ __("Delivery") }}</th>
									<th :class="TH" class="w-28 text-right">{{ __("Weight") }}</th>
									<th :class="TH" class="w-28 text-right">{{ __("Sell") }}</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="l in order.loads" :key="l.name">
									<td :class="TD">
										<RouterLink
											:to="{ name: 'load', params: { loadRef: l.load_number } }"
											class="font-medium hover:underline"
											>{{ l.load_number }}</RouterLink
										>
									</td>
									<td :class="TD">
										<ToneBadge :label="l.status" :tone="statusTone(l.status_color)" />
									</td>
									<td :class="TD" class="truncate">{{ l.destination_place || "—" }}</td>
									<td :class="TD" class="truncate">
										{{ l.carrier_title || __("Not covered") }}
									</td>
									<td :class="TD">{{ formatDay(l.delivery_date) }}</td>
									<td :class="TD" class="text-right tabular-nums">
										{{ weightText(l.weight) }} {{ uomSymbol(l.weight_uom) }}
									</td>
									<td :class="TD" class="text-right tabular-nums">
										{{ l.total_sell ? formatAmount(l.total_sell, l.currency) : "—" }}
									</td>
								</tr>
							</tbody>
						</table>
						<div v-else class="px-3.5 pb-4 pt-2 text-center text-vecto-ink-muted">
							{{ __("No loads yet. Split the order to create them.") }}
						</div>
					</section>
				</div>

				<!-- The rail: Order Totals, Progress, Activity. -->
				<aside class="flex w-[18rem] shrink-0 flex-col gap-3 py-3.5 pr-4">
					<section
						class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
						data-part="vecto.shipments.order.totals"
						aria-labelledby="vecto.shipments.order.totals.title"
					>
						<h2 id="vecto.shipments.order.totals.title" class="mb-2 font-semibold">
							{{ __("Order Totals") }}
						</h2>
						<dl class="flex flex-col gap-1.5">
							<div v-for="t in totals" :key="t.label" class="flex justify-between">
								<dt class="text-vecto-ink-secondary">{{ t.label }}</dt>
								<dd class="tabular-nums">{{ t.value }}</dd>
							</div>
						</dl>
					</section>
					<section
						class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
						data-part="vecto.shipments.order.progress"
						aria-labelledby="vecto.shipments.order.progress.title"
					>
						<h2 id="vecto.shipments.order.progress.title" class="mb-2 font-semibold">
							{{ __("Progress") }}
						</h2>
						<ol class="flex flex-col gap-1.5">
							<li v-for="s in order.progress" :key="s.step" class="flex items-center gap-2">
								<span
									class="size-2.5 shrink-0 rounded-full border"
									:class="
										s.done
											? 'border-vecto-success bg-vecto-success'
											: 'border-vecto-line-strong'
									"
									aria-hidden="true"
								/>
								<span class="flex-1">{{ s.label }}</span>
								<span class="text-label text-vecto-ink-muted">{{ stepNote(s) }}</span>
							</li>
						</ol>
					</section>
					<section
						class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
						data-part="vecto.shipments.order.activity"
						aria-labelledby="vecto.shipments.order.activity.title"
					>
						<h2 id="vecto.shipments.order.activity.title" class="mb-2 font-semibold">
							{{ __("Activity") }}
						</h2>
						<ol class="flex flex-col gap-2">
							<li v-for="(a, i) in order.activity" :key="i" class="flex gap-2.5">
								<span class="w-12 shrink-0 text-label tabular-nums text-vecto-ink-muted">{{
									a.on.slice(11, 16)
								}}</span>
								<span>{{ a.text }}</span>
							</li>
						</ol>
					</section>
				</aside>
			</div>
		</template>

		<WritePreviewDialog
			v-if="order"
			v-model:open="cancelOpen"
			method="vecto.api.shipment_order.cancel"
			:args="{ name: order.name, modified: order.modified, reason: cancelReason }"
			:title="__('Cancel {0}', [order.shipment_number])"
			:subtitle="__('An order with open loads can\'t be cancelled: cancel its loads first.')"
			:confirm-label="__('Cancel Order')"
			:label="(field: string) => LABELS[field] ?? field"
			:show="(_f: string, v: unknown) => (v === null || v === undefined || v === '' ? '—' : String(v))"
			@done="onCancelled"
		>
			<FormControl v-model="cancelReason" type="textarea" :label="__('Reason')" />
		</WritePreviewDialog>
		<SavePreviewDialog
			:open="save.state.step === 'preview'"
			:title="__('Save {0}', [order?.shipment_number || ''])"
			:rows="diffRows"
			:busy="save.state.busy"
			@back="save.reset()"
			@confirm="confirmSave"
		/>
	</div>
</template>

<script setup lang="ts">
import { uomSymbol } from "@/list/format"
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue"
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter, type RouteLocationNormalized } from "vue-router"
import { Button, dialog, Dropdown, FormControl, TabButtons, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import EditableRows, { type RowColumn } from "@/components/form/EditableRows.vue"
import RecordFieldsSection, { type RecordField } from "@/components/form/RecordFieldsSection.vue"
import SavePreviewDialog, { type DiffRow } from "@/components/form/SavePreviewDialog.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { ApiError, get } from "@/api"
import { TABLE_TD as TD, TABLE_TH as TH } from "@/list/columns"
import { formatAmount, formatDay } from "@/list/format"
import { statusTone } from "@/list/tones"
import { errorsByField, type PreviewChange } from "@/loadEdit"
import {
	editableFields,
	laneText,
	MODE_LABELS,
	orderTone,
	payloadNote,
	stepNote,
	stopLine,
	truckDates,
	truckPrice,
	weightText,
	windowText,
	type OrderDetail,
	type SplitMode,
	type SplitPlan,
} from "@/modules/shipments"
import { useLive } from "@/realtime"
import type { RecordDraft } from "@/recordDraft"
import { useRecordTitle } from "@/recordTitle"
import { createOrderSave, newStop, orderChanges, orderDraft } from "@/shipmentEdit"
import { createWriteFlow, type WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

const props = defineProps<{ orderRef: string }>()
const router = useRouter()

const order = ref<OrderDetail | null>(null)
const splitOpen = ref(false) // the split plan (board 77) is open
const error = ref<ApiError | null>(null)
useRecordTitle(
	computed(() => order.value?.shipment_number),
	() => router.currentRoute.value.path,
)

// --- fields -------------------------------------------------------------------------------------------------------
const detailFields: RecordField[] = [
	{
		key: "shipper",
		label: __("Customer"),
		kind: "link",
		required: true,
		link: { doctype: "Shipper", titleField: "shipper_name" },
	},
	{ key: "customer_po", label: __("Customer PO") },
	{
		key: "equipment_type",
		label: __("Equipment"),
		kind: "link",
		link: { doctype: "Equipment Type", titleField: "equipment_name" },
		help: __("Fill Trucks uses its Max Payload."),
	},
	{
		key: "commodity",
		label: __("Commodity"),
		kind: "link",
		link: { doctype: "Commodity", titleField: "commodity_name" },
	},
	{ key: "temperature", label: __("Temperature") },
	{
		key: "weight_uom",
		label: __("Weight Unit"),
		kind: "link",
		link: { doctype: "UOM", titleField: "uom_name" },
	},
	{
		key: "currency",
		label: __("Currency"),
		kind: "link",
		link: { doctype: "Currency", titleField: "name" },
	},
	{
		key: "owner_user",
		label: __("Owner"),
		kind: "link",
		link: { doctype: "User", titleField: "full_name" },
	},
	{ key: "notes", label: __("Notes"), kind: "textarea", wide: true },
]
const record = computed<Record<string, unknown>>(() => (order.value ? { ...order.value } : {}))

const STOP_COLUMNS: RowColumn[] = [
	{
		key: "stop_type",
		label: __("Type"),
		width: "11%",
		kind: "select",
		options: ["Pickup", "Delivery"],
		required: true,
	},
	{
		key: "location",
		label: __("Facility"),
		width: "23%",
		kind: "link",
		required: true,
		link: { doctype: "TMS Location", titleField: "location_name" },
	},
	{ key: "window_start", label: __("Window From"), width: "17%", kind: "datetime" },
	{ key: "window_end", label: __("Window To"), width: "17%", kind: "datetime" },
	// The pickup carries what is delivered: worked out from the deliveries, not typed.
	{
		key: "weight",
		label: __("Weight"),
		width: "10%",
		kind: "number",
		fixed: isPickup,
		show: (_row, i) => weightText(deliveriesSum(i, "weight")),
	},
	{
		key: "pieces",
		label: __("Pallets"),
		width: "8%",
		kind: "number",
		fixed: isPickup,
		show: (_row, i) => String(deliveriesSum(i, "pieces")),
	},
	{ key: "reference", label: __("Reference"), width: "10%" },
]

function isPickup(row: Record<string, unknown>): boolean {
	return row.stop_type === "Pickup"
}
function deliveriesSum(_i: number, key: "weight" | "pieces"): number {
	const rows = (draft.value?.tables.stops ?? []) as Record<string, unknown>[]
	return rows.filter((r) => r.stop_type !== "Pickup").reduce((n, r) => n + (Number(r[key]) || 0), 0)
}

const headerItems = computed(() => {
	const o = order.value
	if (!o) return []
	return [
		{ label: __("Shipment Order"), value: o.shipment_number },
		{ label: __("Customer"), value: o.shipper_title || "—" },
		{ label: __("Customer PO"), value: o.customer_po || "—" },
		{
			label: __("Commodity"),
			value: o.commodity || "—",
		},
		{
			label: __("Temperature"),
			value: o.temperature || "—",
		},
		{ label: __("Equipment"), value: o.equipment_type || "—" },
		{ label: __("Status"), value: o.status },
	]
})
const totals = computed(() => {
	const o = order.value
	if (!o) return []
	return [
		{ label: __("Weight"), value: `${weightText(o.total_weight)} ${o.weight_uom || ""}`.trim() },
		{ label: __("Pallets"), value: String(o.total_pieces) },
		{ label: __("Deliveries"), value: String(o.deliveries) },
		{ label: __("Loads"), value: String(o.loads_count) },
		{ label: __("Total Sell"), value: o.loads_count ? formatAmount(o.total_sell, o.currency) : "—" },
	]
})

// --- reading the order, and keeping it current ---------------------------------------------------------------------
let reads = 0
const reloading = ref(false) // while a read replaces the draft, nothing can be typed that it would drop
async function fetchOrder() {
	const mine = ++reads
	const ref_ = props.orderRef
	reloading.value = true
	try {
		const fresh = await get<OrderDetail>("vecto.api.shipment_order.get", { name: ref_ })
		if (mine !== reads || ref_ !== props.orderRef) return
		error.value = null
		apply(fresh)
	} catch (e) {
		if (mine === reads && ref_ === props.orderRef)
			error.value =
				e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	} finally {
		if (mine === reads) reloading.value = false
	}
}
// A live read while you edit, split or preview a save waits for Load Latest, so the draft and the `modified` it saves
// against stay as you opened them.
const pending = ref<OrderDetail | null>(null)
let liveReads = 0
async function onLive() {
	const mine = ++liveReads
	const ref_ = props.orderRef
	try {
		const fresh = await get<OrderDetail>("vecto.api.shipment_order.get", { name: ref_ })
		if (mine !== liveReads || ref_ !== props.orderRef || !order.value) return
		const sameRights =
			fresh.can_edit === order.value.can_edit &&
			JSON.stringify(fresh.actions) === JSON.stringify(order.value.actions)
		if (fresh.modified === order.value.modified && sameRights) {
			// The same version: its loads (a carrier assigned, a delivery) and activity still move.
			order.value.loads = fresh.loads
			order.value.progress = fresh.progress
			order.value.activity = fresh.activity
			order.value.status = fresh.status
			order.value.status_color = fresh.status_color
			order.value.max_payload = fresh.max_payload
			order.value.payload_uom = fresh.payload_uom
			return
		}
		if (dirty.value || save.value.state.step !== "idle" || splitOpen.value) pending.value = fresh
		else apply(fresh)
	} catch {
		// A failed background read changes nothing on screen; the next event or poll tries again.
	}
}
useLive(onLive, () =>
	order.value
		? { doc: { doctype: "Shipment Order", name: order.value.name }, doctypes: ["Load Order"] }
		: null,
)

function apply(fresh: OrderDetail) {
	++liveReads
	pending.value = null
	order.value = fresh
	const editableNow = editableFields(fresh).size > 0
	original.value = editableNow ? orderDraft(fresh) : null
	draft.value = editableNow ? orderDraft(fresh) : null
}

async function loadLatest() {
	if (save.value.state.busy) return
	if (dirty.value) {
		dialog.danger({
			title: __("Load the latest version?"),
			message: __("Your unsaved changes to this order are dropped."),
			confirmLabel: __("Load Latest"),
			cancelLabel: __("Keep Editing"),
			onConfirm: () => {
				save.value.reset()
				closeSplit()
				void fetchOrder()
			},
		})
		return
	}
	save.value.reset()
	closeSplit()
	await fetchOrder()
}

const moreActions = computed(() => [
	// Not with unsaved edits: cancelling shows the saved order, which would drop them. Save or discard first.
	...(order.value?.actions.includes("cancel") && !dirty.value
		? [
				{
					label: __("Cancel Order"),
					icon: "lucide-x",
					onClick: () => {
						cancelReason.value = "" // a fresh reason each time, never another order's
						cancelOpen.value = true
					},
				},
			]
		: []),
	{
		label: __("Open in Desk"),
		icon: "lucide-external-link",
		onClick: () => order.value && (window.location.href = `/app/shipment-order/${order.value.name}`),
	},
])

// --- editing ------------------------------------------------------------------------------------------------------
const original = ref<RecordDraft | null>(null)
const draft = ref<RecordDraft | null>(null)
// While the split plan is open the order stays as saved: the loads are made from it, so it isn't edited meanwhile.
const editable = computed(() =>
	order.value && !splitOpen.value && !reloading.value ? editableFields(order.value) : new Set<string>(),
)
const save = ref(createOrderSave(props.orderRef))
const changes = computed(() =>
	original.value && draft.value && order.value
		? orderChanges(original.value, draft.value, order.value)
		: {},
)
const dirty = computed(() => Object.keys(changes.value).length > 0)
const fieldErrors = computed(() => errorsByField(save.value.state.errors))
const errorList = computed(() => save.value.state.errors.map((e) => e.message))

async function startSave() {
	if (!order.value || !dirty.value || save.value.state.step !== "idle") return
	const sent = JSON.stringify(changes.value)
	await save.value.runPreview(changes.value, order.value.modified)
	if ((save.value.state.step as string) === "preview" && JSON.stringify(changes.value) !== sent) {
		save.value.reset()
		toast.warning(__("You changed the order while the preview loaded. Save again to see it."))
	}
}
async function confirmSave() {
	if (!order.value) return
	await save.value.confirm(order.value.modified)
	if (save.value.state.step === "done") {
		const number = order.value.shipment_number
		const saved = (save.value.state.result as { order?: OrderDetail } | null)?.order
		save.value.reset()
		if (saved?.name === order.value.name) apply(saved)
		else await fetchOrder()
		toast.success(__("Saved {0}", [number]))
	}
}

const LABELS: Record<string, string> = {
	shipper: __("Customer"),
	customer_po: __("Customer PO"),
	commodity: __("Commodity"),
	equipment_type: __("Equipment"),
	temperature: __("Temperature"),
	currency: __("Currency"),
	weight_uom: __("Weight Unit"),
	owner_user: __("Owner"),
	notes: __("Notes"),
	stops: __("Stops"),
	total_weight: __("Weight"),
	deliveries: __("Deliveries"),
	status: __("Status"),
	load_number: __("Load"),
}
function showValue(field: string, value: unknown, side: "from" | "to"): string {
	if (field === "stops") {
		const preview = save.value.state.preview as { order?: OrderDetail } | null
		const rows = (side === "from" ? order.value : preview?.order)?.stops ?? []
		return rows.length
			? rows
					.map(
						(s) =>
							`${__(s.stop_type)} · ${s.location_title || "—"} · ${windowText(s.window_start, s.window_end, s.time_zone_abbr)} · ${weightText(s.weight)} · ${__("{0} pallets", [String(s.pieces || 0)])} · ${s.reference || "—"}`,
					)
					.join("; ")
			: __("None")
	}
	if (field === "shipper") {
		const preview = save.value.state.preview as { order?: OrderDetail } | null
		const source = side === "from" ? order.value : preview?.order
		if (source && source.shipper === value && source.shipper_title) return source.shipper_title
	}
	if (value === null || value === undefined || value === "") return "—"
	if (field === "total_weight") return weightText(Number(value))
	return String(value)
}
const diffRows = computed<DiffRow[]>(() => {
	const list: PreviewChange[] = save.value.state.preview?.preview?.changes ?? []
	return list.map((c) => ({
		label: LABELS[c.field] ?? c.field,
		from: showValue(c.field, c.from, "from"),
		to: showValue(c.field, c.to, "to"),
	}))
})

// --- split into loads (board 77) ----------------------------------------------------------------------------------
const mode = ref<SplitMode>("per_delivery")
const split = shallowRef(createWriteFlow("vecto.api.shipment_order.split"))
const plan = computed<SplitPlan | null>(
	() => (split.value.state.preview?.plan as SplitPlan | undefined) ?? null,
)
const planWarnings = computed<string[]>(
	() => (split.value.state.preview?.warnings as string[] | undefined) ?? [],
)
const planNote = computed(() => {
	const sheets = [...new Set((plan.value?.trucks ?? []).map((t) => t.sheet).filter(Boolean))]
	const each = __("Each load gets the pickup and its deliveries.")
	return sheets.length
		? `${each} ${__("Sell price comes from Rate Sheet {0}.", [sheets.join(", ")])}`
		: each
})
const modeButtons = computed(() =>
	(Object.keys(MODE_LABELS) as SplitMode[]).map((m) => ({
		label: MODE_LABELS[m],
		value: m,
		disabled: m === "fill_payload" && !order.value?.max_payload,
	})),
)
function previewSplit() {
	if (!order.value) return
	void split.value.runPreview({ name: order.value.name, mode: mode.value, modified: order.value.modified })
}
function openSplit() {
	split.value = createWriteFlow("vecto.api.shipment_order.split")
	if (!order.value?.max_payload) mode.value = "per_delivery" // Fill Trucks needs this order's payload
	splitOpen.value = true
	previewSplit()
}
function setMode(m: SplitMode) {
	if (m === mode.value || split.value.state.busy) return
	mode.value = m
	// A new plan, a new key: the first one's commit never went out (Confirm is only for the plan on screen).
	if (!split.value.state.uncertain) split.value = createWriteFlow("vecto.api.shipment_order.split")
	previewSplit()
}
function closeSplit() {
	if (split.value.state.busy) return
	splitOpen.value = false
	if (pending.value && !dirty.value) apply(pending.value)
}
async function confirmSplit() {
	const preview = split.value.state.preview
	if (!preview || !order.value) return
	const flow = split.value
	const ref_ = props.orderRef
	const name = order.value.name
	// The plan's own `confirm` value goes back: the server creates the loads only if the plan is still this one.
	split.value.state.args = { ...split.value.state.args, confirm: preview.confirm }
	await flow.confirm()
	// Another order opened meanwhile: its page isn't this split's to change.
	if (ref_ !== props.orderRef || flow !== split.value || order.value?.name !== name) return
	const result = split.value.state.result as
		(WriteResult & { order?: OrderDetail; loads?: { load_number: string }[] }) | null
	if (split.value.state.step === "done" && result) {
		splitOpen.value = false
		toast.success(
			__("Created {0} loads: {1}", [
				String(result.loads?.length ?? 0),
				(result.loads ?? []).map((l) => l.load_number).join(", "),
			]),
		)
		if (result.order?.name === name) apply(result.order)
		else await fetchOrder()
	}
}

// --- cancel -------------------------------------------------------------------------------------------------------
const cancelOpen = ref(false)
const cancelReason = ref("")
function onCancelled(result: WriteResult) {
	const after = result.order as OrderDetail | undefined
	cancelReason.value = ""
	toast.success(__("{0} cancelled", [order.value?.shipment_number ?? ""]))
	if (after && after.name === order.value?.name) apply(after)
	else void fetchOrder()
}

// --- leaving with unsaved changes, keyboard -----------------------------------------------------------------------
function guard(to: RouteLocationNormalized) {
	if (!dirty.value) return true
	dialog.danger({
		title: __("Discard unsaved changes?"),
		message: __("Your changes to this order haven’t been saved. If you leave now they are lost."),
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
onBeforeRouteUpdate((to, from) => (to.params.orderRef === from.params.orderRef ? true : guard(to)))

function onKey(event: KeyboardEvent) {
	if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
		event.preventDefault()
		if (dirty.value) startSave()
	}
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
	() => props.orderRef,
	(ref_) => {
		save.value = createOrderSave(ref_)
		order.value = pending.value = null
		original.value = draft.value = null
		error.value = null
		splitOpen.value = false
		cancelOpen.value = false
		cancelReason.value = ""
		fetchOrder()
	},
	{ immediate: true },
)
</script>
