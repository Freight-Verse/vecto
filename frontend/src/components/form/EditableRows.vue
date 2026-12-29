<template>
	<!-- A table of child rows (contacts, addresses, equipment, documents) edited in place: add, change, remove. Rows go to the server
	     as the full list (brief 0021); the server keeps rows by `name`. -->
	<section
		:data-part="part"
		class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
		:aria-labelledby="part"
	>
		<div class="flex items-center justify-between px-3.5 py-2.5">
			<h2 :id="part" class="font-semibold">{{ title }}</h2>
			<Button v-if="rows" :label="addLabel" @click="emit('add')" />
		</div>
		<div v-if="error" role="alert" class="px-3.5 pb-2 text-meta text-vecto-danger-ink">{{ error }}</div>
		<table class="w-full table-fixed border-separate border-spacing-0">
			<thead>
				<tr>
					<th
						v-for="c in columns"
						:key="c.key"
						scope="col"
						:class="[TH, c.align === 'right' && 'text-right']"
						:style="{ width: c.width }"
					>
						{{ c.label }}
					</th>
					<th v-if="rows" scope="col" :class="TH" class="w-10">
						<span class="sr-only">{{ __("Actions") }}</span>
					</th>
				</tr>
			</thead>
			<tbody v-if="rows">
				<tr v-for="(row, i) in rows" :key="row.key">
					<td v-for="c in columns" :key="c.key" :class="TD">
						<Checkbox
							v-if="c.kind === 'check'"
							:model-value="!!row[c.key]"
							:aria-label="__('{0}, row {1}', [c.label, i + 1])"
							@update:model-value="(v) => emit('check', i, c.key, !!v)"
						/>
						<span
							v-else-if="c.kind === 'static' || c.fixed?.(row, i)"
							class="flex h-7 items-center tabular-nums"
							:class="c.align === 'right' ? 'justify-end' : ''"
							>{{ c.show?.(row, i) ?? "—" }}</span
						>
						<Select
							v-else-if="c.kind === 'select'"
							:model-value="(row[c.key] as string) || null"
							:options="(c.options ?? []).map((o) => ({ label: __(o), value: o }))"
							:aria-label="__('{0}, row {1}', [c.label, i + 1])"
							@update:model-value="(v) => (row[c.key] = v ?? null)"
						/>
						<LinkValue
							v-else-if="c.kind === 'link' && c.link"
							:label="c.label"
							:doctype="c.link.doctype"
							:title-field="c.link.titleField"
							:filters="c.link.filters"
							:model-value="String(row[c.key] ?? '')"
							:class="
								rowErrors[i + 1] && c.required && !row[c.key]
									? 'rounded-3 ring-1 ring-vecto-danger'
									: ''
							"
							@update:model-value="(v: string) => (row[c.key] = v || null)"
						/>
						<DatePicker
							v-else-if="c.kind === 'date'"
							:model-value="String(row[c.key] ?? '')"
							:placeholder="__('Choose a date')"
							:aria-label="__('{0}, row {1}', [c.label, i + 1])"
							@update:model-value="(v: string) => (row[c.key] = v || null)"
						/>
						<DateTimePicker
							v-else-if="c.kind === 'datetime'"
							:model-value="String(row[c.key] ?? '')"
							:placeholder="__('Choose a date and time')"
							:aria-label="__('{0}, row {1}', [c.label, i + 1])"
							@update:model-value="(v: string) => (row[c.key] = v || null)"
						/>
						<div
							v-else-if="c.kind === 'file' && c.upload"
							class="flex min-w-0 items-center gap-2"
						>
							<a
								v-if="row[c.key]"
								:href="String(row[c.key])"
								target="_blank"
								rel="noopener"
								class="min-w-0 truncate text-vecto-ink hover:underline"
								>{{ fileName(row[c.key]) }}</a
							>
							<FileUploader
								:doctype="c.upload.doctype"
								:docname="c.upload.docname"
								:private="true"
								@success="(file: UploadedFile) => (row[c.key] = file.file_url)"
							>
								<template #default="{ openFileSelector, uploading, progress }">
									<Button
										:label="
											uploading
												? __('Uploading {0}%', [progress])
												: row[c.key]
													? __('Replace')
													: __('Upload')
										"
										:loading="uploading"
										:aria-label="__('{0}, row {1}', [c.label, i + 1])"
										@click="openFileSelector"
									/>
								</template>
							</FileUploader>
						</div>
						<TextInput
							v-else
							:model-value="(row[c.key] as string) ?? ''"
							:type="c.kind === 'number' ? 'number' : (c.type ?? 'text')"
							:aria-label="__('{0}, row {1}', [c.label, i + 1])"
							:class="
								rowErrors[i + 1] && c.required && !row[c.key]
									? 'rounded-3 ring-1 ring-vecto-danger'
									: ''
							"
							@update:model-value="
								(v: string) =>
									(row[c.key] = c.kind === 'number' ? (v === '' ? null : Number(v)) : v)
							"
						/>
					</td>
					<td :class="TD" class="text-center">
						<Button
							variant="ghost"
							icon="lucide-trash-2"
							:aria-label="__('Remove row {0}', [i + 1])"
							:tooltip="__('Remove')"
							@click="emit('remove', i)"
						/>
					</td>
				</tr>
				<tr v-if="!rows.length">
					<td :class="TD" :colspan="columns.length + 1" class="text-vecto-ink-muted">
						{{ empty }}
					</td>
				</tr>
			</tbody>
			<tbody v-else>
				<tr v-for="(row, i) in saved" :key="i">
					<td v-for="c in columns" :key="c.key" :class="TD">
						<ToneBadge v-if="c.kind === 'check' && row[c.key]" :label="c.label" tone="success" />
						<a
							v-else-if="c.kind === 'file' && row[c.key]"
							:href="String(row[c.key])"
							target="_blank"
							rel="noopener"
							class="hover:underline"
							>{{ fileName(row[c.key]) }}</a
						>
						<span v-else-if="c.kind === 'date' && row[c.key]">{{
							formatDay(String(row[c.key]))
						}}</span>
						<span
							v-else-if="c.kind === 'static'"
							class="block tabular-nums"
							:class="c.align === 'right' ? 'text-right' : ''"
							>{{ c.show?.(row, i) ?? "—" }}</span
						>
						<span
							v-else-if="c.kind !== 'check'"
							class="block"
							:class="[
								c.strong && 'font-medium',
								c.align === 'right' && 'text-right tabular-nums',
							]"
						>
							{{ row[c.key] ?? "—" }}
						</span>
					</td>
				</tr>
				<tr v-if="!saved.length">
					<td :class="TD" :colspan="columns.length" class="text-vecto-ink-muted">{{ empty }}</td>
				</tr>
			</tbody>
		</table>
	</section>
