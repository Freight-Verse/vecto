<template>
	<!-- Details tab (canvas board 11): Load Details grid and Stops. Editable while the load is before Dispatched
	     (ADR-0009); errors from the server show on their fields with a summary above (board 41). -->
	<div
		v-if="errorList.length"
		role="alert"
		class="flex items-start gap-2.5 rounded-4 bg-vecto-danger-tint px-3 py-2.5 text-vecto-danger-ink"
	>
		<span class="lucide-circle-alert mt-px size-4 shrink-0" aria-hidden="true" />
		<div class="flex-1">
			<div class="font-semibold">
				{{
					errorList.length === 1
						? __("Fix 1 field before saving")
						: __("Fix {0} fields before saving", [errorList.length])
				}}
			</div>
			<div v-for="(message, i) in errorList" :key="i">{{ message }}</div>
		</div>
	</div>

	<section
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="load-details"
	>
		<h2 id="load-details" class="mb-2.5 font-semibold">{{ __("Load Details") }}</h2>
		<div class="grid grid-cols-4 gap-x-3.5 gap-y-2.5">
			<div v-for="field in fields" :key="field.key" class="flex min-w-0 flex-col gap-0.75">
				<label :for="`f-${field.key}`" class="text-meta text-vecto-ink-muted">
					{{ field.label }}<span v-if="field.required" class="text-vecto-danger-ink"> *</span>
				</label>
				<template v-if="draft && field.edit">
					<LinkValue
						v-if="field.edit.kind === 'link'"
						:id="`f-${field.key}`"
						:label="field.label"
						:doctype="field.edit.doctype"
						:title-field="field.edit.titleField"
						:model-value="String(draft.fields[field.key as DetailField] ?? '')"
						:title="titles[field.key] ?? field.value ?? undefined"
						:class="invalid(field.key)"
						@update:model-value="(v, t) => setField(field.key as DetailField, v || null, t)"
					/>
					<Select
						v-else-if="field.edit.kind === 'select'"
						:id="`f-${field.key}`"
						:model-value="(draft.fields[field.key as DetailField] as string) || null"
						:options="field.edit.options"
						:class="invalid(field.key)"
						@update:model-value="
							(v) => setField(field.key as DetailField, v == null ? null : String(v))
						"
					/>
					<TextInput
						v-else
						:id="`f-${field.key}`"
						:type="field.edit.kind === 'number' ? 'number' : 'text'"
						:model-value="draft.fields[field.key as DetailField] ?? ''"
						:class="invalid(field.key)"
						:aria-invalid="!!fieldErrors[field.key] || undefined"
						@update:model-value="(v) => setField(field.key as DetailField, v === '' ? null : v)"
					/>
				</template>
				<div
					v-else
					:id="`f-${field.key}`"
					class="flex h-7 min-w-0 items-center truncate rounded-3 bg-vecto-surface px-2 text-vecto-ink-secondary"
				>
					<RouterLink
						v-if="field.to && field.value"
						:to="field.to"
						class="truncate text-vecto-ink hover:underline"
						>{{ field.value }}</RouterLink
					>
					<template v-else>{{ field.value || "—" }}</template>
				</div>
				<span v-if="fieldErrors[field.key]" class="text-meta text-vecto-danger-ink">{{
					fieldErrors[field.key]
				}}</span>
			</div>
		</div>
	</section>

	<section
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="load-stops"
	>
		<div class="mb-2 flex items-center justify-between">
			<h2 id="load-stops" class="font-semibold">{{ __("Stops") }}</h2>
			<Button v-if="draft" :label="__('Add Stop')" @click="addStop" />
		</div>
		<table class="w-full table-fixed border-separate border-spacing-0">
			<thead>
				<tr>
					<th v-for="col in columns" :key="col.label" scope="col" :class="[TH, col.width]">
						<span :class="col.hidden ? 'sr-only' : ''">{{ col.label }}</span>
					</th>
				</tr>
			</thead>
			<tbody v-if="draft">
				<tr v-for="(stop, i) in draft.stops" :key="stop.key">
					<td :class="EDIT_TD" class="!px-2 leading-7">{{ i + 1 }}</td>
					<td :class="EDIT_TD">
						<Select
							class="w-full"
							:model-value="stop.stop_type"
							:options="STOP_TYPES"
							:aria-label="__('Stop {0} Type', [i + 1])"
							@update:model-value="(v) => (stop.stop_type = v == null ? null : String(v))"
						/>
					</td>
					<td :class="EDIT_TD">
						<LinkValue
							class="w-full"
							:label="__('Location')"
							doctype="TMS Location"
							title-field="location_name"
							:model-value="stop.location || ''"
							:title="titles[`stop:${stop.key}:location`] ?? undefined"
							:class="invalid(`stops.${i + 1}.location`)"
							@update:model-value="(v, t) => setStop(stop, v, t)"
						/>
					</td>
					<td :class="EDIT_TD">
						<div class="flex flex-col gap-1">
							<DateTimePicker
								:model-value="stop.window_start || ''"
								:placeholder="__('From')"
								@update:model-value="(v: string) => (stop.window_start = v || null)"
							/>
							<DateTimePicker
								:model-value="stop.window_end || ''"
								:placeholder="__('To')"
								:class="invalid(`stops.${i + 1}.window_end`)"
								@update:model-value="(v: string) => (stop.window_end = v || null)"
							/>
							<span
								v-if="zoneOf(stop)"
								class="text-label text-vecto-ink-muted"
								:title="zoneOf(stop)?.name"
							>
								{{ __("Local time · {0}", [zoneOf(stop)?.abbr ?? ""]) }}
							</span>
						</div>
						<span
							v-if="fieldErrors[`stops.${i + 1}.window_end`]"
							class="text-meta text-vecto-danger-ink"
						>
							{{ fieldErrors[`stops.${i + 1}.window_end`] }}
						</span>
					</td>
					<td :class="EDIT_TD">
						<TextInput
							:model-value="stop.contact_name ?? ''"
							:placeholder="__('Contact')"
							:aria-label="__('Stop {0} Contact', [i + 1])"
							@update:model-value="(v: string) => (stop.contact_name = v || null)"
						/>
					</td>
					<td :class="EDIT_TD">
						<LinkValue
							class="w-full"
							:label="__('Appointment')"
							doctype="Appointment Status"
							title-field="status_name"
							:model-value="stop.appointment_status || ''"
							@update:model-value="(v) => (stop.appointment_status = v || null)"
						/>
					</td>
					<td :class="EDIT_TD">
						<Dropdown :options="stopActions(i)" placement="right">
							<Button
								variant="ghost"
								icon="lucide-more-horizontal"
								:aria-label="__('Stop {0} actions', [i + 1])"
							/>
						</Dropdown>
					</td>
				</tr>
				<tr v-if="!draft.stops.length">
					<td :class="TD" colspan="7" class="text-vecto-ink-muted">
						{{ __("No stops yet. Add one.") }}
					</td>
				</tr>
			</tbody>
			<tbody v-else>
				<tr v-for="(stop, i) in load.stops" :key="stop.name">
					<td :class="TD">{{ i + 1 }}</td>
					<td :class="TD">{{ __(stop.stop_type) }}</td>
					<td :class="TD" :title="place(stop)">{{ place(stop) }}</td>
					<td :class="TD" :title="stop.time_zone || undefined">
						{{ formatWindow(stop.window_start, stop.window_end, stop.time_zone_abbr) }}
					</td>
					<td :class="TD" :title="stop.contact_phone || undefined">
						{{ stop.contact_name || "—" }}
					</td>
					<td :class="[TD, APPOINTMENT_TONE[stop.appointment_category || 'Not Needed']]">
						{{ stop.appointment_status ? __(stop.appointment_status) : "—" }}
					</td>
					<!-- Record Actual Time stays here after the arrival, for the departure (brief 0035). -->
					<td v-if="load.can_record_stop_time" :class="TD" class="!px-1">
						<Dropdown
							:options="[
								{
									label: __('Record Actual Time'),
									icon: 'lucide-clock',
									onClick: () => emit('record-time', stop.name),
								},
							]"
							placement="right"
						>
							<Button
								variant="ghost"
								icon="lucide-more-horizontal"
								:aria-label="__('Stop {0} actions', [i + 1])"
							/>
						</Dropdown>
					</td>
				</tr>
				<tr v-if="!load.stops.length">
					<td :class="TD" :colspan="columns.length" class="text-vecto-ink-muted">
						{{ __("No stops yet.") }}
					</td>
				</tr>
			</tbody>
		</table>
		<p v-if="stopErrors.length" role="alert" class="mt-1.5 text-meta text-vecto-danger-ink">
			{{ stopErrors.join(" ") }}
		</p>
	</section>
