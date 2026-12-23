<template>
	<!-- Change Status (canvas boards 35, 36, 38): pick an allowed status, preview, then confirm once.
	     Allowed and blocked moves come from the server's category rules (ADR-0006); names and colours are data.
	     A move into Dispatched checks the carrier (brief 0028, boards 147, 148): the refusal shows above the list,
	     with an override reason for a Carrier Manager when the carrier needs a review. -->
	<Dialog v-model:open="open" size="2xl" bare>
		<div class="flex max-h-[calc(100vh-48px)] flex-col text-shell" @keydown.esc="open = false">
			<div class="flex items-start gap-2.5 border-b border-vecto-line px-4 pb-3 pt-3.5">
				<div class="min-w-0 flex-1">
					<Dialog.Title class="text-[15px] font-semibold tracking-[-0.01em]">
						{{ __("Change Status") }} · <span class="font-mono">{{ load.load_number }}</span>
					</Dialog.Title>
					<div class="mt-0.5 flex items-center gap-1.5 text-meta text-vecto-ink-muted">
						{{ __("Current status:") }}
						<StatusBadge :status="load.status" />
						{{ __("in {0}", [__(load.status_category || "")]) }}
					</div>
				</div>
				<Button
					variant="ghost"
					icon="lucide-x"
					:aria-label="__('Close')"
					:tooltip="__('Close (Esc)')"
					@click="open = false"
				/>
			</div>

			<!-- Step 1: choose -->
			<template v-if="flow.state.step === 'choose'">
				<div class="flex min-h-0 flex-1 flex-col gap-3 overflow-auto px-4 py-3.5">
					<div
						v-if="flow.state.conflict"
						role="alert"
						class="rounded-3 bg-vecto-warning-tint px-2.5 py-2 text-vecto-warning-ink"
					>
						{{ flow.state.conflict }} {{ __("Nothing was changed. Pick the new status again.") }}
					</div>
					<ComplianceNotice
						v-if="refusal"
						part="vecto.load.status.compliance"
						:notice="refusalNotice(refusal, { canOverride, field: true })"
					/>
					<ErrorState v-else-if="flow.state.error" :error="flow.state.error" />
					<div class="grid grid-cols-[minmax(0,1fr)_220px] gap-3.5">
						<div class="min-w-0">
							<TextInput
								v-model="query"
								:placeholder="__('Find a status')"
								:aria-label="__('Find a Status')"
								class="mb-1"
							/>
							<div
								role="listbox"
								:aria-label="__('Allowed Next Statuses')"
								class="flex flex-col"
							>
								<template v-for="group in groups" :key="group.category">
									<div
										class="px-0.5 pb-0.75 pt-2 text-label font-medium text-vecto-ink-muted"
									>
										{{ __(group.category) }}
									</div>
									<button
										v-for="t in group.items"
										:key="t.status"
										type="button"
										role="option"
										:aria-selected="picked === t.status"
										class="flex min-h-8 w-full items-center gap-2 rounded-3 border px-2.5 text-left"
										:class="
											picked === t.status
												? 'border-vecto-ink bg-vecto-raised'
												: 'border-transparent hover:bg-vecto-hover'
										"
										@click="picked = t.status"
									>
										<span
											class="size-1.5 shrink-0 rounded-full"
											:class="dot(t.color)"
											aria-hidden="true"
										/>
										<span class="flex-1 font-medium">{{ __(t.status) }}</span>
										<span
											v-if="t.billable"
											class="rounded-2 px-1.5 text-label text-vecto-ink-secondary shadow-inset-line"
										>
											{{ __("Billable") }}
										</span>
									</button>
								</template>
								<p v-if="!groups.length" class="px-1 py-3.5 text-vecto-ink-muted">
									{{
										query
											? __("No allowed status matches “{0}”.", [query])
											: __("No status change is allowed now.")
									}}
								</p>
							</div>
						</div>
						<aside
							:aria-label="__('Why Some Statuses Are Missing')"
							class="border-l border-vecto-line pl-3.5"
						>
							<div class="mb-1 font-semibold">
								{{ __("Not Allowed From {0}", [__(load.status_category || "")]) }}
							</div>
							<div
								v-for="b in load.blocked_transitions"
								:key="b.category"
								class="border-b border-vecto-line py-1.25"
							>
								<div class="font-medium">{{ __(b.category) }}</div>
								<div class="text-label text-vecto-ink-muted">{{ b.reason }}</div>
							</div>
							<div class="mt-2 text-label text-vecto-ink-muted">
								{{
									__(
										"Rules come from Status Categories. Status names and colors are set in Settings · Load Statuses.",
									)
								}}
							</div>
						</aside>
					</div>
					<label v-if="pick" class="flex flex-col gap-0.75">
						<span class="text-meta text-vecto-ink-muted">
							{{ __("Reason")
							}}<span v-if="pick.requires_reason" class="text-vecto-danger-ink"> *</span>
						</span>
						<Textarea
							v-model="reason"
							:rows="2"
							:placeholder="
								!pick.requires_reason
									? __('Optional note for the status log')
									: pick.category === 'Cancelled'
										? __('Why is this load being cancelled?')
										: __('Why is this load moving to {0}?', [__(pick.status)])
							"
							:aria-invalid="reasonMissing || undefined"
						/>
						<span v-if="reasonMissing" role="alert" class="text-meta text-vecto-danger-ink">
							{{ __("Add a reason. It is saved to the status log.") }}
						</span>
					</label>
					<label v-if="askOverride" class="flex flex-col gap-0.75">
						<span class="text-meta text-vecto-ink-muted">{{ __("Override Reason") }} *</span>
						<Textarea
							v-model="overrideReason"
							:rows="2"
							:placeholder="__('Why dispatch this carrier anyway?')"
						/>
						<span class="text-label text-vecto-ink-muted">
							{{ __("Saved in the status log.") }}
						</span>
					</label>
					<div
						v-if="pick?.category === 'Cancelled'"
						class="rounded-3 border border-vecto-line bg-vecto-surface px-2.5 py-2 text-vecto-ink-secondary"
					>
						{{
							pick.billable
								? __(
										"Billable cancellation: the load can still be invoiced for the cancellation fee.",
									)
								: __("Not billable: the load can’t move to Billing after this.")
						}}
					</div>
				</div>
				<div class="flex items-center gap-2 border-t border-vecto-line bg-vecto-surface px-4 py-2.5">
					<span class="flex-1 text-label text-vecto-ink-muted">
						{{ __("Nothing changes until you confirm on the next step.") }}
					</span>
					<Button :label="__('Cancel')" @click="open = false" />
					<Button
						variant="solid"
						:label="__('Preview Change')"
						:disabled="!pick"
						:loading="flow.state.busy"
						@click="toPreview"
					/>
				</div>
			</template>

			<!-- Step 2: preview, then confirm -->
			<template v-else>
				<div class="flex min-h-0 flex-1 flex-col gap-3 overflow-auto px-4 py-3.5">
					<div class="flex items-center gap-1.5 text-meta font-medium text-vecto-ink-secondary">
						<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
						{{ __("Preview · nothing has changed yet") }}
					</div>
					<ComplianceNotice
						v-if="checkNotice"
						part="vecto.load.status.compliance"
						:notice="checkNotice"
					/>
					<div class="overflow-clip rounded-4 border border-vecto-line">
						<table class="w-full table-fixed border-collapse">
							<thead>
								<tr>
									<th scope="col" :class="[TH, 'w-[30%]']">{{ __("Field") }}</th>
									<th scope="col" :class="[TH, 'w-[35%]']">{{ __("Now") }}</th>
									<th scope="col" :class="[TH, 'w-[35%]']">{{ __("After Confirm") }}</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="row in diff" :key="row.label">
									<td :class="TD" class="text-vecto-ink-secondary">{{ row.label }}</td>
									<td :class="TD" class="text-vecto-ink-muted line-through">
										{{ row.from }}
									</td>
									<td :class="TD" class="font-medium">{{ row.to }}</td>
								</tr>
							</tbody>
						</table>
					</div>
					<div
						v-if="warning"
						class="rounded-3 bg-vecto-warning-tint px-2.5 py-2 text-vecto-warning-ink"
					>
						{{ warning }}
					</div>
					<ComplianceNotice
						v-if="refusal"
						part="vecto.load.status.compliance"
						:notice="refusalNotice(refusal, { canOverride, field: false })"
					/>
					<ErrorState v-else-if="flow.state.error" :error="flow.state.error" />
					<div class="text-label text-vecto-ink-muted">
						{{
							__(
								"Confirm sends the same request again with one key, so a double click changes the load only once.",
							)
						}}
					</div>
				</div>
				<div class="flex items-center gap-2 border-t border-vecto-line bg-vecto-surface px-4 py-2.5">
					<Button variant="ghost" :label="__('Back')" @click="flow.back()" />
					<span class="flex-1" />
					<Button :label="__('Cancel')" @click="open = false" />
					<Button
						variant="solid"
						:label="__('Confirm Change')"
						:loading="flow.state.busy"
						@click="confirm"
					/>
				</div>
			</template>
		</div>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue"
