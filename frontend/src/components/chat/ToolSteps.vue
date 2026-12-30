<template>
	<!-- The tools an answer used (boards 21, 124): one row each, collapsed to "Used N tools" once the answer is done.
	Each row links to that answer's calls in the AI Audit Log. -->
	<div class="flex flex-col gap-1" data-part="vecto.chat.steps">
		<button
			v-if="collapsible"
			type="button"
			class="flex items-center gap-1.5 self-start rounded-2 text-meta text-vecto-ink-muted hover:text-vecto-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
			:aria-expanded="open"
			@click="open = !open"
		>
			<VIcon :name="open ? 'chevronDown' : 'chevronRight'" :size="12" :stroke-width="2" />
			{{ steps.length === 1 ? __("Used 1 tool") : __("Used {0} tools", [String(steps.length)]) }}
		</button>
		<ul v-show="open || !collapsible" class="flex flex-col gap-1">
			<li v-for="(step, i) in steps" :key="i" class="flex items-center gap-1.5 text-meta">
				<span
					class="size-1.5 shrink-0 rounded-full"
					:class="step.ok ? 'bg-vecto-success' : 'bg-vecto-danger'"
					aria-hidden="true"
				/>
				<RouterLink
					v-if="message"
					:to="{ name: 'ai-audit-log', query: { chat: message } }"
					class="font-mono text-label text-vecto-ink-secondary underline-offset-2 hover:underline"
					:title="__('See in the AI Audit Log')"
					>{{ step.tool }}</RouterLink
				>
				<span v-else class="font-mono text-label text-vecto-ink-secondary">{{ step.tool }}</span>
				<span :class="step.ok ? 'text-vecto-ink-muted' : 'text-vecto-danger-ink'">{{
					stepOutcome(step)
				}}</span>
			</li>
		</ul>
	</div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { RouterLink } from "vue-router"
import VIcon from "@/components/VIcon.vue"
import { stepOutcome, type StepPart } from "@/chat"
import { __ } from "@/translate"

const props = defineProps<{ steps: StepPart[]; streaming: boolean; message: string | null }>()
// Open while the answer is written; a finished answer with several tools shows them folded.
const collapsible = computed(() => !props.streaming && props.steps.length > 2)
const open = ref(false)
watch(
	() => props.streaming,
	(s) => s && (open.value = true),
)
</script>
