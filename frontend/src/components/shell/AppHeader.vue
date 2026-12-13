<template>
	<!-- Header (canvas board 01; sizes follow frappe.io): 40 px, 14 px breadcrumb. Toggle, crumbs, Vecto AI, actions. -->
	<header
		class="flex h-10 shrink-0 items-center gap-2 border-b border-vecto-line bg-vecto-surface pl-5 pr-2.5 text-base"
	>
		<nav aria-label="Breadcrumb" class="flex min-w-0 flex-1 items-center gap-1.5">
			<IconButton
				class="-ml-2"
				:label="sidebarCollapsed ? 'Expand Sidebar' : 'Collapse Sidebar'"
				:locked="sidebarLocked"
				:locked-tip="`Locked by ${lockedBy} Role Layout`"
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
					class="flex h-crumb items-center truncate rounded-lg px-1.5 text-vecto-ink-muted hover:bg-vecto-hover"
				>
					{{ crumb.label }}
				</RouterLink>
				<span
					v-else
					:aria-current="i === crumbs.length - 1 ? 'page' : undefined"
					class="flex h-crumb items-center truncate px-1.5"
					:class="i === crumbs.length - 1 ? 'font-semibold' : 'text-vecto-ink-muted'"
				>
					{{ crumb.label }}
				</span>
			</template>
		</nav>
		<IconButton
			label="Vecto AI Assistant"
			tooltip="Vecto AI Assistant (⌘J)"
			:pressed="assistantOpen"
			:locked="assistantLocked"
			:locked-tip="`Vecto AI Assistant · Kept Open by ${lockedBy} Role`"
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