import { Button, Dialog, Textarea, TextInput } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ComplianceNotice from "@/components/loads/ComplianceNotice.vue"
import StatusBadge from "@/components/StatusBadge.vue"
import { statusTone, TONE_DOT } from "@/list/tones"
import {
	canOverrideCompliance,
	gateError,
	needsOverride,
	refusalNotice,
	resultNotice,
} from "@/complianceGate"
import { createStatusChange } from "@/statusChange"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import type { LoadSummary, TransitionResult } from "@/types"

// `preview`: with `initialStatus`, open at the preview step when the move needs no reason (#241, board 201).
const props = defineProps<{ load: LoadSummary; initialStatus?: string | null; preview?: boolean }>()
const emit = defineEmits<{ done: [result: TransitionResult] }>()
const open = defineModel<boolean>("open", { default: false })

const TH =
	"border-b border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2.5 py-1.75 [tr:last-child>&]:border-b-0"

const flow = ref(createStatusChange(props.load.name))
const query = ref("")
const picked = ref<string | null>(null)
const reason = ref("")
const tried = ref(false)
const overrideReason = ref("")
const session = useSession()
const canOverride = computed(() => canOverrideCompliance(session.boot?.roles))

// Each time the dialog opens: a fresh flow, the preselected status (Cancel Load), empty reason.
watch(
	open,
	(isOpen) => {
		if (!isOpen) return
		flow.value = createStatusChange(props.load.name)
		query.value = ""
		reason.value = ""
		overrideReason.value = ""
		tried.value = false
		picked.value = props.initialStatus ?? null
		// After setup: `pick` is defined below, and the dialog may be mounted open.
		if (props.preview) nextTick(() => pick.value && !pick.value.requires_reason && toPreview())
	},
	{ immediate: true }, // also when mounted already open (Kanban drop)
)

