<template>
	<!-- Compliance Policy (brief 0030 part 2, boards 186-189): the rules no one can change, then each rule's action
	     and limit with how many carriers it reports now; Save Policy previews the effect on carriers first. Carrier
	     Managers read it (board 189). -->
	<div
		class="grid grid-cols-1 items-start gap-3 xl:grid-cols-[minmax(0,1fr)_300px]"
		data-part="vecto.settings.compliance.policy"
	>
		<section
			class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
			aria-labelledby="cp-title"
		>
			<div class="border-b border-vecto-line px-3.5 py-2.5">
				<h2 id="cp-title" class="font-semibold">
					{{ __("{0} · Compliance Policy", [regionTitle]) }}
				</h2>
				<p v-if="subtitle" class="text-meta text-vecto-ink-muted">{{ subtitle }}</p>
			</div>

			<div :class="BAND">
				<b class="font-semibold">{{ __("Always Blocked") }}</b>
				<span class="text-meta text-vecto-ink-muted">{{
					__("No one can change or override these.")
				}}</span>
			</div>
			<div v-if="alwaysBlocked.length" :class="[ROW, 'border-b border-vecto-line']">
				<span class="min-w-0">
					<span class="block font-medium">{{ alwaysBlocked.map((f) => f.label).join(" · ") }}</span>
					<span class="block text-meta text-vecto-ink-muted">{{ fixedHelp }}</span>
				</span>
				<span class="inline-flex items-center gap-1.5 font-medium">
					<VIcon name="lock" :size="12" :stroke-width="2" class="text-vecto-ink-secondary" />
					{{ __("Blocked") }}
				</span>
				<span class="text-right">{{ policy.fixed_carriers }}</span>
			</div>

			<div :class="BAND">
				<b class="font-semibold">{{ __("Your Rules") }}</b>
				<span class="text-meta text-vecto-ink-muted">
					{{
						policy.can_edit
							? __("Pick what each rule does. Limits apply where shown.")
							: __("What each rule does in this region.")
					}}
				</span>
			</div>
			<table class="w-full border-collapse">
				<thead>
					<tr class="text-meta text-vecto-ink-muted">
						<th scope="col" :class="[TH, 'text-left']">{{ __("Rule") }}</th>
						<th scope="col" :class="[TH, 'w-[150px] text-right']">{{ __("Limit") }}</th>
						<th scope="col" :class="[TH, 'w-[230px] text-left']">{{ __("Action") }}</th>
						<th scope="col" :class="[TH, 'w-[76px] text-right']">{{ __("Carriers") }}</th>
					</tr>
				</thead>
				<tbody>
					<template v-for="r in policy.rules" :key="r.rule">
						<tr
							:data-rule="r.rule"
							:class="changed(r.rule) && 'shadow-[inset_2px_0_0_var(--v-ink)]'"
							class="border-b border-vecto-line"
						>
							<td :class="TD">
								<span class="flex items-center gap-1.5 font-medium">
									{{ r.label }}
									<ToneBadge
										v-if="r.needs_data"
										:label="__('Needs FMCSA Data')"
										tone="neutral"
									/>
								</span>
								<span class="block text-meta text-vecto-ink-muted">{{ r.help }}</span>
							</td>
							<td :class="[TD, 'text-right']">
								<span v-if="r.threshold" class="inline-flex items-center justify-end gap-1.5">
									<TextInput
										v-if="policy.can_edit && !r.needs_data"
										:model-value="shownLimit(r)"
										inputmode="numeric"
										:class="r.threshold === 'amount' ? 'w-24' : 'w-16'"
										class="[&_input]:py-0 [&_input]:text-right"
										:aria-label="__('{0} · {1}', [r.label, unitLabel(r)])"
										@update:model-value="(v: string) => setLimit(r.rule, v)"
									/>
									<span v-else class="font-medium">{{ showLimit(r) }}</span>
									<span class="text-meta text-vecto-ink-muted">{{ unit(r) }}</span>
								</span>
							</td>
							<td :class="TD">
								<TabButtons
									v-if="policy.can_edit"
									:model-value="draft[r.rule].action"
									:options="options(r)"
									:aria-label="__('{0} · Action', [r.label])"
									@update:model-value="(v) => setAction(r.rule, v as PolicyAction)"
								/>
								<span v-else class="inline-flex items-center gap-1.5 font-medium">
									<span
										class="size-1.5 rounded-full"
										:class="TONE_DOT[ACTION_TONE[r.action]]"
										aria-hidden="true"
									/>
									{{ __(r.action) }}
								</span>
							</td>
							<td :class="[TD, 'text-right']">{{ r.needs_data ? "—" : r.carriers }}</td>
						</tr>
						<!-- Picking Block says at once that it has no override (board 187). -->
						<tr
							v-if="policy.can_edit && newlyBlocks(policy, draft, r.rule)"
							class="border-b border-vecto-line"
						>
							<td colspan="4" class="px-3.5 pb-2 pt-0">
								<div
									role="note"
									class="flex items-start gap-2 rounded-3 bg-vecto-danger-tint px-2.5 py-2 text-meta text-vecto-danger-ink"
								>
									<span
										class="lucide-circle-alert mt-px size-3.5 shrink-0"
										aria-hidden="true"
									/>
									<span>
										<b class="font-semibold">{{ __("Block has no override.") }}</b>
										{{ blockText(r) }}
									</span>
								</div>
							</td>
						</tr>
					</template>
				</tbody>
			</table>

			<div v-if="policy.can_edit" class="flex items-center gap-2 bg-vecto-surface px-3.5 py-2.5">
				<span class="text-meta text-vecto-ink-muted">{{ footNote(changes.length) }}</span>
				<span class="flex-1" />
				<Button
					v-if="changes.length"
					variant="ghost"
					:label="__('Discard Changes')"
					@click="draft = policyDraftOf(policy)"
				/>
				<Button
					variant="solid"
					:label="__('Save Policy')"
					:disabled="!changes.length"
					@click="saving = true"
				/>
			</div>
			<p v-else class="bg-vecto-surface px-3.5 py-2.5 text-meta text-vecto-ink-muted">
				{{ __("You can see this policy. Only a TMS Admin or System Manager can change it.") }}
			</p>
		</section>

		<div class="flex min-w-0 flex-col gap-3">
			<section
				class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
				aria-labelledby="cp-states"
			>
				<h2 id="cp-states" class="border-b border-vecto-line px-3.5 py-2.5 font-semibold">
					{{ __("Carrier States Now") }}
				</h2>
				<dl>
					<div
						v-for="s in stateRows(policy)"
						:key="s.state"
						class="flex items-center justify-between gap-2.5 border-b border-vecto-line px-3.5 py-1.75"
					>
						<dt><ToneBadge :label="s.label" :tone="s.tone" /></dt>
						<dd class="font-medium">{{ s.count }}</dd>
					</div>
				</dl>
				<p class="px-3.5 py-2 text-meta text-vecto-ink-muted">
					{{
						__("{0} carriers. If several rules match, the strictest one sets the state.", [
							policy.carriers,
						])
					}}
				</p>
			</section>
			<section
				class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
				aria-labelledby="cp-actions"
			>
				<h2 id="cp-actions" class="border-b border-vecto-line px-3.5 py-2.5 font-semibold">
					{{ __("What Each Action Does") }}
				</h2>
				<dl>
					<div
						v-for="a in ACTION_HELP"
						:key="a.action"
						class="border-b border-vecto-line px-3.5 py-2 last:border-b-0"
					>
						<dt class="font-medium">{{ __(a.action) }}</dt>
						<dd class="text-meta text-vecto-ink-secondary">{{ a.text }}</dd>
					</div>
				</dl>
			</section>
		</div>

		<WritePreviewDialog
			v-model:open="saving"
			:method="UPDATE_POLICY_METHOD"
			:args="{ region: policy.region, rules: changes, modified: policy.modified }"
			:title="__('Save the {0} Policy?', [regionTitle])"
			:confirm-label="__('Save Policy')"
			:label="(f: string) => changeLabel(policy, f)"
			:show="(f: string, v: unknown) => changeValue(policy, f, v, money)"
			@done="onSaved"
		>
			<template #preview="{ result }">
				<PolicyEffect :result="result" />
			</template>
		</WritePreviewDialog>
	</div>
