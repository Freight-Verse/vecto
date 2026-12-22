<template>
	<!-- Connection status (board 195): only while live updates are down, one line above the profile in the sidebar
	     footer; a dot when the sidebar is collapsed. Screens keep up by polling (brief 0031 decision 5). -->
	<Tooltip v-if="offline" :text="tip" side="right">
		<div
			role="status"
			tabindex="0"
			:aria-label="__('Offline, updating every {0} seconds', [pollSeconds])"
			class="mb-1 flex h-row items-center gap-2 whitespace-nowrap rounded-3 bg-vecto-warning-tint text-meta font-medium text-vecto-warning-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
			:class="collapsed ? 'justify-center' : 'px-2.5'"
		>
			<span class="size-1.5 shrink-0 rounded-full bg-vecto-warning" aria-hidden="true" />
			<span v-if="!collapsed" class="truncate">{{
				__("Offline · updating every {0} s", [pollSeconds])
			}}</span>
		</div>
	</Tooltip>
</template>

<script setup lang="ts">
import { Tooltip } from "frappe-ui"
import { computed } from "vue"
import { __ } from "@/translate"
import { formatClock } from "@/list/format"
import { lastUpdate, pollSeconds, status } from "@/realtime"

defineProps<{ collapsed: boolean }>()

const offline = computed(() => status.value === "offline")
const tip = computed(() => {
	const base = __("Live updates are down. Screens refresh every {0} s", [pollSeconds.value])
	return lastUpdate.value ? __("{0}; last update {1}.", [base, formatClock(lastUpdate.value)]) : `${base}.`
})
</script>
