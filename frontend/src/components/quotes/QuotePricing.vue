<template>
	<!-- Pricing (boards 63, 64, 111): the linehaul sell and buy, fuel, charges and totals, the margin against the
	     minimum and target, Set Sell to Margin and Valid Until. The totals are the server's, for the draft. -->
	<section
		data-part="vecto.rating.quote.pricing"
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="vecto.rating.quote.pricing"
	>
		<h2 id="vecto.rating.quote.pricing" class="mb-2.5 font-semibold">{{ __("Pricing") }}</h2>
		<table class="w-full border-separate border-spacing-y-1.5 tabular-nums">
			<thead>
				<tr class="text-meta text-vecto-ink-muted">
					<th scope="col" class="w-[34%] text-left font-normal">
						<span class="sr-only">{{ __("Line") }}</span>
					</th>
					<th scope="col" class="text-right font-normal">{{ __("Sell") }}</th>
					<th scope="col" class="text-right font-normal">{{ __("Buy") }}</th>
				</tr>
			</thead>
			<tbody>
				<tr>
					<th scope="row" class="text-left font-normal">{{ __("Linehaul") }}</th>
					<td class="pl-2">
						<TextInput
							v-if="editable"
							:model-value="sell ?? ''"
							type="number"
							:aria-label="__('Linehaul Sell')"
							class="text-right [&_input]:text-right"
							@update:model-value="(v: string) => emit('rates', toNumber(v), buy)"
						/>
						<div v-else class="text-right">{{ amount(quote.quoted_sell_rate) }}</div>
					</td>
					<td class="pl-2">
						<TextInput
							v-if="editable"
							:model-value="buy ?? ''"
							type="number"
							:aria-label="__('Linehaul Buy')"
							class="[&_input]:text-right"
							@update:model-value="(v: string) => emit('rates', sell, toNumber(v))"
						/>
						<div v-else class="text-right">{{ amount(quote.quoted_buy_rate) }}</div>
					</td>
				</tr>
				<tr>
					<th scope="row" class="text-left font-normal">
						{{ __("Fuel Surcharge") }}
						<div v-if="quote.fuel_percent !== null" class="text-label text-vecto-ink-muted">
							{{ `${quote.fuel_percent}%` }}
						</div>
					</th>
					<td class="text-right">{{ amount(quote.fsc_sell) }}</td>
					<td class="text-right">{{ amount(quote.fsc_buy) }}</td>
				</tr>
				<tr>
					<th scope="row" class="text-left font-normal">{{ __("Accessorials") }}</th>
					<td class="text-right">{{ amount(chargesSell) }}</td>
					<td class="text-right">{{ amount(chargesBuy) }}</td>
				</tr>
				<tr class="font-semibold">
					<th scope="row" class="text-left">{{ __("Total") }}</th>
					<td class="text-right">{{ amount(quote.total_sell) }}</td>
					<td class="text-right">{{ amount(quote.total_buy) }}</td>
				</tr>
			</tbody>
		</table>
		<p v-if="fuelLine" class="mt-1 text-label text-vecto-ink-muted">{{ fuelLine }}</p>
		<p v-if="pending" class="mt-1 text-label text-vecto-ink-muted" role="status">
			{{ __("Working out the totals for your edits…") }}
		</p>
		<p v-else-if="problem" class="mt-1 text-label text-vecto-danger-ink" role="alert">{{ problem }}</p>

		<div class="mt-3 border-t border-vecto-line pt-3">
			<div class="flex items-baseline justify-between">
				<span class="font-semibold">{{ __("Margin") }}</span>
				<span class="text-[17px] font-semibold tabular-nums" :class="BAND_TEXT[bandKey]">
					{{ marginText }}
				</span>
			</div>
			<div
				class="relative mt-1.5 h-1.5 rounded-full bg-vecto-line"
				role="meter"
				:aria-label="__('Margin')"
				:aria-valuenow="quote.total_sell ? quote.margin_pct : undefined"
				aria-valuemin="0"
				:aria-valuemax="BAR_TOP"
				:aria-valuetext="marginText"
			>
				<div
					class="absolute inset-y-0 left-0 rounded-full"
					:class="BAND_FILL[bandKey]"
					:style="{ width: `${barPosition(quote.margin_pct) * 100}%` }"
				/>
				<span
					class="absolute -top-0.5 h-2.5 w-px bg-vecto-ink-muted"
					:style="{ left: `${barPosition(quote.minimum_pct) * 100}%` }"
					aria-hidden="true"
				/>
				<span
					class="absolute -top-0.5 h-2.5 w-px bg-vecto-ink"
					:style="{ left: `${barPosition(quote.target_pct) * 100}%` }"
					aria-hidden="true"
				/>
			</div>
			<div class="relative mt-1 h-4 text-label text-vecto-ink-muted">
				<span class="absolute left-0">{{ __("Minimum {0}%", [quote.minimum_pct]) }}</span>
				<span
					class="absolute -translate-x-1/2"
					:style="{ left: `${barPosition(quote.target_pct) * 100}%` }"
					>{{ __("Target {0}%", [quote.target_pct]) }}</span
				>
				<span class="absolute right-0">{{ `${BAR_TOP}%` }}</span>
			</div>
			<div v-if="editable" class="mt-2.5 flex items-center justify-between gap-2">
				<span class="text-label text-vecto-ink-muted">{{ __("Set sell to margin") }}</span>
				<div class="flex overflow-clip rounded-3 border border-vecto-line">
					<button
						v-for="pct in choices"
						:key="pct"
						type="button"
						class="h-7 px-2.5 text-meta tabular-nums hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal disabled:opacity-50 [&:not(:first-child)]:border-l [&:not(:first-child)]:border-vecto-line"
						:disabled="pending || !!problem || variable || sellForMargin(pct, quote) === null"
						:title="variable ? __('Enter the rates of the new accessorials first.') : undefined"
						:aria-label="__('Set the linehaul sell for a {0}% margin', [pct])"
						@click="setMargin(pct)"
					>
						{{ `${pct}%` }}
					</button>
				</div>
			</div>
		</div>

		<div class="mt-3 flex flex-col gap-0.75">
			<label for="quote-valid-until" class="text-meta text-vecto-ink-muted">{{
				__("Valid Until")
			}}</label>
			<DatePicker
				v-if="editable"
				id="quote-valid-until"
				:model-value="validUntil ?? ''"
				:placeholder="__('Choose a date')"
				@update:model-value="(v: string) => emit('valid-until', v || null)"
			/>
			<div v-else id="quote-valid-until" class="flex h-7 items-center">
				{{ formatDay(quote.valid_until) }}
			</div>
		</div>
	</section>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { DatePicker, TextInput } from "frappe-ui"
