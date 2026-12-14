<template>
	<!-- Billing (canvas board 26, brief 0020): the load's ERPNext invoices and the two drafts finance makes from it.
	     Invoices stay drafts; finance submits them in ERPNext. What this user can do comes from the server. -->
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

	<p
		v-if="!load.can_see_invoices"
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3 text-vecto-ink-secondary"
	>
		{{ __("Invoices are visible to finance. Ask a finance user for this load's invoice status.") }}
	</p>

	<template v-else>
		<section
			v-for="side in SIDES"
			:key="side.doctype"
			class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
			:aria-labelledby="side.id"
		>
			<div class="flex items-center justify-between px-3.5 py-2.5">
				<h2 :id="side.id" class="font-semibold">{{ side.title }}</h2>
				<!-- The header names the invoice; the button says what it makes. Screen readers get the full name. -->
				<!-- Text in the slot, not `label`: Frappe UI's Button names itself from `label` and would hide the
				     full accessible name. -->
				<Button v-if="side.can()" :aria-label="side.action" @click="open(side.doctype)">
					{{ __("Create") }}
				</Button>
				<span v-else-if="!invoicesOf(side.doctype).length" class="text-label text-vecto-ink-muted">
					{{ side.waiting() }}
				</span>
			</div>
			<table class="w-full table-fixed border-separate border-spacing-0">
				<thead>
					<tr>
						<th
							v-for="col in COLUMNS"
							:key="col.label"
							scope="col"
							:class="[TH, col.width, col.right ? 'text-right' : '']"
						>
							{{ col.label }}
						</th>
					</tr>
				</thead>
				<tbody>
					<tr v-for="inv in invoicesOf(side.doctype)" :key="inv.name">
						<td :class="TD">
							<a
								:href="inv.url"
								target="_blank"
								rel="noopener"
								class="font-mono text-vecto-signal-text hover:underline"
							>
								{{ inv.name }}
							</a>
						</td>
						<td :class="TD">{{ inv.party }}</td>
						<td :class="TD">{{ formatDay(inv.posting_date) }}</td>
						<td :class="TD">
							<span
								class="inline-flex h-5 items-center gap-1.25 rounded-2 px-1.75 text-meta font-medium"
								:class="tone(inv)"
							>
								{{ __(inv.status) }}
							</span>
						</td>
						<td :class="[TD, 'text-right tabular-nums']">
							{{ formatAmount(inv.grand_total, inv.currency) }}
						</td>
						<td :class="[TD, 'text-right tabular-nums']">
							{{
								inv.docstatus === 1 ? formatAmount(inv.outstanding_amount, inv.currency) : "—"
							}}
						</td>
					</tr>
					<tr v-if="!invoicesOf(side.doctype).length">
						<td :class="TD" colspan="6" class="text-vecto-ink-muted">{{ side.empty }}</td>
					</tr>
				</tbody>
			</table>
		</section>
		<p class="text-label text-vecto-ink-muted">
			{{
				__(
					"Drafts are reviewed and submitted in ERPNext. Cancelling the customer invoice there moves the load back out of Billing.",
				)
			}}
		</p>
	</template>

	<!-- Create a draft: lines, total and status change previewed first (board 36). -->
	<WritePreviewDialog
		v-if="dialogFor"
		v-model:open="dialogOpen"
		:method="
			dialogFor === 'Sales Invoice'
				? 'vecto.api.invoice.create_sales'
				: 'vecto.api.invoice.create_purchase'
		"
		:args="dialogArgs"
		:title="
			dialogFor === 'Sales Invoice'
				? __('Customer Invoice for {0}', [load.load_number])
				: __('Carrier Bill for {0}', [load.load_number])
		"
		:subtitle="__('Saved in ERPNext as a draft, or submitted now.')"
		:confirm-label="submitNow ? __('Save and Submit') : __('Save Draft')"
		:label="label"
		:show="show"
		@done="done"
	>
		<template v-if="dialogFor === 'Purchase Invoice' || canSubmit" #default>
			<div v-if="dialogFor === 'Purchase Invoice'" class="grid grid-cols-2 gap-3">
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Carrier's Invoice Number") }}</span>
					<TextInput v-model="billNo" :placeholder="__('e.g. 88213')" />
				</label>
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Carrier's Invoice Date") }}</span>
					<DatePicker v-model="billDate" :placeholder="__('Choose a date')" />
				</label>
			</div>
			<!-- Finance may submit when saving (maintainer, 2026-12-15); only offered with ERPNext submit permission. -->
			<div v-if="canSubmit" class="flex flex-col gap-0.75">
				<span class="text-meta text-vecto-ink-muted">{{ __("When Saved") }}</span>
				<TabButtons v-model="saveAs" :options="SAVE_AS" :aria-label="__('When Saved')" />
				<span class="text-label text-vecto-ink-muted">
					{{
						saveAs === "submit"
							? __(
									"Submitting posts it to the ledger. To change it later, cancel it in ERPNext.",
								)
							: __("Finance can review the draft and submit it in ERPNext.")
					}}
				</span>
			</div>
		</template>
		<template #preview="{ result }">
			<div v-if="linesOf(result).length" class="overflow-clip rounded-4 border border-vecto-line">
				<table class="w-full table-fixed border-collapse">
					<thead>
						<tr>
							<th scope="col" :class="[PTH, 'w-[60%]']">{{ __("Line") }}</th>
							<th scope="col" :class="[PTH, 'w-[12%] text-right']">{{ __("Qty") }}</th>
							<th scope="col" :class="[PTH, 'w-[28%] text-right']">{{ __("Amount") }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="(line, i) in linesOf(result)" :key="i">
							<td :class="PTD">{{ line.description }}</td>
							<td :class="[PTD, 'text-right tabular-nums']">{{ line.qty }}</td>
							<td :class="[PTD, 'text-right tabular-nums']">{{ money(line.amount) }}</td>
						</tr>
						<tr>
							<td :class="[PTD, 'font-semibold']" colspan="2">{{ __("Total") }}</td>
							<td :class="[PTD, 'text-right font-semibold tabular-nums']">
								{{ money(totalOf(result)) }}
							</td>
						</tr>
					</tbody>
				</table>
			</div>
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref } from "vue"
import { Button, DatePicker, TabButtons, TextInput, toast } from "frappe-ui"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { formatAmount, formatDay } from "@/list/format"
import { __ } from "@/translate"
import type { LoadInvoice, LoadSummary } from "@/types"
import type { WriteResult } from "@/writeFlow"

