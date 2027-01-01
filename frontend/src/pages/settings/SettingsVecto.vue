<template>
	<!-- Settings · Vecto Settings (brief 0037, boards 102, 204 and 226b): billing, company and accounting, automation, margin bands,
	     operations, maps and API keys. One Save previews every change; keys are write-only (Set or Not Set). -->
	<SettingsFrame
		page="settings-vecto"
		part="vecto.settings.vecto"
		:title="__('Vecto Settings')"
		:description="__('Company-wide settings. Changes apply to everyone from the next screen they open.')"
	>
		<template #actions>
			<Button
				v-if="data?.can_edit"
				variant="solid"
				:label="__('Save Settings')"
				:disabled="!Object.keys(changes).length"
				@click="saving = true"
			/>
		</template>

		<div v-if="loading && !data" class="grid grid-cols-2 gap-3" aria-busy="true">
			<div v-for="i in 4" :key="i" class="h-48 animate-pulse rounded-4 bg-vecto-line" />
		</div>
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<div v-else-if="data" class="grid grid-cols-1 items-start gap-3 xl:grid-cols-2">
			<!-- Billing (brief 0038, board 226b): where new invoices start, and the carrier bill tolerance. -->
			<section :class="CARD" aria-labelledby="vs-billing" data-part="vecto.settings.vecto.billing">
				<h2 id="vs-billing" :class="H2">{{ __("Billing") }}</h2>
				<div class="flex flex-col gap-1">
					<span :class="LBL">{{ __("New Invoices") }}</span>
					<TabButtons
						:model-value="String(draft.invoice_submit || 'Save as Draft')"
						:options="INVOICE_START"
						:aria-label="__('New Invoices')"
						:class="{ 'pointer-events-none opacity-60': !data.can_edit }"
						@update:model-value="(v) => (draft.invoice_submit = String(v))"
					/>
					<span :class="HELP">
						{{
							__(
								"Where Create Sales Invoice and Create Carrier Invoice start. People without submit permission can only save drafts.",
							)
						}}
					</span>
				</div>
				<div class="grid grid-cols-2 gap-3">
					<NumberRow
						v-model="draft.bill_tolerance_amount"
						:label="__('Carrier Bill Tolerance · Amount')"
						:unit="
							data.values.default_currency ? String(data.values.default_currency) : undefined
						"
						:disabled="!data.can_edit"
					/>
					<NumberRow
						v-model="draft.bill_tolerance_percent"
						:label="__('Carrier Bill Tolerance · Percent')"
						unit="%"
						:disabled="!data.can_edit"
					/>
				</div>
				<!-- Board 212: the tolerance is per freight bill line; worked examples follow the values typed. -->
				<p :class="HELP">
					{{
						__(
							"A freight bill line matches when it is within either the amount or the percent of the agreed amount.",
						)
					}}
				</p>
				<ul :class="HELP" data-part="vecto.settings.vecto.billing.tolerance_examples">
					<li v-for="e in toleranceExamples" :key="e">{{ e }}</li>
				</ul>
				<p :class="HELP">
					{{
						__(
							"A line over it reads Over Agreed. A charge with no agreed amount reads Not Agreed and must be accepted or cut before approving. TMS Finance and TMS Admins approve and dispute freight bills (Role Permissions); approving makes the carrier's Purchase Invoice in ERPNext.",
						)
					}}
				</p>
			</section>

			<section :class="CARD" aria-labelledby="vs-company" data-part="vecto.settings.vecto.company">
				<h2 id="vs-company" :class="H2">{{ __("Company and Accounting") }}</h2>
				<div class="grid grid-cols-2 gap-3">
					<label v-for="f in LINKS" :key="f.field" class="flex min-w-0 flex-col gap-1">
						<span :class="LBL">{{ f.label }}</span>
						<LinkValue
							:label="f.label"
							:doctype="f.doctype"
							:title-field="f.titleField"
							:filters="f.filters"
							:model-value="String(draft[f.field] ?? '')"
							:title="data.titles[f.field]"
							:class="{ 'pointer-events-none opacity-60': !data.can_edit }"
							@update:model-value="(v: string) => (draft[f.field] = v || null)"
						/>
					</label>
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Fuel Surcharge Update") }}</span>
						<Select
							:model-value="String(draft.fsc_update_frequency ?? 'Manual')"
							:options="FSC_OPTIONS"
							:disabled="!data.can_edit"
							@update:model-value="(v) => (draft.fsc_update_frequency = String(v ?? 'Manual'))"
						/>
					</label>
				</div>
			</section>

			<section :class="CARD" aria-labelledby="vs-auto" data-part="vecto.settings.vecto.automation">
				<h2 id="vs-auto" :class="H2">{{ __("Automation") }}</h2>
				<label class="flex items-start gap-2.5">
					<Switch
						:model-value="!!draft.auto_invoice_on_delivery"
						:disabled="!data.can_edit"
						@update:model-value="(v: boolean) => (draft.auto_invoice_on_delivery = v ? 1 : 0)"
					/>
					<span>
						<span class="font-medium">{{ __("Invoice Automatically on Delivery") }}</span>
						<span :class="HELP">
							{{
								__(
									"Creates a draft Sales Invoice when the POD is in and the load is Delivered.",
								)
							}}
						</span>
					</span>
				</label>
				<NumberRow
					v-model="draft.idempotency_retention_hours"
					:label="__('Idempotency Retention')"
					:unit="__('hours')"
					:help="
						__(
							'How long a repeated write tool call returns its first answer instead of acting again.',
						)
					"
					:disabled="!data.can_edit"
				/>
			</section>

			<section :class="CARD" aria-labelledby="vs-bands" data-part="vecto.settings.vecto.margin">
				<h2 id="vs-bands" :class="H2">{{ __("Margin Bands") }}</h2>
				<p :class="HELP">
					{{ __("Margin bands on carrier options, tenders and the load's totals.") }}
				</p>
				<div class="flex h-2 overflow-hidden rounded-full" aria-hidden="true">
					<span class="bg-vecto-warning" :style="{ width: `${band(low)}%` }" />
					<span
						class="bg-vecto-line"
						:style="{ width: `${Math.max(0, band(good) - band(low))}%` }"
					/>
					<span class="flex-1 bg-vecto-success" />
				</div>
				<div class="flex justify-between text-label text-vecto-ink-muted">
					<span v-for="t in scale.ticks" :key="t">{{ t }}%</span>
				</div>
				<div class="grid grid-cols-2 gap-3">
					<NumberRow
						v-model="draft.margin_low_below"
						:label="__('Low Margin Below')"
						unit="%"
						:help="markupHelp(draft.margin_low_below)"
						:disabled="!data.can_edit"
					/>
					<NumberRow
						v-model="draft.margin_good_from"
						:label="__('Good Margin From')"
						unit="%"
						:help="markupHelp(draft.margin_good_from)"
						:disabled="!data.can_edit"
					/>
				</div>
				<div class="grid grid-cols-2 gap-3">
					<NumberRow
						v-model="draft.quote_valid_days"
						:label="__('Quotes Valid For')"
						:unit="__('days')"
						:help="__('A new quote without a Valid Until date')"
						:disabled="!data.can_edit"
					/>
				</div>
				<p v-if="low > good" class="text-meta text-vecto-danger-ink">
					{{ __("Low Margin Below can't be higher than Good Margin From.") }}
				</p>
				<p :class="HELP">
					{{
						__(
							"Low below {0}% · Fair {0}% to under {1}% · Good from {1}%. Margin is on the sell price: (sell − buy) ÷ sell. Bands only inform; they never block a tender, counter or status change.",
							[String(low), String(good)],
						)
					}}
				</p>
			</section>

			<section :class="CARD" aria-labelledby="vs-reports" data-part="vecto.settings.vecto.reports">
				<h2 id="vs-reports" :class="H2">{{ __("Reports") }}</h2>
				<div class="grid grid-cols-2 gap-3">
					<NumberRow
						v-model="draft.on_time_grace_minutes"
						:label="__('On-Time Grace')"
						:unit="__('min')"
						:help="__('After the window end, a stop still counts as on time')"
						:disabled="!data.can_edit"
					/>
				</div>
				<div class="grid grid-cols-3 gap-3">
					<NumberRow
						v-model="draft.scorecard_excellent_from"
						:label="__('Scorecard Excellent From')"
						unit="%"
						:disabled="!data.can_edit"
					/>
					<NumberRow
						v-model="draft.scorecard_good_from"
						:label="__('Scorecard Good From')"
						unit="%"
						:disabled="!data.can_edit"
					/>
					<NumberRow
						v-model="draft.scorecard_watch_from"
						:label="__('Scorecard Watch From')"
						unit="%"
						:disabled="!data.can_edit"
					/>
				</div>
				<p v-if="!gradesInOrder" class="text-meta text-vecto-danger-ink">
					{{ __("Scorecard limits go Excellent ≥ Good ≥ Watch.") }}
				</p>
				<p :class="HELP">
					{{
						__(
							"A carrier's grade comes from its on-time delivery: Excellent from {0}%, Good from {1}%, Watch from {2}%, else Poor.",
							[
								String(draft.scorecard_excellent_from ?? ""),
								String(draft.scorecard_good_from ?? ""),
								String(draft.scorecard_watch_from ?? ""),
							],
						)
					}}
				</p>
			</section>

			<section :class="CARD" aria-labelledby="vs-claims" data-part="vecto.settings.vecto.claims">
				<h2 id="vs-claims" :class="H2">{{ __("Claims") }}</h2>
				<div class="grid grid-cols-3 gap-3">
					<NumberRow
						v-model="draft.claim_file_within_months"
						:label="__('File Within')"
						:unit="__('months')"
						:help="__('From delivery')"
						:disabled="!data.can_edit"
					/>
					<NumberRow
						v-model="draft.claim_acknowledge_within_days"
						:label="__('Carrier Acknowledges Within')"
						:unit="__('days')"
						:help="__('From filing')"
						:disabled="!data.can_edit"
					/>
					<NumberRow
						v-model="draft.claim_decide_within_days"
						:label="__('Carrier Decides Within')"
						:unit="__('days')"
						:help="__('From filing')"
						:disabled="!data.can_edit"
					/>
				</div>
				<p :class="HELP">
					{{
						__(
							"Each claim shows these deadlines, and the Claims list sorts by the next one. The defaults follow the US carrier claim rules; check with your counsel for your contracts.",
						)
					}}
				</p>
			</section>

			<section :class="CARD" aria-labelledby="vs-ai" data-part="vecto.settings.vecto.ai">
				<h2 id="vs-ai" :class="H2">{{ __("Vecto AI") }}</h2>
				<label class="flex flex-col gap-1">
					<span :class="LBL">{{ __("Intake Model") }}</span>
					<Select
						:model-value="String(draft.intake_model ?? NO_MODEL)"
						:options="modelOptions"
						:disabled="!data.can_edit"
						@update:model-value="
							(v) => (draft.intake_model = !v || v === NO_MODEL ? null : String(v))
						"
					/>
					<span
						v-if="destinationText"
						:class="HELP"
						data-part="vecto.settings.vecto.ai.destination"
					>
						{{ destinationText }}
					</span>
					<span v-if="data.ai_models" :class="HELP">
						{{
							data.ai_models.length
								? __("Models and provider keys are set up in Frappe's Settings → Models.")
								: __(
										"No model you may use is set up. A System Manager adds one in Frappe's Settings → Models and gives you the Flow User role.",
									)
						}}
					</span>
				</label>
				<label class="flex items-start gap-2.5">
					<Switch
						:model-value="!!draft.intake_reads_documents"
						:disabled="
							!data.can_edit ||
							intakeModelChanged ||
							(!draft.intake_reads_documents && !destinationText)
						"
						@update:model-value="(v: boolean) => (draft.intake_reads_documents = v ? 1 : 0)"
					/>
					<span>
						<span class="font-medium">{{ __("Intake Reads Documents") }}</span>
						<span :class="HELP">
							{{
								__(
									"Sends the text and attachments of incoming emails and uploads to the Intake Model's provider, which reads them. A person still confirms everything Intake does. Turn on only if your company allows that provider to see customer documents.",
								)
							}}
						</span>
						<span
							v-if="data.intake_paused && !intakeModelChanged"
							class="mt-1 block text-meta text-vecto-warning-ink"
							role="status"
							data-part="vecto.settings.vecto.ai.paused"
						>
							{{ data.intake_paused }}
						</span>
						<span v-if="intakeModelChanged" :class="HELP">
							{{
								__(
									"Another model may send documents elsewhere: save it, then turn reading on again.",
								)
							}}
						</span>
					</span>
				</label>
				<!-- Vecto AI chat (brief 0049): the default model, the data switch, and an answer's limits. -->
				<div
					class="flex flex-col gap-3 border-t border-vecto-line pt-3"
					data-part="vecto.settings.vecto.chat"
				>
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Chat Model") }}</span>
						<Select
							:model-value="String(draft.chat_model ?? NO_MODEL)"
							:options="chatModelOptions"
							:disabled="!data.can_edit"
							@update:model-value="
								(v) => (draft.chat_model = !v || v === NO_MODEL ? null : String(v))
							"
						/>
						<span :class="HELP">
							{{
								__(
									"Used when a person doesn't pick another. Who may chat with each model is set by its roles in Frappe's Settings → Models; a model with no roles is for TMS Admins.",
								)
							}}
						</span>
					</label>
					<label class="flex items-start gap-2.5">
						<Switch
							:model-value="!!draft.chat_sends_data"
							:disabled="!data.can_edit || (!draft.chat_sends_data && !chatDestinations.length)"
							@update:model-value="(v: boolean) => (draft.chat_sends_data = v ? 1 : 0)"
						/>
						<span>
							<span class="font-medium">{{ __("Chat Sends Data to the Provider") }}</span>
							<span :class="HELP">
								{{
									__(
										"Questions, the files people attach, the page a person is on, and what Vecto's tools return to them go to the chat model's provider. Changes always need the person to confirm. Turn on only if your company allows these providers to see this data.",
									)
								}}
							</span>
							<ul
								v-if="chatDestinations.length && !data.values.chat_sends_data"
								class="mt-1 flex flex-col gap-0.5 text-meta text-vecto-ink-secondary"
								data-part="vecto.settings.vecto.chat.destinations"
							>
								<li v-for="line in chatDestinations" :key="line">{{ line }}</li>
							</ul>
							<span
								v-else-if="!chatDestinations.length && !data.values.chat_sends_data"
								:class="HELP"
							>
								{{
									__(
										"No Flow Model can chat yet. Set one up in Frappe's Settings → Models.",
									)
								}}
							</span>
						</span>
					</label>
					<div class="grid grid-cols-2 gap-3">
						<NumberRow
							v-model="draft.chat_max_tool_calls"
							:label="__('Max Tool Calls per Answer')"
							:help="__('An answer stops after this many tools.')"
							:disabled="!data.can_edit"
						/>
						<NumberRow
							v-model="draft.chat_max_tokens"
							:label="__('Max Tokens per Answer')"
							:help="__('The longest answer a model may write.')"
							:disabled="!data.can_edit"
						/>
					</div>
				</div>
			</section>

			<section :class="CARD" aria-labelledby="vs-ops" data-part="vecto.settings.vecto.operations">
				<h2 id="vs-ops" :class="H2">{{ __("Operations") }}</h2>
				<div class="grid grid-cols-2 gap-3">
					<NumberRow
						v-model="draft.credit_warning_percent"
						:label="__('Credit Warning At')"
						unit="%"
						:help="__('A customer shows Near Limit from this share of its credit limit.')"
						:disabled="!data.can_edit"
					/>
					<NumberRow
						v-model="draft.refresh_interval"
						:label="__('Refresh Interval')"
						:unit="__('seconds')"
						:help="__('When live updates are off, open screens read again this often.')"
						:disabled="!data.can_edit"
					/>
					<NumberRow
						v-model="draft.attention_pickup_hours"
						:label="__('Flag Uncovered Loads')"
						:unit="__('hours before pickup')"
						:disabled="!data.can_edit"
					/>
					<NumberRow
						v-model="draft.attention_uninvoiced_days"
						:label="__('Flag Uninvoiced Loads')"
						:unit="__('days after delivery')"
						:disabled="!data.can_edit"
					/>
					<NumberRow
						v-model="draft.check_call_every_hours"
						:label="__('Check Calls Every')"
						:unit="__('hours in transit')"
						:disabled="!data.can_edit"
					/>
					<NumberRow
						v-model="draft.pod_due_hours"
						:label="__('POD Due After')"
						:unit="__('hours after delivery')"
						:disabled="!data.can_edit"
					/>
					<label class="flex min-w-0 flex-col gap-1">
						<span :class="LBL">{{ __("Default Weight Unit") }}</span>
						<LinkValue
							:label="__('Default Weight Unit')"
							doctype="UOM"
							title-field="uom_name"
							:model-value="String(draft.default_weight_uom ?? '')"
							:class="{ 'pointer-events-none opacity-60': !data.can_edit }"
							@update:model-value="(v: string) => (draft.default_weight_uom = v || null)"
						/>
					</label>
				</div>
			</section>

			<section :class="CARD" aria-labelledby="vs-maps" data-part="vecto.settings.vecto.maps">
				<h2 id="vs-maps" :class="H2">{{ __("Maps") }}</h2>
				<label class="flex flex-col gap-1">
					<span :class="LBL">{{ __("Map Style URL") }}</span>
					<TextInput
						:model-value="String(draft.map_style_url ?? '')"
						:placeholder="__('Empty uses OpenFreeMap (OpenStreetMap data, no key)')"
						:disabled="!data.can_edit"
						@update:model-value="(v: string) => (draft.map_style_url = v)"
					/>
				</label>
				<p :class="HELP">
					{{ __("A MapLibre style. {key} in it becomes the Map API Key below.") }}
				</p>
			</section>

			<section :class="CARD" aria-labelledby="vs-keys" data-part="vecto.settings.vecto.keys">
				<h2 id="vs-keys" :class="H2">{{ __("API Keys") }}</h2>
				<div v-for="k in KEYS" :key="k.field" class="flex items-center gap-3">
					<span class="w-36 shrink-0">{{ k.label }}</span>
					<template v-if="keyDraft[k.field] === undefined">
						<span class="flex-1 font-mono text-meta text-vecto-ink-secondary">
							{{ data.keys[k.field] ? "••••••••••••" : __("Not set") }}
						</span>
						<template v-if="data.can_edit">
							<Button
								:label="data.keys[k.field] ? __('Replace') : __('Add')"
								@click="keyDraft[k.field] = ''"
							/>
							<Button
								v-if="data.keys[k.field]"
								:label="__('Clear')"
								@click="keyDraft[k.field] = null"
							/>
						</template>
					</template>
					<template v-else-if="keyDraft[k.field] === null">
						<span class="flex-1 text-vecto-warning-ink">{{ __("Cleared when you save") }}</span>
						<Button :label="__('Undo')" @click="delete keyDraft[k.field]" />
					</template>
					<template v-else>
						<TextInput
							:model-value="keyDraft[k.field] ?? ''"
							type="password"
							class="flex-1"
							autocomplete="off"
							:aria-label="k.label"
							:placeholder="__('Paste the new key')"
							@update:model-value="(v: string) => (keyDraft[k.field] = v)"
						/>
						<Button :label="__('Cancel')" @click="delete keyDraft[k.field]" />
					</template>
				</div>
				<p :class="HELP">
					{{ __("Stored in encrypted Password fields. Never shown again after saving.") }}
				</p>
			</section>
		</div>

		<WritePreviewDialog
			v-if="data"
			v-model:open="saving"
			:method="UPDATE_METHOD"
			:args="{ changes, modified: data.modified }"
			:title="__('Save Vecto Settings')"
			:subtitle="__('Applies to everyone')"
			:confirm-label="__('Save Settings')"
			:label="(f: string) => LABELS[f] ?? f"
			:show="(_f: string, v: unknown) => shown(v)"
			@done="onSaved"
		/>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue"
