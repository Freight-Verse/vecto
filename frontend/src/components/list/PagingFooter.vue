<template>
	<!-- Paging footer (canvas board 01): 32 px, counts and page totals left, Previous / Page / Next right. -->
	<div
		class="flex h-8 shrink-0 items-center gap-3 border-t border-vecto-line bg-vecto-surface px-3 text-meta text-vecto-ink-secondary"
	>
		<span>{{ info.label }}</span>
		<span v-if="totals" class="text-label text-vecto-ink-muted">{{ totals }}</span>
		<span class="flex-1" />
		<span>Rows per Page {{ size }}</span>
		<IconButton
			:label="__('Previous Page')"
			side="top"
			:disabled="page === 0"
			class="!size-6"
			@click="emit('page', page - 1)"
		>
			<VIcon name="chevronLeft" :size="14" :stroke-width="2" />
		</IconButton>
		<span>{{ info.pageLabel }}</span>
		<IconButton
			:label="__('Next Page')"
			side="top"
			:disabled="!hasMore"
			class="!size-6"
			@click="emit('page', page + 1)"
		>
			<VIcon name="chevronRight" :size="14" :stroke-width="2" />
		</IconButton>
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import { pageInfo } from "@/list/columns"

const props = defineProps<{
	page: number
	size: number
	shown: number
	total: number
	noun: string
	hasMore: boolean
	totals?: string
}>()
const emit = defineEmits<{ page: [page: number] }>()
const info = computed(() => pageInfo(props.page, props.size, props.shown, props.total, props.noun))
</script>
