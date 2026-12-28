<template>
	<!-- A quote action (brief 0041 part 3b; boards 65 and 66): its inputs if it has any, then the server's preview
	     ("Preview · nothing has changed yet"), then one Confirm. Send shows the email and the PDF; Create Load Order
	     the load. Confirm sends the preview's own values back (Send's `confirm`), so what's confirmed is what runs. -->
	<WritePreviewDialog
		v-model:open="open"
		:method="spec.method"
		:args="args"
		:title="spec.title"
		:subtitle="spec.subtitle"
		:confirm-label="spec.confirm"
		:disabled="spec.needs === 'required' && !note.trim()"
		:label="label"
		:show="show"
		:pin="action === 'send' ? pinConfirm : undefined"
		@done="(r) => emit('done', r)"
	>
		<template v-if="spec.needs" #default>
			<!-- The requester's reason, for the one deciding. -->
			<div
				v-if="(action === 'approve' || action === 'reject') && quote.approval_note"
				class="rounded-4 bg-vecto-surface px-3 py-2 text-meta text-vecto-ink-secondary"
				data-part="vecto.rating.quote.approval.request"
			>
				<span class="font-medium text-vecto-ink">{{ __("Asked for because") }}:</span>
				{{ quote.approval_note }}
			</div>
			<FormControl
				v-model="note"
				type="textarea"
				:rows="3"
				:label="spec.noteLabel"
				:placeholder="spec.placeholder"
				:required="spec.needs === 'required'"
				data-part="vecto.rating.quote.action.note"
			/>
		</template>
		<template #preview="{ result }">
			<!-- Send: the email as it goes out (board 65). -->
			<dl
				v-if="action === 'send' && emailOf(result)"
				class="grid grid-cols-[5.5rem_1fr] gap-x-3 gap-y-1.5 rounded-4 border border-vecto-line px-3 py-2.5"
				data-part="vecto.rating.quote.send.email"
			>
				<dt class="text-meta text-vecto-ink-muted">{{ __("To") }}</dt>
				<dd class="min-w-0 break-words">{{ emailOf(result)!.to }}</dd>
				<dt class="text-meta text-vecto-ink-muted">{{ __("Subject") }}</dt>
				<dd class="min-w-0 break-words">{{ emailOf(result)!.subject }}</dd>
				<dt class="text-meta text-vecto-ink-muted">{{ __("Attachment") }}</dt>
				<dd class="min-w-0 break-words">{{ emailOf(result)!.attachment || "—" }}</dd>
				<dd
					class="col-span-2 mt-1 whitespace-pre-line rounded-3 bg-vecto-surface px-3 py-2 text-vecto-ink-secondary"
				>
					{{ emailOf(result)!.message }}
				</dd>
			</dl>
			<!-- Create Load Order: the charges the load gets (board 66). -->
			<div
				v-if="action === 'create_load' && loadOf(result)"
				class="text-meta text-vecto-ink-secondary"
				data-part="vecto.rating.quote.load.charges"
			>
				<template v-if="loadOf(result)!.charges.length">
					{{ __("Charges, planned and approved:") }}
					{{ loadOf(result)!.charges.map(chargeText).join("; ") }}
				</template>
				<template v-else>{{ __("No charges.") }}</template>
				<span v-if="quote.carrier_title" class="mt-1 block">
					{{
						__("{0} is suggested for the tender: the load isn't assigned to it.", [
							quote.carrier_title,
						])
					}}
				</span>
			</div>
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { FormControl } from "frappe-ui"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { formatAmount, formatDay } from "@/list/format"
import type { QuoteDetail } from "@/modules/quotes"
import { QUOTE_ACTIONS, type QuoteAction } from "@/modules/quotes"
import type { PreviewChange, WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

const props = defineProps<{ action: QuoteAction; quote: QuoteDetail }>()
const emit = defineEmits<{ done: [result: WriteResult] }>()
const open = defineModel<boolean>("open", { default: false })

const note = ref("")
watch(open, (isOpen) => {
	if (isOpen) note.value = ""
})

const spec = computed(() => QUOTE_ACTIONS[props.action](props.quote))
// What the tool gets: the quote as read (`modified`, so a change since is refused), the decision, the note.
const args = computed<Record<string, unknown>>(() => {
	const out: Record<string, unknown> = { name: props.quote.name, modified: props.quote.modified }
	if (props.action === "approve" || props.action === "reject")
		out.decision = props.action === "approve" ? "Approved" : "Rejected"
	if (spec.value.needs) out[spec.value.noteArg ?? "note"] = note.value.trim() || null
	return out
})
// The email the preview showed is the email sent: the server refuses another (PREVIEW_CHANGED).
const pinConfirm = (preview: WriteResult) => ({ confirm: preview.confirm })

type Email = { to: string; subject: string; message: string; attachment: string | null }
type ProposedLoad = { charges: { accessorial: string; description: string | null; quantity: number }[] }
const emailOf = (r: WriteResult | null) => (r?.email as Email | undefined) ?? null
const loadOf = (r: WriteResult | null) => (r?.proposed_load as ProposedLoad | undefined) ?? null
const chargeText = (c: ProposedLoad["charges"][number]) =>
	`${c.description || c.accessorial} × ${c.quantity ?? 1}`

const LABELS: Record<string, string> = {
	status: __("Status"),
	approval: __("Approval"),
	approval_note: __("Approval Note"),
	approved_by: __("Approved By"),
	approved_sell: __("Approved Sell"),
	approved_buy: __("Approved Buy"),
	sent_on: __("Sent On"),
	won_on: __("Won On"),
	lost_reason: __("Lost Reason"),
	load_order: __("Load Order"),
	shipper: __("Shipper"),
	origin: __("Origin"),
	destination: __("Destination"),
	pickup_date: __("Pickup Date"),
	equipment_type: __("Equipment Type"),
	sell_rate: __("Sell Rate"),
	buy_rate: __("Buy Rate"),
	fsc_sell: __("FSC Sell"),
	fsc_buy: __("FSC Buy"),
	currency: __("Currency"),
}
const MONEY = new Set(["approved_sell", "approved_buy", "sell_rate", "buy_rate", "fsc_sell", "fsc_buy"])
const DATES = new Set(["pickup_date"])
function label(field: string, change: PreviewChange): string {
	const name = LABELS[field] ?? field
	return change.doctype === "Load Order" && field !== "load_order" ? __("Load · {0}", [name]) : name
}
// Values read as the quote shows them: names for its records, money in its currency.
function show(field: string, value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	const q = props.quote
	if (MONEY.has(field)) return formatAmount(Number(value), q.currency)
	if (DATES.has(field)) return formatDay(String(value))
	if (field === "sent_on" || field === "won_on") return formatDay(String(value).slice(0, 10))
	if (field === "load_order") return q.load_order === value && q.load_number ? q.load_number : String(value)
	const titles: Record<string, [unknown, unknown]> = {
		shipper: [q.shipper, q.shipper_title],
		origin: [q.origin, q.origin_title],
		destination: [q.destination, q.destination_title],
		equipment_type: [q.equipment_type, q.equipment_title],
	}
	const pair = titles[field]
	if (pair && pair[0] === value && pair[1]) return String(pair[1])
	return String(value)
}
</script>