import { Button, Select, Switch, TabButtons, TextInput, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import LinkValue from "@/components/list/LinkValue.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import NumberRow from "@/components/settings/NumberRow.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import { formatAmount, formatMoney } from "@/list/format"
import { toleranceAllowance } from "@/modules/freightBills"
import { shown } from "@/settings"
import { __ } from "@/translate"
import { useUnsaved } from "@/unsaved"
import { useChat } from "@/stores/chat"
import {
	bandScale,
	GET_METHOD,
	intakeDestinationText,
	intakeModelOptions,
	withIntakeDestination,
	withChatDestinations,
	chatDestinationLines,
	NO_MODEL,
	markupOf,
	UPDATE_METHOD,
	valueChanges,
	type VectoSettings,
} from "./vectoSettings"

const CARD = "flex flex-col gap-3 rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
const H2 = "font-semibold"
const LBL = "text-meta text-vecto-ink-secondary"
const HELP = "block text-meta text-vecto-ink-muted"
const FSC_OPTIONS = ["Daily", "Weekly", "Manual"].map((v) => ({ label: __(v), value: v }))
type LinkField = {
	field: string
	label: string
	doctype: string
	titleField: string
	filters?: Record<string, unknown>
}
const LINKS: LinkField[] = [
	{
		field: "default_company",
		label: __("Default Company"),
		doctype: "Company",
		titleField: "company_name",
	},
	{
		field: "default_currency",
		label: __("Default Currency"),
		doctype: "Currency",
		titleField: "name",
		filters: { enabled: 1 },
	},
	{
		field: "default_freight_income_account",
		label: __("Freight Income Account"),
		doctype: "Account",
		titleField: "account_name",
		filters: { is_group: 0 },
	},
	{
		field: "default_carrier_cost_account",
		label: __("Carrier Cost Account"),
		doctype: "Account",
		titleField: "account_name",
		filters: { is_group: 0 },
	},
	{ field: "linehaul_item", label: __("Linehaul Item"), doctype: "Item", titleField: "item_name" },
	{ field: "fsc_item", label: __("Fuel Surcharge Item"), doctype: "Item", titleField: "item_name" },
	{ field: "accessorial_item", label: __("Accessorial Item"), doctype: "Item", titleField: "item_name" },
]
const KEYS = [
	{ field: "vecto_api_key", label: __("Vecto API Key") },
	{ field: "dat_api_key", label: __("DAT API Key") },
	{ field: "truckstop_api_key", label: __("Truckstop API Key") },
	{ field: "map_api_key", label: __("Map API Key") },
]
const destinationText = computed(() =>
	data.value
		? intakeDestinationText(data.value.ai_models, draft.intake_model ? String(draft.intake_model) : null)
		: null,
)
// The Chat Model: the same Flow Models; who may chat with each is the model's roles (brief 0049).
const chatModelOptions = computed(() =>
	intakeModelOptions(
		data.value ? data.value.ai_models : [],
		draft.chat_model ? String(draft.chat_model) : null,
		true,
	),
)
const chatDestinations = computed(() => chatDestinationLines(data.value?.chat_destinations ?? null))
const modelOptions = computed(() =>
	intakeModelOptions(
		data.value ? data.value.ai_models : [],
		draft.intake_model ? String(draft.intake_model) : null,
		// Readiness is the saved model's; another one picked here comes from the list.
		!!data.value?.intake_model_ready && draft.intake_model === data.value.values.intake_model,
	),
)
const INVOICE_START = [
	{ label: __("Save as Draft"), value: "Save as Draft" },
	{ label: __("Submit"), value: "Submit" },
]
const toleranceExamples = computed(() => {
	const currency = data.value?.values.default_currency ? String(data.value.values.default_currency) : null
	const amount = Number(draft.bill_tolerance_amount) || 0
	const percent = Number(draft.bill_tolerance_percent) || 0
	return [
		[__("Linehaul"), 1250],
		[__("Fuel Surcharge"), 200],
		[__("Linehaul"), 3400],
	].map(([charge, agreed]) =>
		__("{0} agreed {1}: up to {2} over or under still matches", [
			charge,
			formatMoney(Number(agreed), currency),
			formatAmount(toleranceAllowance(Number(agreed), amount, percent), currency),
		]),
	)
})

const LABELS: Record<string, string> = {
	invoice_submit: __("New Invoices"),
	bill_tolerance_amount: __("Carrier Bill Tolerance · Amount"),
	bill_tolerance_percent: __("Carrier Bill Tolerance · Percent"),
	...Object.fromEntries(LINKS.map((l) => [l.field, l.label])),
	...Object.fromEntries(KEYS.map((k) => [k.field, k.label])),
	fsc_update_frequency: __("Fuel Surcharge Update"),
	auto_invoice_on_delivery: __("Invoice Automatically on Delivery"),
	idempotency_retention_hours: __("Idempotency Retention (Hours)"),
	margin_low_below: __("Low Margin Below (%)"),
	margin_good_from: __("Good Margin From (%)"),
	quote_valid_days: __("Quotes Valid For (Days)"),
	credit_warning_percent: __("Credit Warning At (%)"),
	refresh_interval: __("Refresh Interval (Seconds)"),
	attention_pickup_hours: __("Flag Uncovered Loads (Hours Before Pickup)"),
	attention_uninvoiced_days: __("Flag Uninvoiced Loads (Days After Delivery)"),
	check_call_every_hours: __("Check Calls Every (Hours)"),
	pod_due_hours: __("POD Due After (Hours)"),
	on_time_grace_minutes: __("On-Time Grace (Minutes)"),
	scorecard_excellent_from: __("Scorecard Excellent From (%)"),
	scorecard_good_from: __("Scorecard Good From (%)"),
	scorecard_watch_from: __("Scorecard Watch From (%)"),
	claim_file_within_months: __("Claims: File Within (Months)"),
	claim_acknowledge_within_days: __("Claims: Carrier Acknowledges Within (Days)"),
	claim_decide_within_days: __("Claims: Carrier Decides Within (Days)"),
	intake_model: __("Intake Model"),
	intake_reads_documents: __("Intake Reads Documents"),
	chat_model: __("Chat Model"),
	chat_sends_data: __("Chat Sends Data to the Provider"),
	chat_max_tool_calls: __("Max Tool Calls per Answer"),
	chat_max_tokens: __("Max Tokens per Answer"),
	default_weight_uom: __("Default Weight Unit"),
	map_style_url: __("Map Style URL"),
}

const data = ref<VectoSettings | null>(null)
const draft = reactive<Record<string, string | number | null>>({})
// A key being added or replaced (text), cleared (null); absent when untouched.
const keyDraft = reactive<Record<string, string | null>>({})
const loading = ref(false)
const error = ref<ApiError | null>(null)
// Another Intake Model turns reading off until it's turned on again for that model (the server does the same).
const intakeModelChanged = computed(
	() => !!data.value && (draft.intake_model ?? null) !== (data.value.values.intake_model ?? null),
)
// The switch as the admin left it for the saved model, so coming back to that model restores their choice.
let readsForSaved: string | number | null = null
watch(intakeModelChanged, (changed) => {
	if (changed) {
		readsForSaved = draft.intake_reads_documents
		draft.intake_reads_documents = 0
	} else if (data.value) {
		draft.intake_reads_documents = readsForSaved ?? data.value.values.intake_reads_documents
	}
})
const saving = ref(false)

const low = computed(() => Number(draft.margin_low_below ?? 0))
const good = computed(() => Number(draft.margin_good_from ?? 0))
const gradesInOrder = computed(
	() =>
		Number(draft.scorecard_excellent_from ?? 0) >= Number(draft.scorecard_good_from ?? 0) &&
		Number(draft.scorecard_good_from ?? 0) >= Number(draft.scorecard_watch_from ?? 0),
)
const scale = computed(() => bandScale(low.value, good.value))
const band = (v: number) => Math.max(0, Math.min(100, (v / scale.value.max) * 100))
// Markup next to each limit, for people who price on cost; the bands themselves use margin.
function markupHelp(v: string | number | null | undefined): string | undefined {
	if (v === null || v === undefined || v === "") return undefined
	const m = markupOf(Number(v))
	return m === null ? undefined : __("{0}% markup", [String(m)])
}
const changes = computed(() => {
	if (!data.value) return {}
	const out = valueChanges(data.value.values, draft)
	for (const [field, value] of Object.entries(keyDraft)) {
		if (value === null) out[field] = ""
		else if (value.trim()) out[field] = value.trim()
	}
	return withChatDestinations(
		withIntakeDestination(
			out,
			data.value.values,
			data.value.ai_models,
			draft.intake_model ? String(draft.intake_model) : null,
		),
		data.value.values,
		data.value.chat_destinations,
	)
})

// Brief 0039 (board 213a): "Vecto was updated" says a reload would discard these.
useUnsaved(() => ({ label: __("Vecto Settings"), count: Object.keys(changes.value).length }))

async function load() {
	loading.value = true
	try {
		data.value = await get<VectoSettings>(GET_METHOD)
		Object.assign(draft, data.value.values)
		readsForSaved = null
		for (const k of Object.keys(keyDraft)) delete keyDraft[k]
		error.value = null
	} catch (e) {
		error.value = e as ApiError
	} finally {
		loading.value = false
	}
}

async function onSaved() {
	toast.success(__("Vecto Settings saved"))
	// The chat panel stays open across pages: turning chat on or off, or another Chat Model, shows there at once.
	void useChat().loadStatus(true)
	await load()
}

// Read once, not live: a reload would replace what the admin is typing. Saving checks `modified`.
onMounted(load)
</script>
