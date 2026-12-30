<template>
	<!-- A change Vecto AI proposes (board 21): nothing changes until the person presses the button that names it.
	The button asks the server to commit it through the card's own tool with the preview's key; Cancel is recorded in
	the AI Audit Log. -->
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
			<span
				v-if="part.about"
				class="ml-auto truncate font-medium"
				data-part="vecto.chat.preview.about"
				>{{ __("On {0}", [`${part.about.doctype} ${part.about.title}`]) }}</span
			>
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
			<tbody v-for="g in groups" :key="g.key">
				<tr data-part="vecto.chat.preview.record">
					<th colspan="3" scope="colgroup" class="px-3 pb-0.5 pt-2 text-left text-meta font-medium">
						{{ g.record }}
					</th>
				</tr>
				<tr v-for="(c, i) in g.changes" :key="i">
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
		<dl
			v-if="money.length"
			class="flex flex-wrap gap-x-4 gap-y-0.5 border-t border-vecto-line px-3 py-2 text-meta"
			data-part="vecto.chat.preview.money"
		>
			<div v-for="m in money" :key="m.label" class="flex gap-1.5">
				<dt class="text-vecto-ink-muted">{{ m.label }}</dt>
				<dd class="font-medium tabular-nums">{{ m.value }}</dd>
			</div>
		</dl>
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
import { changesByRecord, moneyLines, type PreviewPart } from "@/chat"
import { formatMoney } from "@/list/format"
import type { CardState } from "@/stores/chat"
import { __ } from "@/translate"

const props = defineProps<{ part: PreviewPart; state: CardState }>()
const emit = defineEmits<{ confirm: []; cancel: [] }>()
const groups = computed(() => changesByRecord(props.part.preview.changes))
const money = computed(() => moneyLines(props.part.preview.money, formatMoney))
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
