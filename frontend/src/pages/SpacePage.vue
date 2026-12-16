<template>
	<!-- A page of a Space (ADR-0010, brief 0023): a 12-column grid of blocks. Reached at /s/<space>/p/<page> or at the
	     older URL the page keeps (/loads). -->
	<div v-if="space.error" class="m-6 flex flex-col items-start gap-2">
		<ErrorState :error="space.error" />
		<Button :label="__('Retry')" @click="space.load(spaceId, true)" />
	</div>
	<div v-else-if="!space.space" class="flex flex-col gap-3 p-4" aria-busy="true">
		<div class="h-9 w-72 animate-pulse rounded-3 bg-vecto-line" />
		<div class="h-40 animate-pulse rounded-4 bg-vecto-line" />
	</div>
	<NotFound v-else-if="!page" />
	<div
		v-else
		:data-part="`${space.space.id}.page.${page.id}`"
		class="grid h-full min-h-0 grid-cols-12 content-start"
		:class="page.blocks.length > 1 ? 'auto-rows-min gap-3 p-4' : 'grid-rows-[minmax(0,1fr)]'"
	>
		<BlockHost
			v-for="block in blocks"
			:key="block.instance"
			:block="block"
			:style="{
				gridColumn: `${block.layout.x + 1} / span ${block.layout.w}`,
				gridRow: `${block.layout.y + 1} / span ${block.layout.h ?? 1}`,
			}"
			class="h-full"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, watch } from "vue"
import { Button } from "frappe-ui"
import BlockHost from "@/components/space/BlockHost.vue"
import ErrorState from "@/components/ErrorState.vue"
import NotFound from "@/pages/NotFound.vue"
import { providePageContext } from "@/registry/context"
import { provideDataLayer } from "@/registry/data"
import { useSpace } from "@/stores/space"
import { __ } from "@/translate"

const props = defineProps<{ spaceId?: string; pageSlug?: string; legacyPath?: string }>()
const space = useSpace()
const spaceId = computed(() => props.spaceId || "vecto")

watch(spaceId, (id) => space.load(id), { immediate: true })

const page = computed(() =>
	space.space?.id === spaceId.value
		? space.page(props.pageSlug ? { slug: props.pageSlug } : { legacyPath: props.legacyPath })
		: undefined,
)
// Rows first, then columns, so the reading order follows the layout.
const blocks = computed(() =>
	[...(page.value?.blocks ?? [])].sort((a, b) => a.layout.y - b.layout.y || a.layout.x - b.layout.x),
)

// Blocks share the page's context and data (brief 0024); another page starts with neither.
providePageContext(() => blocks.value)
const data = provideDataLayer()
watch(
	() => `${spaceId.value}/${page.value?.id}`,
	() => data.clear(),
)
</script>
