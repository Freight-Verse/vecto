<template>
	<!-- Filters (canvas boards 05, 06): hover shows the applied conditions; click opens the Filter Builder. -->
	<HoverCard v-model:open="summaryOpen" :hover-delay="350" side="bottom" align="end">
		<template #trigger>
			<span class="inline-flex">
				<Popover v-model:open="open" side="bottom" align="end" :offset="6">
					<template #trigger>
						<Button
							variant="ghost"
							:aria-label="
								applied.length ? __('Filters, {0} applied', [applied.length]) : __('Filters')
							"
							aria-haspopup="dialog"
							:aria-expanded="open"
							:class="applied.length ? 'bg-vecto-hover' : ''"
						>
							<!-- #icon makes Button a fixed square; with a count it needs #prefix + content to size itself. -->
							<template v-if="applied.length" #prefix>
								<VIcon name="filter" :stroke-width="1.8" />
							</template>
							<template v-if="applied.length" #default>
								<span
									class="min-w-4 rounded-full bg-vecto-primary px-1 text-center text-2xs font-semibold text-vecto-on-primary"
								>
									{{ applied.length }}
								</span>
							</template>
							<template v-if="!applied.length" #icon>
								<VIcon name="filter" :stroke-width="1.8" />
							</template>
						</Button>
					</template>
					<div role="dialog" :aria-label="__('Filters')" class="w-filter-builder text-shell">
						<div class="flex items-center gap-2 border-b border-vecto-line py-2.5 pl-3.5 pr-2.5">
							<span class="font-semibold">{{ __("Filters") }}</span>
							<Badge variant="outline" :label="__('Match All Conditions')" />
							<span class="flex-1" />
							<Button
								variant="ghost"
								icon="lucide-x"
								:aria-label="__('Close Filters')"
								:tooltip="__('Close')"
								@click="open = false"
							/>
						</div>
						<div class="flex flex-col gap-2 px-3.5 pb-2 pt-3">
							<div
								v-for="(c, i) in draft"
								:key="i"
								class="grid grid-cols-[50px_1.25fr_0.85fr_1.25fr_28px] items-center gap-2"
							>
								<span class="text-right text-meta text-vecto-ink-muted">{{
									i === 0 ? __("Where") : __("And")
								}}</span>
								<Select
									:model-value="c.field"
									:aria-label="__('Field')"
									:options="
										fieldChoices(fields, draft, i).map((f) => ({
											label: f.label,
											value: f.key,
										}))
									"
									@update:model-value="(v) => setField(i, String(v))"
								/>
								<Select
									:model-value="c.op"
									:aria-label="__('Operator')"
									:options="
										fieldOf(c.field).ops.map((op) => ({ label: __(op), value: op }))
									"
									:disabled="fieldOf(c.field).ops.length < 2"
									@update:model-value="(v) => (c.op = v as FilterOp)"
								/>
								<MultiSelect
									v-if="fieldOf(c.field).input.kind === 'multi'"
									:model-value="c.value as string[]"
									:aria-label="__('Value')"
									:placeholder="__('Choose values')"
									:options="optionsOf(c.field)"
									@update:model-value="(v) => (c.value = v.map(String))"
								/>
								<Select
									v-else-if="fieldOf(c.field).input.kind === 'select'"
									:model-value="(c.value as string) || null"
									:aria-label="__('Value')"
									:placeholder="__('Choose a value')"
									:options="optionsOf(c.field)"
									@update:model-value="(v) => (c.value = String(v ?? ''))"
								/>
								<TextInput
									v-else-if="fieldOf(c.field).input.kind === 'text'"
									:model-value="c.value as string"
									:aria-label="__('Value')"
									:placeholder="__('Type a value')"
									@update:model-value="(v: string) => (c.value = v.trim())"
								/>
								<LinkValue
									v-else
									:label="fieldOf(c.field).label"
									v-bind="linkOf(c.field)"
									:model-value="c.value as string"
									:title="c.label"
									@update:model-value="
										(v, title) => Object.assign(c, { value: v, label: title })
									"
								/>
								<Button
									variant="ghost"
									icon="lucide-x"
									:aria-label="__('Remove Condition')"
									:tooltip="__('Remove Condition')"
									@click="draft.splice(i, 1)"
								/>
							</div>
							<p
								v-if="!draft.length"
								class="rounded-4 border border-dashed border-vecto-line-strong p-3.5 text-center text-vecto-ink-muted"
							>
								{{ __("No conditions yet. Add one to narrow this view.") }}
							</p>
							<div class="flex justify-end">
								<Button
									variant="ghost"
									icon-left="lucide-plus"
									:label="__('Add Condition')"
									:disabled="!fieldChoices(fields, draft, -1).length"
									@click="addCondition"
								/>
							</div>
						</div>
						<div
							class="flex items-center gap-1.5 border-t border-vecto-line bg-vecto-surface px-3.5 py-2.5"
						>
							<Button variant="ghost" :label="__('Clear All')" @click="draft = []" />
							<span class="flex-1" />
							<Button variant="solid" :label="__('Apply Filters')" @click="apply" />
						</div>
					</div>
				</Popover>
			</span>
		</template>
		<div class="w-filter-summary text-shell" role="tooltip">
			<div class="flex items-center justify-between px-3 pb-2 pt-2.5">
				<span class="font-semibold">{{ countLabel }}</span>
				<span class="text-label text-vecto-ink-muted">{{ viewName }}</span>
			</div>
			<div
				v-for="(c, i) in applied"
				:key="i"
				class="grid grid-cols-[112px_52px_1fr] items-center gap-2 border-t border-vecto-line px-3 py-1.5"
			>
				<span class="text-vecto-ink-secondary">{{ fieldLabel(c.field) }}</span>
				<span class="text-meta text-vecto-ink-muted">{{ __(c.op) }}</span>
				<span><Badge variant="outline" :label="shownValue(c)" /></span>
			</div>
			<p v-if="!applied.length" class="border-t border-vecto-line px-3 py-2 text-vecto-ink-muted">
				{{ __("No filters applied. Every record in this view is shown.") }}
			</p>
			<div
				class="flex items-center gap-1.5 border-t border-vecto-line bg-vecto-surface px-3 py-2 text-meta text-vecto-ink-muted"
			>
				<span class="flex-1">{{ __("Click to edit filters") }}</span>
				<KeyboardShortcut combo="F" />
			</div>
		</div>
	</HoverCard>