import { formatAmount, formatDay } from "@/list/format"
import { BAR_TOP, barPosition, marginChoices, sellForMargin, type QuoteDetail } from "@/modules/quotes"
import { __ } from "@/translate"

const props = defineProps<{
	quote: QuoteDetail // the server's totals: for the draft while editing, else as saved
	editable: boolean
	sell: number | null // the draft's linehaul sell and buy
	buy: number | null
	validUntil: string | null
	fuelLine: string | null
	pending: boolean // the totals for the latest edits are on their way
	problem: string | null // why the draft can't be priced yet
	// a charge priced as a percent of the linehaul with no rate yet: its amount moves with the sell, so the
	// shortcuts below can't land on a margin
	variable?: boolean
}>()
const emit = defineEmits<{
	rates: [sell: number | null, buy: number | null]
	"valid-until": [value: string | null]
}>()

const amount = (v: number | null | undefined) => formatAmount(v ?? 0, props.quote.currency)
const toNumber = (v: string) => (v === "" || v === null || v === undefined ? null : Number(v))

// The charges are what's left of the total: rounded to cents, so float leftovers don't show as -$0.00.
const cents = (v: number) => Math.round(v * 100) / 100 || 0
const chargesSell = computed(() =>
	cents(props.quote.total_sell - (Number(props.quote.quoted_sell_rate) || 0) - props.quote.fsc_sell),
)
const chargesBuy = computed(() =>
	cents(props.quote.total_buy - (Number(props.quote.quoted_buy_rate) || 0) - props.quote.fsc_buy),
)

const BAND_TEXT = {
	low: "text-vecto-danger-ink",
	fair: "text-vecto-warning-ink",
	good: "",
	none: "",
} as const
const BAND_FILL = {
	low: "bg-vecto-danger",
	fair: "bg-vecto-warning",
	good: "bg-vecto-success",
	none: "bg-vecto-line",
} as const
const bandKey = computed(() => props.quote.band ?? "none")
const marginText = computed(() =>
	props.quote.total_sell
		? `${formatAmount(props.quote.margin, props.quote.currency)} · ${props.quote.margin_pct.toFixed(1)}%`
		: "—",
)
const choices = computed(() => marginChoices(props.quote.minimum_pct, props.quote.target_pct))

function setMargin(pct: number) {
	const next = sellForMargin(pct, props.quote)
	if (next !== null) emit("rates", next, props.buy)
}
</script>
