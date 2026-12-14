<template>
	<!-- Sort and Group By (canvas board 01 toolbar): Frappe UI Dropdowns anchored to icon buttons. -->
	<Dropdown :options="sortOptions" align="end">
		<Button
			variant="ghost"
			aria-label="Sort"
			tooltip="Sort"
			:class="sorts.length ? 'bg-vecto-hover' : ''"
		>
			<template #icon><VIcon name="sort" :stroke-width="1.8" /></template>
		</Button>
	</Dropdown>
	<Dropdown :options="groupOptions" align="end">
		<Button
			variant="ghost"
			aria-label="Group By"
			tooltip="Group By"
			:class="groupBy ? 'bg-vecto-hover' : ''"
		>
			<template #icon><VIcon name="group" :stroke-width="1.8" /></template>
		</Button>
	</Dropdown>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { Button, Dropdown } from "frappe-ui"
import VIcon from "@/components/VIcon.vue"
import type { Sort } from "@/list/columns"

const props = defineProps<{
	sortFields: { field: string; label: string }[]
	sorts: Sort[]
	groups: { key: string; label: string }[]
	groupBy: string | null
}>()
const emit = defineEmits<{
	sort: [field: string, add: boolean]
	group: [key: string | null]
	"clear-sort": []
}>()

function mark(field: string) {
	const i = props.sorts.findIndex((s) => s.field === field)
	if (i < 0) return ""
	return (props.sorts[i].dir === "asc" ? "↑" : "↓") + (props.sorts.length > 1 ? String(i + 1) : "")
}

const sortOptions = computed(() => [
	{
		group: "Sort By · shift-click headers to add",
		options: props.sortFields.map((s) => ({
			label: mark(s.field) ? `${s.label}  ${mark(s.field)}` : s.label,
			selected: !!mark(s.field),
			onClick: () => emit("sort", s.field, false),
		})),
	},
	...(props.sorts.length
		? [{ label: "Clear Sort", icon: "lucide-x", onClick: () => emit("clear-sort") }]
		: []),
])

const groupOptions = computed(() => [
	{
		group: "Group By",
		options: [
			{ label: "None", selected: !props.groupBy, onClick: () => emit("group", null) },
			...props.groups.map((g) => ({
				label: g.label,
				selected: props.groupBy === g.key,
				onClick: () => emit("group", g.key),
			})),
		],
	},
])
</script>
