<template>
	<!-- An EDI message (brief 0047 part 2, boards 91–93): the raw X12 beside what Vecto read, each field with its
	     segment (picking one marks its lines), the checks, the trading partner, and the answers that went back.
	     Reprocess (a 204 in Error) and Respond With 990 (a 204 that waits for one) preview first. -->
	<div
		class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell"
		data-part="vecto.edi.message"
	>
		<Teleport defer to="#page-crumb-extra">
			<ToneBadge v-if="msg" :label="__(msg.status)" :tone="ediTone(msg)" />
		</Teleport>

		<ErrorState v-if="error && !msg" :error="error" class="m-4" @retry="load" />
		<div v-else-if="!msg" class="flex min-h-0 flex-1 gap-3 p-4" aria-busy="true">
			<div class="h-full flex-1 animate-pulse rounded-4 bg-vecto-line" />
			<div class="flex flex-1 flex-col gap-3">
				<div class="h-72 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-40 animate-pulse rounded-4 bg-vecto-line" />
			</div>
		</div>
		<template v-else>
			<!-- The summary strip and the actions (board 91). -->
			<div
				class="flex shrink-0 flex-wrap items-center gap-x-6 gap-y-2 border-b border-vecto-line bg-vecto-raised px-4 py-2.5"
				data-part="vecto.edi.message.summary"
			>
				<div v-for="f in summary" :key="f.label" class="min-w-0">
					<div class="text-label text-vecto-ink-muted">{{ f.label }}</div>
					<div class="truncate font-medium">{{ f.value }}</div>
				</div>
				<span class="flex-1" />
				<div class="flex items-center gap-2">
					<Button
						v-if="msg.direction === 'In' && msg.x12_set === '204'"
						:label="__('Reprocess')"
						:disabled="!msg.can_reprocess"
						:tooltip="
							msg.can_reprocess
								? __('Read this 204 again, after its facility or partner was fixed')
								: __('Only a 204 in Error can be read again')
						"
						@click="reprocessing = true"
					/>
					<Button
						v-if="msg.direction === 'In' && msg.x12_set === '204'"
						variant="solid"
						:label="__('Respond With 990')"
						:disabled="!msg.can_respond"
						:tooltip="msg.can_respond ? undefined : respondBlocked"
						@click="responding = true"
					/>
				</div>
			</div>

			<div class="flex min-h-0 flex-1 gap-3 overflow-auto p-3.5 max-lg:flex-col">
				<!-- Raw X12, one segment per line; the lines of the picked field are marked. -->
				<section
					class="flex min-h-80 min-w-0 flex-1 flex-col"
					:aria-label="__('Raw X12')"
					data-part="vecto.edi.message.raw"
				>
					<div class="flex items-center gap-2 pb-2">
						<h2 class="flex-1 font-semibold">{{ __("Raw X12") }}</h2>
						<span class="text-label text-vecto-ink-muted">{{ channelText }}</span>
					</div>
					<div
						class="min-h-0 flex-1 overflow-auto rounded-4 border border-vecto-line bg-vecto-raised py-2 font-mono text-meta"
					>
						<div v-if="!lines.length" class="px-3 text-vecto-ink-muted">
							{{ __("No X12 kept for this message.") }}
						</div>
						<div
							v-for="(line, i) in lines"
							:key="i"
							:ref="(el) => (lineEls[i] = el as HTMLElement | null)"
							class="whitespace-pre px-3 leading-5"
							:class="marked.has(i) ? 'bg-vecto-info-tint' : ''"
						>
							{{ line }}
						</div>
					</div>
				</section>

				<div class="flex min-w-0 flex-1 flex-col gap-3">
					<!-- Parsed Into Vecto: each field with its segment. -->
					<section
						v-if="msg.parsed.length"
						:class="CARD"
						:aria-label="__('Parsed Into Vecto')"
						data-part="vecto.edi.message.parsed"
					>
						<div class="flex items-center gap-2 px-3.5 pb-1 pt-3">
							<h2 class="flex-1 font-semibold">{{ __("Parsed Into Vecto") }}</h2>
							<RouterLink
								v-if="msg.shipment_number && msg.x12_set === '204'"
								:to="{ name: 'shipment', params: { orderRef: msg.shipment_number } }"
								class="text-meta text-vecto-ink-muted hover:underline"
							>
								{{ outcomeText(msg) }}
							</RouterLink>
							<span v-else class="text-meta text-vecto-ink-muted">{{ outcomeText(msg) }}</span>
						</div>
						<table class="w-full table-fixed border-collapse">
							<tbody>
								<tr
									v-for="f in msg.parsed"
									:key="f.key"
									tabindex="0"
									class="cursor-pointer align-top hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
									:class="picked === f.key ? 'bg-vecto-hover' : ''"
									:aria-label="
										__('{0}: {1}, from {2}', [
											f.label,
											String(f.value || '—'),
											f.ref || '—',
										])
									"
									@click="pick(f)"
									@keydown.enter.prevent="pick(f)"
								>
									<td class="w-[34%] px-3.5 py-1 text-vecto-ink-secondary">
										{{ f.label }}
									</td>
									<td class="px-2 py-1">{{ f.value || "—" }}</td>
									<td class="w-20 px-3.5 py-1 font-mono text-label text-vecto-ink-muted">
										{{ f.ref || "—" }}
									</td>
								</tr>
							</tbody>
						</table>
						<div class="h-2" />
					</section>

					<!-- Checks (board 93 shows the one that stopped it). -->
					<section
						v-if="msg.checks.length || msg.error"
						:class="CARD"
						:aria-label="__('Checks')"
						data-part="vecto.edi.message.checks"
					>
						<h2 class="px-3.5 pb-1.5 pt-3 font-semibold">{{ __("Checks") }}</h2>
						<ul class="flex flex-col gap-2 px-3.5 pb-3">
							<li v-for="c in msg.checks" :key="c.name" class="flex gap-2.5">
								<span
									class="mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full"
									:class="
										c.ok
											? 'bg-vecto-success-tint text-vecto-success'
											: 'bg-vecto-danger-tint text-vecto-danger'
									"
									aria-hidden="true"
								>
									<span :class="c.ok ? 'lucide-check' : 'lucide-x'" class="size-3" />
								</span>
								<span class="min-w-0">
									<span class="font-medium">{{ checkLabel(c) }}</span>
									<span class="sr-only">{{ c.ok ? __("passed") : __("failed") }}</span>
									<span class="block text-label text-vecto-ink-muted">{{ c.text }}</span>
								</span>
							</li>
							<li v-if="msg.error && !failedCheck" class="flex gap-2.5 text-vecto-danger-ink">
								<span
									class="lucide-triangle-alert mt-0.5 size-4 shrink-0"
									aria-hidden="true"
								/>
								<span>{{ msg.error }}</span>
							</li>
						</ul>
					</section>

					<!-- What went back: the 990 and the 997s. -->
					<section
						v-if="msg.replies.length"
						:class="CARD"
						:aria-label="__('Replies')"
						data-part="vecto.edi.message.replies"
					>
						<h2 class="px-3.5 pb-1.5 pt-3 font-semibold">{{ __("Replies") }}</h2>
						<ul class="pb-2">
							<li v-for="r in msg.replies" :key="r.name">
								<RouterLink
									:to="{ name: 'edi-message', params: { messageRef: r.message_number } }"
									class="flex items-center gap-3 px-3.5 py-1 hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
								>
									<span class="w-24 font-medium">{{ r.message_number }}</span>
									<span class="flex-1 truncate">{{ r.set_label || r.x12_set }}</span>
									<ToneBadge :label="__(r.status)" :tone="ediTone(r)" />
									<span class="w-28 text-right text-label text-vecto-ink-muted">
										{{ formatStamp(r.time) }}
									</span>
								</RouterLink>
							</li>
						</ul>
					</section>

					<!-- The trading partner (board 91). -->
					<section
						v-if="partner"
						:class="CARD"
						:aria-label="__('Trading Partner')"
						data-part="vecto.edi.message.partner"
					>
						<div class="flex items-center gap-2 px-3.5 pb-1 pt-3">
							<h2 class="flex-1 font-semibold">{{ __("Trading Partner") }}</h2>
							<Button
								variant="ghost"
								:label="__('Edit Partner')"
								@click="
									router.push({
										name: 'settings-trading-partners',
										query: { partner: partner.name },
									})
								"
							/>
						</div>
						<dl class="grid grid-cols-[34%_1fr] gap-y-1 px-3.5 pb-3">
							<template v-for="row in partnerRows" :key="row.label">
								<dt class="text-vecto-ink-secondary">{{ row.label }}</dt>
								<dd>{{ row.value }}</dd>
							</template>
						</dl>
					</section>
				</div>
			</div>
		</template>

		<WritePreviewDialog
			v-if="msg && reprocessing"
			v-model:open="reprocessing"
			method="vecto.api.edi.reprocess"
			:args="{ name: msg.name, modified: msg.modified }"
			:title="__('Reprocess {0}', [msg.message_number])"
			:subtitle="
				__(
					'Reads the 204 again. When its checks pass now, the Shipment Order is made and the 204 waits for a 990.',
				)
			"
			:confirm-label="__('Reprocess')"
			:label="fieldLabel"
			:show="shownValue"
			@done="onDone(__('{0} read again', [msg.message_number]))"
		>
			<template #preview="{ result: dryRun }">
				<PreviewNotes :result="dryRun" />
			</template>
		</WritePreviewDialog>

		<WritePreviewDialog
			v-if="msg && responding"
			v-model:open="responding"
			method="vecto.api.edi.respond"
			:args="respondArgs(msg, accept, reason)"
			:title="__('Respond to {0} With a 990', [msg.message_number])"
			:subtitle="respondSubtitle"
			:confirm-label="__('Confirm and Send 990')"
			:disabled="!accept && !reason.trim()"
			:label="fieldLabel"
			:show="shownValue"
			@done="onDone(accept ? __('990 Accept queued') : __('990 Decline queued'))"
		>
			<div class="flex flex-col gap-3">
				<TabButtons
					v-model="choice"
					:options="[
						{ label: __('Accept'), value: 'accept' },
						{ label: __('Decline'), value: 'decline' },
					]"
					:aria-label="__('Answer')"
				/>
				<label v-if="!accept" class="flex flex-col gap-1">
					<span class="text-meta text-vecto-ink-muted">{{ __("Reason") }} *</span>
					<Textarea v-model="reason" :rows="2" />
					<span class="text-label text-vecto-ink-muted">
						{{ __("Declining cancels the Shipment Order the 204 made.") }}
					</span>
				</label>
			</div>
			<template #preview="{ result: dryRun }">
				<pre
					v-if="typeof dryRun?.x12 === 'string'"
					class="overflow-auto rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2 font-mono text-meta"
					data-part="vecto.edi.message.990"
					>{{ dryRun.x12 }}</pre>
				<PreviewNotes :result="dryRun" />
			</template>
		</WritePreviewDialog>
	</div>
