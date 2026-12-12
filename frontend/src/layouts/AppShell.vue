<template>
	<div class="flex h-screen bg-vecto-paper text-vecto-ink">
		<!-- region: nav -->
		<nav
			id="nav"
			:class="layout.nav.collapsed ? 'w-14' : 'w-56'"
			class="flex shrink-0 flex-col border-r border-vecto-line bg-vecto-surface transition-all"
			aria-label="Main"
		>
			<RouterLink to="/" class="flex h-12 items-center gap-2 px-4">
				<span class="h-5 w-5 shrink-0 rounded-md bg-vecto-signal" aria-hidden="true" />
				<span v-if="!layout.nav.collapsed" class="font-semibold">Vecto</span>
			</RouterLink>
			<RouterLink
				v-for="item in navItems"
				:key="item.to"
				:to="item.to"
				class="mx-2 flex items-center gap-2 rounded-md border-l-2 border-transparent px-2 py-1.5 text-sm text-vecto-ink-secondary hover:bg-vecto-raised"
				active-class="!border-vecto-signal bg-vecto-raised !text-vecto-ink"
				:exact-active-class="item.exact ? '!border-vecto-signal bg-vecto-raised !text-vecto-ink' : ''"
			>
				<span class="w-5 text-center" aria-hidden="true">{{ item.icon }}</span>
				<span v-if="!layout.nav.collapsed">{{ item.label }}</span>
			</RouterLink>
			<div class="mt-auto p-2">
				<button
					class="w-full rounded-md px-2 py-1.5 text-left text-sm text-vecto-ink-muted hover:bg-vecto-raised disabled:cursor-not-allowed disabled:opacity-60"
					:aria-label="layout.nav.collapsed ? 'Expand navigation' : 'Collapse navigation'"
					:disabled="layout.locked('nav.collapsed')"
					:title="layout.locked('nav.collapsed') ? LOCKED_HINT : undefined"
					@click="layout.set('nav.collapsed', !layout.nav.collapsed)"
				>
					<span v-if="layout.locked('nav.collapsed')" aria-hidden="true">🔒 </span>
					{{ layout.nav.collapsed ? "»" : "« Collapse" }}
				</button>
			</div>
		</nav>

		<div class="flex min-w-0 flex-1 flex-col">
			<header class="flex h-12 items-center gap-3 border-b border-vecto-line bg-vecto-surface px-4">
				<input
					ref="search"
					v-model="query"
					type="search"
					placeholder="Search loads (⌘K)"
					aria-label="Search loads"
					class="w-72 rounded-md border border-vecto-line bg-vecto-raised px-3 py-1 text-sm placeholder:text-vecto-ink-muted"
					@keydown.enter="runSearch"
				/>
				<div class="ml-auto flex items-center gap-2">
					<Button
						variant="ghost"
						:label="theme === 'dark' ? 'Light' : 'Dark'"
						@click="theme = toggleTheme()"
					/>
					<Button
						variant="ghost"
						:label="
							(layout.locked('chat.open') ? '🔒 ' : '') +
							(layout.chat.open ? 'Hide assistant' : 'Assistant')
						"
						:disabled="layout.locked('chat.open')"
						:title="layout.locked('chat.open') ? LOCKED_HINT : undefined"
						@click="layout.set('chat.open', !layout.chat.open)"
					/>
					<Dropdown :options="userMenu">
						<Button variant="ghost" :label="session.boot?.full_name || 'Account'" />
					</Dropdown>
				</div>
			</header>

			<!-- region: workspace -->
			<main id="workspace" class="min-h-0 flex-1 overflow-auto p-6">
				<slot />
			</main>
		</div>

		<!-- region: chat -->
		<aside
			v-if="layout.chat.open"
			id="chat"
			:class="layout.chat.fullScreen ? 'fixed inset-0 z-40' : 'w-96'"
			class="flex shrink-0 flex-col border-l border-vecto-line bg-vecto-surface"
			aria-label="Vecto Assistant"
		>
			<div class="flex h-12 items-center gap-2 border-b border-vecto-line px-4">
				<span class="h-3 w-3 rounded-sm bg-vecto-signal" aria-hidden="true" />
				<span class="text-sm font-medium">Vecto Assistant</span>
				<Button
					class="ml-auto"
					variant="ghost"
					:label="
						(layout.locked('chat.fullScreen') ? '🔒 ' : '') +
						(layout.chat.fullScreen ? 'Exit full screen' : 'Full screen')
					"
					:disabled="layout.locked('chat.fullScreen')"
					:title="layout.locked('chat.fullScreen') ? LOCKED_HINT : undefined"
					@click="layout.set('chat.fullScreen', !layout.chat.fullScreen)"
				/>
			</div>
			<EmptyState
				class="flex-1"
				title="The assistant is coming"
				text="Chat arrives with the M1 chat epic. Agents can already use Vecto through MCP (docs/CONNECT_AI_CLIENT.md)."
			/>
		</aside>
	</div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue"
import { useRouter } from "vue-router"
import { Button, Dropdown } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import { useLayout } from "@/stores/layout"
import { useSession } from "@/stores/session"
import { currentTheme, toggleTheme } from "@/theme"

const layout = useLayout()
const session = useSession()
const router = useRouter()
const theme = ref(currentTheme())
const query = ref("")
const search = ref<HTMLInputElement | null>(null)

const navItems = [
	{ to: "/", label: "Home", icon: "⌂", exact: true },
	{ to: "/loads", label: "Loads", icon: "▤", exact: false },
]
const LOCKED_HINT = "Set by your role's layout"
const userMenu = [
	{ label: "Reset layout to role default", onClick: () => layout.reset() },
	{ label: "Open Desk", onClick: () => (window.location.href = "/app/vecto") },
	{ label: "Log out", onClick: () => (window.location.href = "/api/method/logout") },
]

function runSearch() {
	router.push({ path: "/loads", query: query.value ? { q: query.value } : {} })
}

function onKey(event: KeyboardEvent) {
	if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
		event.preventDefault()
		search.value?.focus()
	}
}
onMounted(() => window.addEventListener("keydown", onKey))
onBeforeUnmount(() => window.removeEventListener("keydown", onKey))
</script>
