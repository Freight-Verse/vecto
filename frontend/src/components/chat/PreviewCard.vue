<template>
	<!-- A change Vecto AI proposes (board 21): nothing changes until the person presses the button that names it.
	The button commits through the tool itself with the preview's key; Cancel is recorded in the AI Audit Log. -->
	<section
		class="overflow-hidden rounded-4 border border-vecto-line bg-vecto-raised"
		:aria-label="__('Preview: {0}', [part.label])"
		data-part="vecto.chat.preview"
	>
		<header
			class="flex items-center gap-2 border-b border-vecto-line bg-vecto-surface px-3 py-2 text-meta"
		>
			<span class="size-1.5 shrink-0 rounded-full" :class="dot" aria-hidden="true" />
			<span class="text-vecto-ink-secondary">{{ heading }}</span>
		</header>
		<table v-if="part.preview.changes.length" class="w-full text-left text-meta">
			<caption class="sr-only">
				{{
					__("Changes")
				}}
			</caption>
			<thead class="sr-only">
				<tr>
					<th scope="col">{{ __("Field") }}</th>
					<th scope="col">{{ __("Before") }}</th>
					<th scope="col">{{ __("After") }}</th>
				</tr>
			</thead>
			<tbody>
				<tr v-for="(c, i) in part.preview.changes" :key="i">
					<th scope="row" class="px-3 py-1 align-top font-normal text-vecto-ink-muted">
						{{ fieldLabel(c.field) }}
					</th>
					<td class="break-words px-3 py-1 align-top text-vecto-ink-muted">
						{{ changeValue(c.from) }}
					</td>
					<td class="break-words px-3 py-1 text-right align-top font-medium">
						{{ changeValue(c.to) }}
					</td>
				</tr>
			</tbody>
		</table>
		<ul
			v-if="part.preview.notifications?.length"
			class="flex flex-col gap-0.5 border-t border-vecto-line px-3 py-2 text-meta text-vecto-ink-secondary"
		>
			<li v-for="(n, i) in part.preview.notifications" :key="i">{{ n }}</li>
		</ul>
		<p
			v-if="state.error"
			role="alert"
			class="border-t border-vecto-line px-3 py-2 text-meta text-vecto-danger-ink"
		>
			{{ state.error }}
		</p>
		<footer
			v-if="!part.outcome"
			class="flex items-center justify-end gap-2 border-t border-vecto-line px-3 py-2"
		>
			<Button
				:label="__('Cancel')"
				:disabled="state.busy || state.uncertain"
				data-part="vecto.chat.preview.cancel"
				@click="emit('cancel')"
			/>
			<Button
				variant="solid"
				:label="part.label"
				:loading="state.busy"
				data-part="vecto.chat.preview.confirm"
				@click="emit('confirm')"
			/>
		</footer>
	</section>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { Button } from "frappe-ui"
import { changeValue, fieldLabel } from "@/modules/aiAudit"
import type { PreviewPart } from "@/chat"
import type { CardState } from "@/stores/chat"
import { __ } from "@/translate"

const props = defineProps<{ part: PreviewPart; state: CardState }>()
const emit = defineEmits<{ confirm: []; cancel: [] }>()
const heading = computed(() =>
	props.part.outcome === "confirmed"
		? __("Done")
		: props.part.outcome === "cancelled"
			? __("Cancelled · nothing changed")
			: __("Preview · nothing has changed yet"),
)
const dot = computed(() =>
	props.part.outcome === "confirmed"
		? "bg-vecto-success"
		: props.part.outcome === "cancelled"
			? "bg-vecto-ink-muted"
			: "bg-vecto-warning",
)
</script>