type Side = "Sales Invoice" | "Purchase Invoice"

const props = defineProps<{ load: LoadSummary }>()
const emit = defineEmits<{ changed: [] }>()

const TH =
	"h-row border-b border-t border-vecto-line bg-vecto-surface px-2 py-0 text-left text-meta font-medium text-vecto-ink-muted first:pl-3.5 last:pr-3.5"
const TD =
	"h-row truncate border-b border-vecto-line px-2 py-0 first:pl-3.5 last:pr-3.5 [tr:last-child>&]:border-b-0"
const PTH =
	"border-b border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const PTD = "border-b border-vecto-line px-2.5 py-1.75 [tr:last-child>&]:border-b-0"
const COLUMNS = [
	{ label: __("Invoice"), width: "w-[20%]" },
	{ label: __("Party"), width: "w-[24%]" },
	{ label: __("Date"), width: "w-[13%]" },
	{ label: __("Status"), width: "w-[13%]" },
	{ label: __("Total"), width: "w-[15%]", right: true },
	{ label: __("Outstanding"), width: "w-[15%]", right: true },
]

// Exact amounts on this tab (invoices, balances, preview lines): finance checks cents.
const money = (v: number | null | undefined) => formatAmount(v ?? 0, props.load.currency)
const stats = computed(() => [
	{ label: __("Total Sell"), value: money(props.load.total_sell) },
	{ label: __("Total Buy"), value: props.load.total_buy ? money(props.load.total_buy) : "—" },
	{ label: __("Margin"), value: props.load.total_buy ? money(props.load.margin) : "—" },
	{ label: __("Status"), value: __(props.load.status) },
])

const SIDES = [
	{
		doctype: "Sales Invoice" as Side,
		id: "billing-customer",
		title: __("Customer Invoice"),
		action: __("Create customer invoice"),
		empty: __("No customer invoice yet."),
		can: () => props.load.can_invoice,
		waiting: () => __("Created by finance once the load is delivered"),
	},
	{
		doctype: "Purchase Invoice" as Side,
		id: "billing-carrier",
		title: __("Carrier Bill"),
		action: __("Create carrier bill"),
		empty: __("No carrier bill yet."),
		can: () => props.load.can_bill_carrier,
		waiting: () =>
			props.load.assigned_carrier
				? __("Created by finance once the load is delivered")
				: __("Needs an assigned carrier"),
	},
]

function invoicesOf(doctype: Side): LoadInvoice[] {
	return (props.load.invoices ?? []).filter((inv) => inv.doctype === doctype)
}

// Draft grey, open amber, paid green, cancelled red: ERPNext's own status names, shown as they are.
function tone(inv: LoadInvoice) {
	if (inv.docstatus === 2) return "bg-vecto-danger-tint text-vecto-danger-ink"
	if (inv.docstatus === 0) return "bg-vecto-surface text-vecto-ink-secondary"
	return inv.outstanding_amount > 0
		? "bg-vecto-warning-tint text-vecto-warning-ink"
		: "bg-vecto-success-tint text-vecto-success-ink"
}

const dialogFor = ref<Side | null>(null)
const dialogOpen = ref(false)
const billNo = ref("")
const billDate = ref("")
const SAVE_AS = [
	{ label: __("Save as Draft"), value: "draft" },
	{ label: __("Submit"), value: "submit" },
]
const saveAs = ref<"draft" | "submit">("draft")
const canSubmit = computed(() =>
	dialogFor.value === "Sales Invoice" ? props.load.can_submit_invoice : props.load.can_submit_bill,
)
const submitNow = computed(() => canSubmit.value && saveAs.value === "submit")
const dialogArgs = computed(() =>
	dialogFor.value === "Purchase Invoice"
		? {
				load: props.load.name,
				bill_no: billNo.value || undefined,
				bill_date: billDate.value || undefined,
				submit: submitNow.value,
			}
		: { load: props.load.name, submit: submitNow.value },
)
function open(doctype: Side) {
	dialogFor.value = doctype
	billNo.value = ""
	billDate.value = ""
	saveAs.value = "draft"
	dialogOpen.value = true
}

type InvoiceLine = { description: string; qty: number; amount: number }
const linesOf = (r: WriteResult | null | undefined) => (r?.lines as InvoiceLine[] | undefined) ?? []
const totalOf = (r: WriteResult | null | undefined) => Number(r?.net_total ?? 0)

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

function done() {
	toast.success(
		dialogFor.value === "Sales Invoice"
			? __("Customer invoice saved for {0}", [props.load.load_number])
			: __("Carrier bill saved for {0}", [props.load.load_number]),
	)
	emit("changed")
}
</script>
