<template>
	<!-- Create Sales Invoice, Create Carrier Invoice and Create Supplemental Invoice (brief 0038 part 2, boards 223a,
	     224–225a). Save As starts from Vecto Settings · Billing · New Invoices; without ERPNext submit permission only
	     a draft is offered. The carrier's bill is checked against the approved carrier charges and the tolerance. -->
	<WritePreviewDialog
		v-model:open="open"
		:method="method"
		:args="args"
		:title="title"
		:subtitle="subtitle"
		:confirm-label="confirmLabel"
		:disabled="!ready"
		:label="label"
		:show="show"
		@done="emit('done')"
	>
		<div v-if="side === 'purchase'" class="grid grid-cols-3 gap-3">
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Carrier Invoice Number") }} *</span>
				<TextInput v-model="billNo" :placeholder="__('e.g. RF-21044')" />
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Bill Date") }} *</span>
				<DatePicker v-model="billDate" :placeholder="__('Choose a date')" />
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Bill Amount") }} *</span>
				<TextInput v-model="billAmount" type="number" inputmode="decimal" class="text-right" />
			</label>
		</div>
		<div class="flex flex-col gap-1">
			<span :class="LBL">{{ __("Save As") }}</span>
			<TabButtons v-if="canSubmit" v-model="saveAs" :options="SAVE_AS" :aria-label="__('Save As')" />
			<span v-else class="font-medium">{{ __("Draft") }}</span>
			<span class="text-label text-vecto-ink-muted">
				{{
					canSubmit
						? __("Starts from Vecto Settings · Billing · New Invoices ({0}).", [__(settingLabel)])
						: __("You can't submit invoices in ERPNext, so this is saved as a draft for finance.")
				}}
			</span>
		</div>

		<template #preview="{ result }">
			<div v-if="linesOf(result).length" class="overflow-clip rounded-4 border border-vecto-line">
				<table class="w-full table-fixed border-collapse">
					<thead>
						<tr>
							<th scope="col" :class="[PTH, 'w-[50%]']">{{ __("Line") }}</th>
							<th scope="col" :class="[PTH, 'w-[25%]']">{{ __("Qty × Rate") }}</th>
							<th scope="col" :class="[PTH, 'w-[25%] text-right']">{{ __("Amount") }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="(line, i) in linesOf(result)" :key="i">
							<td :class="PTD">{{ line.description }}</td>
							<td :class="PTD" class="tabular-nums">
								{{ formatNumber(line.qty, line.qty % 1 ? 2 : 0) }} × {{ money(line.rate) }}
							</td>
							<td :class="PTD" class="text-right tabular-nums">{{ money(line.amount) }}</td>
						</tr>
						<tr>
							<td :class="[PTD, 'font-semibold']" colspan="2">{{ __("Total") }}</td>
							<td :class="[PTD, 'text-right font-semibold tabular-nums']">
								{{ money(Number(result?.net_total ?? 0)) }}
							</td>
						</tr>
					</tbody>
				</table>
			</div>
			<div
				v-for="(note, i) in notesOf(result)"
				:key="i"
				class="rounded-4 bg-vecto-info-tint px-3 py-2 text-vecto-info-ink"
			>
				{{ note }}
			</div>
			<div v-if="pendingNote" class="rounded-4 bg-vecto-warning-tint px-3 py-2 text-vecto-warning-ink">
				{{ pendingNote }}
			</div>
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { DatePicker, TabButtons, TextInput } from "frappe-ui"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { formatAmount, formatNumber } from "@/list/format"
import { onCarrier, onCustomer } from "@/modules/charges"
import { notesOf } from "@/settings"
import { __ } from "@/translate"
import type { LoadSummary } from "@/types"
import type { WriteResult } from "@/writeFlow"

export type InvoiceSide = "sales" | "purchase"

const props = defineProps<{ load: LoadSummary; side: InvoiceSide; supplemental: boolean }>()
const emit = defineEmits<{ done: [] }>()
const open = defineModel<boolean>("open", { default: false })

const LBL = "text-meta text-vecto-ink-muted"
const PTH =
	"border-b border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const PTD = "border-b border-vecto-line px-2.5 py-1.75 [tr:last-child>&]:border-b-0"
const SAVE_AS = [
	{ label: __("Save as Draft"), value: "draft" },
	{ label: __("Submit"), value: "submit" },
]

const billNo = ref("")
const billDate = ref("")
const billAmount = ref("")
const saveAs = ref<"draft" | "submit">("draft")

const settingLabel = computed(() => props.load.charges?.invoice_submit ?? "Save as Draft")
const canSubmit = computed(() =>
	props.side === "sales" ? props.load.can_submit_invoice : props.load.can_submit_bill,
)
watch(
	open,
	(isOpen) => {
		if (!isOpen) return
		billNo.value = ""
		billDate.value = ""
		billAmount.value = ""
		saveAs.value = canSubmit.value && settingLabel.value === "Submit" ? "submit" : "draft"
	},
	{ immediate: true },
)
const submitNow = computed(() => canSubmit.value && saveAs.value === "submit")

const method = computed(() =>
	props.supplemental
		? "vecto.api.invoice.create_supplemental"
		: props.side === "sales"
			? "vecto.api.invoice.create_sales"
			: "vecto.api.invoice.create_purchase",
)
const ready = computed(
	() => props.side === "sales" || (!!billNo.value.trim() && !!billDate.value && billAmount.value !== ""),
)
const args = computed(() => ({
	load: props.load.name,
	...(props.supplemental ? { side: props.side } : {}),
	...(props.side === "purchase"
		? { bill_no: billNo.value.trim(), bill_date: billDate.value, bill_amount: Number(billAmount.value) }
		: {}),
	submit: submitNow.value,
}))

const party = computed(() =>
	props.side === "sales" ? props.load.shipper_title : props.load.assigned_carrier_title,
)
const mainInvoice = computed(() => props.load.charges?.uninvoiced[props.side].invoice ?? "")
const title = computed(() => {
	if (props.supplemental) return __("Create Supplemental Invoice")
	return props.side === "sales"
		? __("Create Sales Invoice · {0}", [party.value ?? ""])
		: __("Create Carrier Invoice · {0}", [party.value ?? ""])
})
const subtitle = computed(() => {
	if (props.supplemental)
		return props.side === "sales"
			? __(
					"A separate Sales Invoice for {0} with only the approved charges that aren't invoiced. {1} stays as it is.",
					[party.value ?? "", mainInvoice.value],
				)
			: __(
					"A separate Purchase Invoice for {0} with only the approved carrier charges that aren't invoiced. {1} stays as it is.",
					[party.value ?? "", mainInvoice.value],
				)
	return props.side === "sales"
		? __("A Sales Invoice in ERPNext for the approved customer charges.")
		: __(
				"A Purchase Invoice in ERPNext for the approved carrier charges. Enter the carrier's bill to check it first.",
			)
})
const confirmLabel = computed(() => {
	if (props.supplemental)
		return submitNow.value
			? __("Create and Submit Supplemental Invoice")
			: __("Create Supplemental Invoice")
	if (props.side === "sales")
		return submitNow.value ? __("Create and Submit Invoice") : __("Create Draft Invoice")
	return submitNow.value ? __("Create and Submit Carrier Invoice") : __("Create Draft Carrier Invoice")
})

// Charges still waiting aren't on this invoice (board 225): say where they go once approved.
const pendingNote = computed(() => {
	const rows = (props.load.charges?.rows ?? []).filter(
		(c) =>
			c.approval === "Pending" &&
			(props.side === "sales" ? onCustomer(c.billable_to) : onCarrier(c.billable_to)),
	)
	if (!rows.length) return ""
	const amount = rows.reduce((sum, c) => sum + (props.side === "sales" ? c.sell : c.buy), 0)
	const where = submitNow.value
		? __("Once approved they go on a supplemental invoice.")
		: __("Once approved they join this draft.")
	return props.side === "sales"
		? __("{0} pending customer charges ({1}) aren't included.", [rows.length, money(amount)]) +
				" " +
				where
		: __("{0} pending carrier charges ({1}) aren't included.", [rows.length, money(amount)]) + " " + where
})

const money = (v: number) => formatAmount(v, props.load.currency)
type InvoiceLine = { description: string; qty: number; rate: number; amount: number }
const linesOf = (r: WriteResult | null | undefined) => (r?.lines as InvoiceLine[] | undefined) ?? []

const LABELS: Record<string, string> = {
	net_total: __("Invoice Total"),
	docstatus: __("Invoice Status"),
	status: __("Load Status"),
	created: __("Created in ERPNext"),
}
function label(field: string) {
	return LABELS[field] ?? field
}
function show(field: string, value: unknown) {
	if (value === null || value === undefined || value === "") return "—"
	if (field === "net_total") return money(Number(value))
	return __(String(value))
}
</script>