</template>

<script setup lang="ts">
import { RouterLink } from "vue-router"
import { computed } from "vue"
import { Button, DateTimePicker, Dropdown, Select, TextInput } from "frappe-ui"
import LinkValue from "@/components/list/LinkValue.vue"
import { __ } from "@/translate"
import { asOptions, loadTypes, stopTypes } from "@/vocabulary"
import { formatNumber, formatStamp, formatWeight, formatWindow, uomSymbol } from "@/list/format"
import { newStop, type DetailField, type Draft, type DraftStop, type Titles } from "@/loadEdit"
import type { LoadStop, LoadSummary } from "@/types"

const props = defineProps<{
	load: LoadSummary
	fieldErrors?: Record<string, string> // server errors by field path
	otherErrors?: string[] // errors without a field
}>()
// The editable copy; null when the load can't be edited.
const draft = defineModel<Draft | null>("draft", { default: null })
const titles = defineModel<Titles>("titles", { default: () => ({}) })
const emit = defineEmits<{ "record-time": [stop: string] }>()

const fieldErrors = computed(() => props.fieldErrors ?? {})
const errorList = computed(() => [...Object.values(fieldErrors.value), ...(props.otherErrors ?? [])])
const stopErrors = computed(() =>
	Object.entries(fieldErrors.value)
		.filter(([k]) => k.startsWith("stops") && !k.endsWith(".window_end") && !k.endsWith(".location"))
		.map(([, v]) => v),
)

