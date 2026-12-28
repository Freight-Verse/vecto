<template>
	<!-- A record picker for a filter value: Frappe UI Combobox searching the server; IDs in, titles shown. -->
	<Combobox
		v-model:query="query"
		:model-value="modelValue || null"
		:options="options"
		:filterable="false"
		:loading="loading"
		:placeholder="__('Choose {0}', [label])"
		:aria-label="`${label} value`"
		:empty-text="__('No matches')"
		@update:model-value="choose"
		@update:open="(open: boolean) => open && search()"
	/>
</template>

<script setup lang="ts">
import { __ } from "@/translate"
import { computed, ref, watch } from "vue"
import { Combobox } from "frappe-ui"
import { get } from "@/api"

const props = defineProps<{
	label: string
	doctype: string
	titleField: string
	extra?: string[] // fixed choices shown before the records, e.g. Assigned / Unassigned
	modelValue: string
	title?: string
	filters?: Record<string, unknown> // narrows the choices, e.g. { carrier: "…" } for drivers
}>()
const emit = defineEmits<{ "update:modelValue": [value: string, title: string] }>()

const query = ref("")
const loading = ref(false)
const results = ref<{ name: string; title: string }[]>([])

const options = computed(() => {
	const fixed = (props.extra ?? []).map((x) => ({ label: __(x), value: x }))
	const found = results.value.map((r) => ({ label: r.title, value: r.name }))
	const current =
		props.modelValue &&
		!found.some((o) => o.value === props.modelValue) &&
		!props.extra?.includes(props.modelValue)
			? [{ label: props.title || props.modelValue, value: props.modelValue }]
			: []
	return [...fixed, ...current, ...found]
})

let timer: ReturnType<typeof setTimeout> | undefined
let ticket = 0 // only the latest search's answer is shown: an older one may be for other text or another scope
async function search() {
	const mine = ++ticket
	loading.value = true
	try {
		const rows = await get<Record<string, string>[]>("frappe.client.get_list", {
			doctype: props.doctype,
			fields: ["name", props.titleField],
			filters: [
				...Object.entries(props.filters ?? {}).map(([k, v]) => [k, "=", v]),
				...(query.value ? [[props.titleField, "like", `%${query.value}%`]] : []),
			],
			order_by: `${props.titleField} asc`,
			limit_page_length: 20,
		})
		if (mine === ticket)
			results.value = rows.map((r) => ({ name: r.name, title: r[props.titleField] || r.name }))
	} catch {
		if (mine === ticket) results.value = []
	} finally {
		if (mine === ticket) loading.value = false
	}
}
// Another DocType or scope (a driver picker whose carrier changed): the old choices go, and a search going is dropped.
watch(
	// One string: an equal filter object made again on a re-render isn't another scope.
	() => JSON.stringify([props.doctype, props.titleField, props.filters ?? {}]),
	() => {
		ticket++
		results.value = []
		loading.value = false
	},
)
watch(query, () => {
	clearTimeout(timer)
	timer = setTimeout(search, 250)
})

function choose(value: unknown) {
	const v = value == null ? "" : String(value)
	const option = options.value.find((o) => o.value === v)
	emit("update:modelValue", v, option?.label ?? v)
}
</script>
