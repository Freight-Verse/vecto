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
		class="grid h-full min-h-0 content-start"
		:class="[
			stacked ? 'grid-cols-1' : 'grid-cols-12',
			several ? 'auto-rows-min gap-3 overflow-auto p-4' : 'grid-rows-[minmax(0,1fr)]',
		]"
	>
		<Teleport v-if="canRefresh" defer to="#page-actions">
			<Button
				variant="ghost"
				icon="lucide-refresh-cw"
				:aria-label="__('Refresh Page')"
				:tooltip="__('Refresh (R)')"
				:loading="data.loading.value"
				@click="data.refreshAll()"
			/>
		</Teleport>
		<BlockHost
			v-for="block in blocks"
			:key="block.instance"
			:block="block"
			:card="several"
			:page-title="page.title"
			:style="
				stacked
					? undefined
					: {
							gridColumn: `${block.layout.x + 1} / span ${block.layout.w}`,
							gridRow: `${block.layout.y + 1} / span ${block.layout.h ?? 1}`,
						}
			"
			class="h-full"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, watch } from "vue"
import { Button } from "frappe-ui"
import BlockHost from "@/components/space/BlockHost.vue"
import ErrorState from "@/components/ErrorState.vue"
import NotFound from "@/pages/NotFound.vue"
import { providePageContext } from "@/registry/context"
import { provideDataLayer } from "@/registry/data"
import { typing } from "@/shortcuts"
import { useSpace } from "@/stores/space"
import { __ } from "@/translate"
import { NARROW_BELOW, useBelow } from "@/viewport"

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

// Narrow screens: blocks stack at full width in reading order (ADR-0010 §5, default reflow).
const narrow = useBelow(NARROW_BELOW)
const several = computed(() => (page.value?.blocks.length ?? 0) > 1)
const stacked = computed(() => narrow.value && several.value)

// Refresh, or R, reads the page's blocks again. A page that is one list has that list's own Refresh.
const canRefresh = computed(() => several.value && data.inUse.value)
function onKey(event: KeyboardEvent) {
	if (event.metaKey || event.ctrlKey || event.altKey || typing(event.target)) return
	if (event.key.toLowerCase() !== "r" || document.querySelector('[role="dialog"]')) return
	if (canRefresh.value) data.refreshAll()
}
onMounted(() => window.addEventListener("keydown", onKey))
onBeforeUnmount(() => window.removeEventListener("keydown", onKey))
</script>
