<template>
	<!-- A claim action (brief 0044 part 2; boards 84 and 85): its inputs if it has any, then the server's preview
	     ("Preview · nothing has changed yet"), then one Confirm. File shows the email to the carrier and what's
	     attached; Confirm sends the preview's own values back (`confirm`), so the email confirmed is the email sent. -->
	<WritePreviewDialog
		v-model:open="open"
		:method="spec.method"
		:args="args"
		:title="spec.title"
		:subtitle="spec.subtitle"
		:confirm-label="spec.confirm"
		:disabled="(spec.reason && !reason.trim()) || (action === 'record_payment' && !(Number(amount) > 0))"
		:label="label"
		:show="show"
		:pin="action === 'file' ? pinConfirm : action === 'record_payment' ? pinPayment : undefined"
		@done="(r) => emit('done', r)"
	>
		<template v-if="hasInputs" #default>
			<!-- File: the photos and documents that go with the claim form. -->
			<fieldset
				v-if="action === 'file'"
				class="flex flex-col gap-1.5"
				data-part="vecto.claims.claim.file.attachments"
			>
				<legend class="mb-1 text-meta font-medium text-vecto-ink-secondary">
					{{ __("Attach to the Email") }}
				</legend>
				<div class="text-meta text-vecto-ink-muted">
					{{ __("The claim form PDF always goes; pick the photos and documents to send with it.") }}
				</div>
				<label v-for="f in claim.attachments" :key="f.name" class="flex items-center gap-2">
					<Checkbox
						:model-value="picked.has(f.name)"
						:aria-label="f.file_name"
						@update:model-value="(on: boolean | 0 | 1 | undefined) => toggle(f.name, !!on)"
					/>
					<span class="min-w-0 flex-1 truncate">{{ f.file_name }}</span>
					<span class="text-label text-vecto-ink-muted">{{ formatFileSize(f.file_size) }}</span>
				</label>
				<div v-if="!claim.attachments.length" class="text-meta text-vecto-ink-muted">
					{{ __("No photos or documents on the claim yet.") }}
				</div>
			</fieldset>
			<div
				v-else-if="action === 'record_payment'"
				class="grid grid-cols-2 gap-3"
				data-part="vecto.claims.claim.payment"
			>
				<FormControl
					v-model="amount"
					type="number"
					:label="__('Amount ({0})', [claim.currency || ''])"
					:required="true"
				/>
				<FormControl v-model="paidOn" type="date" :label="__('Paid On')" />
				<FormControl v-model="payer" type="select" :options="payerOptions" :label="__('Paid By')" />
				<FormControl
					v-model="reference"
					:label="__('Reference')"
					:placeholder="__('Check or wire number')"
				/>
			</div>
			<FormControl
				v-else-if="spec.reason"
				v-model="reason"
				type="textarea"
				:rows="3"
				:label="__('Why the Carrier Denied It')"
				:required="true"
				data-part="vecto.claims.claim.deny.reason"
			/>
		</template>
		<template #preview="{ result }">
			<!-- File: the email as it goes out (board 85). -->
			<dl
				v-if="action === 'file' && emailOf(result)"
				class="grid grid-cols-[5.5rem_1fr] gap-x-3 gap-y-1.5 rounded-4 border border-vecto-line px-3 py-2.5"
				data-part="vecto.claims.claim.file.email"
			>
				<dt class="text-meta text-vecto-ink-muted">{{ __("To") }}</dt>
				<dd class="min-w-0 break-words">{{ emailOf(result)!.to }}</dd>
				<dt class="text-meta text-vecto-ink-muted">{{ __("Subject") }}</dt>
				<dd class="min-w-0 break-words">{{ emailOf(result)!.subject }}</dd>
				<dt class="text-meta text-vecto-ink-muted">{{ __("Attached") }}</dt>
				<dd class="min-w-0 break-words">{{ emailOf(result)!.attachments.join(", ") }}</dd>
				<dd
					class="col-span-2 mt-1 whitespace-pre-line rounded-3 bg-vecto-surface px-3 py-2 text-vecto-ink-secondary"
				>
					{{ emailOf(result)!.message }}
				</dd>
			</dl>
			<!-- Record Payment: the payment as it is recorded. -->
			<dl
				v-if="action === 'record_payment' && newPayment(result)"
				class="grid grid-cols-[5.5rem_1fr] gap-x-3 gap-y-1.5 rounded-4 border border-vecto-line px-3 py-2.5"
				data-part="vecto.claims.claim.payment.preview"
			>
				<dt class="text-meta text-vecto-ink-muted">{{ __("Amount") }}</dt>
				<dd>{{ formatAmount(newPayment(result)!.amount, claim.currency) }}</dd>
				<dt class="text-meta text-vecto-ink-muted">{{ __("Paid On") }}</dt>
				<dd>{{ formatDate(newPayment(result)!.paid_on) }}</dd>
				<dt class="text-meta text-vecto-ink-muted">{{ __("Paid By") }}</dt>
				<dd>{{ __(newPayment(result)!.payer) }}</dd>
				<dt class="text-meta text-vecto-ink-muted">{{ __("Reference") }}</dt>
				<dd>{{ newPayment(result)!.reference || "—" }}</dd>
			</dl>
			<div
				v-for="(w, i) in warningsOf(result)"
				:key="i"
				role="status"
				class="rounded-4 bg-vecto-warning-tint px-3 py-2 text-meta text-vecto-warning-ink"
			>
				{{ w }}
			</div>
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Checkbox, FormControl } from "frappe-ui"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { formatAmount, formatDate, formatDay } from "@/list/format"
import { CLAIM_ACTIONS, formatFileSize, PAYERS, type ClaimAction, type ClaimDetail } from "@/modules/claims"
import type { WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

const props = defineProps<{ action: ClaimAction; claim: ClaimDetail }>()
const emit = defineEmits<{ done: [result: WriteResult] }>()
const open = defineModel<boolean>("open", { default: false })

const spec = computed(() => CLAIM_ACTIONS[props.action](props.claim))
const hasInputs = computed(() => ["file", "record_payment", "deny"].includes(props.action))

const picked = ref(new Set<string>())
const amount = ref<string | number>("")
const paidOn = ref("")
const payer = ref<string>("Carrier")
const reference = ref("")
const reason = ref("")
watch(
	open,
	(isOpen) => {
		if (!isOpen) return
		// Every photo and document goes unless unticked, as board 85 lists them all.
		picked.value = new Set(props.claim.attachments.map((f) => f.name))
		amount.value = ""
		paidOn.value = "" // empty: the site's today, which the preview names and Confirm then sends as it is

		payer.value = "Carrier"
		reference.value = reason.value = ""
	},
	{ immediate: true },
)
function toggle(name: string, on: boolean) {
	const next = new Set(picked.value)
	if (on) next.add(name)
	else next.delete(name)
	picked.value = next
}
const payerOptions = PAYERS.map((p) => ({ label: __(p), value: p }))

// What the tool gets: the claim as read (`modified`, so a change since is refused) and the action's own values.
const args = computed<Record<string, unknown>>(() => {
	const out: Record<string, unknown> = { name: props.claim.name, modified: props.claim.modified }
	if (props.action === "file")
		out.attachments = props.claim.attachments.filter((f) => picked.value.has(f.name)).map((f) => f.name)
	if (props.action === "record_payment") {
		out.amount = Number(amount.value)
		out.paid_on = paidOn.value || null
		out.payer = payer.value
		out.reference = reference.value.trim() || null
	}
	if (props.action === "deny") out.reason = reason.value.trim()
	return out
})
// The email the preview showed is the email sent: the server refuses another (PREVIEW_CHANGED).
const pinConfirm = (preview: WriteResult) => ({ confirm: preview.confirm })
// The payment the preview shows (the site's date when none was typed) is the payment recorded, even after midnight.
const newPayment = (r: WriteResult | null) => {
	const rows = (r?.claim as ClaimDetail | undefined)?.payments ?? []
	return rows.length > props.claim.payments.length ? rows[rows.length - 1] : null
}
const pinPayment = (preview: WriteResult) => {
	const p = newPayment(preview)
	return p ? { paid_on: p.paid_on } : {}
}

type Email = { to: string; subject: string; message: string; attachments: string[] }
const emailOf = (r: WriteResult | null) => (r?.email as Email | undefined) ?? null
const warningsOf = (r: WriteResult | null) => (r?.warnings as string[] | undefined) ?? []

const LABELS: Record<string, string> = {
	status: __("Status"),
	filed_on: __("Filed On"),
	settled_on: __("Settled On"),
	decided_on: __("Carrier Decided On"),
	acknowledged_on: __("Carrier Acknowledged On"),
	denied_reason: __("Denied Because"),
	paid_amount: __("Paid So Far"),
	payments: __("Payments"),
	next_deadline: __("Next Deadline"),
}
const MONEY = new Set(["paid_amount"])
const DATES = new Set(["filed_on", "settled_on", "decided_on", "acknowledged_on", "next_deadline"])
function label(field: string): string {
	return LABELS[field] ?? field
}
// Values read as the claim shows them: money in its currency, dates as days.
function show(field: string, value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	if (MONEY.has(field)) return formatAmount(Number(value), props.claim.currency)
	if (DATES.has(field)) return formatDay(String(value).slice(0, 10))
	return String(value)
}
</script>
