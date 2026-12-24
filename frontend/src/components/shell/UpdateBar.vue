<template>
	<!-- Board 213b: one bar for the whole workspace when a newer Vecto is deployed or several blocks need it. Calm (info
	     blue), announced politely; Reload is the only action. -->
	<div
		v-if="showUpdateBar"
		role="status"
		aria-live="polite"
		class="flex h-11 shrink-0 items-center gap-2 border-b border-vecto-line bg-vecto-info-tint px-3.5 text-shell text-vecto-ink"
		data-part="vecto.shell.update_bar"
	>
		<VIcon name="updated" :size="15" :stroke-width="2" class="text-vecto-info-ink" />
		<span class="min-w-0 flex-1 truncate">
			<b>{{ __("A new version of Vecto is ready") }}</b>
			<span class="text-vecto-ink-secondary">
				· {{ __("Reload to get it. Nothing you saved is lost.") }}</span
			>
			<span v-if="unsaved" class="text-vecto-warning-ink">
				· {{ __("Reload discards unsaved changes on this page: {0}.", [unsaved]) }}</span
			>
		</span>
		<Button variant="solid" @click="reloadPage">{{ __("Reload") }}</Button>
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { Button } from "frappe-ui"
import VIcon from "@/components/VIcon.vue"
import { reloadPage, showUpdateBar } from "@/build"
import { __ } from "@/translate"
import { unsavedSummary } from "@/unsaved"

const unsaved = computed(() => unsavedSummary())
</script>
