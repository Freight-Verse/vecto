<template>
	<!-- The notes a rate sheet preview carries (boards 234, 237, 240): what else changes, and that quotes already sent and
	     loads already priced keep their rates. -->
	<ul v-if="notes.length" class="flex flex-col gap-1.5" data-part="vecto.rating.preview_notes">
		<li
			v-for="(note, i) in notes"
			:key="i"
			class="flex items-start gap-2 rounded-3 bg-vecto-surface px-3 py-2 text-meta text-vecto-ink-secondary"
		>
			<span class="mt-1.5 size-1.5 shrink-0 rounded-full bg-vecto-ink-muted" aria-hidden="true" />
			<span>{{ note }}</span>
		</li>
	</ul>
</template>

<script setup lang="ts">
defineProps<{ notes: string[] }>()
</script>