// Canvas `.t2`: 30 px rows, 8 px padding, muted 12 px headers on the surface colour.
const TH =
	"h-row border-b border-vecto-line bg-vecto-surface px-2 py-0 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "h-row truncate border-b border-vecto-line px-2 py-0 [tr:last-child>&]:border-b-0"
const EDIT_TD =
	"min-w-0 border-b border-vecto-line px-1 py-1 align-top [tr:last-child>&]:border-b-0 [&>*]:min-w-0"
const STOP_TYPES = asOptions(stopTypes())
const LOAD_TYPES = asOptions(loadTypes())
// Appointment Status names are configurable (ADR-0006); the colour follows the fixed category.
const APPOINTMENT_TONE: Record<string, string> = {
	"Not Needed": "text-vecto-ink-muted",
	Needed: "text-vecto-warning-ink",
	Requested: "text-vecto-info-ink",
	Confirmed: "text-vecto-success-ink",
}

// The facility zone of a saved stop at its saved location (a moved or new stop shows it after Save).
function zoneOf(stop: { name?: string; location: string | null }) {
	const saved = props.load.stops.find((s) => s.name === stop.name)
	if (!saved?.time_zone || saved.location !== stop.location) return null
	return { name: saved.time_zone, abbr: saved.time_zone_abbr || saved.time_zone }
}

const columns = computed(() => [
	{ label: "#", width: "w-[5%]" },
	{ label: __("Stop Type"), width: draft.value ? "w-[13%]" : "w-[12%]" },
	{ label: __("Location"), width: draft.value ? "w-[26%]" : "w-[31%]" },
	{
		label: draft.value ? __("Appointment Window (Local)") : __("Appointment Window"),
		width: draft.value ? "w-[22%]" : "w-[25%]",
	},
	{ label: __("Contact"), width: "w-[13%]" },
	{ label: __("Appointment"), width: draft.value ? "w-[15%]" : "w-[14%]" },
	...(draft.value || props.load.can_record_stop_time
		? [{ label: __("Actions"), width: "w-10", hidden: true }]
		: []),
])

