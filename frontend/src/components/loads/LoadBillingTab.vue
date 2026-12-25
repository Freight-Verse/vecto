<template>
	<!-- Billing (brief 0038 part 2, boards 219–225; earlier board 26): the load's charges with their approval, the
	     approved totals and the pending amounts apart, then the ERPNext invoices. What this user can do comes from
	     the server; the tools check again. -->
	<section
		class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised text-shell"
		aria-labelledby="billing-charges"
		data-part="vecto.load.billing.charges"
	>
		<div class="flex items-center gap-2 px-3.5 py-2.5">
			<h2 id="billing-charges" class="flex-1 font-semibold">{{ __("Charges") }}</h2>
			<ToneBadge
				v-if="charges.pending.count"
				:label="__('{0} Pending', [charges.pending.count])"
				tone="warning"
			/>
			<Button
				v-if="charges.can_add"
				variant="solid"
				:label="__('Add Charge')"
				@click="addOpen = true"
			/>
		</div>

		<!-- A submitted invoice isn't changed: approved charges after it go on a supplemental invoice (board 223). -->
		<div
			v-for="b in banners"
			:key="b.side"
			role="status"
			class="mx-3.5 mb-2.5 flex items-center gap-3 rounded-4 bg-vecto-info-tint px-3 py-2 text-vecto-info-ink"
		>
			<span class="flex-1">
				<b>{{ b.headline }}</b> {{ b.detail }}
			</span>
			<!-- Text in the slot, not `label`: Frappe UI's Button names itself from `label`, hiding which side. -->
			<Button v-if="b.can" :aria-label="b.action" @click="openSupplemental(b.side)">
				{{ __("Create Supplemental Invoice") }}
			</Button>
		</div>

		<div v-if="!lines.length" class="border-t border-vecto-line px-3.5 py-6 text-center">
			<div class="font-semibold">{{ __("No charges yet") }}</div>
			<div class="mt-0.5 text-meta text-vecto-ink-muted">
				{{
					charges.base.rate_override
						? __(
								"The load's totals are entered by hand, without linehaul or fuel lines. Add detention, lumper and other charges with Add Charge.",
							)
						: __(
								"Linehaul and fuel come from the customer rate and the accepted tender. Add detention, lumper and other charges with Add Charge.",
							)
				}}
			</div>
		</div>
		<table v-else class="w-full table-fixed border-separate border-spacing-0">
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
					<th scope="col" :class="[TH, 'w-16']">
						<span class="sr-only">{{ __("Actions") }}</span>
					</th>
				</tr>
			</thead>
			<tbody>
				<tr v-for="line in lines" :key="line.key" :data-charge="line.key">
					<td :class="TD">
						<div class="truncate font-medium">{{ line.title }}</div>
						<div v-if="line.note" class="line-clamp-2 text-label text-vecto-ink-muted">
							{{ line.note }}
						</div>
					</td>
					<td :class="TD" class="tabular-nums">
						<div>{{ line.rate.first }}</div>
						<div
							v-if="line.rate.second"
							class="whitespace-nowrap text-label text-vecto-ink-muted"
						>
							{{ line.rate.second }}
						</div>
					</td>
					<td :class="TD" class="text-right tabular-nums">
						<div :class="line.counted ? '' : 'text-vecto-ink-muted'">{{ line.total.first }}</div>
						<div class="whitespace-nowrap text-label text-vecto-ink-muted">
							{{ line.total.second }}
						</div>
					</td>
					<td :class="TD">{{ __(line.billableTo) }}</td>
					<td :class="TD">{{ line.planned ? __("Planned") : __("Unplanned") }}</td>
					<td :class="TD">
						<ToneBadge :label="__(line.approval)" :tone="APPROVAL_TONE[line.approval]" />
						<div
							v-if="line.reason"
							class="mt-0.5 text-label text-vecto-ink-muted"
							:title="line.reasonTitle || undefined"
						>
							{{ line.reason }}
						</div>
					</td>
					<td :class="TD">
						<a
							v-if="line.receipt"
							:href="line.receipt"
							target="_blank"
							rel="noopener"
							class="block truncate text-vecto-signal-text hover:underline"
							:title="line.receiptName || undefined"
						>
							{{ line.receiptName }}
						</a>
						<span v-else-if="line.missingReceipt" class="text-vecto-warning-ink">
							{{ __("Missing") }}
						</span>
						<span v-else class="text-vecto-ink-muted">—</span>
					</td>
					<td :class="TD">
						<div v-for="inv in line.invoices" :key="inv.side" class="leading-4">
							<a
								v-if="inv.name && invoiceUrl(inv.name)"
								:href="invoiceUrl(inv.name)!"
								target="_blank"
								rel="noopener"
								class="block truncate font-mono text-vecto-signal-text hover:underline"
								>{{ inv.name }}</a
							>
							<span v-else-if="inv.name" class="block truncate font-mono">{{ inv.name }}</span>
							<span v-else class="text-label text-vecto-ink-muted">{{ inv.empty }}</span>
						</div>
					</td>
					<td :class="TD" class="text-right">
						<div
							v-if="line.charge && line.approval === 'Pending' && charges.can_approve"
							class="flex justify-end gap-1"
						>
							<IconButton
								:label="__('Approve {0}', [line.title])"
								:tooltip="__('Approve')"
								class="!size-6 shadow-inset-line"
								@click="decide(line.charge, 'approve')"
							>
								<VIcon name="check" :size="14" :stroke-width="2" />
							</IconButton>
							<IconButton
								:label="__('Reject {0}', [line.title])"
								:tooltip="__('Reject')"
								class="!size-6 shadow-inset-line"
								@click="decide(line.charge, 'reject')"
							>
								<VIcon name="close" :size="14" :stroke-width="2" />
							</IconButton>
						</div>
					</td>
				</tr>
			</tbody>
		</table>

		<div
			v-if="showTotals"
			class="grid grid-cols-[repeat(4,minmax(0,1fr))_auto] items-start gap-3 border-t border-vecto-line px-3.5 py-2.5"
			data-part="vecto.load.billing.totals"
		>
			<div v-for="stat in stats" :key="stat.label">
				<div class="text-label text-vecto-ink-muted">{{ stat.label }}</div>
				<div class="font-semibold tabular-nums">{{ stat.value }}</div>
			</div>
			<div
				:class="
					charges.pending.count
						? 'rounded-3 bg-vecto-warning-tint px-2 py-1 text-vecto-warning-ink'
						: ''
				"
			>
				<div class="text-label" :class="charges.pending.count ? '' : 'text-vecto-ink-muted'">
					{{
						charges.pending.count
							? __("Pending · {0} charges, not counted", [charges.pending.count])
							: __("Pending")
					}}
				</div>
				<div class="whitespace-nowrap font-semibold tabular-nums">
					{{ charges.pending.count ? pendingText(charges.pending, load.currency) : __("None") }}
				</div>
			</div>
		</div>
		<p v-if="showTotals" class="px-3.5 pb-2.5 text-label text-vecto-ink-muted">
			{{
				charges.base.rate_override
					? __(
							"Only approved charges count in totals, margin and invoices. The load's totals are entered by hand; charges approved after delivery add to them.",
						)
					: __(
							"Only approved charges count in totals, margin and invoices. Approve and Reject show for TMS Finance and TMS Admin.",
						)
			}}
		</p>
	</section>

	<section
		class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised text-shell"
		aria-labelledby="billing-invoices"
		data-part="vecto.load.billing.invoices"
	>
		<div class="flex items-center gap-2 px-3.5 py-2.5">
			<h2 id="billing-invoices" class="flex-1 font-semibold">{{ __("Invoices") }}</h2>
			<Button
				v-if="load.can_invoice"
				:label="__('Create Sales Invoice')"
				:disabled="blocked.length > 0"
				@click="openInvoice('sales')"
			/>
			<Button
				v-if="load.can_bill_carrier"
				:label="__('Create Carrier Invoice')"
				@click="openInvoice('purchase')"
			/>
		</div>
		<!-- Boards 209, 209a: what keeps the customer invoice from being made, and the fix where there is one. -->
		<div
			v-if="blocked.length"
			role="status"
			class="mx-3.5 mb-3 rounded-3 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
			data-part="vecto.load.billing.blocked"
		>
			<div class="mb-1 font-medium">{{ __("Missing for Billing") }}</div>
			<div v-for="b in blocked" :key="b.code" class="flex items-center gap-2 py-0.5">
				<span class="min-w-0 flex-1 text-vecto-ink">{{ blockedText(b.code, b.message) }}</span>
				<Button
					v-if="b.code === 'NO_POD'"
					:label="__('Mark POD Received')"
					@click="emit('markPod')"
				/>
			</div>
		</div>
		<template v-if="(load.invoices ?? []).length">
			<table class="w-full table-fixed border-separate border-spacing-0">
				<thead>
					<tr>
						<th
							v-for="col in INVOICE_COLUMNS"
							:key="col.label"
							scope="col"
							:class="[TH, col.width, col.right ? 'text-right' : '']"
						>
							{{ col.label }}
						</th>
					</tr>
				</thead>
				<tbody>
					<tr v-for="inv in load.invoices" :key="inv.name">
						<td :class="TD">
							<a
								v-if="inv.url"
								:href="inv.url"
								target="_blank"
								rel="noopener"
								class="font-mono text-vecto-signal-text hover:underline"
								>{{ inv.name }}</a
							>
							<span v-else class="font-mono">{{ inv.name }}</span>
						</td>
						<td :class="TD">
							{{ inv.doctype === "Sales Invoice" ? __("Customer") : __("Carrier") }}
						</td>
						<td :class="TD">{{ inv.vecto_supplemental ? __("Supplemental") : __("Invoice") }}</td>
						<td :class="TD">
							<ToneBadge :label="__(inv.status)" :tone="invoiceTone(inv)" />
						</td>
						<td :class="TD" class="text-right tabular-nums">
							{{ formatAmount(inv.grand_total, inv.currency) }}
						</td>
						<td :class="TD">{{ paymentText(inv) }}</td>
					</tr>
				</tbody>
			</table>
			<p class="border-t border-vecto-line px-3.5 py-2.5 text-label text-vecto-ink-muted">
				{{
					load.can_open_invoices
						? __(
								"Status and payment come from ERPNext. A submitted invoice isn't changed: charges approved after it go on a supplemental invoice.",
							)
						: __("A summary of this load's invoices. Finance opens and changes them in ERPNext.")
				}}
			</p>
		</template>
		<p v-else class="border-t border-vecto-line px-3.5 py-2.5 text-label text-vecto-ink-muted">
			{{
				__(
					"No invoices yet. Create Sales Invoice uses the approved customer charges; Create Carrier Invoice checks the carrier's bill against the approved carrier charges.",
				)
			}}
		</p>
	</section>

	<LoadCarrierBills :load="load.name" :version="load.modified" />

	<AddChargeDialog
		v-if="charges.can_add"
		v-model:open="addOpen"
		:load="load"
		@done="changed(__('Charge added'))"
	/>
	<ChargeDecisionDialog
		v-if="deciding"
		v-model:open="decisionOpen"
		:load="load"
		:charge="deciding.charge"
		:action="deciding.action"
		@done="changed(deciding.action === 'approve' ? __('Charge approved') : __('Charge rejected'))"
	/>
	<InvoiceDialog
		v-if="invoiceSide"
		v-model:open="invoiceOpen"
		:load="load"
		:side="invoiceSide"
		:supplemental="supplemental"
		@done="invoiceDone"
	/>
