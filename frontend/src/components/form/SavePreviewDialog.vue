<template>
	<!-- Save preview (ADR-0003): what changes, then Confirm commits once with the preview's key. Shared by every form. -->
	<Dialog
		:model-value="open"
		:title="title"
		size="2xl"
		@update:model-value="(value: boolean) => !value && emit('back')"
	>
		<template #default>
			<div class="flex flex-col gap-3 text-shell">
				<div class="flex items-center gap-1.5 text-meta font-medium text-vecto-ink-secondary">
					<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
					{{ __("Preview · nothing has changed yet") }}
				</div>
				<!-- Warn only: the save still goes ahead (brief 0035, closed facilities). -->
				<div
					v-if="warnings?.length"
					role="status"
					class="flex flex-col gap-0.5 rounded-3 bg-vecto-warning-tint px-2.5 py-2 text-vecto-warning-ink"
				>
					<div v-for="(w, i) in warnings" :key="i">{{ w }}</div>
				</div>
				<div class="overflow-clip rounded-4 border border-vecto-line">
					<table class="w-full table-fixed border-separate border-spacing-0">
						<thead>
							<tr>
								<th scope="col" :class="[TH, 'w-[30%]']">{{ __("Field") }}</th>
								<th scope="col" :class="[TH, 'w-[35%]']">{{ __("Now") }}</th>
								<th scope="col" :class="[TH, 'w-[35%]']">{{ __("After Save") }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="(row, i) in rows" :key="i">
								<td :class="TD" class="text-vecto-ink-secondary">{{ row.label }}</td>
								<td :class="TD" class="text-vecto-ink-muted line-through">{{ row.from }}</td>
								<td :class="TD" class="font-medium">{{ row.to }}</td>
							</tr>
						</tbody>
					</table>
				</div>
				<p class="text-label text-vecto-ink-muted">
					{{
						__(
							"Confirm sends the same request again with one key, so a double click saves only once.",
						)
					}}
				</p>
			</div>
		</template>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button variant="ghost" :label="__('Back')" @click="emit('back')" />
				<Button
					variant="solid"
					:label="__('Confirm Save')"
					:loading="busy"
					@click="emit('confirm')"
				/>
			</div>
		</template>
	</Dialog>
</template>

<script setup lang="ts">
import { Button, Dialog } from "frappe-ui"
import { __ } from "@/translate"

export type DiffRow = { label: string; from: string; to: string }
defineProps<{ open: boolean; title: string; rows: DiffRow[]; busy: boolean; warnings?: string[] }>()
const emit = defineEmits<{ back: []; confirm: [] }>()

const TH =
	"h-row border-b border-vecto-line bg-vecto-surface px-2.5 py-0 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "h-row truncate border-b border-vecto-line px-2.5 py-0 [tr:last-child>&]:border-b-0"
</script>
