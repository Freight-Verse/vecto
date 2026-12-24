<template>
	<!-- Settings · Charge Codes (brief 0038 part 2, boards 226, 226a): the charges a load can carry beyond linehaul and
	     fuel. A row opens its form beside the list; Save Charge Code previews the change first. -->
	<SettingsFrame
		page="settings-charge-codes"
		part="vecto.settings.charge_codes"
		:title="__('Charge Codes')"
		:description="__('Charges a load can carry beyond linehaul and fuel')"
	>
		<template #actions>
			<Button
				v-if="data?.can_edit"
				variant="solid"
				:label="__('New Charge Code')"
				@click="edit(null)"
			/>
		</template>

		<div v-if="loading && !data" class="h-40 animate-pulse rounded-4 bg-vecto-line" aria-busy="true" />
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<EmptyState
			v-else-if="data && !data.codes.length"
			:title="__('No Charge Codes Yet')"
			:description="__('Add detention, lumper, layover and the other charges your loads carry.')"
		/>
		<div v-else-if="data">
			<div :class="TABLE_WRAP">
				<table class="w-full border-collapse" data-part="vecto.settings.charge_codes.table">
					<thead>
						<tr>
							<th
								v-for="h in HEADS"
								:key="h.label"
								scope="col"
								:class="[TH, h.right ? 'text-right' : '']"
							>
								{{ h.label }}
							</th>
						</tr>
					</thead>
					<tbody>
						<tr
							v-for="c in data.codes"
							:key="c.name"
							tabindex="0"
							:class="[ROW, editing?.name === c.name ? 'bg-vecto-hover' : '']"
							class="cursor-pointer hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
							@click="edit(c)"
							@keydown.enter.prevent="edit(c)"
						>
							<td :class="[TD, 'font-medium', !c.is_active && 'text-vecto-ink-muted']">
								{{ c.accessorial_name }}
							</td>
							<td :class="TD">{{ countedAs(c) }}</td>
							<td :class="[TD, 'text-right tabular-nums']">
								<div>{{ defaultText(c) }}</div>
								<div v-if="carrierText(c)" class="text-label text-vecto-ink-muted">
									{{ carrierText(c) }}
								</div>
							</td>
							<td :class="TD">{{ __(c.billable_to || "Both") }}</td>
							<td :class="TD">{{ c.needs_receipt ? __("Needed") : __("Not needed") }}</td>
							<td :class="[TD, 'text-right tabular-nums']">
								{{ c.auto_approve_limit > 0 ? money(c.auto_approve_limit) : __("Never") }}
							</td>
							<td :class="TD">
								<ToneBadge
									:label="c.is_active ? __('Active') : __('Inactive')"
									:tone="c.is_active ? 'success' : 'neutral'"
								/>
							</td>
						</tr>
					</tbody>
				</table>
			</div>
			<p class="mt-2.5 text-label text-vecto-ink-muted">
				{{
					__(
						"A charge added before delivery is Planned and approved. After delivery it is Unplanned: approved automatically when it is within Approve Automatically Up To and has its receipt (if needed); otherwise it waits for TMS Finance or a TMS Admin.",
					)
				}}
			</p>
		</div>
		<template #side>
			<!-- The form beside the list (board 226a). -->
			<aside
				v-if="editing && data"
				class="flex w-[22rem] shrink-0 flex-col overflow-y-auto border-l border-vecto-line bg-vecto-raised"
				:aria-label="editing.name ? editing.name : __('New Charge Code')"
				data-part="vecto.settings.charge_codes.form"
				@keydown.esc="editing = null"
			>
				<div class="flex items-center gap-2 border-b border-vecto-line px-3.5 py-2.5">
					<h2 class="flex-1 truncate font-semibold">{{ editing.name || __("New Charge Code") }}</h2>
					<ToneBadge
						v-if="editing.name"
						:label="editing.is_active ? __('Active') : __('Inactive')"
						:tone="editing.is_active ? 'success' : 'neutral'"
					/>
				</div>
				<fieldset :disabled="!data.can_edit" class="flex flex-col gap-3 px-3.5 py-3">
					<label v-if="!editing.name" class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Charge") }} *</span>
						<TextInput v-model="draft.accessorial_name" />
					</label>
					<label class="flex min-w-0 flex-col gap-1">
						<span :class="LBL">{{ __("Item") }}</span>
						<LinkValue
							:label="__('Item')"
							doctype="Item"
							title-field="item_name"
							:model-value="draft.item"
							@update:model-value="(v: string) => (draft.item = v || '')"
						/>
						<span :class="HELP">{{ __("The ERPNext Item on invoice lines") }}</span>
					</label>
					<div class="grid grid-cols-2 gap-3">
						<label class="flex flex-col gap-1">
							<span :class="LBL">{{ __("Charge Type") }}</span>
							<Select v-model="draft.charge_type" :options="TYPES" />
						</label>
						<label v-if="draft.charge_type === 'Per Unit'" class="flex min-w-0 flex-col gap-1">
							<span :class="LBL">{{ __("Unit") }}</span>
							<LinkValue
								:label="__('Unit')"
								doctype="UOM"
								title-field="uom_name"
								:model-value="draft.unit"
								@update:model-value="(v: string) => (draft.unit = v || '')"
							/>
						</label>
					</div>
					<div v-if="draft.charge_type === 'Per Unit'" class="grid grid-cols-2 gap-3">
						<label class="flex flex-col gap-1">
							<span :class="LBL">{{ __("Quantity From") }}</span>
							<Select v-model="draft.quantity_from" :options="QUANTITY_FROM" />
							<span v-if="draft.quantity_from === 'Hours at Stop'" :class="HELP">
								{{ __("Stop times: hours at the stop past the free time") }}
							</span>
						</label>
						<label class="flex flex-col gap-1">
							<span :class="LBL">{{ __("Free Time") }}</span>
							<TextInput v-model="draft.free_quantity" type="number" inputmode="decimal" />
						</label>
					</div>
					<div class="grid grid-cols-2 gap-3">
						<label class="flex flex-col gap-1">
							<span :class="LBL">
								{{
									draft.charge_type === "Percent of Linehaul"
										? __("Percent")
										: __("Default Amount")
								}}
							</span>
							<TextInput v-model="draft.default_amount" type="number" inputmode="decimal" />
							<span :class="HELP">{{ __("Customer") }}</span>
						</label>
						<label
							v-if="
								draft.charge_type !== 'Percent of Linehaul' &&
								draft.billable_to !== 'Customer'
							"
							class="flex flex-col gap-1"
						>
							<span :class="LBL">{{ __("Default Carrier Amount") }}</span>
							<TextInput
								v-model="draft.default_carrier_amount"
								type="number"
								inputmode="decimal"
							/>
							<span :class="HELP">{{ __("Carrier; empty: the default amount") }}</span>
						</label>
					</div>
					<div class="grid grid-cols-2 gap-3">
						<label class="flex flex-col gap-1">
							<span :class="LBL">{{ __("Billable To") }}</span>
							<Select v-model="draft.billable_to" :options="sideOptions" />
						</label>
						<label class="flex flex-col gap-1">
							<span :class="LBL">{{ __("Approve Automatically Up To") }}</span>
							<TextInput v-model="draft.auto_approve_limit" type="number" inputmode="decimal" />
							<span :class="HELP">{{
								__("0: unplanned charges always wait for approval")
							}}</span>
						</label>
					</div>
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Description") }}</span>
						<TextInput v-model="draft.description" />
					</label>
					<label class="flex items-start gap-2.5">
						<Switch v-model="draft.needs_receipt" />
						<span>
							<span class="font-medium">{{ __("Needs Receipt") }}</span>
							<span :class="HELP" class="block">
								{{ __("Without one, an unplanned charge always waits for approval") }}
							</span>
						</span>
					</label>
					<label class="flex items-start gap-2.5">
						<Switch v-model="draft.is_active" />
						<span>
							<span class="font-medium">{{ __("Active") }}</span>
							<span :class="HELP" class="block">
								{{ __("Inactive codes stay on loads that use them but can't be added") }}
							</span>
						</span>
					</label>
				</fieldset>
				<div
					v-if="data.can_edit"
					class="flex justify-end gap-2 border-t border-vecto-line px-3.5 py-2.5"
				>
					<Button :label="__('Cancel')" @click="editing = null" />
					<Button
						variant="solid"
						:label="__('Save Charge Code')"
						:disabled="
							!Object.keys(values).length || (!editing.name && !draft.accessorial_name.trim())
						"
						@click="saving = true"
					/>
				</div>
			</aside>
		</template>

		<WritePreviewDialog
			v-if="editing && saving"
			v-model:open="saving"
			method="vecto.api.charge.save_code"
			:args="{
				charge_code: editing.name || undefined,
				values,
				modified: editing.modified || undefined,
			}"
			:title="editing.name ? __('Save {0}', [editing.name]) : __('Add Charge Code')"
			:subtitle="__('Charges added from now on use it; charges already on loads keep their amounts.')"
			:confirm-label="__('Save Charge Code')"
			:label="(f: string) => LABELS[f] ?? f"
			:show="(_f: string, v: unknown) => shown(v)"
			@done="onSaved"
		/>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import { Button, Select, Switch, TextInput, toast } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import LinkValue from "@/components/list/LinkValue.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import { formatAmount } from "@/list/format"
