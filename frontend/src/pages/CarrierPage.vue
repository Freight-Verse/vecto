<template>
	<!-- Carrier Form (briefs 0022 and 0027, canvas board 27): tabs in the URL, compliance, Save with a
	     preview, and the right rail. Tabs, sections and rail cards have stable IDs (ADR-0010). -->
	<div class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell">
		<Teleport defer to="#page-crumb-extra">
			<ToneBadge v-if="record" :label="badge.label" :tone="badge.tone" />
			<span v-if="dirty" class="ml-1 flex items-center gap-1.25 text-label text-vecto-ink-muted">
				<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
				{{ __("Unsaved changes") }}
			</span>
		</Teleport>
		<Teleport defer to="#page-actions">
			<template v-if="record">
				<Dropdown :options="moreActions" placement="right">
					<Button
						variant="ghost"
						icon="lucide-more-horizontal"
						:aria-label="__('More Actions')"
						:tooltip="__('More Actions')"
					/>
				</Dropdown>
				<Button
					v-if="overlayRail"
					variant="ghost"
					icon="lucide-panel-right"
					:aria-label="__('Carrier Summary')"
					:tooltip="__('Carrier Summary')"
					:aria-pressed="railOpen"
					@click="railOpen = !railOpen"
				/>
				<Button
					v-if="record.editable"
					variant="solid"
					:label="__('Save')"
					:tooltip="__('Save (⌘S)')"
					:disabled="!dirty"
					:loading="save.state.busy && save.state.step === 'idle'"
					@click="startSave"
				/>
			</template>
		</Teleport>

		<ErrorState v-if="error" :error="error" class="m-4" />
		<div v-else-if="!record" class="flex flex-col gap-3 p-4" aria-busy="true">
			<div class="h-9 w-72 animate-pulse rounded-3 bg-vecto-line" />
			<div class="h-40 animate-pulse rounded-4 bg-vecto-line" />
		</div>
		<Tabs v-else v-model="tab" class="flex min-h-0 flex-1 flex-col">
			<TabList
				:aria-label="__('Form Sections')"
				class="h-9 shrink-0 !gap-4.5 border-b border-vecto-line bg-vecto-raised px-4 [&>div]:!h-0.5 [&>div]:!bg-vecto-ink"
			>
				<TabTrigger
					v-for="t in TABS"
					:key="t.value"
					:value="t.value"
					:data-part="`vecto.carrier.form.${t.value}`"
					class="h-9 !px-0.5 [&>span]:!h-full"
				>
					{{ t.label }}
				</TabTrigger>
			</TabList>
			<div class="flex min-h-0 flex-1 overflow-auto">
				<div class="flex min-w-0 flex-1 flex-col gap-3 px-4 py-3.5">
					<div
						v-if="save.state.conflict"
						role="alert"
						class="flex items-center gap-2.5 rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
					>
						<span class="flex-1">
							{{
								__(
									"{0} was changed by someone else after you opened it. Nothing was saved and your edits are kept.",
									[record.carrier_name],
								)
							}}
						</span>
						<Button :label="__('Load Latest')" @click="loadLatest" />
					</div>
					<div
						v-if="errorList.length"
						role="alert"
						class="rounded-4 bg-vecto-danger-tint px-3 py-2.5 text-vecto-danger-ink"
					>
						<div class="font-semibold">{{ __("Fix these before saving") }}</div>
						<div v-for="(message, i) in errorList" :key="i">{{ message }}</div>
					</div>
					<TabPanel value="compliance" class="flex flex-col gap-3 [&[hidden]]:hidden">
						<CarrierComplianceTab
							v-model:draft="draft"
							:carrier="record"
							:editable="record.editable && record.can_edit_compliance"
							:field-errors="fieldErrors"
							:currency="currency"
							@checked="fetchRecord(true, true)"
						/>
					</TabPanel>
					<TabPanel value="details" class="flex flex-col gap-3 [&[hidden]]:hidden">
						<RecordFieldsSection
							v-for="section in DETAILS"
							:id="section.id"
							:key="section.id"
							v-model:draft="draft"
							:title="section.title"
							:grid="section.grid"
							:fields="section.fields"
							:record="record as unknown as Record<string, unknown>"
							:editable="record.editable"
							:field-errors="fieldErrors"
						/>
					</TabPanel>
					<TabPanel value="equipment" class="flex flex-col gap-3 [&[hidden]]:hidden">
						<EditableRows
							part="vecto.carrier.form.equipment.table"
							:title="__('Equipment Types')"
							:add-label="__('Add Equipment')"
							:empty="__('No equipment yet.')"
							:columns="EQUIPMENT_COLUMNS"
							:rows="draft?.tables.equipment_types ?? null"
							:saved="record.equipment_types"
							:row-errors="rowErrors('equipment_types')"
							@add="draft?.tables.equipment_types.push(emptyRow(SHAPE.tables.equipment_types))"
							@remove="(i) => draft?.tables.equipment_types.splice(i, 1)"
						/>
					</TabPanel>
					<TabPanel value="loads" class="flex flex-col gap-3 [&[hidden]]:hidden">
						<RecentLoads
							part="vecto.carrier.form.loads.recent"
							:loads="record.recent_loads"
							:amount-label="__('Buy')"
							:amount="(l) => l.total_buy"
							:empty="__('No loads with this carrier yet.')"
							@open-in-loads="openInLoads"
						/>
					</TabPanel>
					<TabPanel value="documents" class="flex flex-col gap-3 [&[hidden]]:hidden">
						<EditableRows
							part="vecto.carrier.form.documents.table"
							:title="__('Documents')"
							:add-label="__('Add Document')"
							:empty="__('No documents on file.')"
							:columns="documentColumns"
							:rows="draft?.tables.documents ?? null"
							:saved="record.documents"
							:row-errors="rowErrors('documents')"
							@add="draft?.tables.documents.push(emptyRow(SHAPE.tables.documents))"
							@remove="(i) => draft?.tables.documents.splice(i, 1)"
						/>
						<p class="text-label text-vecto-ink-muted">
							{{
								__(
									"Required documents and which have an expiry are set in Carrier Document Type.",
								)
							}}
						</p>
					</TabPanel>
				</div>
				<CarrierRail v-if="!overlayRail || railOpen" :carrier="record" :overlay="overlayRail" />
			</div>
		</Tabs>

		<SavePreviewDialog
			:open="save.state.step === 'preview'"
			:title="__('Save {0}', [record?.carrier_name || ''])"
			:rows="diffRows"
			:busy="save.state.busy"
			@back="save.reset()"
			@confirm="confirmSave"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, ref } from "vue"