</template>

<script setup lang="ts">
import { computed, defineComponent, h, onBeforeUpdate, onMounted, ref, watch } from "vue"
import { RouterLink, useRouter } from "vue-router"
import { Button, TabButtons, Textarea, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { ApiError, get } from "@/api"
import { formatStamp } from "@/list/format"
import {
	checkLabel,
	directionText,
	failedRef,
	documentsText,
	ediTone,
	linesFor,
	outcomeText,
	respondArgs,
	segments,
	statusLine,
	type EdiMessage,
	type ParsedField,
} from "@/modules/edi"
import { useLive } from "@/realtime"
import { useRecordTitle } from "@/recordTitle"
import type { WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

const props = defineProps<{ messageRef: string }>()
const router = useRouter()
const CARD = "rounded-4 border border-vecto-line bg-vecto-raised"

const msg = ref<EdiMessage | null>(null)
const error = ref<ApiError | null>(null)
useRecordTitle(
	computed(() => msg.value?.message_number),
	() => router.currentRoute.value.path,
)

// Only the latest read lands: a slow earlier one (a live refresh) can't replace it.
let reads = 0
async function load() {
	const mine = ++reads
	const ref_ = props.messageRef
	try {
		const got = await get<EdiMessage>("vecto.api.edi.get", { name: ref_ })
		if (mine !== reads || ref_ !== props.messageRef) return
		msg.value = got
		error.value = null
	} catch (e) {
		if (mine !== reads) return
		error.value = e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	}
}
onMounted(load)
watch(
	() => props.messageRef,
	() => {
		msg.value = null
		picked.value = null
		load()
	},
)
// A 990, a 997 or a reprocess changes this message or its replies.
useLive(load, () => ({ doctypes: ["EDI Message"] }))

// --- raw and parsed -------------------------------------------------------------------------------------------------
const lines = computed(() => segments(msg.value?.raw ?? null))
const lineEls: (HTMLElement | null)[] = []
onBeforeUpdate(() => (lineEls.length = 0))
const picked = ref<string | null>(null)
const marked = computed(() => {
	const m = msg.value
	const f = m?.parsed.find((p) => p.key === picked.value)
	// Nothing picked: a failed check's segment is marked (board 93).
	const ref = f ? f.ref : m ? failedRef(m.checks) : null
	return new Set(linesFor(ref, lines.value))
})
function pick(f: ParsedField) {
	picked.value = picked.value === f.key ? null : f.key
	const first = [...marked.value][0]
	if (first !== undefined) lineEls[first]?.scrollIntoView({ block: "nearest" })
}

const failedCheck = computed(() => msg.value?.checks.some((c) => !c.ok) ?? false)

const summary = computed(() => {
	const m = msg.value
	if (!m) return []
	return [
		{ label: __("Message"), value: m.message_number },
		{ label: __("Partner"), value: m.partner_name || "—" },
		{ label: __("Type"), value: directionText(m) },
		{ label: m.direction === "In" ? __("Received") : __("Created"), value: formatStamp(m.time) },
		{ label: __("Status"), value: statusLine(m) },
		...(m.ack_status ? [{ label: __("Acknowledgement"), value: __(m.ack_status) }] : []),
	]
})

const channelText = computed(() => {
	const m = msg.value
	if (!m) return ""
	if (m.direction === "In") return m.channel ? __("received by {0}", [__(m.channel)]) : ""
	if (m.sent_at) return __("sent {0}", [formatStamp(m.sent_at)])
	return m.attempts ? __("not sent yet · {0} tries", [String(m.attempts)]) : __("not sent yet")
})

const partner = computed(() => msg.value?.partner_detail ?? null)
const partnerRows = computed(() => {
	const p = partner.value
	if (!p) return []
	return [
		{ label: __("Name"), value: p.partner_name },
		{ label: __("Customer"), value: p.shipper_name || "—" },
		{ label: __("ISA Qualifier · ID"), value: `${p.isa_qualifier} · ${p.isa_id}` },
		{ label: __("Usage"), value: __(p.usage) },
		{ label: __("Documents"), value: documentsText(p) },
		{
			label: __("990 Due Within"),
			value: p.respond_within_hours ? __("{0} h", [String(p.respond_within_hours)]) : "—",
		},
		...(p.is_active ? [] : [{ label: __("Active"), value: __("No") }]),
	]
})

// --- actions --------------------------------------------------------------------------------------------------------
const reprocessing = ref(false)
const responding = ref(false)
const choice = ref<"accept" | "decline">("accept")
const accept = computed(() => choice.value === "accept")
const reason = ref("")
watch(responding, (open) => {
	if (open) {
		choice.value = "accept"
		reason.value = ""
	}
})
const respondBlocked = computed(() => {
	const m = msg.value
	if (!m) return ""
	if (m.status === "Error") return __("Fix the error and reprocess first")
	if (m.status !== "Needs Response") return __("This 204 has been answered")
	return __("You can't answer load tenders")
})
const respondSubtitle = computed(() =>
	accept.value
		? __(
				"Accepting keeps Shipment Order {0}. The 990 is queued, then marked sent when the connector sends it. A 204 gets one 990.",
				[msg.value?.shipment_number || "—"],
			)
		: __(
				"Declining cancels Shipment Order {0}. The 990 is queued, then marked sent when the connector sends it. A 204 gets one 990.",
				[msg.value?.shipment_number || "—"],
			),
)
const LABELS: Record<string, string> = {
	status: __("Status"),
	ack_status: __("Acknowledgement"),
	shipment_order: __("Shipment Order"),
}
const fieldLabel = (field: string) => LABELS[field] ?? field
const shownValue = (_field: string, value: unknown) =>
	value === null || value === undefined || value === "" ? "—" : __(String(value))

function onDone(text: string) {
	toast.success(text)
	load()
}

// The preview's notes (what it queues, what it cancels), under the changes.
const PreviewNotes = defineComponent({
	props: { result: { type: Object as () => WriteResult | null, default: null } },
	setup(p) {
		return () => {
			const shown = p.result?.preview as { notifications?: string[] } | null | undefined
			const notes = shown?.notifications ?? []
			if (!notes.length) return null
			return h(
				"ul",
				{ class: "flex flex-col gap-1 text-meta text-vecto-ink-secondary" },
				notes.map((n) => h("li", n)),
			)
		}
	},
})
</script>
