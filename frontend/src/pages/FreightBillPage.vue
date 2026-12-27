<template>
	<!-- A freight bill (brief 0040 part 2b, boards 206–208): the carrier's invoice on the left; on the right each line
	     against the load's agreed carrier side, the checks and the decision. Approve makes the carrier's Purchase
	     Invoice (206c, 208); Dispute records why and what we'll pay, sending nothing (207, 207a); a disputed bill is
	     resolved with the corrected bill (207b) or accepted as billed. Blocks have stable IDs (ADR-0010). -->
	<div class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell">
		<Teleport defer to="#page-crumb-extra">
			<ToneBadge v-if="bill" :label="bill.status" :tone="statusTone(bill.status_color)" />
			<span v-if="edited" class="ml-1 flex items-center gap-1.25 text-label text-vecto-ink-muted">
				<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
				{{ __("Unsaved changes") }}
			</span>
		</Teleport>
		<Teleport defer to="#page-actions">
			<template v-if="bill">
				<Button :label="__('Open Load')" @click="openLoad" />
				<Dropdown :options="moreActions" placement="right">
					<Button
						variant="ghost"
						icon="lucide-more-horizontal"
						:aria-label="__('More Actions')"
						:tooltip="__('More Actions')"
					/>
				</Dropdown>
			</template>
		</Teleport>

		<!-- Someone changed the bill while this page holds decisions: they stay on the version they were made on. -->
		<div
			v-if="newer && bill"
			class="flex items-center gap-2 border-b border-vecto-line bg-vecto-warning-tint px-3.5 py-2 text-meta text-vecto-warning-ink"
			role="status"
			data-part="vecto.billing.freight_bill.newer"
		>
			<span class="flex-1">{{
				__(
					"Someone changed this bill. Your decisions aren't saved; Load Latest keeps those on lines still there.",
				)
			}}</span>
			<Button size="sm" :label="__('Load Latest')" @click="loadLatest" />
		</div>
		<ErrorState v-if="error && !bill" :error="error" class="m-4" />
		<div v-else-if="!bill" class="flex gap-4 p-4" aria-busy="true">
			<div class="h-96 w-[440px] animate-pulse rounded-4 bg-vecto-line" />
			<div class="h-96 flex-1 animate-pulse rounded-4 bg-vecto-line" />
		</div>
		<div v-else class="flex min-h-0 flex-1">
			<!-- The carrier's invoice as entered, and its PDF. -->
			<section
				class="flex w-[440px] shrink-0 flex-col gap-3 overflow-auto border-r border-vecto-line p-3.5"
				data-part="vecto.billing.freight_bill.invoice"
			>
				<div class="flex items-center justify-between">
					<h1 class="font-semibold">{{ __("Freight Bill {0}", [bill.bill_number]) }}</h1>
					<a
						v-if="bill.attachment && isSiteFile(bill.attachment)"
						:href="bill.attachment"
						target="_blank"
						rel="noopener"
						class="rounded-3 px-2 py-1 hover:bg-vecto-hover"
						>{{ __("Open PDF") }}</a
					>
				</div>
				<div class="-mt-2 text-meta text-vecto-ink-muted">{{ enteredText }}</div>
				<dl
					class="grid grid-cols-[120px_1fr] gap-y-1.5 rounded-4 border border-vecto-line bg-vecto-raised p-3"
				>
					<template v-for="f in invoiceFields" :key="f.label">
						<dt class="text-meta text-vecto-ink-muted">{{ f.label }}</dt>
						<dd class="min-w-0 truncate">{{ f.value }}</dd>
					</template>
				</dl>
				<template v-if="bill.attachment && isSiteFile(bill.attachment)">
					<div class="text-meta text-vecto-ink-muted">
						{{ __("Attached PDF · {0}", [bill.attachment.split("/").pop() ?? ""]) }}
					</div>
					<img
						v-if="isImage(bill.attachment)"
						:src="bill.attachment"
						:alt="__('The carrier\'s invoice')"
						class="rounded-4 border border-vecto-line"
					/>
					<!-- Only a PDF is shown in the page: an HTML or other file would run as this site. -->
					<iframe
						v-else-if="/\.pdf$/i.test(bill.attachment)"
						:src="bill.attachment"
						:title="__('The carrier\'s invoice')"
						class="h-[560px] w-full rounded-4 border border-vecto-line bg-vecto-raised"
					/>
				</template>
				<div
					v-else
					class="rounded-4 border border-dashed border-vecto-line p-3 text-meta text-vecto-ink-muted"
				>
					{{ __("No PDF attached. Compare with the carrier's invoice by hand.") }}
				</div>
			</section>

			<div class="flex min-w-0 flex-1 flex-col gap-3 overflow-auto p-3.5">
				<div class="grid grid-cols-3 gap-3" data-part="vecto.billing.freight_bill.totals">
					<div
						v-for="t in totals"
						:key="t.label"
						class="rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5"
					>
						<div class="text-label text-vecto-ink-muted">{{ t.label }}</div>
						<div class="text-[18px] font-semibold tabular-nums" :class="t.class">
							{{ t.value }}
						</div>
					</div>
				</div>

				<!-- Approved: the carrier's Purchase Invoice and its payment, from ERPNext (208, 208a). -->
				<section
					v-if="bill.purchase_invoice"
					class="rounded-4 border border-vecto-line bg-vecto-raised p-3"
					data-part="vecto.billing.freight_bill.purchase_invoice"
				>
					<div class="flex items-center gap-2">
						<h2 class="flex-1 font-semibold">{{ __("Purchase Invoice") }}</h2>
						<a
							v-if="bill.purchase_invoice_url"
							:href="bill.purchase_invoice_url"
							class="rounded-3 px-2 py-1 hover:bg-vecto-hover"
							>{{ __("Open {0} in ERPNext", [bill.purchase_invoice]) }}</a
						>
					</div>
					<div class="mt-1 text-vecto-ink-secondary">
						{{
							!bill.payment
								? __("Payment details follow Purchase Invoice access; ask Finance.")
								: bill.payment.submitted
									? paymentText(bill.payment, bill.currency)
									: __(
											"{0} is a draft: Finance submits it in ERPNext, and the bill's status follows.",
											[bill.purchase_invoice],
										)
						}}
					</div>
				</section>

				<!-- Disputed: why, what we'll pay and the message given to the carrier (207a). -->
				<section
					v-if="bill.status_category === 'Disputed'"
					class="rounded-4 border border-vecto-line bg-vecto-raised p-3"
					data-part="vecto.billing.freight_bill.dispute"
				>
					<div class="flex items-center gap-2">
						<h2 class="font-semibold">{{ __("Dispute") }}</h2>
						<ToneBadge :label="bill.status" :tone="statusTone(bill.status_color)" />
					</div>
					<p class="mt-1.5">
						{{
							__(
								"We'll pay {0} of {1} billed. Waiting for {2}'s answer, given by phone or email.",
								[
									formatAmount(bill.pay_amount ?? bill.approved, bill.currency),
									formatAmount(bill.billed, bill.currency),
									bill.carrier_title || "",
								],
							)
						}}
					</p>
					<p v-if="bill.tax" class="mt-1 text-meta text-vecto-ink-muted">
						{{
							__("Charges before tax. The {0} tax is paid as billed.", [
								formatAmount(bill.tax, bill.currency),
							])
						}}
					</p>
					<div v-if="bill.dispute_message" class="mt-2">
						<div class="mb-1 flex items-center justify-between">
							<span class="text-meta text-vecto-ink-muted">{{
								__("Message given to the carrier")
							}}</span>
							<Button :label="__('Copy Message')" @click="copyMessage" />
						</div>
						<div class="whitespace-pre-wrap rounded-4 bg-vecto-surface px-3 py-2.5">
							{{ bill.dispute_message }}
						</div>
					</div>
					<div v-if="bill.can_resolve" class="mt-3 flex justify-end gap-2">
						<Button :label="__('Accept As Billed')" @click="acceptOpen = true" />
						<Button
							variant="solid"
							:label="__('Record Corrected Bill')"
							@click="correctedOpen = true"
						/>
					</div>
				</section>

				<section
					class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
					data-part="vecto.billing.freight_bill.lines"
				>
					<div class="flex items-center justify-between px-3 py-2.5">
						<h2 class="font-semibold">{{ __("Charges vs Agreed Rate") }}</h2>
						<span class="text-meta text-vecto-ink-muted">
							{{ __("Agreed = load {0}'s carrier side", [bill.load_number || ""]) }}
						</span>
					</div>
					<table class="w-full table-fixed border-collapse">
						<thead>
							<tr>
								<th scope="col" :class="[TH, 'w-[20%]']">{{ __("Charge") }}</th>
								<th scope="col" :class="[TH, 'w-[13%] text-right']">{{ __("Billed") }}</th>
								<th scope="col" :class="[TH, 'w-[13%] text-right']">{{ __("Agreed") }}</th>
								<th scope="col" :class="[TH, 'w-[16%] text-right']">{{ __("Approve") }}</th>
								<th scope="col" :class="TH">{{ __("Check") }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="line in bill.lines" :key="line.name" class="align-top">
								<td :class="TD" class="font-medium">
									{{ line.charge }}
									<div
										v-if="line.description"
										class="text-label font-normal text-vecto-ink-muted"
									>
										{{ line.description }}
									</div>
								</td>
								<td :class="TD" class="text-right tabular-nums">{{ money(line.billed) }}</td>
								<td :class="TD" class="text-right tabular-nums">
									{{ line.agreed === null ? "—" : money(line.agreed) }}
								</td>
								<td :class="TD" class="text-right">
									<!-- A charge the load doesn't have: Accept (an approved carrier charge) or Cut (206b). -->
									<div
										v-if="editable && line.check === 'Not Agreed' && !decisionOf(line)"
										class="inline-flex overflow-clip rounded-3 shadow-inset-line"
									>
										<!-- Only a charge code becomes an approved carrier charge; linehaul or fuel the load
										     doesn't agree is cut, or the load's rate changed first. -->
										<button
											v-if="line.line_type === 'Charge'"
											type="button"
											:class="SEG"
											@click="decide(line, 'Accepted')"
										>
											{{ __("Accept") }}
										</button>
										<button
											type="button"
											:class="[SEG, 'border-l border-vecto-line']"
											@click="decide(line, 'Cut')"
										>
											{{ __("Cut") }}
										</button>
									</div>
									<div
										v-else-if="editable && decisionOf(line)"
										class="flex items-center justify-end gap-1"
									>
										<span class="tabular-nums">{{
											money(approvedOf(line, edits[line.name]))
										}}</span>
										<Button
											variant="ghost"
											:label="__('Undo')"
											:aria-label="
												__('Undo {0} on {1}', [decisionOf(line) || '', line.charge])
											"
											@click="undoDecision(line)"
										/>
									</div>
									<TextInput
										v-else-if="editable && line.check !== 'Missing From Bill'"
										:model-value="edits[line.name]?.approved ?? String(line.approved)"
										inputmode="decimal"
										class="[&_input]:text-right"
										:aria-label="__('Approve, {0}', [line.charge])"
										@update:model-value="(v: string) => setApproved(line, v)"
									/>
									<span v-else class="tabular-nums">{{ money(line.approved) }}</span>
								</td>
								<td :class="TD">
									<div class="flex items-start gap-2">
										<ToneBadge
											:label="
												decisionOf(line)
													? __(decisionOf(line) as string)
													: auditLabel(line.check)
											"
											:tone="
												decisionOf(line) === 'Cut' ? 'neutral' : auditTone(line.check)
											"
										/>
										<span class="text-meta text-vecto-ink-secondary">{{
											lineText(line)
										}}</span>
									</div>
									<TextInput
										v-if="editable && needsReason(line, edits[line.name])"
										:model-value="edits[line.name]?.reason ?? line.reason ?? ''"
										class="mt-1.5"
										:placeholder="__('Why pay more than agreed?')"
										:aria-label="__('Reason, {0}', [line.charge])"
										@update:model-value="(v: string) => setReason(line, v)"
									/>
								</td>
							</tr>
							<tr>
								<td :class="TD" class="font-semibold">{{ __("Total") }}</td>
								<td :class="TD" class="text-right font-semibold tabular-nums">
									{{ money(bill.billed) }}
								</td>
								<td :class="TD" class="text-right font-semibold tabular-nums">
									{{ money(bill.agreed) }}
								</td>
								<td :class="TD" class="text-right font-semibold tabular-nums">
									{{ money(approveTotal) }}
								</td>
								<td :class="TD" class="text-meta text-vecto-ink-muted">{{ lessText }}</td>
							</tr>
						</tbody>
					</table>
				</section>

				<section
					class="rounded-4 border border-vecto-line bg-vecto-raised p-3"
					data-part="vecto.billing.freight_bill.checks"
				>
					<h2 class="mb-1 font-semibold">{{ __("Checks") }}</h2>
					<ul>
						<li
							v-for="c in bill.checks"
							:key="c.key"
							class="flex items-start gap-2 border-b border-vecto-line py-2 last:border-b-0"
						>
							<span
								class="mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full"
								:class="
									c.ok
										? 'bg-vecto-success-tint text-vecto-success-ink'
										: 'bg-vecto-warning-tint text-vecto-warning-ink'
								"
								aria-hidden="true"
							>
								<VIcon :name="c.ok ? 'check' : 'close'" :size="10" :stroke-width="3" />
							</span>
							<div>
								<div class="font-medium">
									{{ c.label }}
									<span class="sr-only">{{
										c.ok ? __("passed") : __("needs a look")
									}}</span>
								</div>
								<div class="text-meta text-vecto-ink-muted">{{ c.text }}</div>
							</div>
						</li>
					</ul>
				</section>

				<section
					v-if="open"
					class="flex items-center gap-2 rounded-4 border border-vecto-line bg-vecto-raised p-3"
					data-part="vecto.billing.freight_bill.decision"
				>
					<h2 class="font-semibold">{{ __("Decision") }}</h2>
					<span
						class="flex-1 text-meta"
						:class="blocker ? 'text-vecto-warning-ink' : 'text-vecto-ink-muted'"
					>
						{{
							blocker ||
							__(
								"Approve makes the carrier's Purchase Invoice in ERPNext; nothing is paid yet.",
							)
						}}
					</span>
					<Button v-if="bill.can_dispute" :label="__('Dispute')" @click="disputeOpen = true" />
					<Button
						v-if="manage"
						variant="solid"
						:label="__('Approve {0}', [money(payTotal)])"
						:disabled="!!blocker"
						@click="approveOpen = true"
					/>
				</section>
				<div v-else-if="!bill.purchase_invoice" class="text-meta text-vecto-ink-muted">
					{{ __("This bill is {0}: nothing to decide.", [bill.status]) }}
				</div>
			</div>
		</div>

		<!-- 206c: what Approve makes. -->
		<WritePreviewDialog
			v-if="bill"
			v-model:open="approveOpen"
			method="vecto.api.freight_bill.approve"
			:args="{ name: bill.name, lines: editsToSend(bill.lines, edits), modified: bill.modified }"
			:pin="(r) => ({ expected: (r.bill as BillDetail | undefined)?.payable })"
			:title="__('Approve {0}', [bill.bill_number])"
			:subtitle="bill.carrier_title || ''"
			:confirm-label="__('Approve')"
			:label="label"
			:show="show"
			@done="afterWrite"
		>
			<template #preview="{ result }">
				<BillLinesPreview v-if="result?.bill" :bill="result.bill as BillDetail" paying />
			</template>
		</WritePreviewDialog>

		<!-- 207: why and what we'll pay; the message to send by phone or email. -->
		<WritePreviewDialog
			v-if="bill"
			v-model:open="disputeOpen"
			method="vecto.api.freight_bill.dispute"
			:args="{
				name: bill.name,
				reason: reason.trim(),
				pay_amount: parseAmount(payAmount) ?? undefined,
				modified: bill.modified,
			}"
			:pin="(r) => ({ pay_amount: (r.bill as BillDetail | undefined)?.pay_amount ?? undefined })"
			:title="__('Dispute {0}', [bill.bill_number])"
			:subtitle="__('Vecto sends nothing to the carrier: you get a message to send by phone or email.')"
			:confirm-label="__('Record Dispute')"
			:disabled="!reason.trim() || payInvalid"
			:label="label"
			:show="show"
			@done="afterWrite"
		>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Why") }} *</span>
				<Textarea
					v-model="reason"
					:rows="3"
					:placeholder="__('What doesn\'t match the agreed rate, in words the carrier can read.')"
				/>
			</label>
			<label class="flex w-48 flex-col gap-1">
				<span :class="LBL">{{ __("We'll Pay") }}</span>
				<TextInput v-model="payAmount" inputmode="decimal" class="[&_input]:text-right" />
				<span v-if="payInvalid" role="alert" class="text-label text-vecto-danger-ink">
					{{ __("Enter an amount, such as 1,535.00, or leave it blank.") }}
				</span>
			</label>
			<template #preview="{ result }">
				<div
					v-if="result?.message"
					class="whitespace-pre-wrap rounded-4 bg-vecto-surface px-3 py-2.5"
				>
					{{ result.message }}
				</div>
			</template>
		</WritePreviewDialog>

		<!-- 207b: the carrier's corrected invoice replaces the billed amounts; the bill is Received and audited again. -->
		<WritePreviewDialog
			v-if="bill"
			v-model:open="correctedOpen"
			method="vecto.api.freight_bill.resolve"
			:args="correctedArgs"
			:title="__('Record Corrected Bill')"
			:subtitle="__('Enter the corrected invoice as it reads.')"
			:confirm-label="__('Save Corrected Bill')"
			:disabled="!correctedReady"
			:label="label"
			:show="show"
			@done="afterWrite"
		>
			<div class="grid grid-cols-3 gap-3">
				<label class="flex flex-col gap-1">
					<span :class="LBL">{{ __("Carrier Invoice Number") }} *</span>
					<TextInput v-model="corrected.invoice" />
				</label>
				<label class="flex flex-col gap-1">
					<span :class="LBL">{{ __("Bill Date") }}</span>
					<DatePicker v-model="corrected.billDate" />
				</label>
				<label class="flex flex-col gap-1">
					<span :class="LBL">{{ __("Tax") }}</span>
					<TextInput v-model="corrected.tax" inputmode="decimal" />
				</label>
			</div>
			<div class="overflow-clip rounded-4 border border-vecto-line">
				<table class="w-full table-fixed border-collapse">
					<thead>
						<tr>
							<th scope="col" :class="TH">{{ __("Charge") }}</th>
							<th scope="col" :class="[TH, 'text-right']">{{ __("Billed Before") }}</th>
							<th scope="col" :class="[TH, 'text-right']">{{ __("Corrected") }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="(line, i) in corrected.lines" :key="i">
							<td :class="TD" class="font-medium">{{ line.label }}</td>
							<td :class="TD" class="text-right tabular-nums text-vecto-ink-secondary">
								{{ money(line.before) }}
							</td>
							<td :class="TD">
								<TextInput
									v-model="line.billed"
									inputmode="decimal"
									class="[&_input]:text-right"
									:aria-label="__('Corrected, {0}', [line.label])"
								/>
							</td>
						</tr>
					</tbody>
				</table>
			</div>
			<template #preview="{ result }">
				<BillLinesPreview
					v-if="result?.bill"
					:bill="result.bill as BillDetail"
					:before="correctedBefore"
				/>
			</template>
		</WritePreviewDialog>

		<WritePreviewDialog
			v-if="bill"
			v-model:open="acceptOpen"
			method="vecto.api.freight_bill.resolve"
			:args="{ name: bill.name, action: 'accept_as_billed', modified: bill.modified }"
			:title="__('Accept {0} As Billed', [bill.bill_number])"
			:subtitle="__('Every line is paid as billed, and the carrier\'s Purchase Invoice is made.')"
			:confirm-label="__('Accept As Billed')"
			:label="label"
			:show="show"
			@done="afterWrite"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue"
import { useRouter } from "vue-router"
import { Button, DatePicker, Dropdown, Textarea, TextInput, toast } from "frappe-ui"
import BillLinesPreview from "@/components/billing/BillLinesPreview.vue"
import ErrorState from "@/components/ErrorState.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import VIcon from "@/components/VIcon.vue"
import { ApiError, get } from "@/api"
import { formatAmount, formatDay, formatStamp } from "@/list/format"
import { statusTone } from "@/list/tones"
import {
	approvedOf,
	auditLabel,
	auditTone,
	editsToSend,
	invalidAmounts,
	liveBill,
	needsReason,
	parseAmount,
	paymentText,
	stillUndecided,
	toApprove,
	type BillDetail,
	type BillLine,
	type LineEdit,
} from "@/modules/freightBills"
import { useLive } from "@/realtime"
import { useRecordTitle } from "@/recordTitle"
import { __ } from "@/translate"

const props = defineProps<{ billRef: string }>()
const router = useRouter()

const LBL = "text-meta font-medium text-vecto-ink-secondary"
const TH =
	"border-y border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2.5 py-1.75 [tr:last-child>&]:border-b-0"
const SEG =
	"h-7 px-2.5 text-meta font-medium hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"

const bill = ref<BillDetail | null>(null)
const error = ref<ApiError | null>(null)
const edits = ref<Record<string, LineEdit>>({})
const newer = ref<BillDetail | null>(null) // a newer version held back while this page has decisions
const approveOpen = ref(false)
const disputeOpen = ref(false)
const correctedOpen = ref(false)
const acceptOpen = ref(false)
const reason = ref("")
const payAmount = ref("")

useRecordTitle(
	computed(() => bill.value?.bill_number),
	() => router.currentRoute.value.path,
)

let ticket = 0 // a slower answer for another bill, or an older one, is dropped
async function load() {
	const mine = ++ticket
	const ref_ = props.billRef
	try {
		const got = await get<BillDetail>("vecto.api.freight_bill.get", { name: ref_ })
		if (mine !== ticket || ref_ !== props.billRef) return
		error.value = null
		// With decisions on screen, a newer version waits: the decisions and `modified` stay on the bill they were made
		// on (a save then refuses what changed instead of applying them to other lines), until the user loads it.
		if (liveBill(bill.value, got, edited.value) === "hold") {
			newer.value = got
			return
		}
		apply(got)
	} catch (e) {
		if (mine !== ticket) return
		error.value = e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	}
}
function apply(got: BillDetail) {
	// Edits are kept on lines that are still there.
	const keep = new Set(got.lines.map((l) => l.name))
	edits.value = Object.fromEntries(Object.entries(edits.value).filter(([k]) => keep.has(k)))
	bill.value = got
	newer.value = null
}
function loadLatest() {
	if (newer.value) apply(newer.value)
}
watch(
	() => props.billRef,
	() => {
		bill.value = null
		newer.value = null
		edits.value = {}
		// Another bill: no dialog stays open with this one's inputs.
		approveOpen.value = disputeOpen.value = correctedOpen.value = acceptOpen.value = false
		reason.value = payAmount.value = ""
		void load()
	},
	{ immediate: true },
)
useLive(load, () => (bill.value ? { doc: { doctype: "Freight Bill", name: bill.value.name } } : null))

const open = computed(() => ["Received", "Disputed"].includes(bill.value?.status_category ?? ""))
// The server's rights: whoever may dispute or resolve an open bill may approve it once every line is decided.
const manage = computed(
	() => !!bill.value && (bill.value.can_approve || bill.value.can_dispute || bill.value.can_resolve),
)
const editable = computed(() => open.value && manage.value)
const edited = computed(() => Object.keys(edits.value).length > 0)
// Decisions cleared (or saved): nothing holds the newer version back any more.
watch(edited, (value) => {
	if (!value) loadLatest()
})
const approveTotal = computed(() => (bill.value ? toApprove(bill.value.lines, edits.value) : 0))
// What Approve's Purchase Invoice pays: the approved lines plus the carrier's tax.
const payTotal = computed(() => approveTotal.value + (bill.value?.tax ?? 0))
const money = (v: number) => formatAmount(v, bill.value?.currency ?? null)

const blocker = computed(() => {
	const b = bill.value
	if (!b) return ""
	const bad = invalidAmounts(b.lines, edits.value)
	if (bad.length)
		return __("Enter an amount to approve for {0}; 0 pays nothing.", [
			bad.map((l) => l.charge).join(", "),
		])
	const left = stillUndecided(b.lines, edits.value)
	if (left.length) return __("Accept or cut {0} before approving.", [left.map((l) => l.charge).join(", ")])
	const why = b.lines.find(
		(l) => needsReason(l, edits.value[l.name]) && !(edits.value[l.name]?.reason ?? l.reason)?.trim(),
	)
	if (why) return __("Say why {0} pays more than agreed.", [why.charge])
	if (approveTotal.value <= 0) return __("Nothing to pay on this bill.")
	return ""
})

const lessText = computed(() => {
	const b = bill.value
	if (!b) return ""
	const less = b.billed - approveTotal.value
	if (Math.abs(less) < 0.005) return __("Same as billed")
	return less > 0 ? __("{0} less than billed", [money(less)]) : __("{0} more than billed", [money(-less)])
})

const totals = computed(() => {
	const b = bill.value
	if (!b) return []
	return [
		{ label: __("Billed"), value: money(b.billed), class: "" },
		{ label: __("Agreed"), value: money(b.agreed), class: "" },
		{
			label: open.value ? __("To Approve") : __("Approved"),
			value: money(open.value ? approveTotal.value : b.approved),
			class:
				open.value && Math.abs(approveTotal.value - b.billed) > 0.005 ? "text-vecto-warning-ink" : "",
		},
		// The carrier's tax goes on the Purchase Invoice on top of the approved lines.
		...(b.tax ? [{ label: __("Tax"), value: money(b.tax), class: "" }] : []),
		// To Pay: with tax, or when the invoice paid another amount than approved (rounded, on an older invoice).
		...(b.tax || (!open.value && Math.abs(b.payable - b.approved) > 0.005)
			? [{ label: __("To Pay"), value: money(open.value ? payTotal.value : b.payable), class: "" }]
			: []),
	]
})

const enteredText = computed(() => {
	const b = bill.value
	if (!b) return ""
	return __("Entered by {0} · {1}", [b.entered_by || "—", b.entered_on ? formatStamp(b.entered_on) : "—"])
})
const invoiceFields = computed(() => {
	const b = bill.value
	if (!b) return []
	return [
		{ label: __("Carrier"), value: b.carrier_title || "—" },
		{ label: __("Load"), value: [b.load_number, b.lane].filter(Boolean).join(" · ") || "—" },
		{ label: __("Carrier Invoice"), value: b.carrier_invoice },
		{ label: __("Bill Date"), value: b.bill_date ? formatDay(b.bill_date) : "—" },
		{ label: __("Due Date"), value: b.due_date ? formatDay(b.due_date) : "—" },
		{ label: __("Status"), value: b.status },
		...(b.other_bills.length
			? [
					{
						label: __("Other Bills"),
						value: b.other_bills.join(", "),
					},
				]
			: []),
	]
})

// Only this site's own files are shown in the page; the server refuses any other attachment on save.
function isSiteFile(url: string) {
	return url.startsWith("/files/") || url.startsWith("/private/files/")
}
function isImage(url: string) {
	return /\.(png|jpe?g|webp|gif)$/i.test(url)
}

function decisionOf(line: BillLine) {
	const e = edits.value[line.name]
	return e?.decision !== undefined ? e.decision : line.decision
}
// A decision made on this page reads as what Approve will do; the server's text describes the saved bill.
function lineText(line: BillLine) {
	const local = edits.value[line.name]?.decision
	if (local === "Accepted")
		return __("Accepted on Approve: an approved carrier charge on {0}.", [bill.value?.load_number ?? ""])
	if (local === "Cut") return __("Cut: nothing is paid for it.")
	if (line.check === "Not Agreed" && line.line_type !== "Charge" && !decisionOf(line))
		return __("{0} isn't on the load's carrier side: cut it, or change the load's rate first.", [
			line.charge,
		])
	return line.check_text
}
function patch(line: BillLine, change: Partial<LineEdit>) {
	edits.value = { ...edits.value, [line.name]: { ...edits.value[line.name], ...change } }
}
function decide(line: BillLine, decision: "Accepted" | "Cut") {
	patch(line, { decision })
}
function undoDecision(line: BillLine) {
	// A decision saved on the bill (one reopened after its invoice was cancelled) is undone by clearing it.
	if (line.decision) return patch(line, { decision: null })
	const next = { ...edits.value }
	const e = { ...next[line.name] }
	delete e.decision
	if (Object.keys(e).length) next[line.name] = e
	else delete next[line.name]
	edits.value = next
}
function setApproved(line: BillLine, value: string) {
	patch(line, { approved: value })
}
function setReason(line: BillLine, value: string) {
	patch(line, { reason: value })
}

// The corrected bill starts from what was billed, line by line (207b).
const corrected = reactive({
	invoice: "",
	billDate: "",
	tax: "",
	modified: "", // the bill these lines were copied from: a bill changed since is refused, not overwritten
	lines: [] as {
		charge: string
		label: string
		before: number
		billed: string
		description: string | null
	}[],
})
watch(correctedOpen, (isOpen) => {
	const b = bill.value
	if (!isOpen || !b) return
	corrected.invoice = b.carrier_invoice
	corrected.modified = b.modified
	corrected.billDate = b.bill_date || ""
	corrected.tax = String(b.tax ?? 0)
	corrected.lines = b.lines
		.filter((l) => l.check !== "Missing From Bill")
		.map((l) => ({
			charge: l.accessorial || l.line_type,
			label: l.charge,
			before: l.billed,
			billed: String(l.billed),
			description: l.description,
		}))
})
// What each line was billed before, in the order the corrected lines are sent: two lines with one charge code stay apart.
const correctedBefore = computed(() => corrected.lines.map((l) => l.before))
// Every line needs a number: a blank or malformed one is an input error, never a line dropped from the bill.
const correctedReady = computed(
	() =>
		!!corrected.invoice.trim() &&
		corrected.lines.length > 0 &&
		corrected.lines.every((l) => parseAmount(l.billed) !== null) &&
		(!corrected.tax.trim() || parseAmount(corrected.tax) !== null),
)
const correctedArgs = computed(() => ({
	name: bill.value?.name,
	action: "corrected",
	modified: corrected.modified || undefined,
	carrier_invoice: corrected.invoice.trim() || undefined,
	bill_date: corrected.billDate || undefined,
	tax: corrected.tax.trim() ? parseAmount(corrected.tax) : 0, // cleared means no tax, not "keep the old one"
	// Each line keeps its description: the corrected bill replaces the lines, so a dropped one would be lost.
	lines: corrected.lines.map((l) => ({
		charge: l.charge,
		billed: parseAmount(l.billed),
		description: l.description || undefined,
	})),
}))

// "We'll Pay" left blank pays the approved amounts; anything typed must be an amount, never replaced by that default.
const payInvalid = computed(() => !!payAmount.value.trim() && parseAmount(payAmount.value) === null)
watch(disputeOpen, (isOpen) => {
	if (!isOpen) return
	reason.value = ""
	// With an amount to approve still blank or mistyped, the total isn't known: leave it blank (the approved amounts).
	const b = bill.value
	payAmount.value = b && invalidAmounts(b.lines, edits.value).length ? "" : String(approveTotal.value)
})

const LABELS: Record<string, string> = {
	status: __("Status"),
	approved_total: __("Approved"),
	tax: __("Tax"),
	payable_total: __("To Pay"),
	billed_total: __("Billed"),
	agreed_total: __("Agreed"),
	audit: __("Audit"),
	purchase_invoice: __("Purchase Invoice"),
	dispute_reason: __("Dispute Reason"),
	pay_amount: __("We'll Pay"),
	carrier_invoice: __("Carrier Invoice"),
	bill_date: __("Bill Date"),
	approved: __("Approve"),
	billed: __("Billed"),
	decision: __("Decision"),
	created: __("Purchase Invoice"),
	items: __("Invoice Lines"),
	carrier_pay: __("Carrier Pay on the Load"),
}
function label(field: string) {
	return LABELS[field] ?? field
}
function show(field: string, value: unknown) {
	if (value === null || value === undefined || value === "") return "—"
	if (/total$|^approved$|^billed$|^pay_amount$|^carrier_pay$/.test(field) && typeof value === "number")
		return money(value)
	return String(value)
}

function afterWrite() {
	edits.value = {}
	toast.success(__("{0} updated", [bill.value?.bill_number ?? ""]))
	void load()
}

async function copyMessage() {
	if (!bill.value?.dispute_message) return
	await navigator.clipboard.writeText(bill.value.dispute_message)
	toast.success(__("Message copied"))
}

function openLoad() {
	if (bill.value?.load_number)
		router.push({ name: "load", params: { loadRef: bill.value.load_number, tab: "billing" } })
}
const moreActions = computed(() => [
	{
		label: __("Open in Desk"),
		icon: "lucide-external-link",
		onClick: () => bill.value && (window.location.href = `/app/freight-bill/${bill.value.name}`),
	},
	{
		label: __("All Freight Bills"),
		icon: "lucide-list",
		onClick: () => router.push({ name: "freight-bills" }),
	},
])
</script>
