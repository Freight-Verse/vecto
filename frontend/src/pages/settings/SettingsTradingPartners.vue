<template>
	<!-- Settings · Trading Partners (brief 0047 part 2): the customers that send X12 load tenders, their ISA and GS
	     IDs and which documents go each way. A row opens its form beside the list, as Load Statuses does; Save
	     Partner previews the change first. TMS Admins edit; Dispatchers and Account Managers read. -->
	<SettingsFrame
		page="settings-trading-partners"
		part="vecto.settings.trading_partners"
		:title="__('Trading Partners')"
		:description="
			__('Customers that exchange X12 with you: load tenders in, answers, status and invoices out')
		"
	>
		<template #actions>
			<Button
				v-if="data?.can_manage"
				variant="solid"
				:label="__('New Trading Partner')"
				@click="edit(null)"
			/>
		</template>

		<div v-if="loading && !data" class="h-40 animate-pulse rounded-4 bg-vecto-line" aria-busy="true" />
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<EmptyState
			v-else-if="data && !data.partners.length"
			:title="__('No Trading Partners Yet')"
			:description="
				__(
					'Add a customer that sends 204 load tenders, with the ISA ID it sends as. Your own ISA ID is in Vecto Settings.',
				)
			"
		/>
		<div v-else-if="data" :class="TABLE_WRAP">
			<table class="w-full border-collapse" data-part="vecto.settings.trading_partners.table">
				<thead>
					<tr>
						<th v-for="h in HEADS" :key="h" scope="col" :class="TH">{{ h }}</th>
					</tr>
				</thead>
				<tbody>
					<tr
						v-for="p in data.partners"
						:key="p.name"
						tabindex="0"
						:class="[ROW, editing?.name === p.name ? 'bg-vecto-hover' : '']"
						class="cursor-pointer hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
						@click="edit(p)"
						@keydown.enter.prevent="edit(p)"
					>
						<td :class="[TD, 'font-medium', !p.is_active && 'text-vecto-ink-muted']">
							{{ p.partner_name }}
						</td>
						<td :class="TD">{{ p.shipper_name || "—" }}</td>
						<td :class="[TD, 'font-mono text-meta']">{{ p.isa_qualifier }} · {{ p.isa_id }}</td>
						<td :class="TD">{{ __(p.usage) }}</td>
						<td :class="TD">{{ documentsText(p) }}</td>
						<td :class="TD">
							<ToneBadge
								:label="p.is_active ? __('Active') : __('Inactive')"
								:tone="p.is_active ? 'success' : 'neutral'"
							/>
						</td>
					</tr>
				</tbody>
			</table>
		</div>

		<template #side>
			<aside
				v-if="editing && data"
				class="flex w-[22rem] shrink-0 flex-col overflow-y-auto border-l border-vecto-line bg-vecto-raised"
				:aria-label="editing.name ? editing.partner_name : __('New Trading Partner')"
				data-part="vecto.settings.trading_partners.form"
				@keydown.esc="editing = null"
			>
				<div class="flex items-center gap-2 border-b border-vecto-line px-3.5 py-2.5">
					<h2 class="flex-1 truncate font-semibold">
						{{ editing.name ? editing.partner_name : __("New Trading Partner") }}
					</h2>
					<ToneBadge
						v-if="editing.name"
						:label="editing.is_active ? __('Active') : __('Inactive')"
						:tone="editing.is_active ? 'success' : 'neutral'"
					/>
				</div>
				<fieldset :disabled="!data.can_manage" class="flex flex-col gap-3 px-3.5 py-3">
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Name") }} *</span>
						<TextInput v-model="draft.partner_name" />
					</label>
					<label class="flex min-w-0 flex-col gap-1">
						<span :class="LBL">{{ __("Customer") }} *</span>
						<LinkValue
							:label="__('Customer')"
							doctype="Shipper"
							title-field="shipper_name"
							:model-value="draft.shipper"
							:title="
								editing.shipper === draft.shipper
									? editing.shipper_name || undefined
									: undefined
							"
							@update:model-value="(v: string) => (draft.shipper = v || '')"
						/>
						<span :class="HELP">{{ __("The customer its load tenders are for") }}</span>
					</label>
					<div class="grid grid-cols-[5rem_1fr] gap-3">
						<label class="flex flex-col gap-1">
							<span :class="LBL">{{ __("ISA Qualifier") }} *</span>
							<TextInput v-model="draft.isa_qualifier" maxlength="2" />
						</label>
						<label class="flex flex-col gap-1">
							<span :class="LBL">{{ __("ISA ID") }} *</span>
							<TextInput v-model="draft.isa_id" maxlength="15" />
						</label>
					</div>
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("GS ID") }} *</span>
						<TextInput v-model="draft.gs_id" maxlength="15" />
						<span :class="HELP">{{ __("The partner's application code in GS02") }}</span>
					</label>
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Usage") }}</span>
						<TabButtons
							v-model="draft.usage"
							:options="[
								{ label: __('Production'), value: 'Production' },
								{ label: __('Test'), value: 'Test' },
							]"
							:aria-label="__('Usage')"
						/>
						<span :class="HELP">{{
							__("A test partner's 204s are read and answered, but make no Shipment Order")
						}}</span>
					</label>
					<div class="flex flex-col gap-1.5">
						<span :class="LBL">{{ __("Documents") }}</span>
						<label v-for="d in DOCS" :key="d.key" class="flex items-center gap-2.5">
							<Switch v-model="draft[d.key]" />
							<span>{{ d.label }}</span>
						</label>
					</div>
					<div class="grid grid-cols-2 gap-3">
						<label class="flex min-w-0 flex-col gap-1">
							<span :class="LBL">{{ __("Default Equipment") }}</span>
							<LinkValue
								:label="__('Default Equipment')"
								doctype="Equipment Type"
								title-field="equipment_name"
								:model-value="draft.default_equipment"
								@update:model-value="(v: string) => (draft.default_equipment = v || '')"
							/>
						</label>
						<label class="flex flex-col gap-1">
							<span :class="LBL">{{ __("Answer 204s Within (Hours)") }}</span>
							<TextInput
								v-model="draft.respond_within_hours"
								type="number"
								inputmode="numeric"
							/>
						</label>
					</div>
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Notes") }}</span>
						<Textarea v-model="draft.notes" :rows="2" />
					</label>
					<label class="flex items-start gap-2.5">
						<Switch v-model="draft.is_active" />
						<span>
							<span class="font-medium">{{ __("Active") }}</span>
							<span :class="HELP" class="block">
								{{ __("X12 from an inactive partner is refused; its messages stay") }}
							</span>
						</span>
					</label>
				</fieldset>
				<div
					v-if="data.can_manage"
					class="flex justify-end gap-2 border-t border-vecto-line px-3.5 py-2.5"
				>
					<Button :label="__('Cancel')" @click="editing = null" />
					<Button
						variant="solid"
						:label="__('Save Partner')"
						:disabled="!Object.keys(values).length || !draft.partner_name.trim()"
						@click="saving = true"
					/>
				</div>
			</aside>
		</template>

		<WritePreviewDialog
			v-if="editing && saving"
			v-model:open="saving"
			method="vecto.api.edi.partner_save"
			:args="{ name: editing.name || undefined, values, modified: editing.modified || undefined }"
			:title="editing.name ? __('Save {0}', [editing.partner_name]) : __('Add Trading Partner')"
			:subtitle="__('Messages already received keep what they were read with.')"
			:confirm-label="__('Save Partner')"
			:label="(f: string) => LABELS[f] ?? f"
			:show="(_f: string, v: unknown) => shown(v)"
			@done="onSaved"
		/>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import { useRoute } from "vue-router"