</template>

<script setup lang="ts">
import { computed, ref } from "vue"
import { Button, TabButtons, TextInput, toast } from "frappe-ui"
import ToneBadge from "@/components/ToneBadge.vue"
import VIcon from "@/components/VIcon.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import {
	ACTIONS,
	ACTION_HELP,
	ACTION_TONE,
	UPDATE_POLICY_METHOD,
	changeLabel,
	changeValue,
	footNote,
	isChanged,
	newlyBlocks,
	blockCount,
	policyChanges,
	policyDraftOf,
	policySubtitle,
	stateRows,
	type Policy,
	type PolicyAction,
	type PolicyDraft,
	type PolicyRule,
} from "@/compliancePolicy"
import { digits } from "@/complianceRegion"
import { formatMoney, formatNumber, formatStamp } from "@/list/format"
import { TONE_DOT } from "@/list/tones"
import { __ } from "@/translate"
import type { WriteResult } from "@/writeFlow"
import PolicyEffect from "./PolicyEffect.vue"

const props = defineProps<{ policy: Policy; regionTitle: string; regulator: string | null }>()
const draft = defineModel<PolicyDraft>("draft", { required: true })
const emit = defineEmits<{ saved: [result: WriteResult] }>()

const BAND = "flex items-baseline gap-2 border-b border-vecto-line bg-vecto-surface px-3.5 py-1.75"
const ROW = "grid grid-cols-[minmax(0,1fr)_auto_76px] items-center gap-x-6 px-3.5 py-2"
const TH = "border-b border-vecto-line px-3.5 py-1.75 font-medium first:pl-3.5"
const TD = "px-3.5 py-2 align-middle"