</template>

<script setup lang="ts">
import { __ } from "@/translate"
import { computed, ref, watch } from "vue"
import {
	Badge,
	Button,
	HoverCard,
	KeyboardShortcut,
	MultiSelect,
	Popover,
	Select,
	TextInput,
} from "frappe-ui"
import LinkValue from "@/components/list/LinkValue.vue"
import VIcon from "@/components/VIcon.vue"
import {
	emptyValue,
	fieldChoices,
	isComplete,
	valueLabel,
	type Condition,
	type FilterField,
	type FilterOp,
} from "@/list/filters"

const props = defineProps<{ fields: FilterField[]; applied: Condition[]; viewName: string }>()
const emit = defineEmits<{ apply: [conditions: Condition[]] }>()

const open = ref(false)
// The hover summary never shows while the Filter Builder is open, and closes as soon as it opens.
const hoverOpen = ref(false)
const summaryOpen = computed({
	get: () => hoverOpen.value && !open.value,
	set: (value: boolean) => (hoverOpen.value = value && !open.value),
})
const draft = ref<Condition[]>([])

const countLabel = computed(() =>
	props.applied.length
		? props.applied.length === 1
			? __("1 Filter Applied")
			: __("{0} Filters Applied", [props.applied.length])
		: __("No Filters"),
)

function fieldOf(key: string): FilterField {
	return props.fields.find((f) => f.key === key) ?? props.fields[0]
}
function fieldLabel(key: string) {
	return fieldOf(key).label
}
// Fixed values (Today, Assigned, status categories…) are keys: translated where they're shown.
function labelOf(key: string, value: string) {
	const input = fieldOf(key).input
	return ((input.kind === "multi" || input.kind === "select") && input.labels?.[value]) || __(value)
}
function shownValue(c: Condition) {
	if (Array.isArray(c.value)) return c.value.map((v) => labelOf(c.field, v)).join(", ")
	return c.label && c.label !== c.value ? c.label : __(valueLabel(c))
}

function optionsOf(key: string) {
	const input = fieldOf(key).input
	return "options" in input ? input.options.map((o) => ({ label: labelOf(key, o), value: o })) : []
}
function linkOf(key: string) {
	const input = fieldOf(key).input
	return input.kind === "link"
		? { doctype: input.doctype, titleField: input.titleField, extra: input.extra }
		: { doctype: "", titleField: "" }
}

function toggle() {
	open.value = !open.value
}
watch(open, (isOpen) => {
	if (isOpen) hoverOpen.value = false
	if (isOpen)
		draft.value = props.applied.map((c) => ({
			...c,
			value: Array.isArray(c.value) ? [...c.value] : c.value,
		}))
})

function addCondition() {
	const used = new Set(draft.value.map((c) => c.field))
	const free = fieldChoices(props.fields, draft.value, -1)
	const field = free.find((f) => !used.has(f.key)) ?? free[0]
	if (!field) return // every field is taken once
	draft.value.push({ field: field.key, op: field.ops[0], value: emptyValue(field) })
}

function setField(i: number, key: string) {
	const field = fieldOf(key)
	draft.value[i] = { field: key, op: field.ops[0], value: emptyValue(field) }
}

function apply() {
	emit("apply", draft.value.filter(isComplete))
	open.value = false
}

defineExpose({ toggle })
</script>
