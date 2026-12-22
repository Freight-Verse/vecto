<template>
	<!-- Check History (brief 0027, canvas board 27): the last 10 registry checks and policy changes (board 191),
	     newest first. A check that changed
	     the carrier's compliance (brief 0029, board 165) is marked with a bar in the new state's colour, the change
	     message, the state change and the changed fields under it. -->
	<section
		data-part="vecto.carrier.form.compliance.history"
		class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
		aria-labelledby="check-history"
	>
		<div class="flex items-baseline gap-2 px-3.5 py-2.5">
			<h2 id="check-history" class="font-semibold">{{ __("Check History") }}</h2>
			<span v-if="history.length" class="text-label text-vecto-ink-muted">
				{{ __("Last 10, newest first") }}
			</span>
		</div>
		<p v-if="!history.length" class="border-t border-vecto-line px-3.5 py-3 text-vecto-ink-muted">
			{{ __("Never checked.") }}
		</p>
		<table v-else class="w-full table-fixed border-separate border-spacing-0">
			<thead>
				<tr>
					<th scope="col" :class="TH" class="w-[19%]">{{ __("Checked") }}</th>
					<th scope="col" :class="TH" class="w-[15%]">{{ __("Checked By") }}</th>
					<th scope="col" :class="TH" class="w-[12%]">{{ __("Result") }}</th>
					<th scope="col" :class="TH" class="w-[54%]">{{ __("Changes") }}</th>
				</tr>
			</thead>
			<tbody>
				<tr
					v-for="h in rows"
					:key="h.row.snapshot ?? h.row.event?.name"
					:data-event="h.event ? h.row.event?.name : undefined"
					:class="h.event ? 'align-top' : undefined"
				>
					<td :class="[TD, h.event ? ['py-1.75', BAR[h.event.tone]] : undefined]">
						{{ formatStamp(h.row.checked_at) }}
					</td>
					<td :class="[TD, h.event ? 'py-1.75' : undefined]" :title="h.row.source">
						{{ h.row.checked_by_title ?? "—" }}
					</td>
					<td :class="[TD, h.event ? 'py-1.75' : undefined]">
						<span class="inline-flex items-center gap-1.5" :class="RESULT_TEXT[h.row.result]">
							<span
								v-if="h.row.result !== 'Found' && h.row.result !== 'Policy'"
								class="size-1.5 shrink-0 rounded-full"
								:class="TONE_DOT[RESULT[h.row.result].tone]"
								aria-hidden="true"
							/>
							{{ RESULT[h.row.result].label }}
						</span>
					</td>
					<td
						v-if="h.event"
						class="whitespace-normal border-b border-vecto-line px-2.5 py-1.75 [tr:last-child>&]:border-b-0"
					>
						<div class="flex flex-wrap items-baseline gap-x-2.5">
							<span class="font-medium text-vecto-ink">{{ h.event.message }}</span>
							<span
								class="inline-flex items-center gap-1.5 whitespace-nowrap font-medium"
								:class="STATE_TEXT[h.event.tone]"
							>
								<span
									class="size-1.5 shrink-0 rounded-full"
									:class="TONE_DOT[h.event.tone]"
									aria-hidden="true"
								/>
								{{ h.event.states }}
							</span>
						</div>
						<div class="mt-px text-label text-vecto-ink-muted">{{ h.changes }}</div>
					</td>
					<td v-else :class="[TD, changeTone(h.row)]" :title="h.changes">{{ h.changes }}</td>
				</tr>
			</tbody>
		</table>
	</section>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { formatStamp } from "@/list/format"
import { TONE_DOT, type Tone } from "@/list/tones"
import { __ } from "@/translate"
import type { RegistryCheckRow } from "@/types"
import { RESULT, changesText, eventLine } from "./fmcsaCheck"

const props = defineProps<{ history: RegistryCheckRow[] }>()

const rows = computed(() =>
	props.history.map((row) => ({ row, event: eventLine(row), changes: changesText(row) })),
)

const TH =
	"h-row border-y border-vecto-line bg-vecto-surface px-2.5 py-0 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "h-row truncate border-b border-vecto-line px-2.5 py-0 [tr:last-child>&]:border-b-0"

// Board 165: the bar and the state change take the new state's colour.
const BAR: Record<Tone, string> = {
	neutral: "shadow-[inset_3px_0_0_var(--v-ink-muted)]",
	info: "shadow-[inset_3px_0_0_var(--v-info)]",
	warning: "shadow-[inset_3px_0_0_var(--v-warning)]",
	danger: "shadow-[inset_3px_0_0_var(--v-danger)]",
	success: "shadow-[inset_3px_0_0_var(--v-success)]",
}
const STATE_TEXT: Record<Tone, string> = {
	neutral: "text-vecto-ink-secondary",
	info: "text-vecto-info-ink",
	warning: "text-vecto-warning-ink",
	danger: "text-vecto-danger-ink",
	success: "text-vecto-success-ink",
}
const RESULT_TEXT: Record<RegistryCheckRow["result"], string> = {
	Found: "text-vecto-ink-secondary",
	"Not Found": "text-vecto-warning-ink",
	Error: "text-vecto-danger-ink",
	Policy: "text-vecto-ink-secondary",
}

function changeTone(row: RegistryCheckRow): string | undefined {
	if (row.result === "Error") return "text-vecto-danger-ink"
	if (!row.changes?.length) return "text-vecto-ink-secondary"
	return undefined
}
</script>
