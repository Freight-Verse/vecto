<template>
	<!-- One card of a record's fields (brief 0022): editable from the draft, or read-only. A stable `data-part` ID per
	     card (ADR-0010). -->
	<section
		:data-part="id"
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		:aria-labelledby="id"
	>
		<h2 :id="id" class="mb-2.5 font-semibold">{{ title }}</h2>
		<div class="grid gap-x-3.5 gap-y-2.5" :class="grid">
			<div v-for="f in fields" :key="f.key" class="flex min-w-0 flex-col gap-0.75">
				<label :for="`r-${f.key}`" class="text-meta text-vecto-ink-muted">
					{{ f.label }}<span v-if="f.required" class="text-vecto-danger-ink"> *</span>
				</label>
				<template v-if="draft && editable">
					<Select
						v-if="f.kind === 'select'"
						:id="`r-${f.key}`"
						:model-value="(draft.fields[f.key] as string) || null"
						:options="(f.options ?? []).map((o) => ({ label: __(o), value: o }))"
						@update:model-value="(v) => (draft!.fields[f.key] = v ?? null)"
					/>
					<DatePicker
						v-else-if="f.kind === 'date'"
						:id="`r-${f.key}`"
						:model-value="String(draft.fields[f.key] ?? '')"
						:placeholder="__('Choose a date')"
						@update:model-value="(v: string) => (draft!.fields[f.key] = v || null)"
					/>
					<TextInput
						v-else
						:id="`r-${f.key}`"
						:model-value="(draft.fields[f.key] as string | number) ?? ''"
						:type="inputType(f)"
						:class="fieldErrors[f.key] ? 'rounded-3 ring-1 ring-vecto-danger' : ''"
						:aria-invalid="!!fieldErrors[f.key] || undefined"
						@update:model-value="
							(v: string) =>
								(draft!.fields[f.key] =
									f.kind === 'number' ? (v === '' ? null : Number(v)) : v)
						"
					/>
				</template>
				<div v-else :id="`r-${f.key}`" class="flex h-7 items-center truncate">{{ shown(f) }}</div>
				<span v-if="fieldErrors[f.key]" class="text-meta text-vecto-danger-ink">{{
					fieldErrors[f.key]
				}}</span>
			</div>
		</div>
	</section>
</template>

<script setup lang="ts">
import { DatePicker, Select, TextInput } from "frappe-ui"
import { formatDay, formatMoney } from "@/list/format"
import type { RecordDraft } from "@/recordDraft"
import { __ } from "@/translate"

export type RecordField = {
	key: string
	label: string
	required?: boolean
	kind?: "text" | "tel" | "email" | "number" | "money" | "date" | "select"
	options?: string[]
}
const props = defineProps<{
	id: string
	title: string
	grid: string // Tailwind grid columns, e.g. grid-cols-3
	fields: RecordField[]
	record: Record<string, unknown>
	editable: boolean
	fieldErrors: Record<string, string>
	currency?: string | null
}>()
const draft = defineModel<RecordDraft | null>("draft", { required: true })

const numeric = (f: RecordField) => f.kind === "number" || f.kind === "money"
function inputType(f: RecordField): "text" | "tel" | "email" | "number" {
	if (numeric(f)) return "number"
	return f.kind === "tel" || f.kind === "email" ? f.kind : "text"
}

function shown(f: RecordField) {
	const value = props.record[f.key]
	if (value === null || value === undefined || value === "") return "—"
	if (f.kind === "date") return formatDay(String(value))
	if (f.kind === "money") return formatMoney(Number(value), props.currency ?? null)
	return f.kind === "select" ? __(String(value)) : String(value)
}
</script>