const saving = ref(false)
const changes = computed(() => policyChanges(props.policy, draft.value))
const changed = (code: string) => isChanged(props.policy, draft.value, code)
const subtitle = computed(() => policySubtitle(props.policy, formatStamp(props.policy.modified)))
const alwaysBlocked = computed(() => props.policy.fixed.filter((f) => f.action === "Block"))
const fixedHelp = computed(() =>
	__("Marked Do Not Use by your team, or {0} says the carrier can't operate.", [
		props.regulator || __("the registry"),
	]),
)
const money = (n: number) => formatMoney(n, props.policy.currency)

const options = (r: PolicyRule) =>
	ACTIONS.map((a) => ({
		value: a,
		label: __(a),
		disabled: r.needs_data ? a !== "Off" : !r.actions.includes(a),
	}))
const unit = (r: PolicyRule) =>
	r.threshold === "days" ? __("days") : r.threshold ? props.policy.currency : ""
const unitLabel = (r: PolicyRule) => (r.threshold === "days" ? __("Days") : __("Minimum"))
// Amounts read with separators as on the board ("1,000,000"); typing keeps only the digits.
const shownLimit = (r: PolicyRule) => {
	const limit = draft.value[r.rule].limit
	return r.threshold === "amount" && limit ? formatNumber(Number(limit)) : limit
}
const showLimit = (r: PolicyRule) =>
	r.threshold === "days" ? String(r.days ?? "—") : r.amount ? formatNumber(r.amount) : "—"

function setAction(code: string, action: PolicyAction) {
	draft.value = { ...draft.value, [code]: { ...draft.value[code], action } }
}
function setLimit(code: string, value: string) {
	draft.value = { ...draft.value, [code]: { ...draft.value[code], limit: digits(String(value)) } }
}

function blockText(r: PolicyRule) {
	const base = __(
		"Carriers that match can't be tendered or accept offers, and no one can override it on a load, not even a TMS Admin.",
	)
	// The count is the saved rule's; when the rule was Off or its limit changed, Save Policy's preview counts.
	const n = blockCount(r, draft.value)
	if (n === null) return `${base} ${__("Save Policy shows which carriers it blocks.")}`
	return n === 1
		? `${base} ${__("Today that's 1 carrier.")}`
		: `${base} ${__("Today that's {0} carriers.", [n])}`
}

function onSaved(result: WriteResult) {
	const n = changes.value.length
	toast.success(
		n === 1
			? __("{0} policy saved · 1 rule changed", [props.regionTitle])
			: __("{0} policy saved · {1} rules changed", [props.regionTitle, n]),
	)
	emit("saved", result)
}
</script>
