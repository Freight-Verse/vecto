<template>
	<!-- Carrier Pay on a load's Billing tab (brief 0040 part 2b, board 208b): the carrier's freight bills for this load,
	     with their status, the Purchase Invoice and its payment from ERPNext. Hidden when there are none and the user
	     can't see freight bills. -->
	<section
		v-if="bills.length || error"
		class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised text-shell"
		aria-labelledby="billing-carrier-pay"
		data-part="vecto.load.billing.carrier_pay"
	>
		<div class="flex items-center gap-2 px-3.5 py-2.5">
			<h2 id="billing-carrier-pay" class="flex-1 font-semibold">{{ __("Carrier Pay") }}</h2>
		</div>
		<ErrorState v-if="error" :error="error" class="mx-3.5 mb-3" />
		<table v-else class="w-full table-fixed border-separate border-spacing-0">
			<thead>
				<tr>
					<th scope="col" :class="[TH, 'w-[15%]']">{{ __("Freight Bill") }}</th>
					<th scope="col" :class="[TH, 'w-[14%]']">{{ __("Status") }}</th>
					<th scope="col" :class="[TH, 'w-[13%] text-right']">{{ __("Billed") }}</th>
					<th scope="col" :class="[TH, 'w-[13%] text-right']">{{ __("Approved") }}</th>
					<th scope="col" :class="[TH, 'w-[17%]']">{{ __("Purchase Invoice") }}</th>
					<th scope="col" :class="TH">{{ __("Payment") }}</th>
				</tr>
			</thead>
			<tbody>
				<tr v-for="b in bills" :key="b.name">
					<td :class="TD">
						<RouterLink
							:to="{ name: 'freight-bill', params: { billRef: b.bill_number } }"
							class="font-mono text-vecto-signal-text hover:underline"
							>{{ b.bill_number }}</RouterLink
						>
					</td>
					<td :class="TD"><ToneBadge :label="b.status" :tone="statusTone(b.status_color)" /></td>
					<td :class="TD" class="text-right tabular-nums">
						{{ formatAmount(b.billed, b.currency) }}
					</td>
					<td :class="TD" class="text-right tabular-nums">
						{{
							b.status_category === "Approved" || b.status_category === "Posted"
								? formatAmount(b.approved, b.currency)
								: "—"
						}}
					</td>
					<td :class="TD" class="font-mono">{{ b.purchase_invoice || "—" }}</td>
					<td :class="TD">
						{{ carrierPayText(b) }}
					</td>
				</tr>
			</tbody>
		</table>
		<p class="border-t border-vecto-line px-3.5 py-2.5 text-label text-vecto-ink-muted">
			{{
				__("Posted once Finance submits the Purchase Invoice in ERPNext; payment reads from ERPNext.")
			}}
		</p>
	</section>
</template>

<script setup lang="ts">
import { ref, watch } from "vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import { ApiError, get } from "@/api"
import { formatAmount } from "@/list/format"
import { statusTone } from "@/list/tones"
import { carrierPayText, type BillRow } from "@/modules/freightBills"
import { useLive } from "@/realtime/live"
import { __ } from "@/translate"

// `version` changes when the load page reads the load again, so the bills follow it.
const props = defineProps<{ load: string; version?: string | null }>()

const TH =
	"h-8 border-b border-t border-vecto-line bg-vecto-surface px-2 py-0 text-left text-meta font-medium text-vecto-ink-muted first:pl-3.5 last:pr-3.5"
const TD =
	"border-b border-vecto-line px-2 py-1.75 align-top first:pl-3.5 last:pr-3.5 [tr:last-child>&]:border-b-0"

const bills = ref<BillRow[]>([])
const error = ref<ApiError | null>(null)
let ticket = 0
async function refresh(load: string, fresh = false) {
	const mine = ++ticket
	if (fresh) bills.value = []
	try {
		const got = await get<{ items: BillRow[] }>("vecto.api.freight_bill.search", {
			load,
			view: "all",
			limit: 50,
		})
		if (mine !== ticket) return
		bills.value = got.items
		error.value = null
	} catch (e) {
		if (mine !== ticket) return
		// No access to freight bills: the section stays hidden, as for a user who sees none.
		const denied = e instanceof ApiError && e.errors.some((x) => /PERMITTED|PERMISSION/i.test(x.code))
		error.value = denied
			? null
			: e instanceof ApiError
				? e
				: new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
		bills.value = []
	}
}
watch(
	() => [props.load, props.version] as const,
	([load], before) => refresh(load, load !== before?.[0]),
	{ immediate: true },
)
// A freight bill saved elsewhere (approved, posted when Finance submits its invoice in ERPNext, paid) refreshes
// Carrier Pay: the load itself doesn't change then.
useLive(
	() => refresh(props.load),
	() => ({ doctypes: ["Freight Bill"] }),
)
</script>
