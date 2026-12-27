<template>
	<!-- A freight bill's lines as the server checked them (boards 205c, 207b): Charge, Billed, Agreed, Check. -->
	<div
		class="overflow-clip rounded-4 border border-vecto-line"
		data-part="vecto.billing.freight_bill.lines_preview"
	>
		<table class="w-full table-fixed border-collapse">
			<thead>
				<tr>
					<th scope="col" :class="[TH, 'w-[34%]']">{{ __("Charge") }}</th>
					<th scope="col" :class="[TH, 'text-right']">
						{{ before ? __("Billed Before") : __("Billed") }}
					</th>
					<th scope="col" :class="[TH, 'text-right']">
						{{ before ? __("Corrected") : paying ? __("Approve") : __("Agreed") }}
					</th>
					<th scope="col" :class="[TH, 'w-[30%]']">{{ __("Check") }}</th>
				</tr>
			</thead>
			<tbody>
				<tr v-for="(line, i) in bill.lines" :key="line.name">
					<td :class="TD" class="font-medium">{{ line.charge }}</td>
					<td :class="TD" class="text-right tabular-nums text-vecto-ink-secondary">
						{{ before ? money(before[i] ?? null) : money(line.billed) }}
					</td>
					<td :class="TD" class="text-right tabular-nums">
						{{ before ? money(line.billed) : paying ? money(line.approved) : money(line.agreed) }}
					</td>
					<td :class="TD" :title="line.check_text">
						<!-- A line accepted or cut reads as its decision: that is what the invoice does with it. -->
						<ToneBadge
							:label="line.decision ? __(line.decision) : auditLabel(line.check)"
							:tone="
								line.decision === 'Cut'
									? 'neutral'
									: line.decision
										? 'success'
										: auditTone(line.check)
							"
						/>
					</td>
				</tr>
				<tr>
					<td :class="TD" class="font-semibold">{{ __("Total") }}</td>
					<td :class="TD" class="text-right font-semibold tabular-nums">
						{{ before ? money(beforeTotal) : money(bill.billed) }}
					</td>
					<td :class="TD" class="text-right font-semibold tabular-nums">
						{{ before ? money(bill.billed) : paying ? money(bill.approved) : money(bill.agreed) }}
					</td>
					<td :class="TD" />
				</tr>
				<!-- Approve's invoice pays the tax on top: shown, so Confirm says what is posted. -->
				<template v-if="!before && bill.tax">
					<tr>
						<td :class="TD">{{ __("Tax") }}</td>
						<td :class="TD" class="text-right tabular-nums">{{ money(bill.tax) }}</td>
						<td :class="TD" class="text-right tabular-nums">
							{{ paying ? money(bill.tax) : "" }}
						</td>
						<td :class="TD" />
					</tr>
					<tr v-if="paying">
						<td :class="TD" class="font-semibold">{{ __("To Pay") }}</td>
						<td :class="TD" />
						<td :class="TD" class="text-right font-semibold tabular-nums">
							{{ money(bill.payable) }}
						</td>
						<td :class="TD" />
					</tr>
				</template>
			</tbody>
		</table>
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue"
import ToneBadge from "@/components/ToneBadge.vue"
import { formatAmount } from "@/list/format"
import { auditLabel, auditTone, type BillDetail } from "@/modules/freightBills"
import { __ } from "@/translate"

// before: what each line was billed before a correction (board 207b), in the bill's line order.
// paying: the Approve preview, which shows what each line pays instead of what was agreed (206c).
const props = defineProps<{ bill: BillDetail; before?: number[]; paying?: boolean }>()

const TH =
	"border-b border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2.5 py-1.75 [tr:last-child>&]:border-b-0"

const money = (v: number | null) => (v === null ? "—" : formatAmount(v, props.bill.currency))
const beforeTotal = computed(() => (props.before ?? []).reduce((s, v) => s + v, 0))
</script>