import { useRouter } from "vue-router"
import { Button, Dropdown, TabList, TabPanel, Tabs, TabTrigger } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import CarrierComplianceTab from "@/components/carriers/CarrierComplianceTab.vue"
import CarrierRail from "@/components/carriers/CarrierRail.vue"
import EditableRows, { type RowColumn } from "@/components/form/EditableRows.vue"
import RecordFieldsSection, { type RecordField } from "@/components/form/RecordFieldsSection.vue"
import SavePreviewDialog, { type DiffRow } from "@/components/form/SavePreviewDialog.vue"
import RecentLoads from "@/components/loads/RecentLoads.vue"
import type { PreviewChange } from "@/loadEdit"
import { COMPLIANCE } from "@/modules/carriers"
import { emptyRow, type DraftShape } from "@/recordDraft"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import type { CarrierDetail } from "@/types"
import { useRecordForm } from "@/useRecordForm"
import { OVERLAY_PANELS_BELOW, useBelow } from "@/viewport"

const props = defineProps<{ carrierId: string; tab?: string }>()
const TABS = [
	{ value: "compliance", label: __("Compliance") },
	{ value: "details", label: __("Details") },
	{ value: "equipment", label: __("Equipment") },
	{ value: "loads", label: __("Loads") },
	{ value: "documents", label: __("Documents") },
]
const SHAPE: DraftShape & { tables: Record<"equipment_types" | "documents", readonly string[]> } = {
	fields: [
		"carrier_name",
		"status",
		"mc_number",
		"dot_number",
		"contact_name",
		"phone",
		"email",
		"address_line_1",
		"address_line_2",
		"city",
		"state",
		"zip_code",
		"notes",
		"authority_status",
		"safety_rating",
		"auto_liability_amount",
		"auto_liability_expiry",
		"cargo_insurance_amount",
		"cargo_insurance_expiry",
	],
	tables: {
		equipment_types: ["equipment_type", "units", "notes"],
		documents: ["document_type", "file", "expiry_date", "notes"],
	},
}
const DETAILS: { id: string; title: string; grid: string; fields: RecordField[] }[] = [
	{
		id: "vecto.carrier.form.details.carrier",
		title: __("Carrier"),
		grid: "grid-cols-3",
		fields: [
			{ key: "carrier_name", label: __("Carrier Name"), required: true },
			{ key: "mc_number", label: __("MC Number") },
			{ key: "dot_number", label: __("USDOT") },
			{ key: "contact_name", label: __("Dispatch Contact") },
			{ key: "phone", label: __("Phone"), kind: "tel" },
			{ key: "email", label: __("Email"), kind: "email" },
		],
	},
	{
		id: "vecto.carrier.form.details.address",
		title: __("Address"),
		grid: "grid-cols-[2fr_1fr_1fr_1fr]",
		fields: [
			{ key: "address_line_1", label: __("Address") },
			{ key: "city", label: __("City") },
			{ key: "state", label: __("State") },
			{ key: "zip_code", label: __("ZIP") },
		],
	},
]
const EQUIPMENT_COLUMNS: RowColumn[] = [
	{
		key: "equipment_type",
		label: __("Equipment Type"),
		width: "40%",
		kind: "link",
		required: true,
		strong: true,
		link: { doctype: "Equipment Type", titleField: "equipment_name", filters: { is_active: 1 } },
	},
	{ key: "units", label: __("Units"), width: "20%", kind: "number" },
	{ key: "notes", label: __("Notes"), width: "40%" },
]