</template>

<script setup lang="ts">
import { computed, ref } from "vue"
import { Button, toast } from "frappe-ui"
import IconButton from "@/components/IconButton.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import VIcon from "@/components/VIcon.vue"
import LoadCarrierBills from "@/components/billing/LoadCarrierBills.vue"
import AddChargeDialog from "@/components/loads/AddChargeDialog.vue"
import ChargeDecisionDialog from "@/components/loads/ChargeDecisionDialog.vue"
import InvoiceDialog, { type InvoiceSide } from "@/components/loads/InvoiceDialog.vue"
import { formatAmount, formatPercent } from "@/list/format"
import type { Tone } from "@/list/tones"
import {
	APPROVAL_TONE,
	pendingText,
	rateLines,
	reasonLabel,
	totalLines,
	type Approval,
	type BillableTo,
	type LoadCharge,
	type LoadCharges,
} from "@/modules/charges"
import { __ } from "@/translate"
import type { LoadInvoice, LoadSummary } from "@/types"

const props = defineProps<{ load: LoadSummary }>()
const emit = defineEmits<{ changed: []; markPod: [] }>()

const blocked = computed(() => props.load.invoice_blocked ?? [])
function blockedText(code: string, message: string) {
	if (code === "NO_POD") return __("No proof of delivery")
	if (code === "NO_CUSTOMER_RATE") return __("No customer rate")
	return message
}