import { countedAs, sideChoices, unitLabel, type ChargeCode, type ChargeCodes } from "@/modules/charges"
import { useLive } from "@/realtime"
import { ROW, TABLE_WRAP, TD, TH, shown } from "@/settings"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import { newValues, valueChanges } from "./vectoSettings"

type Draft = {
	accessorial_name: string
	item: string
	charge_type: string
	unit: string
	quantity_from: string
	free_quantity: string
	default_amount: string
	default_carrier_amount: string
	billable_to: string
	auto_approve_limit: string
	description: string
	needs_receipt: boolean
	is_active: boolean
}

const LBL = "text-meta text-vecto-ink-muted"
const HELP = "text-label text-vecto-ink-muted"
const HEADS = [
	{ label: __("Charge") },
	{ label: __("Counted As") },
	{ label: __("Default Amount"), right: true },
	{ label: __("Billable To") },
	{ label: __("Receipt") },
	{ label: __("Auto-Approve Up To"), right: true },
	{ label: __("Active") },
]
const LABELS: Record<string, string> = {
	added: __("Charge Code"),
	accessorial_name: __("Charge"),
	item: __("Item"),
	charge_type: __("Charge Type"),
	unit: __("Unit"),
	quantity_from: __("Quantity From"),
	free_quantity: __("Free Time"),
	default_amount: __("Default Amount"),
	default_carrier_amount: __("Default Carrier Amount"),
	billable_to: __("Billable To"),
	needs_receipt: __("Needs Receipt"),
	auto_approve_limit: __("Approve Automatically Up To"),
	is_active: __("Active"),
	description: __("Description"),
}

