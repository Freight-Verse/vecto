<template>
	<!-- Check History (brief 0027, canvas board 27): the last 10 registry checks, newest first. -->
	<section
		data-part="vecto.carrier.form.compliance.history"
		class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
		aria-labelledby="check-history"
	>
		<div class="px-3.5 py-2.5">
			<h2 id="check-history" class="font-semibold">{{ __("Check History") }}</h2>
		</div>
		<p v-if="!history.length" class="border-t border-vecto-line px-3.5 py-3 text-vecto-ink-muted">
			{{ __("Never checked.") }}
		</p>
		<table v-else class="w-full table-fixed border-separate border-spacing-0">
			<thead>
				<tr>
					<th scope="col" :class="TH" class="w-[22%]">{{ __("Checked") }}</th>
					<th scope="col" :class="TH" class="w-[18%]">{{ __("Checked By") }}</th>
					<th scope="col" :class="TH" class="w-[14%]">{{ __("Result") }}</th>
					<th scope="col" :class="TH" class="w-[46%]">{{ __("Changes") }}</th>
				</tr>
			</thead>
			<tbody>
				<tr v-for="h in history" :key="h.snapshot">
					<td :class="TD">{{ formatStamp(h.checked_at) }}</td>
					<td :class="TD" :title="h.source">{{ h.checked_by_title ?? "—" }}</td>
					<td :class="TD">
						<ToneBadge :label="RESULT[h.result].label" :tone="RESULT[h.result].tone" />
					</td>
					<td :class="TD" :title="changesText(h)">{{ changesText(h) }}</td>
				</tr>
			</tbody>
		</table>
	</section>
</template>

<script setup lang="ts">
import ToneBadge from "@/components/ToneBadge.vue"
import { formatStamp } from "@/list/format"
import { __ } from "@/translate"
import type { RegistryCheckRow } from "@/types"
import { RESULT, changesText } from "./fmcsaCheck"

defineProps<{ history: RegistryCheckRow[] }>()

const TH =
	"h-row border-y border-vecto-line bg-vecto-surface px-2.5 py-0 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "h-row truncate border-b border-vecto-line px-2.5 py-0 [tr:last-child>&]:border-b-0"
</script>
