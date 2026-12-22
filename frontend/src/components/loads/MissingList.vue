<template>
	<!-- What the load lacks (boards 200, 201): danger first, severity in words as well as colour, a button per fix. -->
	<ul class="flex flex-col" :aria-label="title">
		<li
			v-for="item in missing.items"
			:key="item.code + item.message"
			class="grid border-b border-vecto-line"
			:class="
				compact
					? 'min-h-row grid-cols-[14px_minmax(0,1fr)_auto] items-center gap-2'
					: 'grid-cols-[16px_minmax(0,1fr)_auto] items-start gap-2.5 px-3.5 py-2.5'
			"
		>
			<span
				class="shrink-0"
				:class="[
					item.severity === 'danger'
						? 'lucide-circle-alert text-vecto-danger-ink'
						: 'lucide-triangle-alert text-vecto-warning-ink',
					compact ? 'size-3.5' : 'mt-px size-4',
				]"
				role="img"
				:aria-label="severityWord(item.severity)"
			/>
			<span v-if="compact" class="truncate" :title="item.message">{{ item.message }}</span>
			<div v-else class="min-w-0">
				<div class="font-medium">{{ item.message }}</div>
				<div class="mt-0.5 text-label text-vecto-ink-muted">
					{{
						item.detail
							? `${severityWord(item.severity)} · ${item.detail}`
							: severityWord(item.severity)
					}}
				</div>
			</div>
			<!-- Text in the slot, not `label`: Button names itself from `label` and would hide the full accessible name. -->
			<Button
				:variant="compact ? 'ghost' : undefined"
				:class="compact ? '!px-1.5 text-vecto-info-ink' : ''"
				:aria-label="`${fixLabel(item.fix)}: ${item.message}`"
				@click="emit('fix', item)"
			>
				{{ fixLabel(item.fix) }}
			</Button>
		</li>
	</ul>
</template>

<script setup lang="ts">
import { Button } from "frappe-ui"
import { fixLabel, missingTitle, severityWord, type Missing, type MissingItem } from "@/loadMissing"
import { computed } from "vue"

const props = defineProps<{ missing: Missing; compact?: boolean }>()
const emit = defineEmits<{ fix: [item: MissingItem] }>()
const title = computed(() => missingTitle(props.missing))
</script>