const TH =
	"h-8 border-b border-t border-vecto-line bg-vecto-surface px-2 py-0 text-left text-meta font-medium text-vecto-ink-muted first:pl-3.5 last:pr-3.5"
const TD =
	"border-b border-vecto-line px-2 py-1.75 align-top first:pl-3.5 last:pr-3.5 [tr:last-child>&]:border-b-0"
const COLUMNS = [
	{ label: __("Charge"), width: "w-[18%]" },
	{ label: __("Qty × Rate"), width: "w-[15%]" },
	{ label: __("Total"), width: "w-[14%]", right: true },
	{ label: __("Billable To"), width: "w-[9%]" },
	{ label: __("Added"), width: "w-[9%]" },
	{ label: __("Approval"), width: "w-[12%]" },
	{ label: __("Receipt"), width: "w-[9%]" },
	{ label: __("Invoice"), width: "w-[9%]" },
]
const INVOICE_COLUMNS = [
	{ label: __("Invoice"), width: "w-[17%]" },
	{ label: __("Side"), width: "w-[13%]" },
	{ label: __("Kind"), width: "w-[13%]" },
	{ label: __("ERPNext Status"), width: "w-[18%]" },
	{ label: __("Amount"), width: "w-[15%]", right: true },
	{ label: __("Payment"), width: "w-[24%]" },
]

