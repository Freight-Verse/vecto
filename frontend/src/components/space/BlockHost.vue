<template>
	<!-- One block of a page (ADR-0010, brief 0023): its component, or a placeholder that says why not. A failure stays
	     inside the block; the rest of the page keeps working. -->
	<section
		:data-part="`block.${block.instance}`"
		:data-component="block.component"
		class="flex min-h-0 min-w-0 flex-col"
		:aria-label="placeholder ? block.title || block.component : undefined"
	>
		<div
			v-if="placeholder"
			:role="placeholder.alert ? 'alert' : 'status'"
			:data-state="placeholder.state"
			class="m-4 flex flex-col items-start gap-1 rounded-4 border border-dashed border-vecto-line-strong bg-vecto-surface px-4 py-3.5"
		>
			<span class="font-semibold">{{ placeholder.title }}</span>
			<span class="text-vecto-ink-secondary">{{ placeholder.text }}</span>
			<span class="font-mono text-label text-vecto-ink-muted">{{ block.component }}</span>
			<Button v-if="placeholder.retry" :label="__('Retry')" class="mt-1" @click="retry" />
		</div>
		<component :is="view" v-else :key="attempt" v-bind="{ ...block.config, ...context }" />
	</section>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onErrorCaptured, ref, shallowRef, watch } from "vue"
import { Button } from "frappe-ui"
import { useBlockContext, useReportBroken } from "@/registry/context"
import { CORE_COMPONENTS } from "@/registry/core"
import { provideDenied, provideRefreshModes } from "@/registry/data"
import { ALL_MODES } from "@/realtime"
import { __ } from "@/translate"
import type { BlockState, SpaceBlock } from "@/types"

const props = defineProps<{ block: SpaceBlock }>()

const failed = ref<string | null>(null)
const attempt = ref(0)

// The record the block is bound to. Another record is a fresh start: an error or "No Access" was about the last one.
const context = useBlockContext(() => props.block)
const denied = ref(false)
provideDenied(() => (denied.value = true))
// What keeps the block current is what its component declares (brief 0031).
provideRefreshModes(props.block.refresh ?? ALL_MODES)
watch(
	() => context.value?.record?.name,
	() => {
		denied.value = false
		failed.value = null
	},
)

// The component, loaded when shown; a failed import lands in onErrorCaptured like a render error.
const view = shallowRef<ReturnType<typeof defineAsyncComponent> | null>(null)
watch(
	() => props.block.component,
	(id) => {
		const loader = CORE_COMPONENTS[id]
		view.value = loader ? defineAsyncComponent(loader) : null
	},
	{ immediate: true },
)

type Placeholder = {
	state: BlockState | "error"
	title: string
	text: string
	retry?: boolean
	alert?: boolean
}
const placeholder = computed<Placeholder | null>(() => {
	const b = props.block
	if (b.state === "no_access")
		return {
			state: "no_access",
			title: __("No Access"),
			text: __("You don't have access to {0}. Ask an administrator if you need it.", [
				b.title || b.component,
			]),
		}
	if (b.state === "needs_update")
		return {
			state: "needs_update",
			title: __("Needs an update"),
			text: __("{0} is installed at version {1}, which this page doesn't support.", [
				b.title || b.component,
				b.component_version || "?",
			]),
		}
	if (b.state === "unavailable" || !view.value)
		return {
			state: "unavailable",
			title: __("Component unavailable"),
			text: __("It comes from {0}, which isn't installed or can't be shown here yet.", [b.app]),
		}
	if (b.state === "needs_context")
		return {
			state: "needs_context",
			title: __("Needs a connection"),
			text: b.message || __("This block isn't connected to a record."),
		}
	if (denied.value)
		return {
			state: "no_access",
			title: __("No Access"),
			text: context.value?.record
				? __("You don't have access to this record. Ask an administrator if you need it.")
				: __("You don't have access to {0}. Ask an administrator if you need it.", [
						b.title || b.component,
					]),
		}
	if (failed.value)
		return {
			state: "error",
			title: __("Component unavailable"),
			text: __("{0} stopped working: {1}", [b.title || b.component, failed.value]),
			retry: true,
			alert: true,
		}
	return null
})

useReportBroken(props.block.instance, () => !!placeholder.value)

onErrorCaptured((error) => {
	failed.value = error instanceof Error ? error.message : String(error)
	return false // handled here: the page and the other blocks keep working
})

function retry() {
	failed.value = null
	attempt.value += 1
}
</script>
