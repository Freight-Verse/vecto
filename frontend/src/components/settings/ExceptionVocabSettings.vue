<template>
	<!-- Settings · Exception Types and Exception Reasons (brief 0042 part 3): the vocabulary people rename freely
	     (ADR-0006); each row keeps its fixed rule or category. A row opens its form beside the list; Save previews. -->
	<SettingsFrame :page="spec.page" :part="spec.part" :title="spec.title" :description="spec.description">
		<template #actions>
			<Button
				v-if="data?.can_edit"
				variant="solid"
				:label="__('New {0}', [spec.noun])"
				@click="edit(null)"
			/>
		</template>

		<div v-if="loading && !data" class="h-40 animate-pulse rounded-4 bg-vecto-line" aria-busy="true" />
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<EmptyState
			v-else-if="data && !data.items.length"
			:title="__('Nothing Here Yet')"
			:description="spec.description"
		/>
		<div v-else-if="data">
			<div :class="TABLE_WRAP">
				<table class="w-full border-collapse" :data-part="`${spec.part}.table`">
					<thead>
						<tr>
							<th scope="col" :class="TH">{{ __("Name") }}</th>
							<th
								v-for="f in columns"
								:key="f.field"
								scope="col"
								:class="[TH, f.kind === 'number' ? 'text-right' : '']"
							>
								{{ f.label }}
							</th>
						</tr>
					</thead>
					<tbody>
						<tr
							v-for="row in data.items"
							:key="row.name"
							tabindex="0"
							:class="[ROW, editing?.name === row.name ? 'bg-vecto-hover' : '']"
							class="cursor-pointer hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
							@click="edit(row)"
							@keydown.enter.prevent="edit(row)"
						>
							<td :class="[TD, 'font-medium', !row.is_active && 'text-vecto-ink-muted']">
								<span class="inline-flex items-center gap-2">
									<span
										v-if="kind === 'type'"
										class="size-1.5 rounded-full"
										:class="
											TONE_DOT[tone(row.color as string | null, row.severity as string)]
										"
										aria-hidden="true"
									/>
									{{ row.name }}
								</span>
							</td>
							<td
								v-for="f in columns"
								:key="f.field"
								:class="[TD, f.kind === 'number' ? 'text-right tabular-nums' : '']"
							>
								<ToneBadge
									v-if="f.kind === 'switch'"
									:label="row[f.field] ? __('Active') : __('Inactive')"
									:tone="row[f.field] ? 'success' : 'neutral'"
								/>
								<template v-else-if="f.kind === 'select'">
									{{ row[f.field] ? optionLabel(f.field, String(row[f.field])) : "—" }}
								</template>
								<template v-else-if="f.field === 'act_within_minutes'">
									{{ span(Number(row[f.field])) }}
								</template>
								<template v-else>{{ row[f.field] }}</template>
							</td>
						</tr>
					</tbody>
				</table>
			</div>
			<p class="mt-2.5 text-label text-vecto-ink-muted">{{ spec.note }}</p>
		</div>
		<template #side>
			<aside
				v-if="editing && data"
				class="flex w-[22rem] shrink-0 flex-col overflow-y-auto border-l border-vecto-line bg-vecto-raised"
				:aria-label="editing.name || __('New {0}', [spec.noun])"
				:data-part="`${spec.part}.form`"
				@keydown.esc="editing = null"
			>
				<div class="flex items-center gap-2 border-b border-vecto-line px-3.5 py-2.5">
					<h2 class="flex-1 truncate font-semibold">
						{{ editing.name || __("New {0}", [spec.noun]) }}
					</h2>
				</div>
				<fieldset :disabled="!data.can_edit" class="flex flex-col gap-3 px-3.5 py-3">
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Name") }} *</span>
						<TextInput v-model="draft.name as string" :aria-label="__('Name')" />
						<span v-if="editing.name" :class="HELP">{{
							__("A new name renames it everywhere")
						}}</span>
					</label>
					<template v-for="f in spec.fields" :key="f.field">
						<label v-if="f.kind === 'switch'" class="flex items-start gap-2.5">
							<Switch v-model="draft[f.field] as boolean" :aria-label="f.label" />
							<span>
								<span class="font-medium">{{ f.label }}</span>
								<span v-if="f.help" :class="HELP" class="block">{{ f.help }}</span>
							</span>
						</label>
						<label v-else class="flex flex-col gap-1">
							<span :class="LBL">{{ f.label }}</span>
							<Select
								v-if="f.kind === 'select'"
								v-model="draft[f.field] as string"
								:aria-label="f.label"
								:placeholder="f.field === 'color' ? __('From severity') : undefined"
								:options="
									(data.options[f.field] ?? []).map((v) => ({
										label: optionLabel(f.field, v),
										value: v,
									}))
								"
							/>
							<TextInput
								v-else
								v-model="draft[f.field] as string"
								type="number"
								inputmode="numeric"
								:aria-label="f.label"
							/>
							<span v-if="f.help" :class="HELP">{{ f.help }}</span>
						</label>
					</template>
				</fieldset>
				<div
					v-if="data.can_edit"
					class="flex justify-end gap-2 border-t border-vecto-line px-3.5 py-2.5"
				>
					<Button :label="__('Cancel')" @click="editing = null" />
					<Button
						variant="solid"
						:label="__('Save {0}', [spec.noun])"
						:disabled="!Object.keys(values).length || !String(draft.name).trim()"
						@click="saving = true"
					/>
				</div>
			</aside>
		</template>

		<WritePreviewDialog
			v-if="editing && saving"
			v-model:open="saving"
			:method="spec.save"
			:args="{ name: editing.name || undefined, values, modified: editing.modified || undefined }"
			:title="editing.name ? __('Save {0}', [editing.name]) : __('Add {0}', [spec.noun])"
			:subtitle="__('Exceptions already open keep their values; new ones use this.')"
			:confirm-label="__('Save {0}', [spec.noun])"
			:label="(f: string) => labels[f] ?? f"
			:show="
				(f: string, v: unknown) =>
					f === 'rule' || f === 'category' || f === 'severity'
						? optionLabel(f, String(v ?? ''))
						: shown(v)
			"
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
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import { TONE_DOT } from "@/list/tones"
import {
	VOCAB,
	optionLabel,
	span,
	tone,
	vocabDraft,
	vocabValues,
	type VocabKind,
	type VocabList,
	type VocabRow,
} from "@/modules/exceptions"
import { useLive } from "@/realtime"
import { ROW, TABLE_WRAP, TD, TH, shown } from "@/settings"
import { __ } from "@/translate"

