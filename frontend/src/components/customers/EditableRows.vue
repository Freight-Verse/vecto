<template>
	<!-- A table of child rows (contacts, shipping addresses) edited in place: add, change, remove. Rows go to the server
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
					<th v-for="c in columns" :key="c.key" scope="col" :class="TH" :style="{ width: c.width }">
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
						<TextInput
							v-else
							:model-value="(row[c.key] as string) ?? ''"
							:type="c.type ?? 'text'"
							:aria-label="__('{0}, row {1}', [c.label, i + 1])"
							:class="
								rowErrors[i + 1] && c.required && !row[c.key]
									? 'rounded-3 ring-1 ring-vecto-danger'
									: ''
							"
							@update:model-value="(v: string) => (row[c.key] = v)"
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
						<span v-else-if="c.kind !== 'check'" :class="c.strong ? 'font-medium' : ''">
							{{ row[c.key] || "—" }}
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
import { Button, Checkbox, TextInput } from "frappe-ui"
import ToneBadge from "@/components/ToneBadge.vue"
import { __ } from "@/translate"

export type RowColumn = {
	key: string
	label: string
	width: string
	kind?: "text" | "check"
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
const emit = defineEmits<{
	add: []
	remove: [index: number]
	check: [index: number, key: string, value: boolean]
}>()

const TH =
	"h-row border-y border-vecto-line bg-vecto-surface px-2.5 py-0 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "h-row border-b border-vecto-line px-2.5 py-1 [tr:last-child>&]:border-b-0"
</script>