const session = useSession()
const currency = computed(() => session.boot?.currency ?? null)
const money = (v: number) => formatAmount(v, currency.value)
// Options from the DocType (vecto.api.charge.search), so the form offers what the server accepts.
const choices = (field: "charge_type" | "quantity_from") =>
	(data.value?.options[field] ?? []).map((t) => ({ label: __(t), value: t }))
const TYPES = computed(() => choices("charge_type"))
const QUANTITY_FROM = computed(() => choices("quantity_from"))
const sideOptions = computed(() =>
	sideChoices(data.value?.options.billable_to, draft.value.charge_type === "Percent of Linehaul"),
)

function perUnit(c: ChargeCode) {
	return c.charge_type === "Per Unit" && c.unit ? ` / ${unitLabel(c.unit)}` : ""
}
// No default: the amount is entered with each charge.
function defaultText(c: ChargeCode) {
	if (!c.default_amount && !c.default_carrier_amount) return "—"
	if (c.charge_type === "Percent of Linehaul") return `${c.default_amount}%`
	if (c.billable_to === "Carrier") return money(c.default_carrier_amount || c.default_amount) + perUnit(c)
	return money(c.default_amount) + perUnit(c)
}
function carrierText(c: ChargeCode) {
	if (c.charge_type === "Percent of Linehaul" || c.billable_to !== "Both") return ""
	if (!c.default_amount && !c.default_carrier_amount) return ""
	return __("carrier {0}", [money(c.default_carrier_amount || c.default_amount) + perUnit(c)])
}

