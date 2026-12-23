<template>
	<!-- The Settings screen's frame (brief 0037, board 29): the section list, then the section with its title,
	     description and actions. Every section uses it, Carrier Compliance included. -->
	<div class="flex h-full min-h-0 text-shell" :data-part="part">
		<!-- The same item, heading and selected styles as the app sidebar (AppSidebar.vue, boards 01 and 29). -->
		<nav
			:aria-label="__('Settings')"
			class="flex w-sidebar shrink-0 flex-col gap-px overflow-y-auto border-r border-vecto-line bg-vecto-surface px-2 pb-2 pt-1 text-shell text-vecto-ink"
			data-part="vecto.settings.nav"
		>
			<template v-for="g in groups" :key="g.group">
				<div
					class="mt-1.5 flex h-nav-head shrink-0 items-center px-2.25 text-label font-medium text-vecto-ink-muted"
				>
					{{ g.group }}
				</div>
				<RouterLink
					v-for="link in g.links"
					:key="link.page"
					:to="link.to"
					:aria-current="link.page === page ? 'page' : undefined"
					class="relative flex h-row w-full items-center whitespace-nowrap rounded-3 px-2.25 text-vecto-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal max-lg:min-h-10"
					:class="link.page === page ? 'bg-vecto-raised shadow-inset-line' : 'hover:bg-vecto-hover'"
				>
					<span
						v-if="link.page === page"
						class="absolute -left-2 bottom-1.75 top-1.75 w-0.75 rounded-marker bg-vecto-signal"
						aria-hidden="true"
					/>
					{{ link.label }}
				</RouterLink>
			</template>
		</nav>

		<div class="min-w-0 flex-1 overflow-auto bg-vecto-paper">
			<div class="flex max-w-[1180px] flex-col gap-3 px-4 py-3.5">
				<div v-if="title" class="flex flex-wrap items-start gap-3">
					<div class="min-w-0 flex-1">
						<h1 class="text-[16px] font-semibold">{{ title }}</h1>
						<p v-if="description" class="mt-0.5 text-vecto-ink-secondary">{{ description }}</p>
					</div>
					<slot name="actions" />
				</div>
				<slot />
			</div>
		</div>
		<slot name="side" />
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { RouterLink, useRouter } from "vue-router"
import { settingsGroups } from "@/settings"
import { useSpace } from "@/stores/space"
import { useRecordTitle } from "@/recordTitle"
import { useSecondaryNav } from "@/secondaryNav"
import { __ } from "@/translate"

// `crumb` names the section in the breadcrumb when it draws its own heading (Carrier Compliance).
const props = defineProps<{
	page: string
	part: string
	title?: string
	description?: string
	crumb?: string
}>()
const space = useSpace()
const router = useRouter()
const groups = computed(() => settingsGroups(space.space))
useSecondaryNav() // the app sidebar folds to the rail beside the section list
// The breadcrumb reads Settings / <section> (board 29).
useRecordTitle(
	computed(() => props.crumb ?? props.title),
	() => router.currentRoute.value.path,
)
</script>
