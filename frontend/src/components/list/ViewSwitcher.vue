<template>
	<!-- View Switcher (canvas board 07): the current view's icon and name; the menu lists the module's views. -->
	<Dropdown :options="options" placement="right">
		<Button :tooltip="__('Switch View')" aria-haspopup="menu">
			<template #prefix><VIcon :name="current.icon" :size="14" :stroke-width="1.8" /></template>
			{{ current.label }}
			<template #suffix><VIcon name="chevronDown" :size="14" class="text-vecto-ink-muted" /></template>
		</Button>
	</Dropdown>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { Button, Dropdown } from "frappe-ui"
import VIcon from "@/components/VIcon.vue"
import type { IconName } from "@/icons"
import { __ } from "@/translate"

export type ViewOption = { key: string; label: string; icon: IconName; ready: boolean }

const props = defineProps<{ views: ViewOption[]; modelValue: string }>()
const emit = defineEmits<{ "update:modelValue": [view: string] }>()

const current = computed(() => props.views.find((v) => v.key === props.modelValue) ?? props.views[0])

const options = computed(() => [
	{
		group: __("Your choice is remembered for this module"),
		options: props.views.map((v) => ({
			label: v.ready ? v.label : __("{0} · Coming Soon", [v.label]),
			...(v.key === props.modelValue && { icon: "lucide-check" }),
			disabled: !v.ready,
			onClick: () => emit("update:modelValue", v.key),
		})),
	},
])
</script>
