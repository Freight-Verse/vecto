<template>
	<!-- Add Charge (brief 0038 part 2, boards 220–220b): a charge code with its defaults, the hours at a stop for an
	     hourly code, each side's rate, a description and a receipt; then the preview says whether it waits for
	     approval and where it goes. -->
	<WritePreviewDialog
		v-model:open="open"
		method="vecto.api.charge.add"
		:args="args"
		:title="__('Add Charge to {0}', [load.load_number])"
		:subtitle="
			load.charges?.planned_now
				? __('The load isn\'t delivered yet, so this charge is Planned and approved.')
				: __('The load is {0}, so this charge is Unplanned.', [__(load.status)])
		"
		:confirm-label="__('Add Charge')"
		:disabled="!ready"
		:label="label"
		:show="show"
		@done="emit('done')"
	>
		<div v-if="codesError" class="text-meta text-vecto-danger-ink" role="alert">
			{{ __("Charge codes couldn't load.") }} {{ codesError }}
		</div>
		<label class="flex flex-col gap-1">
			<span :class="LBL">{{ __("Charge Code") }} *</span>
			<Select v-model="codeName" :options="codeOptions" :placeholder="__('Choose a charge code')" />
			<span v-if="code" :class="HELP">{{ codeSummary(code, load.currency) }}</span>
		</label>

		<template v-if="hourly">
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Hours at Stop") }}</span>
				<Select v-model="stop" :options="stopOptions" :placeholder="__('Choose a stop')" />
			</label>
			<div v-if="suggestion?.errors?.length" class="text-meta text-vecto-warning-ink" role="status">
				{{ suggestion.errors[0].message }} {{ suggestion.errors[0].hint || "" }}
			</div>
			<template v-else-if="suggestion">
				<dl
					class="grid grid-cols-5 gap-2 rounded-4 border border-vecto-line bg-vecto-surface px-2.5 py-2"
				>
					<div v-for="t in times" :key="t.label">
						<dt class="text-label text-vecto-ink-muted">{{ t.label }}</dt>
						<dd class="font-medium tabular-nums">{{ t.value }}</dd>
					</div>
				</dl>
				<div class="flex items-center gap-3">
					<span class="flex-1 text-meta text-vecto-ink-secondary">{{ suggestionText }}</span>
					<Button
						:label="__('Use {0} h', [formatNumber(suggestion.quantity ?? 0, 2)])"
						:disabled="!suggestion.quantity"
						@click="quantity = String(suggestion.quantity)"
					/>
				</div>
			</template>
		</template>

		<div class="grid grid-cols-2 gap-3">
			<label v-if="!percent" class="flex flex-col gap-1">
				<span :class="LBL">{{ hourly ? __("Hours") : __("Quantity") }} *</span>
				<TextInput v-model="quantity" type="number" inputmode="decimal" class="text-right" />
			</label>
			<label v-else class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Percent of Linehaul") }} *</span>
				<TextInput v-model="customerRate" type="number" inputmode="decimal" />
			</label>
			<div class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Billable To") }}</span>
				<TabButtons v-model="billableTo" :options="sideOptions" :aria-label="__('Billable To')" />
			</div>
		</div>

		<div v-if="!percent" class="grid grid-cols-2 gap-3">
			<label v-if="onCustomer(billableTo)" class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Customer Rate") }} *</span>
				<TextInput v-model="customerRate" type="number" inputmode="decimal" />
			</label>
			<label v-if="onCarrier(billableTo)" class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Carrier Rate") }} *</span>
				<TextInput v-model="carrierRate" type="number" inputmode="decimal" />
			</label>
		</div>

		<label class="flex flex-col gap-1">
			<span :class="LBL">{{ __("Description") }}</span>
			<TextInput v-model="description" :placeholder="__('Shown on the invoice line')" />
		</label>

		<div class="flex flex-col gap-1">
			<span :class="LBL">
				{{
					code?.needs_receipt
						? __("Receipt (needed for automatic approval)")
						: __("Receipt (optional)")
				}}
			</span>
			<div
				class="flex items-center gap-2 rounded-4 border border-dashed border-vecto-line px-2.5 py-2 text-meta text-vecto-ink-muted"
			>
				<VIcon name="upload" :size="14" />
				<a
					v-if="receipt"
					:href="receipt"
					target="_blank"
					rel="noopener"
					class="min-w-0 flex-1 truncate text-vecto-ink hover:underline"
					>{{ receipt.split("/").pop() }}</a
				>
				<span v-else class="flex-1">{{ __("A PDF or photo of the receipt") }}</span>
				<FileUploader doctype="Load Order" :docname="load.name" :private="true" @success="onUploaded">
					<template #default="{ openFileSelector, uploading, progress }">
						<Button
							:label="
								uploading
									? __('Uploading {0}%', [progress])
									: receipt
										? __('Replace Receipt')
										: __('Attach Receipt')
							"
							:loading="uploading"
							@click="openFileSelector"
						/>
					</template>
				</FileUploader>
			</div>
		</div>

		<div class="flex items-center justify-between text-meta">
			<span class="text-vecto-ink-muted">{{ __("Total") }}</span>
			<span class="font-semibold tabular-nums">{{ totalText }}</span>
		</div>

		<template #preview="{ result }">
			<div
				v-for="(note, i) in notesOf(result)"
				:key="i"
				class="rounded-4 px-3 py-2"
				:class="
					result?.approval === 'Pending' && i === 0
						? 'bg-vecto-warning-tint text-vecto-warning-ink'
						: 'bg-vecto-surface text-vecto-ink-secondary'
				"
			>
				{{ note }}
			</div>
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Button, FileUploader, Select, TabButtons, TextInput } from "frappe-ui"
import VIcon from "@/components/VIcon.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get } from "@/api"
import { formatAmount, formatNumber } from "@/list/format"
import {
	chargeTotals,
	codeSummary,
	hoursText,
	onCarrier,
	onCustomer,
	type BillableTo,
	type ChargeCode,
	sideChoices,
	type ChargeCodes,
} from "@/modules/charges"
import { notesOf } from "@/settings"
import { __ } from "@/translate"
import type { LoadSummary } from "@/types"