const EMPTY: LoadCharges = {
	base: { sell_rate: 0, buy_rate: 0, fsc_sell: 0, fsc_buy: 0, rate_override: false },
	rows: [],
	pending: { count: 0, sell: 0, buy: 0 },
	uninvoiced: {
		sales: { count: 0, amount: 0, invoice: null, submitted: false, can_supplement: false },
		purchase: { count: 0, amount: 0, invoice: null, submitted: false, can_supplement: false },
	},
	planned_now: true,
	can_add: false,
	can_approve: false,
	invoice_submit: "Save as Draft",
}
const charges = computed<LoadCharges>(() => props.load.charges ?? EMPTY)
const money = (v: number | null | undefined) => formatAmount(v ?? 0, props.load.currency)

// The load's main invoice of each side, for the linehaul and fuel lines: they're always on it.
const mainInvoice = (doctype: LoadInvoice["doctype"]) =>
	(props.load.invoices ?? []).find((i) => i.doctype === doctype && !i.vecto_supplemental && i.docstatus < 2)
		?.name ?? null
const invoiceUrl = (name: string) => (props.load.invoices ?? []).find((i) => i.name === name)?.url ?? null

type Line = {
	key: string
	charge: LoadCharge | null
	title: string
	note: string | null
	rate: { first: string; second: string | null }
	total: { first: string; second: string }
	billableTo: BillableTo
	planned: boolean
	approval: Approval
	counted: boolean
	reason: string | null
	reasonTitle: string | null
	receipt: string | null
	receiptName: string | null
	missingReceipt: boolean
	invoices: { side: string; name: string | null; empty: string }[]
}

function invoiceCells(billableTo: BillableTo, sales: string | null, purchase: string | null) {
	const out = []
	if (billableTo !== "Carrier") out.push({ side: "sales", name: sales, empty: __("Not invoiced") })
	if (billableTo !== "Customer") out.push({ side: "purchase", name: purchase, empty: __("Not invoiced") })
	return out
}

function baseLine(key: string, title: string, note: string | null, sell: number, buy: number): Line | null {
	if (!sell && !buy) return null
	const side: BillableTo = sell && buy ? "Both" : sell ? "Customer" : "Carrier"
	return {
		key,
		charge: null,
		title,
		note,
		rate: {
			first: `1 × ${money(sell || buy)}`,
			second: side === "Both" ? __("Carrier × {0}", [money(buy)]) : null,
		},
		total: {
			first: money(sell || buy),
			second: side === "Both" ? __("Carrier {0}", [money(buy)]) : __(side),
		},
		billableTo: side,
		planned: true,
		approval: "Approved",
		counted: true,
		reason: null,
		reasonTitle: null,
		receipt: null,
		receiptName: null,
		missingReceipt: false,
		invoices: invoiceCells(side, mainInvoice("Sales Invoice"), mainInvoice("Purchase Invoice")),
	}
}

const lane = computed(
	() => [props.load.origin_title, props.load.destination_title].filter(Boolean).join(" → ") || null,
)