import { Button, Switch, TabButtons, Textarea, TextInput, toast } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import LinkValue from "@/components/list/LinkValue.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import { documentsText, partnerDraft, partnerValues, type EdiPartner, type PartnerDraft } from "@/modules/edi"
import { useLive } from "@/realtime"
import { ROW, TABLE_WRAP, TD, TH, shown } from "@/settings"
import { __ } from "@/translate"
import type { WriteResult } from "@/writeFlow"

type Partners = { partners: EdiPartner[]; can_manage: boolean }

const LBL = "text-meta text-vecto-ink-muted"
const HELP = "text-label text-vecto-ink-muted"
const HEADS = [
	__("Partner"),
	__("Customer"),
	__("ISA Qualifier · ID"),
	__("Usage"),
	__("Documents"),
	__("Active"),
]
const DOCS: { key: "receives_204" | "sends_990" | "sends_214" | "sends_210"; label: string }[] = [
	{ key: "receives_204", label: __("204 Load Tenders In") },
	{ key: "sends_990", label: __("990 Responses Out") },
	{ key: "sends_214", label: __("214 Status Updates Out") },
	{ key: "sends_210", label: __("210 Invoices Out") },
]
const LABELS: Record<string, string> = {
	added: __("Trading Partner"),
	partner_name: __("Name"),
	shipper: __("Customer"),
	is_active: __("Active"),
	usage: __("Usage"),
	isa_qualifier: __("ISA Qualifier"),
	isa_id: __("ISA ID"),
	gs_id: __("GS ID"),
	receives_204: __("204 Load Tenders In"),
	sends_990: __("990 Responses Out"),
	sends_214: __("214 Status Updates Out"),
	sends_210: __("210 Invoices Out"),
	default_equipment: __("Default Equipment"),
	respond_within_hours: __("Answer 204s Within (Hours)"),
	notes: __("Notes"),
}

const route = useRoute()
const data = ref<Partners | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const editing = ref<EdiPartner | null>(null)
const saving = ref(false)
const draft = ref<PartnerDraft>(partnerDraft(null))

const values = computed(() =>
	editing.value ? partnerValues(editing.value.name ? editing.value : null, draft.value) : {},
)

// Only the latest read lands: a slow earlier one (a live refresh) can't replace it.
let ticket = 0
async function load() {
	const mine = ++ticket
	loading.value = true
	try {
		const got = await get<Partners>("vecto.api.edi.partner_list")
		if (mine !== ticket) return
		data.value = got
		error.value = null
		// The open form follows the saved partner (another user's change), unless it has unsaved edits.
		const open = editing.value?.name && got.partners.find((p) => p.name === editing.value?.name)
		if (open && !Object.keys(values.value).length) {
			editing.value = open
			draft.value = partnerDraft(open)
		}
	} catch (e) {
		if (mine === ticket) error.value = e as ApiError
	} finally {
		if (mine === ticket) loading.value = false
	}
}

function edit(p: EdiPartner | null) {
	if (!p && !data.value?.can_manage) return
	editing.value = p ?? ({ name: "", modified: null, partner_name: "" } as unknown as EdiPartner)
	draft.value = partnerDraft(p)
}

async function onSaved(result: WriteResult) {
	toast.success(__("Trading partner saved"))
	saving.value = false
	const saved = (result.partner as EdiPartner | undefined)?.name || editing.value?.name
	editing.value = null
	await load()
	const row = data.value?.partners.find((p) => p.name === saved)
	if (row) edit(row)
}

onMounted(async () => {
	await load()
	// Edit Partner on a message opens that partner (?partner=<id>).
	const wanted = data.value?.partners.find((p) => p.name === route.query.partner)
	if (wanted) edit(wanted)
})
useLive(load, () => ({ doctypes: ["EDI Partner"] }))
</script>