const pick = computed(() => props.load.allowed_transitions.find((t) => t.status === picked.value) ?? null)
// A refusal belongs to the status it was asked for: picking another one clears it.
watch(picked, () => {
	flow.value.state.error = null
	overrideReason.value = ""
})
const refusal = computed(() => gateError(flow.value.state.error))
const askOverride = computed(
	() => canOverride.value && (needsOverride(flow.value.state.error) || !!overrideReason.value.trim()),
)
const checkNotice = computed(() => resultNotice(flow.value.state.preview))
const override = () => overrideReason.value.trim() || undefined
const reasonMissing = computed(() => tried.value && !!pick.value?.requires_reason && !reason.value.trim())

const groups = computed(() => {
	const q = query.value.trim().toLowerCase()
	const out: { category: string; items: LoadSummary["allowed_transitions"] }[] = []
	for (const t of props.load.allowed_transitions) {
		if (q && !__(t.status).toLowerCase().includes(q) && !__(t.category).toLowerCase().includes(q))
			continue
		const group = out.find((g) => g.category === t.category)
		if (group) group.items.push(t)
		else out.push({ category: t.category, items: [t] })
	}
	return out
})

function dot(color: string | null) {
	return TONE_DOT[statusTone(color)]
}

function toPreview() {
	tried.value = true
	if (!pick.value || reasonMissing.value) return
	flow.value.runPreview(
		pick.value.status,
		reason.value.trim() || undefined,
		props.load.modified,
		override(),
	)
}

async function confirm() {
	if (!pick.value) return
	await flow.value.confirm(
		pick.value.status,
		reason.value.trim() || undefined,
		props.load.modified,
		override(),
	)
	if (flow.value.state.step === "done" && flow.value.state.result) {
		open.value = false
		emit("done", flow.value.state.result)
	}
}

const diff = computed(() => {
	const p = flow.value.state.preview
	if (!p) return []
	return [
		{ label: __("Status"), from: __(p.from_status), to: __(p.to_status) },
		{ label: __("Status Category"), from: __(p.from_category || "—"), to: __(p.to_category || "—") },
	]
})

const warning = computed(() => {
	const t = pick.value
	if (!t || t.category !== "Cancelled") return ""
	return t.billable
		? __(
				"This load stays billable. It can move to Billing later so you can invoice the cancellation fee.",
			)
		: __(
				"This load can’t be billed after it is cancelled. Pick the billable cancellation status if you will charge a fee.",
			)
})
</script>