type Edit =
	| { kind: "link"; doctype: string; titleField: string }
	| { kind: "select"; options: { label: string; value: string }[] }
	| { kind: "text" | "number" }
type Field = {
	key: string
	label: string
	value: string | null
	required?: boolean
	edit?: Edit
	to?: { name: string; params: Record<string, string> }
}

const fields = computed<Field[]>(() => {
	const l = props.load
	const link = (doctype: string, titleField: string): Edit => ({ kind: "link", doctype, titleField })
	const text: Edit = { kind: "text" }
	const number: Edit = { kind: "number" }
	return [
		{
			key: "shipper",
			label: __("Customer"),
			value: l.shipper_title,
			required: true,
			edit: link("Shipper", "shipper_name"),
		},
		{ key: "po_number", label: __("PO Number"), value: l.po_number, edit: text },
		// A load split from a shipment order links back to it (brief 0045); set only by the split.
		...(l.shipment_order
			? [
					{
						key: "shipment_order",
						label: __("Shipment Order"),
						value: l.shipment_number || null,
						to: { name: "shipment", params: { orderRef: l.shipment_number || l.shipment_order } },
					},
				]
			: []),
		{
			key: "load_type",
			label: __("Load Type"),
			value: l.load_type,
			required: true,
			edit: { kind: "select", options: LOAD_TYPES },
		},
		{
			key: "commodity",
			label: __("Commodity"),
			value: l.commodity,
			edit: link("Commodity", "commodity_name"),
		},
		{
			key: "weight",
			label: l.weight_uom ? __("Weight ({0})", [uomSymbol(l.weight_uom)]) : __("Weight"),
			value: l.weight ? formatWeight(l.weight, l.weight_uom) : null,
			required: true,
			edit: number,
		},
		{ key: "pieces", label: __("Pieces"), value: l.pieces ? formatNumber(l.pieces) : null, edit: number },
		{
			key: "dispatcher",
			label: __("Dispatcher"),
			value: l.dispatcher_title || l.dispatcher,
			edit: link("User", "full_name"),
		},
		{ key: "created", label: __("Created"), value: formatStamp(l.creation) },
		{
			key: "equipment_type",
			label: __("Equipment"),
			value: l.equipment_type,
			edit: link("Equipment Type", "equipment_name"),
		},
		{ key: "miles", label: __("Miles"), value: l.miles ? formatNumber(l.miles) : null, edit: number },
		// Every amount on the load is in this currency; it changes only while details are editable (brief 0018).
		{
			key: "currency",
			label: __("Currency"),
			value: l.currency,
			required: true,
			edit: link("Currency", "currency_name"),
		},
	]
})

function invalid(path: string) {
	return fieldErrors.value[path] ? "rounded-3 ring-1 ring-vecto-danger" : ""
}

function setField(field: DetailField, value: string | number | null, title?: string) {
	if (!draft.value) return
	draft.value.fields[field] = value
	if (title !== undefined) titles.value = { ...titles.value, [field]: title }
}

function setStop(stop: DraftStop, value: string, title: string) {
	stop.location = value || null
	titles.value = { ...titles.value, [`stop:${stop.key}:location`]: title }
}

function addStop() {
	draft.value?.stops.push(newStop())
}

function stopActions(i: number) {
	const stops = draft.value?.stops ?? []
	const move = (to: number) => {
		const [row] = stops.splice(i, 1)
		stops.splice(to, 0, row)
	}
	return [
		...(i > 0 ? [{ label: __("Move Up"), icon: "lucide-arrow-up", onClick: () => move(i - 1) }] : []),
		...(i < stops.length - 1
			? [{ label: __("Move Down"), icon: "lucide-arrow-down", onClick: () => move(i + 1) }]
			: []),
		{ label: __("Remove Stop"), icon: "lucide-trash-2", onClick: () => stops.splice(i, 1) },
	]
}

function place(stop: LoadStop) {
	return [stop.location_title, stop.location_place].filter(Boolean).join(", ") || "—"
}
</script>
