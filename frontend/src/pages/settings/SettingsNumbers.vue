<template>
	<!-- Settings · Number Formats (brief 0037, the Document Numbers card of board 102): how Load, Tender and Trip numbers
	     look, and the number each next record gets. Records keep a UUID as their ID (ADR-0008). -->
	<SettingsFrame
		page="settings-numbers"
		part="vecto.settings.numbers"
		:title="__('Number Formats')"
		:description="__('How document numbers look. A record keeps its number when the format changes.')"
	>
		<template #actions>
			<Button
				v-if="data?.can_edit"
				variant="solid"
				:label="__('Save Formats')"
				:disabled="!changes"
				@click="saving = true"
			/>
		</template>

		<div v-if="loading && !data" class="h-40 animate-pulse rounded-4 bg-vecto-line" aria-busy="true" />
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<template v-else-if="data">
			<div class="overflow-auto rounded-4 border border-vecto-line bg-vecto-raised">
				<table class="w-full border-collapse" data-part="vecto.settings.numbers.table">
					<thead>
						<tr>
							<th v-for="h in HEADS" :key="h" scope="col" :class="TH">{{ h }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="(d, i) in drafts" :key="d.document_type">
							<td :class="[TD, 'font-medium']">{{ d.document_type }}</td>
							<td :class="TD">
								<TextInput
									v-model="d.prefix"
									class="w-28"
									:aria-label="__('Prefix of {0}', [d.document_type])"
									:disabled="!data.can_edit"
								/>
							</td>
							<td :class="TD">
								<TextInput
									v-model="d.digits"
									type="number"
									class="w-20"
									:aria-label="__('Digits of {0}', [d.document_type])"
									:disabled="!data.can_edit"
								/>
							</td>
							<td :class="TD">
								<TextInput
									v-model="d.suffix"
									class="w-28"
									:aria-label="__('Suffix of {0}', [d.document_type])"
									:disabled="!data.can_edit"
								/>
							</td>
							<td :class="[TD, 'font-mono text-meta']">{{ formatOf(d) }}</td>
							<td :class="[TD, 'font-mono text-meta text-vecto-ink-secondary']">
								{{ changed(i) ? __("after saving") : data.number_formats[i]?.next }}
							</td>
						</tr>
					</tbody>
				</table>
			</div>
			<p class="text-meta text-vecto-ink-muted">
				{{
					__(
						"{YYYY}, {YY} and {MM} in a prefix or suffix become the year and month. Give each document a prefix or suffix, so numbers can't look alike.",
					)
				}}
			</p>
		</template>

		<WritePreviewDialog
			v-if="data"
			v-model:open="saving"
			:method="UPDATE_METHOD"
			:args="{ changes: { number_formats: changes }, modified: data.modified }"
			:title="__('Save Number Formats')"
			:subtitle="__('New records use the new format. Existing numbers stay.')"
			:confirm-label="__('Save Formats')"
			:label="(f: string) => (f === 'format' ? __('Format') : f)"
			:show="(_f: string, v: unknown) => shown(v)"
			@done="onSaved"
		/>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import { Button, TextInput, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import { shown } from "@/settings"
import { __ } from "@/translate"
import {
	GET_METHOD,
	UPDATE_METHOD,
	formatChanges,
	formatOf,
	type FormatDraft,
	type VectoSettings,
} from "./vectoSettings"

const TH =
	"border-b border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2.5 py-1.5 [tr:last-child>&]:border-b-0"
const HEADS = [__("Document"), __("Prefix"), __("Digits"), __("Suffix"), __("Format"), __("Next")]

const data = ref<VectoSettings | null>(null)
const drafts = ref<FormatDraft[]>([])
const loading = ref(false)
const error = ref<ApiError | null>(null)
const saving = ref(false)

const changes = computed(() => (data.value ? formatChanges(data.value.number_formats, drafts.value) : null))
const changed = (i: number) => {
	const row = data.value?.number_formats[i]
	const d = drafts.value[i]
	return !!row && !!d && formatOf(d) !== row.format
}

async function load() {
	loading.value = true
	try {
		data.value = await get<VectoSettings>(GET_METHOD)
		drafts.value = data.value.number_formats.map((f) => ({
			document_type: f.document_type,
			prefix: f.prefix,
			digits: String(f.digits),
			suffix: f.suffix,
		}))
		error.value = null
	} catch (e) {
		error.value = e as ApiError
	} finally {
		loading.value = false
	}
}

async function onSaved() {
	toast.success(__("Number formats saved"))
	await load()
}

// Read once, not live: a reload would replace what the admin is typing. Saving checks `modified`.
onMounted(load)
</script>
