<template>
	<!-- Workspace menu (canvas board 51): `.pop` 248 px under the workspace button. One site is one workspace. -->
	<div
		role="menu"
		aria-label="Workspaces"
		class="absolute left-0 top-9.5 z-40 w-ws-menu rounded-4 border border-vecto-line bg-vecto-overlay p-1 text-shell shadow-overlay"
	>
		<div class="px-2 py-1 text-label text-vecto-ink-muted">Workspaces</div>
		<button
			type="button"
			role="menuitemradio"
			aria-checked="true"
			class="flex h-9 w-full items-center gap-2 whitespace-nowrap rounded-2 px-2 text-left hover:bg-vecto-hover"
			@click="emit('close')"
		>
			<span
				class="flex size-avatar shrink-0 items-center justify-center rounded-2 bg-vecto-primary text-2xs font-semibold text-vecto-on-primary"
			>
				{{ workspaceInitials(company || siteName) }}
			</span>
			<span class="flex min-w-0 flex-1 flex-col leading-stack">
				<span class="truncate">{{ company || siteName }}</span>
				<span class="truncate text-label text-vecto-ink-muted">
					{{ siteName }} · {{ memberCount }} {{ memberCount === 1 ? "member" : "members" }}
				</span>
			</span>
			<svg
				width="14"
				height="14"
				viewBox="0 0 24 24"
				fill="none"
				stroke="currentColor"
				stroke-width="2.2"
				aria-hidden="true"
				class="text-vecto-signal-text"
			>
				<path d="M5 12l5 5 9-10" />
			</svg>
		</button>
		<div class="my-1 h-px bg-vecto-line" role="separator" />
		<button
			v-for="item in items"
			:key="item.label"
			type="button"
			role="menuitem"
			class="flex min-h-7 w-full items-center gap-2 whitespace-nowrap rounded-2 px-2 text-left hover:bg-vecto-hover"
			@click="go(item.href)"
		>
			{{ item.label }}
		</button>
	</div>
</template>

<script setup lang="ts">
import { workspaceInitials } from "@/notifications"

defineProps<{ company: string | null; siteName: string; memberCount: number }>()
const emit = defineEmits<{ close: [] }>()

const items = [
	{ label: "Workspace Settings", href: "/app/tms-settings" },
	{ label: "Open Desk", href: "/app/vecto" },
]

function go(href: string) {
	emit("close")
	window.location.href = href
}
</script>
