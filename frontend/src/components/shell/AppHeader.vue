<template>
	<!-- Header: canvas board 01 exactly. 44 px; toggle, divider, breadcrumb; then Vecto AI and page actions. -->
	<header
		class="flex h-11 shrink-0 items-center gap-1.5 border-b border-vecto-line bg-vecto-surface pl-4 pr-3 text-shell text-vecto-ink"
	>
		<nav :aria-label="__('Breadcrumb')" class="flex min-w-0 flex-1 items-center gap-1.5">
			<IconButton
				class="-ml-2"
				:label="sidebarCollapsed ? __('Expand Sidebar') : __('Collapse Sidebar')"
				:locked="sidebarLocked"
				:locked-tip="__('Locked by {0} Role Layout', [lockedBy])"
				side="bottom"
				@click="emit('toggle-sidebar')"
			>
				<VIcon name="sidebar" :stroke-width="1.8" />
			</IconButton>
			<span class="mx-0.5 h-4 w-px bg-vecto-line" aria-hidden="true" />
			<template v-for="(crumb, i) in crumbs" :key="i">
				<span v-if="i > 0" class="text-vecto-line-strong" aria-hidden="true">/</span>
				<RouterLink
					v-if="crumb.to"
					:to="crumb.to"
					class="flex h-crumb items-center truncate rounded-3 border border-transparent px-1.5 text-vecto-ink-muted hover:bg-vecto-hover"
				>
					{{ crumb.label }}
				</RouterLink>
				<span
					v-else
					:aria-current="i === crumbs.length - 1 ? 'page' : undefined"
					class="flex h-crumb items-center truncate rounded-3 border border-transparent px-1.5"
					:class="i === crumbs.length - 1 ? 'font-semibold' : 'text-vecto-ink-muted'"
				>
					{{ crumb.label }}
				</span>
			</template>
			<!-- Pages add to the breadcrumb (status badge, Unsaved changes) with <Teleport defer to="#page-crumb-extra">. -->
			<span id="page-crumb-extra" class="flex min-w-0 items-center gap-1.5" />
		</nav>
		<!-- Hidden while the panel is open: the Vecto AI mark shows once (board 176); the panel has Close. -->
		<IconButton
			v-if="!assistantOpen"
			:label="__('Vecto AI')"
			:tooltip="__('Vecto AI (⌘J)')"
			:locked="assistantLocked"
			:locked-tip="__('Vecto AI · Kept Open by {0} Role', [lockedBy])"
			aria-keyshortcuts="Meta+J"
			@click="emit('toggle-assistant')"
		>
			<VectoSparkle />
		</IconButton>
		<!-- Pages put their own actions here with <Teleport defer to="#page-actions">. -->
		<div id="page-actions" class="flex items-center gap-1.5" />
	</header>
</template>

<script setup lang="ts">
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import VectoSparkle from "@/components/VectoSparkle.vue"

export type Crumb = { label: string; to?: string }

defineProps<{
	crumbs: Crumb[]
	sidebarCollapsed: boolean
	sidebarLocked: boolean
	assistantOpen: boolean
	assistantLocked: boolean
	lockedBy: string
}>()
const emit = defineEmits<{ "toggle-sidebar": []; "toggle-assistant": [] }>()
</script>
