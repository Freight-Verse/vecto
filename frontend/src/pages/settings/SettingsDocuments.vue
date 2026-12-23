<template>
	<!-- Settings · Document Requirements (brief 0037, board 101), carrier documents: which types carriers keep on
	     file, which are required before a tender and which expire. Load documents come with their own rules later. -->
	<SettingsFrame
		page="settings-documents"
		part="vecto.settings.documents"
		:title="__('Document Requirements')"
		:description="
			__(
				'Documents carriers keep on file. A required one missing, or one expired, puts the carrier in review before its next tender.',
			)
		"
	>
		<template #actions>
			<Button v-if="data?.can_edit" :label="__('Add Document Type')" @click="openEdit(null)" />
		</template>

		<div v-if="loading && !data" class="h-40 animate-pulse rounded-4 bg-vecto-line" aria-busy="true" />
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<EmptyState
			v-else-if="data && !data.document_types.length"
			:title="__('No Document Types Yet')"
			:description="
				__('Add the documents carriers must keep on file, like a W-9 or an insurance certificate.')
			"
		/>
		<div v-else-if="data" class="overflow-auto rounded-4 border border-vecto-line bg-vecto-raised">
			<table class="w-full border-collapse" data-part="vecto.settings.documents.table">
				<thead>
					<tr>
						<th v-for="h in HEADS" :key="h" scope="col" :class="TH">{{ h }}</th>
					</tr>
				</thead>
				<tbody>
					<tr
						v-for="d in data.document_types"
						:key="d.name"
						tabindex="0"
						class="cursor-pointer hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
						@click="openEdit(d)"
						@keydown.enter.prevent="openEdit(d)"
					>
						<td :class="[TD, 'font-medium', !d.is_active && 'text-vecto-ink-muted']">
							{{ d.document_type_name }}
						</td>
						<td :class="TD">{{ __("Carrier") }}</td>
						<td :class="TD">{{ d.is_required ? __("Before a tender") : __("Optional") }}</td>
						<td :class="TD">
							<ToneBadge v-if="d.is_required" :label="__('Review')" tone="warning" />
							<span v-else class="text-vecto-ink-muted">—</span>
						</td>
						<td :class="TD">{{ d.has_expiry ? __("Yes") : __("No") }}</td>
						<td :class="[TD, 'text-right tabular-nums text-vecto-ink-secondary']">
							{{ d.carriers }}
						</td>
						<td :class="TD">
							<ToneBadge
								:label="d.is_active ? __('Active') : __('Off')"
								:tone="d.is_active ? 'success' : 'neutral'"
							/>
						</td>
					</tr>
				</tbody>
			</table>
		</div>

		<WritePreviewDialog
			v-if="editing"
			v-model:open="open"
			:method="SAVE_METHOD"
			:args="{
				document_type: editing.name || undefined,
				values,
				modified: editing.modified || undefined,
			}"
			:title="editing.name ? __('Edit {0}', [editing.name]) : __('Add Document Type')"
			:subtitle="__('Carrier documents')"
			:confirm-label="editing.name ? __('Save Document Type') : __('Add Document Type')"
			:disabled="!Object.keys(values).length || !draft.document_type_name.trim()"
			:label="(f: string) => LABELS[f] ?? f"
			:show="(_f: string, v: unknown) => shown(v)"
			@done="onSaved"
		>
			<div class="flex flex-col gap-3">
				<FormControl
					v-model="draft.document_type_name"
					:label="__('Document Type') + ' *'"
					:disabled="!!editing.name"
				/>
				<p v-if="editing.name" class="-mt-2 text-meta text-vecto-ink-muted">
					{{ __("The name can't change: turn this type off and add another.") }}
				</p>
				<label class="flex items-start gap-2">
					<Switch v-model="draft.is_required" />
					<span>
						{{ __("Required") }}
						<span class="block text-meta text-vecto-ink-muted">
							{{ __("A carrier without it on file needs review before a tender.") }}
						</span>
					</span>
				</label>
				<label class="flex items-start gap-2">
					<Switch v-model="draft.has_expiry" />
					<span>
						{{ __("Expires") }}
						<span class="block text-meta text-vecto-ink-muted">
							{{ __("An expired one needs review; one expiring soon shows as Expiring.") }}
						</span>
					</span>
				</label>
				<label class="flex items-center gap-2">
					<Switch v-model="draft.is_active" />
					<span>{{ __("Active") }}</span>
				</label>
				<FormControl v-model="draft.description" type="textarea" :label="__('Description')" />
			</div>
		</WritePreviewDialog>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import { Button, FormControl, Switch, toast } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import { useLive } from "@/realtime"
import { shown } from "@/settings"
import { __ } from "@/translate"
import { valueChanges } from "./vectoSettings"

type DocType = {
	name: string
	document_type_name: string
	is_required: 0 | 1
	has_expiry: 0 | 1
	is_active: 0 | 1
	description: string | null
	modified: string
	carriers: number
}
type DocTypes = { document_types: DocType[]; can_edit: boolean }

const SAVE_METHOD = "vecto.api.carrier_document_type.save"
const TH =
	"border-b border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2.5 py-1.75 [tr:last-child>&]:border-b-0"
const HEADS = [
	__("Document Type"),
	__("Attached To"),
	__("Required"),
	__("If Missing"),
	__("Expires"),
	__("Carriers With It"),
	__("Active"),
]
const LABELS: Record<string, string> = {
	added: __("Document Type"),
	document_type_name: __("Document Type"),
	is_required: __("Required"),
	has_expiry: __("Expires"),
	is_active: __("Active"),
	description: __("Description"),
}

const data = ref<DocTypes | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const editing = ref<DocType | null>(null)
const open = ref(false)
const draft = ref({
	document_type_name: "",
	is_required: false,
	has_expiry: false,
	is_active: true,
	description: "",
})

const values = computed(() => {
	const e = editing.value
	if (!e) return {}
	const stored: Record<string, string | number | null> = e.name
		? {
				is_required: e.is_required,
				has_expiry: e.has_expiry,
				is_active: e.is_active,
				description: e.description,
			}
		: { document_type_name: "", is_required: 0, has_expiry: 0, is_active: 0, description: "" }
	const { document_type_name, ...rest } = draft.value
	return valueChanges(stored, e.name ? rest : { document_type_name: document_type_name.trim(), ...rest })
})

async function load() {
	loading.value = true
	try {
		data.value = await get<DocTypes>("vecto.api.carrier_document_type.search")
		error.value = null
	} catch (e) {
		error.value = e as ApiError
	} finally {
		loading.value = false
	}
}

function openEdit(d: DocType | null) {
	if (!data.value?.can_edit && !d) return
	editing.value = d ?? {
		name: "",
		document_type_name: "",
		is_required: 0,
		has_expiry: 0,
		is_active: 1,
		description: null,
		modified: "",
		carriers: 0,
	}
	draft.value = {
		document_type_name: d?.document_type_name ?? "",
		is_required: !!d?.is_required,
		has_expiry: !!d?.has_expiry,
		is_active: d ? !!d.is_active : true,
		description: d?.description ?? "",
	}
	open.value = !!data.value?.can_edit
}

async function onSaved() {
	toast.success(__("Document type saved"))
	editing.value = null
	await load()
}

onMounted(load)
useLive(load, () => ({ doctypes: ["Carrier Document Type"] }))
</script>
