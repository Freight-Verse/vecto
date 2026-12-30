<template>
	<!-- Counter offer on a Pending tender (brief 0033, boards 203, 203a, 203b): rate, who countered, an optional new
	     expiry and note; then the preview with the margin before and after. A Low margin warns, never refuses. -->
	<WritePreviewDialog
		v-model:open="open"
		method="vecto.api.tender.counter"
		:args="args"
		:title="__('Counter {0} · {1}', [tender.tender_number, tender.carrier_title || tender.carrier])"
		:subtitle="nowLine"
		:confirm-label="__('Record Counter')"
		:disabled="!validRate"
		:label="label"
		:show="show"
		@done="onDone"
	>
		<template #default>
			<div class="grid grid-cols-2 gap-3">
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted"
						>{{ __("Rate ({0})", [currency || ""]) }} *</span
					>
					<TextInput
						type="number"
						:model-value="rate ?? ''"
						:aria-invalid="rate !== null && !validRate ? true : undefined"
						@update:model-value="(v: string) => (rate = v === '' ? null : Number(v))"
					/>
					<span v-if="rate !== null && !validRate" class="text-label text-vecto-danger-ink">
						{{ __("Enter a rate above 0.") }}
					</span>
				</label>
				<div class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Side") }}</span>
					<TabButtons v-model="side" :options="SIDES" :aria-label="__('Who Countered')" />
				</div>
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">
						{{ zoneLabel ? __("New Expiry ({0})", [zoneLabel]) : __("New Expiry") }}
					</span>
					<DateTimePicker
						:model-value="expiry"
						:placeholder="keepExpiry"
						@update:model-value="(v: string) => (expiry = v || '')"
					/>
				</label>
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Notes") }}</span>
					<Textarea v-model="notes" :rows="1" :placeholder="__('Optional')" />
				</label>
			</div>
		</template>
		<template #preview="{ result }">
			<div v-if="marginOf(result)" class="grid grid-cols-[34%_33%_33%] px-2.5 text-shell">
				<span class="text-vecto-ink-secondary">{{ __("Margin") }}</span>
				<span class="text-vecto-ink-muted">
					{{ marginLine(marginOf(result)!.now) }}
					<MarginBandPill :band="marginOf(result)!.now?.band" />
				</span>
				<span class="font-medium">
					{{ marginLine(marginOf(result)!.after) }}
					<MarginBandPill :band="marginOf(result)!.after?.band" />
				</span>
			</div>
			<div
				v-if="lowWarning(result)"
				role="status"
				class="rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
			>
				{{ lowWarning(result) }}
			</div>
			<p class="text-label text-vecto-ink-muted">{{ keepLine }}</p>
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { DateTimePicker, TabButtons, Textarea, TextInput, toast } from "frappe-ui"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import MarginBandPill from "@/components/loads/MarginBandPill.vue"
import { formatAmount, formatWallStamp } from "@/list/format"
import { parseServerTime, siteZoneLabel } from "@/siteTime"
import { BANDS, marginText, type MarginBand } from "@/marginBand"
import { __ } from "@/translate"
import type { LoadTender } from "@/types"

type MarginAt = { rate: number; margin: number; margin_pct: number; band: MarginBand | null } | null
type CounterResult = {
	margin?: { now: MarginAt; after: MarginAt }
	warnings?: { code: string; message: string }[]
}

// The picker takes the site's wall clock; when the browser is elsewhere, the label names the site's zone on the
// expiry's own date (CST in winter, CDT in summer).
const zoneLabel = computed(() => {
	const at = parseServerTime(expiry.value || props.tender.expiry_datetime) ?? new Date()
	return siteZoneLabel(at)
})
const props = defineProps<{ tender: LoadTender; currency: string | null }>()
const emit = defineEmits<{ done: [] }>()
const open = defineModel<boolean>("open", { default: false })

const SIDES = [
	{ label: __("Carrier Countered"), value: "Carrier" },
	{ label: __("We Countered"), value: "Us" },
]
const rate = ref<number | null>(null)
const side = ref<"Carrier" | "Us">("Carrier")
const expiry = ref("")
const notes = ref("")
watch(open, (isOpen) => {
	if (!isOpen) return
	rate.value = null
	side.value = "Carrier"
	expiry.value = ""
	notes.value = ""
})

const money = (v: number) => formatAmount(v, props.currency) // to the cent: a counter may differ by cents
const validRate = computed(() => rate.value !== null && rate.value > 0)
const args = computed(() => ({
	tender: props.tender.name,
	rate: rate.value,
	side: side.value,
	...(expiry.value && { expiry: expiry.value }),
	...(notes.value.trim() && { notes: notes.value.trim() }),
}))

const nowLine = computed(() => {
	const t = props.tender
	const parts = [
		t.offered_rate ? __("Now {0}", [money(t.offered_rate)]) : __("No offer yet"),
		t.margin != null
			? [marginText(t.margin, t.margin_pct, money), t.margin_band && BANDS[t.margin_band].label]
					.filter(Boolean)
					.join(" ")
			: null,
		props.currency ? __("{0}, the tender’s currency", [props.currency]) : null,
	]
	return parts.filter(Boolean).join(" · ")
})
const keepExpiry = computed(() =>
	props.tender.expiry_datetime
		? __("Keep {0}", [formatWallStamp(props.tender.expiry_datetime)])
		: __("Optional"),
)
const keepLine = computed(() =>
	[
		__("Stays Pending."),
		expiry.value
			? __("Expiry changes to {0}.", [formatWallStamp(expiry.value)])
			: __("Expiry unchanged."),
		side.value === "Us"
			? __("Recorded as our counter; Vecto sends nothing to the carrier.")
			: __("Recorded as the carrier’s counter; Vecto sends nothing to the carrier."),
	].join(" "),
)

const marginOf = (result: unknown) => (result as CounterResult | null)?.margin ?? null
const marginLine = (m: MarginAt) => (m ? marginText(m.margin, m.margin_pct, money) : "—")
const lowWarning = (result: unknown) =>
	(result as CounterResult | null)?.warnings?.find((w) => w.code === "LOW_MARGIN")?.message ?? ""

const LABELS: Record<string, string> = { offered_rate: __("Rate"), expiry_datetime: __("Expires") }
const label = (field: string) => LABELS[field] ?? field
function show(field: string, value: unknown) {
	if (value === null || value === undefined || value === "") return "—"
	// The expiry is typed in the site's wall clock: every line of this dialog shows it that way, so they agree.
	return field === "offered_rate" ? money(Number(value)) : formatWallStamp(String(value))
}

function onDone() {
	toast.success(__("Counter recorded · {0} at {1}", [props.tender.tender_number, money(rate.value ?? 0)]))
	emit("done")
}
</script>