const session = useSession()
const router = useRouter()
const overlayRail = useBelow(OVERLAY_PANELS_BELOW)
const railOpen = ref(false)
const currency = session.boot?.currency ?? null

const {
	record,
	error,
	draft,
	dirty,
	save,
	fieldErrors,
	errorList,
	tab,
	fetchRecord,
	startSave,
	confirmSave,
	loadLatest,
} = useRecordForm<CarrierDetail>({
	id: () => props.carrierId,
	getMethod: "vecto.api.carrier.get",
	updateMethod: "vecto.api.carrier.update",
	idArg: "carrier_id",
	conflictCode: "CARRIER_CHANGED",
	shape: SHAPE,
	editable: (c) => c.editable,
	title: (c) => c.carrier_name,
	routeName: "carrier",
	routeParam: "carrierId",
	tabs: TABS.map((t) => t.value),
	tab: () => props.tab,
	noun: "carrier",
})

const badge = computed(() => COMPLIANCE[record.value?.compliance ?? "review"])
// Uploaded files attach to this carrier.
const documentColumns = computed<RowColumn[]>(() => [
	{
		key: "document_type",
		label: __("Document"),
		width: "30%",
		kind: "link",
		required: true,
		strong: true,
		link: {
			doctype: "Carrier Document Type",
			titleField: "document_type_name",
			filters: { is_active: 1 },
		},
	},
	{
		key: "file",
		label: __("File"),
		width: "30%",
		kind: "file",
		upload: { doctype: "Carrier", docname: props.carrierId },
	},
	{ key: "expiry_date", label: __("Expires"), width: "20%", kind: "date" },
	{ key: "notes", label: __("Notes"), width: "20%" },
])

function rowErrors(table: string): Record<number, string> {
	const out: Record<number, string> = {}
	for (const [path, message] of Object.entries(fieldErrors.value)) {
		const [t, row] = path.split(".")
		if (t === table && row) out[Number(row)] = message
	}
	return out
}

const moreActions = computed(() => [
	{
		label: __("Open in Desk"),
		icon: "lucide-external-link",
		onClick: () => record.value && (window.location.href = `/app/carrier/${record.value.name}`),
	},
])

function openInLoads() {
	if (!record.value) return
	router.push({
		name: "loads",
		query: { carrier: record.value.name, carrier_title: record.value.carrier_name },
	})
}

const LABELS: Record<string, string> = Object.fromEntries(
	[...DETAILS.flatMap((s) => s.fields), ...EQUIPMENT_COLUMNS, ...documentColumns.value].map((f) => [
		f.key,
		f.label,
	]),
)
Object.assign(LABELS, {
	status: __("Status"),
	authority_status: __("Authority Status"),
	safety_rating: __("Safety Rating"),
	auto_liability_amount: __("Auto Liability Amount"),
	auto_liability_expiry: __("Auto Liability Expiry"),
	cargo_insurance_amount: __("Cargo Insurance Amount"),
	cargo_insurance_expiry: __("Cargo Insurance Expiry"),
	notes: __("Notes"),
	address_line_2: __("Address Line 2"),
})
const diffRows = computed<DiffRow[]>(() => {
	const list: PreviewChange[] = save.value.state.preview?.preview?.changes ?? []
	const show = (v: unknown) => (v === null || v === undefined || v === "" ? "—" : String(v))
	return list.map((c) => {
		const table = c.doctype === "Carrier Document Detail" ? __("Document") : __("Equipment")
		if (c.field === "added") return { label: __("{0} Added", [table]), from: "—", to: show(c.to) }
		if (c.field === "removed") return { label: __("{0} Removed", [table]), from: show(c.from), to: "—" }
		const label = LABELS[c.field] ?? c.field
		return {
			label: c.doctype === "Carrier" ? label : `${table} · ${label}`,
			from: show(c.from),
			to: show(c.to),
		}
	})
})
</script>