const props = defineProps<{ kind: VocabKind }>()
const LBL = "text-meta text-vecto-ink-muted"
const HELP = "text-label text-vecto-ink-muted"

const spec = computed(() => VOCAB[props.kind])
const columns = computed(() => spec.value.fields.filter((f) => f.field !== "sequence"))
const labels = computed<Record<string, string>>(() => ({
	[spec.value.nameField]: __("Name"),
	added: spec.value.noun,
	...Object.fromEntries(spec.value.fields.map((f) => [f.field, f.label])),
}))

const data = ref<VocabList | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const editing = ref<VocabRow | null>(null)
const saving = ref(false)
const draft = ref<Record<string, string | number | boolean>>(vocabDraft(props.kind, null))
const values = computed(() =>
	editing.value ? vocabValues(props.kind, editing.value.name ? editing.value : null, draft.value) : {},
)

// Only the latest read lands; the open form follows a change made elsewhere unless it has unsaved edits.
let ticket = 0
async function load() {
	const mine = ++ticket
	loading.value = true
	try {
		const got = await get<VocabList>(spec.value.search)
		if (mine !== ticket) return
		data.value = got
		error.value = null
		const open = editing.value?.name && got.items.find((r) => r.name === editing.value?.name)
		if (open && !Object.keys(values.value).length) {
			editing.value = open
			draft.value = vocabDraft(props.kind, open)
		}
	} catch (e) {
		if (mine === ticket) error.value = e as ApiError
	} finally {
		if (mine === ticket) loading.value = false
	}
}

function edit(row: VocabRow | null) {
	if (!row && !data.value?.can_edit) return
	editing.value = row ?? ({ name: "", modified: "" } as unknown as VocabRow)
	draft.value = vocabDraft(props.kind, row)
}

async function onSaved() {
	toast.success(__("{0} saved", [spec.value.noun]))
	saving.value = false
	const name = String(draft.value.name).trim()
	editing.value = null
	await load()
	const saved = data.value?.items.find((r) => r.name === name)
	if (saved) edit(saved)
}

onMounted(load)
useLive(load, () => ({ doctypes: [spec.value.doctype] }))
</script>
