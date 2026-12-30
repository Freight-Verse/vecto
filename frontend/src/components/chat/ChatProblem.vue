<template>
	<!-- A problem in an answer (board 127): what happened, and the way on. What was said before it stays. -->
	<div
		role="alert"
		class="flex flex-col gap-1.5 rounded-4 border border-l-[3px] border-vecto-line bg-vecto-raised px-3 py-2.5"
		:class="view.tone === 'danger' ? 'border-l-vecto-danger' : 'border-l-vecto-warning'"
		data-part="vecto.chat.problem"
	>
		<div class="font-semibold">{{ view.title }}</div>
		<p v-if="part.message" class="text-meta text-vecto-ink-secondary">{{ part.message }}</p>
		<div v-if="view.action === 'retry' && canRetry" class="flex">
			<Button :label="__('Try Again')" :disabled="busy" @click="emit('retry')" />
		</div>
		<div v-else-if="view.action === 'settings'" class="flex">
			<Button :label="__('Open Settings')" @click="emit('settings')" />
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { Button } from "frappe-ui"
import { problemView, type ProblemPart } from "@/chat"
import { __ } from "@/translate"

const props = defineProps<{ part: ProblemPart; canManage: boolean; canRetry: boolean; busy: boolean }>()
const emit = defineEmits<{ retry: []; settings: [] }>()
const view = computed(() => problemView(props.part.code, props.canManage))
</script>