const data = ref<ChargeCodes | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const editing = ref<ChargeCode | null>(null)
const saving = ref(false)
const draft = ref<Draft>(blank())

function blank(c?: ChargeCode | null): Draft {
	return {
		accessorial_name: c?.accessorial_name ?? "",
		item: c?.item ?? "",
		charge_type: c?.charge_type ?? "Flat",
		unit: c?.unit ?? "",
		quantity_from: c?.quantity_from ?? "Entered",
		free_quantity: String(c?.free_quantity ?? 0),
		default_amount: String(c?.default_amount ?? 0),
		default_carrier_amount: c?.default_carrier_amount ? String(c.default_carrier_amount) : "",
		billable_to: c?.billable_to ?? "Both",
		auto_approve_limit: String(c?.auto_approve_limit ?? 0),
		description: c?.description ?? "",
		needs_receipt: !!c?.needs_receipt,
		is_active: c ? !!c.is_active : true,
	}
}

// The values a save sends, as numbers where the field is one; only what changed on an existing code.
const values = computed(() => {
	const e = editing.value
	if (!e) return {}
	const d = draft.value
	const out = {
		item: d.item || null,
		charge_type: d.charge_type,
		unit: d.charge_type === "Per Unit" ? d.unit || null : null,
		quantity_from: d.charge_type === "Per Unit" ? d.quantity_from : "Entered",
		free_quantity: Number(d.free_quantity || 0),
		default_amount: Number(d.default_amount || 0),
		default_carrier_amount: Number(d.default_carrier_amount || 0),
		billable_to: d.billable_to,
		auto_approve_limit: Number(d.auto_approve_limit || 0),
		description: d.description,
		needs_receipt: d.needs_receipt,
		is_active: d.is_active,
	}
	if (!e.name) return newValues({ accessorial_name: d.accessorial_name, ...out })
	return valueChanges(
		{
			item: e.item,
			charge_type: e.charge_type,
			unit: e.unit,
			quantity_from: e.quantity_from,
			free_quantity: e.free_quantity,
			default_amount: e.default_amount,
			default_carrier_amount: e.default_carrier_amount,
			billable_to: e.billable_to,
			auto_approve_limit: e.auto_approve_limit,
			description: e.description,
			needs_receipt: e.needs_receipt,
			is_active: e.is_active,
		},
		out,
	)
})

// Only the latest read lands: a slow earlier one (a live refresh) can't replace it.
let ticket = 0
async function load() {
	const mine = ++ticket
	loading.value = true
	try {
		const got = await get<ChargeCodes>("vecto.api.charge.search", { include_inactive: 1 })
		if (mine !== ticket) return
		data.value = got
		error.value = null
		// The open form follows the saved code (another user's change), unless it has unsaved edits.
		const open = editing.value?.name && data.value.codes.find((c) => c.name === editing.value?.name)
		if (open && !Object.keys(values.value).length) {
			editing.value = open
			draft.value = blank(open)
		}
	} catch (e) {
		if (mine === ticket) error.value = e as ApiError
	} finally {
		if (mine === ticket) loading.value = false
	}
}

function edit(c: ChargeCode | null) {
	if (!c && !data.value?.can_edit) return
	editing.value = c ?? ({ ...blank(), name: "", modified: "" } as unknown as ChargeCode)
	draft.value = blank(c)
}

async function onSaved() {
	toast.success(__("Charge code saved"))
	saving.value = false
	const name = editing.value?.name || draft.value.accessorial_name.trim()
	editing.value = null
	await load()
	const saved = data.value?.codes.find((c) => c.name === name)
	if (saved) edit(saved)
}

onMounted(load)
useLive(load, () => ({ doctypes: ["Accessorial"] }))
</script>