const lines = computed<Line[]>(() => {
	const b = charges.value.base
	const out = [
		baseLine("linehaul", __("Linehaul"), lane.value, b.sell_rate, b.buy_rate),
		baseLine("fuel", __("Fuel Surcharge"), null, b.fsc_sell, b.fsc_buy),
	].filter((l): l is Line => !!l)
	for (const c of charges.value.rows) {
		out.push({
			key: c.name,
			charge: c,
			title: c.accessorial,
			note: c.description,
			rate: rateLines(c, props.load.currency),
			total: totalLines(c, props.load.currency),
			billableTo: c.billable_to,
			planned: c.planned,
			approval: c.approval,
			counted: c.approval === "Approved",
			reason:
				c.approval === "Pending"
					? reasonLabel(c.why_pending)
					: c.approval === "Rejected"
						? c.approval_note
						: null,
			reasonTitle:
				c.approval === "Rejected" && c.approved_by ? __("Rejected by {0}", [c.approved_by]) : null,
			receipt: c.receipt,
			receiptName: c.receipt_name,
			missingReceipt: c.why_pending === "receipt",
			invoices:
				c.approval === "Rejected"
					? [{ side: "none", name: null, empty: "—" }]
					: invoiceCells(c.billable_to, c.sales_invoice, c.purchase_invoice).map((i) => ({
							...i,
							empty: c.approval === "Pending" ? "—" : i.empty,
						})),
		})
	}
	return out
})

// Totals show with any line, and always for totals entered by hand: they are invoiced without lines here.
const showTotals = computed(() => lines.value.length > 0 || charges.value.base.rate_override)
const stats = computed(() => [
	{ label: __("Approved Sell"), value: money(props.load.total_sell) },
	{ label: __("Approved Buy"), value: props.load.total_buy ? money(props.load.total_buy) : "—" },
	{ label: __("Margin"), value: props.load.total_buy ? money(props.load.margin) : "—" },
	{ label: __("Margin %"), value: props.load.total_buy ? formatPercent(props.load.margin_pct) : "—" },
])

const banners = computed(() =>
	(["sales", "purchase"] as const)
		.map((side) => ({ side, u: charges.value.uninvoiced[side] }))
		.filter(({ u }) => u.submitted && u.count > 0)
		.map(({ side, u }) => ({
			side,
			can: u.can_supplement,
			headline:
				u.count === 1
					? __("1 approved charge, {0}, isn't invoiced.", [money(u.amount)])
					: __("{0} approved charges, {1}, aren't invoiced.", [u.count, money(u.amount)]),
			detail:
				side === "sales"
					? __("{0} is submitted, so they go on a supplemental invoice.", [u.invoice ?? ""])
					: __("Carrier invoice {0} is submitted, so they go on a supplemental carrier invoice.", [
							u.invoice ?? "",
						]),
			action:
				side === "sales"
					? __("Create supplemental customer invoice")
					: __("Create supplemental carrier invoice"),
		})),
)

function invoiceTone(inv: LoadInvoice): Tone {
	if (inv.docstatus === 2) return "danger"
	if (inv.docstatus === 0) return "neutral"
	return inv.outstanding_amount > 0 ? "warning" : "success"
}
function paymentText(inv: LoadInvoice): string {
	if (inv.docstatus === 2) return "—"
	if (inv.docstatus === 1 && inv.outstanding_amount <= 0) return __("Paid")
	const received = inv.grand_total - inv.outstanding_amount
	if (inv.docstatus === 1 && received > 0)
		return __("Part Paid · {0} received", [formatAmount(received, inv.currency)])
	return __("Unpaid")
}

const addOpen = ref(false)
const decisionOpen = ref(false)
const deciding = ref<{ charge: LoadCharge; action: "approve" | "reject" } | null>(null)
function decide(charge: LoadCharge, action: "approve" | "reject") {
	deciding.value = { charge, action }
	decisionOpen.value = true
}

const invoiceOpen = ref(false)
const invoiceSide = ref<InvoiceSide | null>(null)
const supplemental = ref(false)
function openInvoice(side: InvoiceSide) {
	invoiceSide.value = side
	supplemental.value = false
	invoiceOpen.value = true
}
function openSupplemental(side: InvoiceSide) {
	invoiceSide.value = side
	supplemental.value = true
	invoiceOpen.value = true
}
function invoiceDone() {
	changed(
		supplemental.value
			? __("Supplemental invoice saved for {0}", [props.load.load_number])
			: invoiceSide.value === "sales"
				? __("Sales invoice saved for {0}", [props.load.load_number])
				: __("Carrier invoice saved for {0}", [props.load.load_number]),
	)
}

function changed(message: string) {
	toast.success(message)
	emit("changed")
}
</script>