const props = defineProps<{ load: LoadSummary }>()
const emit = defineEmits<{ done: [] }>()
const open = defineModel<boolean>("open", { default: false })

const LBL = "text-meta text-vecto-ink-muted"
const HELP = "text-label text-vecto-ink-muted"

type Suggestion = {
	quantity: number | null
	hours: number | null
	free: number | null
	arrival: string | null
	departure: string | null
	window_start: string | null
	window_end: string | null
	errors: { code: string; message: string; hint?: string | null }[]
}

const codes = ref<ChargeCode[]>([])
const codesError = ref("")
const codeName = ref("")
const stop = ref("")
const suggestion = ref<Suggestion | null>(null)
const quantity = ref("1")
const customerRate = ref("")
const carrierRate = ref("")
const billableTo = ref<BillableTo>("Both")
const description = ref("")
const receipt = ref("")

const code = computed(() => codes.value.find((c) => c.name === codeName.value) ?? null)
const hourly = computed(() => code.value?.quantity_from === "Hours at Stop")
const percent = computed(() => code.value?.charge_type === "Percent of Linehaul")
const codeOptions = computed(() => codes.value.map((c) => ({ label: c.accessorial_name, value: c.name })))
const stopOptions = computed(() =>
	(props.load.stops ?? []).map((s) => ({
		label: __("Stop {0} · {1}", [s.sequence, s.location_title || s.stop_type]),
		value: String(s.sequence),
	})),
)
const sides = ref<string[]>([])
const sideOptions = computed(() => sideChoices(sides.value, percent.value))

// Each time it opens: fresh inputs and the active codes.
watch(
	open,
	async (isOpen) => {
		if (!isOpen) return
		codeName.value = ""
		stop.value = ""
		suggestion.value = null
		quantity.value = "1"
		description.value = ""
		receipt.value = ""
		codesError.value = ""
		try {
			const got = await get<ChargeCodes>("vecto.api.charge.search")
			codes.value = got.codes
			sides.value = got.options.billable_to
		} catch (e) {
			codesError.value = e instanceof Error ? e.message : String(e)
		}
	},
	{ immediate: true },
)

// A code brings its defaults: side, the two rates.
watch(code, (c) => {
	if (!c) return
	billableTo.value = c.billable_to || "Both"
	customerRate.value = String(c.default_amount ?? 0)
	carrierRate.value = String(c.default_carrier_amount || c.default_amount || 0)
	suggestion.value = null
	stop.value = ""
})