</template>

<script setup lang="ts">
import { Button, Checkbox, DatePicker, DateTimePicker, FileUploader, Select, TextInput } from "frappe-ui"
import LinkValue from "@/components/list/LinkValue.vue"
import { formatDay } from "@/list/format"
import ToneBadge from "@/components/ToneBadge.vue"
import { __ } from "@/translate"

export type RowColumn = {
	key: string
	label: string
	width: string
	kind?: "text" | "check" | "link" | "number" | "date" | "datetime" | "file" | "select" | "static"
	options?: readonly string[] // kind "select"
	show?: (row: Record<string, unknown>, index: number) => string // kind "static": a value worked out elsewhere
	fixed?: (row: Record<string, unknown>, index: number) => boolean // this row shows `show`, not an input
	align?: "right"
	link?: { doctype: string; titleField: string; filters?: Record<string, unknown> }
	upload?: { doctype: string; docname: string } // where an uploaded file is attached
	type?: "text" | "tel" | "email"
	required?: boolean
	strong?: boolean
}
// `rows` is the editable draft (null when the user can't edit); `saved` is shown read-only then.
defineProps<{
	part: string
	title: string
	addLabel: string
	empty: string
	columns: RowColumn[]
	rows: { key: string; [field: string]: unknown }[] | null
	saved: Record<string, unknown>[]
	rowErrors: Record<number, string>
	error?: string
}>()
type UploadedFile = { file_url: string }
const fileName = (url: unknown) => decodeURIComponent(String(url).split("/").pop() || "")
const emit = defineEmits<{
	add: []
	remove: [index: number]
	check: [index: number, key: string, value: boolean]
}>()

const TH =
	"h-row border-y border-vecto-line bg-vecto-surface px-2.5 py-0 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "h-row border-b border-vecto-line px-2.5 py-1 [tr:last-child>&]:border-b-0"
</script>