// The description this dialog wrote from a stop's times: replaced when the stop or charge changes, kept once typed over.
let suggested = ""
watch([stop, codeName], async ([s, name]) => {
	suggestion.value = null
	if (suggested && description.value === suggested) description.value = ""
	suggested = ""
	if (!s || !name || !hourly.value) return
	const asked = `${s}|${name}`
	const got = await get<Suggestion>("vecto.api.charge.suggest_quantity", {
		load: props.load.name,
		accessorial: name,
		stop: Number(s),
	})
	if (`${stop.value}|${codeName.value}` !== asked) return // a later choice wins
	suggestion.value = got
	if (got.quantity && !description.value) {
		const place = props.load.stops?.find((x) => String(x.sequence) === s)?.location_title
		description.value = __("Stop {0} · {1}, {2} at stop", [s, place || "", hoursText(got.hours)])
		suggested = description.value
	}
})

const clock = (v: string | null) => (v ? v.slice(11, 16) : "—")
const times = computed(() => {
	const g = suggestion.value
	if (!g) return []
	return [
		{ label: __("Arrived"), value: clock(g.arrival) },
		{
			label: __("Appointment"),
			value: g.window_start ? `${clock(g.window_start)} – ${clock(g.window_end)}` : "—",
		},
		{ label: __("Departed"), value: clock(g.departure) },
		{ label: __("At Stop"), value: hoursText(g.hours) },
		{ label: __("Free Time"), value: hoursText(g.free) },
	]
})
const suggestionText = computed(() => {
	const g = suggestion.value
	if (!g || g.hours === null) return ""
	const billable = Math.max(0, (g.hours ?? 0) - (g.free ?? 0))
	return __("{0} at stop − {1} free = {2}, rounded up to the quarter hour: {3} h", [
		hoursText(g.hours),
		hoursText(g.free),
		hoursText(billable),
		formatNumber(g.quantity ?? 0, 2),
	])
})

const num = (v: string) => (v === "" ? NaN : Number(v))
const totals = computed(() =>
	percent.value
		? { sell: 0, buy: 0 }
		: chargeTotals(
				num(quantity.value) || 0,
				num(customerRate.value) || 0,
				num(carrierRate.value) || 0,
				billableTo.value,
			),
)
const totalText = computed(() => {
	if (percent.value) return __("{0}% of linehaul", [customerRate.value || "0"])
	const parts = []
	if (onCustomer(billableTo.value))
		parts.push(__("Customer {0}", [formatAmount(totals.value.sell, props.load.currency)]))
	if (onCarrier(billableTo.value))
		parts.push(__("Carrier {0}", [formatAmount(totals.value.buy, props.load.currency)]))
	return parts.join(" · ")
})

function onUploaded(file: { file_url: string }) {
	receipt.value = file.file_url
}

const ready = computed(() => {
	if (!code.value) return false
	if (percent.value) return num(customerRate.value) >= 0
	if (!(num(quantity.value) > 0)) return false
	if (onCustomer(billableTo.value) && !(num(customerRate.value) >= 0)) return false
	if (onCarrier(billableTo.value) && !(num(carrierRate.value) >= 0)) return false
	return true
})

const args = computed(() => ({
	load: props.load.name,
	accessorial: codeName.value,
	quantity: percent.value ? undefined : num(quantity.value),
	rate: onCustomer(billableTo.value) || percent.value ? num(customerRate.value) : undefined,
	carrier_rate: !percent.value && onCarrier(billableTo.value) ? num(carrierRate.value) : undefined,
	billable_to: billableTo.value,
	description: description.value || undefined,
	receipt: receipt.value || undefined,
}))

const LABELS: Record<string, string> = {
	charge: __("Charge"),
	total_sell: __("Approved Sell"),
	total_buy: __("Approved Buy"),
	margin: __("Margin"),
}
function label(field: string) {
	return LABELS[field] ?? field
}
function show(field: string, value: unknown) {
	if (value === null || value === undefined || value === "") return "—"
	if (field in LABELS && field !== "charge") return formatAmount(Number(value), props.load.currency)
	return String(value)
}
</script>
